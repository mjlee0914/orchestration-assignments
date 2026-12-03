# 워크플로우 엔진 인프라 어댑터
# PlannerWorkflowEngine(Protocol) 포트를 구현
# -> LangGraph 실행, PostgreSQL 트랜잭션, Langfuse 콜백 캡슐화

# [이 파일의 역할]
#   application 계층은 "계획 시작 / 승인 재개 / 되돌리기"만 요청하고,
#   LangGraph·PostgreSQL·Langfuse 같은 기술 세부사항은 모두 이 엔진 안에 숨긴다 (캡슐화)
#   → domain의 Port(PlannerWorkflowEngine)를 구현하는 Adapter (slack_sse_adapter와 같은 구조)
#
# [3개 메서드 공통 패턴]
#   1) Langfuse handler 생성
#   2) pool에서 DB 연결 빌림 (async with → 끝나면 자동 반납)
#   3) 그 연결로 checkpointer 생성 → 설계도(_base_graph)를 compile
#   4) config에 thread_id + callbacks + metadata 담아 ainvoke
#   5) aget_state로 상태 확인 → WorkflowExecutionResult로 포장해 반환

from typing import Any
from langchain_core.messages import HumanMessage
from langgraph.types import Command
from planner.domain.enums import PlanStatus
from planner.domain.plan import ApprovalDecision
from planner.domain.service.workflow_service import PlannerWorkflowEngine, WorkflowExecutionResult
from planner.infrastructure.langgraph.workflow import build_workflow_graph
from shared.core.exceptions import BadRequestException
from shared.core.logger import get_logger
from shared.infra.database import DatabaseManager
from shared.infra.observability import ObservabilityManager

logger = get_logger(__file__)

# 함수 이름 앞 _ : "이 파일 안에서만 쓰는 내부용"이라는 관례
# nodes.py의 "리스트 블록 대응"을 공용 헬퍼로 뺀 것
#   str → 그대로 / list → 문자열·text만 뽑아 줄바꿈으로 합침 / 그 외 → str()로 변환
def _extract_text_content(content: Any) -> str:
    """AIMessage content가 list[dict] 형태일 경우 text만 안전하게 병합 추출"""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        texts = []
        for item in content:
            if isinstance(item, str):
                texts.append(item)
            elif isinstance(item, dict) and "text" in item:
                texts.append(str(item["text"]))
        return "\n".join(texts)
    return str(content)

