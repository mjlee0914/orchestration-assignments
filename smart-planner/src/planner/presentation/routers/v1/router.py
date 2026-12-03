"""
[Planner REST API] 계획 생성 / 수동 승인 / Time Travel 롤백 엔드포인트

- POST /v1/planner/plans                      → 201, 계획 생성 (필요 시 승인 대기 + Slack 알림)
- POST /v1/planner/plans/{thread_id}/approval → 200, APPROVE/MODIFY/REJECT로 재개
- POST /v1/planner/plans/{thread_id}/rollback → 200, 과거 체크포인트에서 fork
"""
# [Planner REST API (presentation 계층)]
#   HTTP 요청 받기 → schemas로 검증 → application 서비스 호출 → domain 결과를 API 응답 모양으로 변환
#   router는 비즈니스 로직을 갖지 않는다 (얇게 유지). 실제 흐름 결정은 application 서비스가 한다.
#
#   엔드포인트 3개 = application 서비스 메서드 3개와 1:1
#     POST /v1/planner/plans                       → create_initial_plan  (계획 생성, 필요 시 승인 대기 + Slack 알림)
#     POST /v1/planner/plans/{thread_id}/approval  → resume_hitl_approval (사람 결정으로 재개, curl 수동 승인용)
#     POST /v1/planner/plans/{thread_id}/rollback  → rollback_and_fork    (Time Travel)
from fastapi import APIRouter, Depends, status
from planner.application.service import PlannerApplicationService
from planner.domain.plan import ApprovalDecision
from planner.presentation.dependencies import provide_planner_service
from planner.presentation.schemas import (
    CreatePlanRequest,
    ManualApprovalRequest,
    PlanWorkflowResponse,
    RollbackRequest,
)
from shared.core.schemas import APIResponse

# prefix: 이 router의 모든 경로 앞에 붙음 / tags: Swagger(/docs)에서 묶어서 보여 줄 그룹 이름
router = APIRouter(prefix="/v1/planner", tags=["Planner API"])

# ─── ① 계획 생성 ───────────────────────────────
#   response_model: 응답 JSON 모양 규격 (APIResponse 공통 포맷 안에 PlanWorkflowResponse가 data로 들어감)
#   status_code=201: 새 리소스(계획)를 만들었다는 의미
@router.post(
    "/plans",
    response_model=APIResponse[PlanWorkflowResponse],
    status_code=status.HTTP_201_CREATED
    )
async def create_plan(
    req: CreatePlanRequest,  # body JSON → CreatePlanRequest로 자동 검증 (틀리면 422)
    # Depends: FastAPI가 요청마다 provide_planner_service()를 호출해 결과를 넣어 줌
    #   → 실제로는 wiring의 dependency_overrides로 교체된 함수가 호출됨
    service: PlannerApplicationService = Depends(provide_planner_service),
):
    res = await service.create_initial_plan(req.thread_id, req.city, req.max_budget, req.prompt)
    # domain 결과(WorkflowExecutionResult) → API 응답(PlanWorkflowResponse)으로 변환
    #   status는 enum이라 .value로 문자열 변환 / plan_content → current_plan 으로 이름도 바꿈
    return APIResponse.ok(
        data=PlanWorkflowResponse(
            thread_id=res.thread_id,
            status=res.status.value,
            current_plan=res.plan_content,
            is_interrupted=res.is_interrupted,
        )
    )

# ─── ② 수동 승인/수정/반려 (curl 등) ─────────────
#   {thread_id}: 경로 변수 → 함수 인자 thread_id로 들어옴
#   대기 중이 아닌 세션이면 engine이 BadRequestException → exception_handlers가 400으로 응답
@router.post(
    "/plans/{thread_id}/approval",
    response_model=APIResponse[PlanWorkflowResponse]
)
async def submit_approval(
    thread_id: str,
    req: ManualApprovalRequest,
    service: PlannerApplicationService = Depends(provide_planner_service),
):
    # API 요청(DTO) → domain 값 객체(ApprovalDecision, frozen)로 변환해서 서비스에 전달
    decision = ApprovalDecision(action=req.action, comment=req.comment, override_budget=req.override_budget)
    res = await service.resume_hitl_approval(thread_id, decision)
    return APIResponse.ok(
        data=PlanWorkflowResponse(
            thread_id=res.thread_id,
            status=res.status.value,
            current_plan=res.plan_content,
            is_interrupted=res.is_interrupted,
        )
    )

# ─── ③ Time Travel 롤백 ────────────────────────
#   응답은 별도 스키마 없이 dict로 반환 (response_model=APIResponse[dict])
#   metadata = interrupt_payload = {"restored_checkpoint_id": ...} (어느 지점으로 되돌렸는지)
#   ※ engine.py 한계: status가 항상 CONFIRMED로 나옴 (실제로는 다시 승인 대기일 수 있음)
@router.post(
    "/plans/{thread_id}/rollback",
    response_model=APIResponse[dict]
    )
async def rollback_plan(
    thread_id: str,
    req: RollbackRequest,
    service: PlannerApplicationService = Depends(provide_planner_service),
):
    res = await service.rollback_and_fork(thread_id, req.steps_back, req.override_instruction)
    return APIResponse.ok(
        data={
            "thread_id": res.thread_id,
            "status": res.status.value,
            "forked_plan": res.plan_content,
            "metadata": res.interrupt_payload,
        }
    )
