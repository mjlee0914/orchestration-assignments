# 원격 MCP 호출 Slack 알림 어댑터

# [SSE = Server-Sent Events]
#   서버 → 클라이언트 한 방향으로, 연결을 열어 둔 채 이벤트를 계속 보내는 HTTP 연결 (Content-Type: text/event-stream)
#   일반 HTTP = 편지(요청 1번 → 응답 1번 → 끝) / SSE = 라디오(연결 유지, 서버가 계속 방송)
#   SSE는 한 방향뿐이라 길을 둘로 나눔:
#     - 받는 길: GET /sse (연결 유지, 결과가 여기로 도착)       ↔ Postman 탭 1
#     - 보내는 길: POST /messages/?session_id=... (202만 응답)  ↔ Postman 탭 2
#   받는 길(탭 1)이 닫히면 session이 사라져 404(Could not find session)

# [파일 이름 의미]
#   slack   : Slack 승인 요청을 보낸다
#   sse     : Slack을 직접 부르지 않고, SSE로 연결된 원격 MCP 서버(send_slack_approval tool)를 거친다
#   adapter : domain 규격(NotificationDomainService = Port)에 맞춘 실제 구현체
#   흐름: domain 규격 → slack_sse_adapter → remote_mcp.connect_sse() → mcp-server → Slack

import json
from planner.domain.service.notification_service import NotificationDomainService
from shared.core.config import settings
from shared.core.logger import get_logger
from shared.infra.remote_mcp import RemoteMCPSessionFactory

logger = get_logger(__file__)

# Protocol(Port)을 명시적으로 상속
#   - Protocol은 상속 없이 모양만 맞아도 인정되지만,
#     상속하면 "이 클래스는 이 Port의 구현체"라는 의도가 드러나고 VS Code가 규격 불일치를 더 잘 잡아 준다.
class SlackSSEMCPNotificationAdapter(NotificationDomainService):
    """공용 원격 FastMCP 서버의 send_slack_approval 도구를 호출하는 어댑터"""
    def __init__(self):
        # 접속할 mcp-server SSE 주소 (.env의 REMOTE_MCP_SSE_URL)
        self.endpoint_url = settings.REMOTE_MCP_SSE_URL

    # 규격 일치: 메서드 이름 / async / 인자 4개(이름·타입) / -> bool 이 Protocol과 똑같아야 함
    async def send_approval_request(
            self,
            thread_id: str,
            city: str,
            max_budget: float,
            plan_summary: str,
    ) -> bool:
        logger.info("[Slack Remote Adapter] 공용 MCP 서버로 알림 전송 위임: thread=%s", thread_id)
        try:
            # SSE 연결 + initialize 핸드셰이크 → 블록이 끝나면 연결 자동 종료 (remote_mcp.py)
            async with RemoteMCPSessionFactory.connect_sse(self.endpoint_url) as session:
                # [Postman 탭 2] tools/call 에 해당
                # arguments의 키 이름은 mcp-server send_slack_approval의 파라미터 이름과 같아야 함 (다르면 validation error)
                res = await session.call_tool(
                    name="send_slack_approval",
                    arguments={
                        "task_title": "여행 플래너 승인 대기 알림",  # 카드 제목(header)
                        "thread_id": thread_id,                    # 어떤 세션의 승인인지 (버튼 value에도 실림)
                        "metadata_fields": {                       # 카드의 2열 표(fields)
                            "여행 도시": city,
                            "가용 예산": f"{max_budget:,.0f}원"     # 800000 → 800,000원 (, 천 단위 / .0f 소수점 없음)
                        },
                        "summary_text": plan_summary,              # 카드 본문(코드블록)
                    },
                )
                # 응답이 비어 있으면 [0]에서 IndexError가 나므로 미리 실패 처리
                if not res.content:
                    return False
                # tool이 반환한 dict는 JSON 텍스트로 옴
                #   예) {"success": false, "message": "SLACK_WEBHOOK_URL이 설정되지 않았습니다."}
                payload = json.loads(res.content[0].text)
                return payload.get("success", False)
        except Exception as exc:
            # mcp-server 꺼짐(All connection attempts failed), JSON 파싱 실패 등
            # → 그래프 전체가 죽지 않도록 False만 domain에 알려 줌
            logger.error("[Slack Remote Adapter] MCP 도구 호출 실패: %s", exc)
            return False
        
