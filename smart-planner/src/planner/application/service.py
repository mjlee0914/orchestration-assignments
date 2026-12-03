from planner.domain.plan import ApprovalDecision
from planner.domain.service.notification_service import NotificationDomainService
from planner.domain.service.workflow_service import PlannerWorkflowEngine, WorkflowExecutionResult
from shared.core.logger import get_logger


logger = get_logger(__file__)

# [application 계층 = 유스케이스 조율자 🎼]
#   직접 일하지 않고 "엔진 돌리고 → 멈췄으면 알림 보내기" 같은 순서만 정한다
#   실제 일은 Port 뒤의 Adapter(engine.py, slack_sse_adapter.py)가 한다
#
# [import를 보면 계층 규칙이 보임 = DIP]
#   domain(Port, 값 객체)과 shared만 import, infrastructure(engine, slack adapter)는 import하지 않음
#   → 실제 구현체는 wiring에서 연결
#
# [테스트하기 쉬움]
#   생성자가 Port 타입으로 받으므로, 상속 없이 모양만 맞춘 Fake 구현체를 끼워
#   LLM·DB·네트워크 없이 로직만 테스트 가능 (실제로 FakeEngine/FakeNotifier로 확인함)

class PlannerApplicationService:
    """비즈니스 유스케이스 오케스트레이션 서비스"""

    # Port 2개를 밖에서 주입받음 (dependency injection)
    #   workflow_engine      : 계획 생성/재개/되돌리기 (실제 구현 = LangGraphPlannerEngine)
    #   notification_service : 승인 요청 알림 (실제 구현 = SlackSSEMCPNotificationAdapter)
    def __init__(
            self,
            workflow_engine: PlannerWorkflowEngine,
            notification_service: NotificationDomainService,
    ):
        self._workflow_engine = workflow_engine
        self._notification_service = notification_service

    async def create_initial_plan(
            self,
            thread_id: str,
            city: str,
            max_budget: float,
            prompt: str,
    ) -> WorkflowExecutionResult:
        result = await self._workflow_engine.run_initial_plan(
            thread_id=thread_id,
            city=city,
            max_budget=max_budget,
            prompt=prompt,
        )


        # HITL interrupt 발생 시 알림 도메인 포트를 통해 외부에 승인 요청
        #   interrupt O (WAITING_APPROVAL) → Slack 알림 1번 / interrupt X (CONFIRMED) → 알림 없음
        #   (참고) send_approval_request가 False(전송 실패)를 반환해도 확인하지 않고 그대로 진행
        if result.is_interrupted:
            await self._notification_service.send_approval_request(
                thread_id=thread_id,
                city=city,
                max_budget=max_budget,
                plan_summary=result.plan_content,
            )

        return result

    async def resume_hitl_approval(
            self,
            thread_id: str,
            decision: ApprovalDecision,
    ) -> WorkflowExecutionResult:
        # 사람 결정(승인/수정/반려)을 엔진에 그대로 위임
        #   (참고) MODIFY 후 재계획되어 다시 WAITING_APPROVAL이 돼도 Slack 알림은 다시 가지 않음
        #          (알림은 create_initial_plan에만 있음)
        return await self._workflow_engine.resume_with_decision(
            thread_id=thread_id,
            decision=decision
        )

    async def rollback_and_fork(
            self,
            thread_id: str,
            steps_back: int,
            override_instruction: str,
    ) -> WorkflowExecutionResult:
        # Time Travel: 과거 체크포인트로 되돌려 새 지시로 다시 실행 (fork)
        #   엔진 결과를 그대로 전달 → engine.py의 "rollback status 항상 CONFIRMED" 한계도 그대로 이어짐
        return await self._workflow_engine.rollback_to_checkpoint(
            thread_id=thread_id,
            steps_back=steps_back,
            override_instruction=override_instruction,
        )