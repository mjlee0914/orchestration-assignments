"""
[Planner API 요청/응답 DTO] pydantic 모델로 HTTP JSON 검증·변환

- 요청: CreatePlanRequest / ManualApprovalRequest / RollbackRequest (제약 위반 시 422)
- 응답: PlanWorkflowResponse (domain 결과 → API 모양으로 변환)
"""
# [presentation 계층의 API 입출력 규격 (DTO)]
#   HTTP 요청 JSON → 이 pydantic 모델로 자동 검증·변환 → 실패하면 FastAPI가 422 응답
#   (우리 exception_handlers.py가 REQUEST_VALIDATION_ERROR로 포장)
#   domain 객체(ApprovalDecision, WorkflowExecutionResult)와 분리해 두는 이유:
#   API 모양이 바뀌어도 domain은 그대로 둘 수 있음
from pydantic import BaseModel, Field
from planner.domain.enums import ApprovalAction

# POST /v1/planner/plans 요청 body
#   Field(...) 제약조건: min_length(최소 글자 수), gt(초과), ge(이상) → 어기면 422
#   description은 Swagger(/docs) 화면에 설명으로 표시됨
class CreatePlanRequest(BaseModel):
    thread_id: str = Field(min_length=2, description="세션 고유 식별자")  # 테스트마다 새 값 사용 권장
    city: str = Field(min_length=1, description="여행 목적지 도시")
    max_budget: float = Field(default=250000.0, gt=0, description="최대 가용 예산")  # 생략 시 25만, 0 이하 불가
    prompt: str = Field(description="일정 요청 프롬프트")

# POST /v1/planner/plans/{thread_id}/approval 요청 body (curl 등으로 직접 승인할 때)
#   action 타입이 ApprovalAction(enum) → "APPROVE"/"REJECT"/"MODIFY" 외의 값이면 422
class ManualApprovalRequest(BaseModel):
    action: ApprovalAction = Field(description="심사 결정 (APPROVE, REJECT, MODIFY)")
    comment: str | None = Field(default=None, description="피드백 코멘트")
    override_budget: float | None = Field(default=None, description="수정 예산")  # MODIFY일 때만 의미 있음

# POST /v1/planner/plans/{thread_id}/rollback 요청 body (Time Travel)
#   steps_back ≥ 1 (0이면 현재 지점이라 의미 없음)
#   ※ engine.py에서 확인한 한계: tool 실행 직전 지점으로 되돌리면 OpenAI 400 에러
class RollbackRequest(BaseModel):
    steps_back: int = Field(default=1, ge=1, description="되돌릴 체크포인트 단계 수")
    override_instruction: str = Field(description="롤백 지점에 주입할 새로운 지시사항")

# 계획 생성/승인 응답의 data 부분
#   WorkflowExecutionResult(domain) → 이 모델(API)로 변환해서 반환
#   status는 enum이 아니라 str (.value로 변환해 넣음 → JSON에 "WAITING_APPROVAL" 같은 문자열로 나감)
class PlanWorkflowResponse(BaseModel):
    thread_id: str
    status: str
    current_plan: str
    is_interrupted: bool = False
