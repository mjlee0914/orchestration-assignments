"""
[planner 도메인 DI 조립] Port ↔ 실제 구현체(Adapter) 연결

- 유일하게 infrastructure를 import하는 곳 (다른 계층은 Port만 앎 → DIP)
- Adapter 인스턴스를 모듈 레벨에서 한 번만 생성 → 모든 요청이 같은 객체 공유
    (LangGraphPlannerEngine은 db_manager를 주입받음)
- app.dependency_overrides: presentation/dependencies.py의 placeholder 함수 → create_xxx 함수로 교체
    → router의 Depends(provide_planner_service)가 실제로는 create_planner_service()를 호출
"""
from fastapi import FastAPI
from planner.application.service import PlannerApplicationService
from planner.domain.service.notification_service import NotificationDomainService
from planner.domain.service.workflow_service import PlannerWorkflowEngine
from planner.infrastructure.langgraph.engine import LangGraphPlannerEngine
from planner.infrastructure.slack.slack_sse_adapter import SlackSSEMCPNotificationAdapter
from planner.presentation.dependencies import (
    provide_notification_service,
    provide_planner_service,
    provide_workflow_engine,
)
from shared.infra.database import db_manager

# 인프라 어댑터 인스턴스화
workflow_adapter = LangGraphPlannerEngine(db_manager=db_manager)
slack_mcp_adapter = SlackSSEMCPNotificationAdapter()

def create_workflow_engine() -> PlannerWorkflowEngine:
    return workflow_adapter

def create_notification_service() -> NotificationDomainService:
    return slack_mcp_adapter

def create_planner_service() -> PlannerApplicationService:
    return PlannerApplicationService(
        workflow_engine=workflow_adapter,
        notification_service=slack_mcp_adapter,
    )

def wire_planner_dependencies(app: FastAPI) -> None:
    app.dependency_overrides.update({
        provide_workflow_engine: create_workflow_engine,
        provide_notification_service: create_notification_service,
        provide_planner_service: create_planner_service,
    })