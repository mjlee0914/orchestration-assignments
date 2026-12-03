from langgraph.graph import END, StateGraph
from langgraph.prebuilt import ToolNode
from planner.domain.state import PlannerWorkflowState
from planner.infrastructure.langgraph.nodes import human_approval_node, planner_agent_node
from planner.infrastructure.langgraph.tools import PLANNER_MCP_TOOLS

# [그래프 구조]
#   START → planner
#   planner ─┬→ tools ──→ planner     (tool_calls 있으면: ReAct 루프)
#            ├→ human_approval        (최종안 + 검토 필요 → interrupt로 멈춤)
#            └→ END
#   human_approval ─┬→ planner        (MODIFY, iteration < 4)
#                   └→ END            (APPROVE / REJECT)
#
# [실제 실행 경로 예시]
#   1st run : planner[get_weather, evaluate_budget] → tools → planner → ⏸️interrupt
#   MODIFY  : human_approval → planner[evaluate_budget] → tools → planner → ⏸️interrupt
#   APPROVE : human_approval → END

# planner 다음 어디로 갈지 결정 (조건부 edge의 라우터 함수: 반환한 문자열 = 다음 노드 이름)
#   순서 중요: tool_calls 확인이 먼저 → tool을 다 쓰기 전엔 사람에게 보내지 않음
def route_after_planner(state: PlannerWorkflowState) -> str:
    last_msg = state["messages"][-1]
    if getattr(last_msg, "tool_calls", None):
        return "tools"
    if state.get("requires_human_review", False):
        return "human_approval"
    return END

# 사람 결정 이후 어디로 갈지 결정
#   APPROVE → END / MODIFY → planner 재계획 / REJECT → END
#   iteration_count < 4: MODIFY가 무한 반복되지 않게 막는 안전장치
def route_after_approval(state: PlannerWorkflowState) -> str:
    # state.get(키, 기본값): False는 APPROVE 결과가 아니라 "키가 없을 때" 쓰는 기본값
    #   APPROVE 거침 → human_approved=True → END
    #   MODIFY/REJECT → False / 아직 세팅 안 됨(키 없음) → 기본값 False → 다음 if로
    #   TypedDict state는 처음에 모든 키가 채워져 있지 않음 → state["키"]면 KeyError, .get()이면 안전
    if state.get("human_approved", False):
        return END
    if state.get("requires_human_review", False) and state.get("iteration_count", 0) < 4:
        return "planner"
    return END

# compile 전 그래프(설계도)만 반환
#   checkpointer는 나중에 wiring/application 쪽에서 compile(checkpointer=PostgresSaver)로 붙임
#   → 테스트할 땐 compile(checkpointer=InMemorySaver())로 바꿔 끼울 수 있음
def build_workflow_graph() -> StateGraph:
    workflow = StateGraph(PlannerWorkflowState)

    # 노드 등록 (ToolNode에 원격 FastMCP 도구 바인딩)
    #   ToolNode: LLM의 tool_calls를 읽어 실제 tool 실행 → 결과를 ToolMessage로 messages에 추가
    #   (tool이 async 전용이라 그래프는 ainvoke/astream으로 실행)
    workflow.add_node("planner", planner_agent_node)
    workflow.add_node("tools", ToolNode(PLANNER_MCP_TOOLS))
    workflow.add_node("human_approval", human_approval_node)

    # edge 연결
    workflow.set_entry_point("planner")  # START → planner

    # 조건부 edge: 라우터 반환값 → 실제 노드 매핑
    workflow.add_conditional_edges(
        "planner",
        route_after_planner,
        {
            "tools": "tools",
            "human_approval": "human_approval",
            END: END,
        }
    )
    # 고정 edge: tool 결과를 들고 다시 LLM에게 → ReAct 루프
    workflow.add_edge("tools", "planner")
    workflow.add_conditional_edges(
        "human_approval",
        route_after_approval,
        {
            "planner": "planner",
            END: END,
        }
    )

    # [실행하며 발견한 한계 (교안 설계, 참고)]
    #   1) MODIFY의 override_budget은 state만 바뀌고 LLM에게 전달 안 됨 (system prompt에 max_budget 없음)
    #      → 재계획 시 evaluate_budget 한도가 여전히 처음 값(30만)이었음. needs_review 판단에만 쓰임
    #   2) weather_risk를 세팅하는 곳이 없음 → 항상 False, 예산 조건만으로 검토 여부 결정
    return workflow