# Port(PlannerWorkflowEngine)를 명시적으로 상속 → "이 클래스는 엔진 Port의 구현체"
class LangGraphPlannerEngine(PlannerWorkflowEngine):
    # db_manager를 밖에서 받아옴 (dependency injection)
    #   → 엔진이 직접 DatabaseManager()를 만들지 않으므로 pool이 하나로 유지되고, 테스트 때 바꿔 끼우기 쉬움
    def __init__(self, db_manager: DatabaseManager):
        self._db_manager = db_manager
        # 설계도(compile 전 그래프)는 한 번만 만들어 두고,
        # compile은 요청마다 "그 요청이 빌린 연결의 checkpointer"로 한다
        self._base_graph = build_workflow_graph()

    # ─── ① 최초 계획 생성 ─────────────────────────────
    async def run_initial_plan(
            self,
            thread_id: str,
            city: str,
            max_budget: float,
            prompt: str,
    ) -> WorkflowExecutionResult:
        handler = ObservabilityManager.get_langfuse_handler()

        async with self._db_manager.pool.connection() as conn:
            checkpointer = self._db_manager.get_checkpointer(conn)
            app = self._base_graph.compile(checkpointer=checkpointer)

            # config: 그래프 실행 옵션
            #   configurable.thread_id : 어느 대화(세션)의 state를 저장/불러올지 → checkpointer가 이 값으로 구분
            #   callbacks             : Langfuse handler → LLM·tool 호출이 trace로 기록됨
            #   metadata              : Langfuse에서 session으로 묶고 tag로 검색하기 위한 정보
            config = {
                "configurable": {"thread_id": thread_id},
                "callbacks": [handler],
                "metadata": {
                    "langfuse_session_id": thread_id,
                    "langfuse_tags": ["initial_plan", city, "gpt-6-luna"]
                },
            }

            # 처음 시작하므로 state의 모든 필드를 기본값으로 채움
            #   사용자 요청은 HumanMessage 하나로 만들어 messages에 넣음 → planner 노드의 LLM이 읽음
            initial_state = {
                "messages": [HumanMessage(content=f"목적지: {city}, 가용 예산: {max_budget:,.0f}원, 요구사항: {prompt}")],
                "city": city,
                "max_budget": max_budget,
                "weather_risk": False,
                "plan_b_triggered": False,
                "requires_human_review": False,
                "human_approved": False,
                "review_comments": [],
                "iteration_count": 0,
            }

            # tool이 async 전용이라 ainvoke로 실행
            output = await app.ainvoke(initial_state, config=config)
            # aget_state: 같은 thread_id의 "현재 저장된 상태" 조회
            #   .next = 다음에 실행될 노드 목록 → 비어 있지 않으면 interrupt로 멈춘 상태
            state_snapshot = await app.aget_state(config)
            is_interrupted = bool(state_snapshot.next)

            # interrupt()에 넘긴 dict(승인자에게 보여줄 정보)를 꺼냄
            #   tasks[0].interrupts[0].value = nodes.py의 interrupt({...}) 내용
            interrupt_data = None
            if is_interrupted and state_snapshot.tasks:
                interrupt_data = state_snapshot.tasks[0].interrupts[0].value if state_snapshot.tasks[0].interrupts else None

            # 텍스트 추출 헬퍼 함수 적용
            plan_text = _extract_text_content(output["messages"][-1].content)

            # LangGraph 결과를 domain이 이해하는 결과 객체로 변환
            #   멈췄으면 WAITING_APPROVAL(승인 대기), 끝까지 갔으면 CONFIRMED
            return WorkflowExecutionResult(
                thread_id=thread_id,
                status=PlanStatus.WAITING_APPROVAL if is_interrupted else PlanStatus.CONFIRMED,
                plan_content=plan_text,
                is_interrupted=is_interrupted,
                interrupt_payload=interrupt_data,
            )

    # ─── ② 사람 결정으로 재개 (HITL) ───────────────────
    async def resume_with_decision(
            self,
            thread_id: str,
            decision: ApprovalDecision,
    ) -> WorkflowExecutionResult:
        handler = ObservabilityManager.get_langfuse_handler()

        async with self._db_manager.pool.connection() as conn:
            checkpointer = self._db_manager.get_checkpointer(conn)
            app = self._base_graph.compile(checkpointer=checkpointer)

            config = {
                "configurable": {"thread_id": thread_id},
                "callbacks": [handler],
                "metadata": {
                    "langfuse_session_id": thread_id,  # 같은 session으로 묶여 최초 실행과 이어서 보임
                    "langfuse_tags": ["hitl_resume"],
                },
            }
            # 방어 코드: 멈춰 있지 않은 세션(이미 끝났거나 없는 thread_id)에 resume하면 400 에러
            state_snapshot = await app.aget_state(config)
            if not state_snapshot.next:
                raise BadRequestException("현재 대기 중인 세션이 아닙니다.")

            # Command(resume=...) → 이 dict가 nodes.py interrupt()의 반환값(decision_payload)이 됨
            #   decision.action.value: enum → 문자열 "APPROVE" 등 (StrEnum이라 비교도 그대로 동작)
            resume_cmd = Command(resume={
                "action": decision.action.value,
                "comment": decision.comment,
                "override_budget": decision.override_budget,
            })
            output = await app.ainvoke(resume_cmd, config=config)
            # MODIFY면 planner가 재계획 후 다시 interrupt로 멈출 수 있음 → 다시 확인
            after_snapshot = await app.aget_state(config)
            is_interrupted = bool(after_snapshot.next)

            # text 추출 헬퍼 함수 적용
            plan_text = _extract_text_content(output["messages"][-1].content)

            return WorkflowExecutionResult(
                thread_id=thread_id,
                status=PlanStatus.WAITING_APPROVAL if is_interrupted else PlanStatus.CONFIRMED,
                plan_content=plan_text,
                is_interrupted=is_interrupted,
            )

    # ─── ③ Time Travel: 과거 체크포인트로 되돌려 다시 실행 ──
    async def rollback_to_checkpoint(
            self,
            thread_id: str,
            steps_back: int,
            override_instruction: str,
    ) -> WorkflowExecutionResult:
        handler = ObservabilityManager.get_langfuse_handler()

        async with self._db_manager.pool.connection() as conn:
            checkpointer = self._db_manager.get_checkpointer(conn)
            app = self._base_graph.compile(checkpointer=checkpointer)

            # aget_state_history: 이 thread의 저장 기록(세이브 포인트) 전체를 "최신 → 과거" 순서로 가져옴
            #   async generator라서 [s async for s in ...]로 list로 모음
            config = {"configurable": {"thread_id": thread_id}}
            history = [s async for s in app.aget_state_history(config)]

            # history[0] = 현재, history[1] = 한 단계 전 ... → steps_back 만큼 과거가 있어야 함
            if len(history) <= steps_back:
                raise BadRequestException(f"되돌릴 체크포인트가 부족합니다. (저장된 스냅샷: {len(history)}개)")

            # 되돌아갈 세이브 포인트의 고유 ID
            target_checkpoint = history[steps_back]
            target_checkpoint_id = target_checkpoint.config["configurable"]["checkpoint_id"]
            logger.info("[TimeTravel] 복원 목표 Checkpoint ID: %s", target_checkpoint_id)

            # fork_config: thread_id + checkpoint_id를 함께 주면 "그 시점부터" 실행
            #   과거 기록을 지우는 게 아니라, 그 지점에서 새 갈래(fork)를 만들어 이어감 (게임에서 옛 세이브 불러오기)
            fork_config = {
                "configurable": {
                    "thread_id": thread_id,
                    "checkpoint_id": target_checkpoint_id,
                },
                "callbacks": [handler],
                "metadata": {
                    "langfuse_session_id": thread_id,
                    "langfuse_tags": ["time_travel_rollback"],
                },
            }
            # 새 지시(override_instruction)를 HumanMessage로 추가하고 그 시점부터 다시 실행
            #   messages는 add_messages reducer라 과거 메시지 뒤에 이어 붙음
            output = await app.ainvoke(
                {
                    "messages": [HumanMessage(content=override_instruction)],
                    "requires_human_review": False
                    },
                    config=fork_config
            )

            # text 추출 헬퍼 함수 적용
            plan_text = _extract_text_content(output["messages"][-1].content)

            # 어느 체크포인트로 복원했는지 interrupt_payload에 담아 돌려줌
            # (실행해서 확인한 한계)
            #   1) status를 항상 CONFIRMED로 반환 → 실제로는 fork 실행 후 다시 human_approval에서 멈춰
            #      aget_state().next == ('human_approval',)인데도 CONFIRMED / is_interrupted=False로 나옴
            #   2) 되돌린 지점의 마지막 메시지가 AIMessage(tool_calls)면 (tool 실행 전 지점)
            #      그 뒤에 HumanMessage를 붙여 LLM 호출 → OpenAI 400 "No tool output found for function call"
            #      → steps_back은 tool 실행 전 지점을 피해서 골라야 함
            return WorkflowExecutionResult(
                thread_id=thread_id,
                status=PlanStatus.CONFIRMED,
                plan_content=plan_text,
                is_interrupted=False,
                interrupt_payload={"restored_checkpoint_id": target_checkpoint_id},
            )
