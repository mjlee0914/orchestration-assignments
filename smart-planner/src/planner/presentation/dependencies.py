"""
[의존성 placeholder] router가 Depends로 받을 "자리"만 정의

- 실제 구현체는 wiring/planner.py가 dependency_overrides로 끼워 넣음
- wiring을 빠뜨리면 NotImplementedError → 500으로 바로 드러남
"""
# [의존성 "자리표시자" (placeholder)]
#   router는 Depends(provide_planner_service)로 서비스를 받는다.
#   그런데 여기서 직접 LangGraphPlannerEngine 등을 만들면 presentation이 infrastructure에 의존하게 됨 (DIP 위반)
#   → 여기서는 "이런 타입이 필요하다"는 빈 함수만 두고, 일부러 NotImplementedError를 던진다.
#   → 실제 구현체는 wiring에서 app.dependency_overrides[provide_xxx] = 실제_생성_함수 로 바꿔 끼운다.
#
#   비유: 콘센트 🔌 = 이 함수들 / 플러그 = wiring이 꽂아 주는 실제 구현체
#   wiring을 빠뜨리면 요청 시 NotImplementedError → 500 에러로 바로 드러남 (조용히 잘못 동작하지 않음)
#
#   import도 domain(Port)과 application만 → infrastructure는 import하지 않음
from planner.application.service import PlannerApplicationService
from planner.domain.service.notification_service import NotificationDomainService
from planner.domain.service.workflow_service import PlannerWorkflowEngine

# 엔진 Port 자리 (실제 = LangGraphPlannerEngine)
def provide_workflow_engine() -> PlannerWorkflowEngine:
    raise NotImplementedError("PlannerWorkflowEngine이 바인딩되지 않았습니다.")

# 알림 Port 자리 (실제 = SlackSSEMCPNotificationAdapter)
def provide_notification_service() -> NotificationDomainService:
    raise NotImplementedError("NotificationDomainService가 바인딩되지 않았습니다.")

# router가 실제로 Depends로 받는 것 (실제 = 위 두 개를 주입한 PlannerApplicationService)
def provide_planner_service() -> PlannerApplicationService:
    raise NotImplementedError("PlannerApplicationService가 바인딩되지 않았습니다.")
