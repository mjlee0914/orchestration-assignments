"""
[Slack Interactivity 수신] Slack 카드 버튼 클릭 → HITL 재개

- POST /v1/slack/interactions (form: payload=<JSON>)
- 버튼 value의 thread_id/action으로 resume → 원래 카드를 결과 텍스트로 교체(replace_original)
"""
# [Slack 버튼 클릭 수신 endpoint (Interactivity Request URL)]
#   Slack 카드의 ✅승인/❌반려 버튼을 누르면 → Slack이 이 주소로 POST를 보냄
#   → 버튼 value에서 thread_id/action을 꺼내 → application 서비스로 HITL 재개
#
#   흐름: slack.py(mcp-server)가 버튼 value에 {"thread_id", "action"} JSON 저장
#         → 클릭 → Slack이 그 value를 그대로 실어 보냄 → 여기서 json.loads로 꺼냄
#
#   ※ 실제 Slack이 여기를 호출하려면 Slack App의 Interactivity 설정 + 외부에서 접근 가능한 URL 필요
#     (localhost는 Slack이 접근 못 함 → 교안처럼 curl로 Slack 요청을 흉내 내서 테스트)
import json
from fastapi import APIRouter, Depends, Form, status
from planner.application.service import PlannerApplicationService
from planner.domain.enums import ApprovalAction
from planner.domain.plan import ApprovalDecision
from planner.presentation.dependencies import provide_planner_service
from shared.core.logger import get_logger

logger = get_logger(__file__)
router = APIRouter(prefix="/v1/slack", tags=["Slack Webhook"])

@router.post("/interactions", status_code=status.HTTP_200_OK)
async def handle_slack_interaction(
    # Slack은 JSON body가 아니라 form 형식(application/x-www-form-urlencoded)으로
    #   payload=<JSON 문자열> 하나를 보냄 → Form()으로 받아 json.loads로 직접 파싱
    #   (Form을 쓰려면 python-multipart 패키지 필요)
    payload: str = Form(),
    service: PlannerApplicationService = Depends(provide_planner_service),
) -> dict:
    data = json.loads(payload)
    # 버튼 클릭이 아닌 다른 상호작용이면 actions가 없음 → 무시
    actions = data.get("actions", [])
    if not actions:
        return {"status": "ignored"}

    # 버튼 value는 JSON "문자열"이라 한 번 더 json.loads
    #   예) '{"thread_id": "trip-0412", "action": "APPROVE"}'
    action_value = json.loads(actions[0].get("value", "{}"))
    thread_id = action_value.get("thread_id")
    action_str = action_value.get("action", "APPROVE")  # 없으면 기본값 APPROVE
    user_name = data.get("user", {}).get("name", "관리자")  # 누가 눌렀는지 (없으면 "관리자")

    logger.info("[Slack] %s님이 %s 액션 클릭 (thread: %s)", user_name, action_str, thread_id)
    # ApprovalAction(action_str): 문자열 → enum 변환 (정의에 없는 값이면 ValueError)
    #   Slack 버튼에는 승인/반려만 있으므로 override_budget 없이 결정 생성
    decision = ApprovalDecision(action=ApprovalAction(action_str), comment=f"Slack @{user_name}에 의해 {action_str} 처리됨")
    res = await service.resume_hitl_approval(thread_id, decision)

    # Slack에 돌려주는 응답: replace_original=True → 원래 카드(버튼)를 이 텍스트로 교체
    #   → 버튼이 사라져서 같은 결정을 두 번 누르는 걸 막아 줌
    status_text = "✅ 승인 완료" if action_str == "APPROVE" else "❌ 반려 완료"
    return {"replace_original": True, "text": f"{status_text} (처리자: @{user_name})\n\n*최종 일정 상태:* {res.status.value}"}
