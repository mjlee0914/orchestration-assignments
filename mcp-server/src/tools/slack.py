import json   # 버튼 value에 dict를 문자열(JSON)로 담기 위해 사용
import os     # 환경변수(SLACK_WEBHOOK_URL) 읽기
import httpx  # 비동기 HTTP 요청 (Slack Webhook으로 POST)
from fastmcp import FastMCP

def register_slack_tools(mcp: FastMCP) -> None:
    """Slack 인터렉션 및 HITL 알림 관련 도구를 FastMCP 인스턴스에 등록한다."""

    @mcp.tool()
    async def send_slack_approval(
        task_title: str,                    # 카드 제목 (header에 표시)
        thread_id: str,                     # 어떤 작업/세션에 대한 승인인지 식별하는 ID
        metadata_fields: dict[str, str],    # 카드에 표로 보여줄 추가 정보 {"라벨": "값"}
        summary_text: str,                  # 승인자가 읽을 작업 요약 본문
        webhook_url: str | None = None,     # 직접 넘기면 우선 사용, 없으면 환경변수 사용
    ) -> dict:
        """
        인간 승인(Human in the Loop)에 필요한 워크플로우를 위해 Slack으로 Block Kit 카드를 발송한다.
        Block Kit: 슬랙 메시지 UI 프레임워크. 슬랙이 만든 규격
        """

        # 1) 발송 대상 Webhook URL 결정
        #    우선순위: 인자로 받은 값 > 환경변수 > "" (없음)
        target_webhook = webhook_url or os.getenv("SLACK_WEBHOOK_URL", "")
        # URL이 없으면 요청 자체를 보낼 수 없으므로 예외 대신 실패 dict를 반환 (LLM이 읽고 판단할 수 있게)
        if not target_webhook:
            return {"success": False,
                    "message": "SLACK_WEBHOOK_URL이 설정되지 않았습니다."}

        # 2) 카드 중간의 "필드 영역" 만들기
        #    section 블록의 fields는 2열 표처럼 보여지는 짧은 텍스트 목록
        #    mrkdwn = Slack식 마크다운 (*굵게*, \n 줄바꿈 등)
        fields = [{"type": "mrkdwn", "text": f"*세션 ID:*\n{thread_id}"}]  # 첫 칸은 항상 세션 ID

        # metadata_fields의 각 (라벨, 값)을 필드 한 칸씩으로 추가
        for key, val in metadata_fields.items():
            fields.append({
                "type": "mrkdwn",
                "text": f"*{key}:*\n{val}"
            })

        # 3) Block Kit 카드 전체 구성 (위에서 아래 순서대로 렌더링됨)
        blocks = [
            # (a) 제목 줄
            {
                "type": "header",
                "text": {"type": "plain_text", "text": f"🔔 {task_title}"},
            },
            # (b) 메타데이터 표 (위에서 만든 fields)
            {"type": "section", "fields": fields},
            # (c) 요약 본문: 코드블록(```)으로 감싸고, 너무 길지 않게 400자까지만 자름
            {
                "type": "section",
                "text": {"type": "mrkdwn", "text": f"*작업 요약 내용:*\n```{summary_text[:400]}...```"},
            },
            # (d) 구분선
            {"type": "divider"},
            # (e) 승인/반려 버튼 영역
            {
                "type": "actions",
                "block_id": "approval_actions",
                "elements": [
                    {
                        "type": "button",
                        "text": {"type": "plain_text", "text": "✅ 승인"},
                        "style": "primary",              # 초록색 버튼
                        "action_id": "approve_action",   # 클릭 시 Slack이 보내주는 이벤트에서 어떤 버튼인지 구분하는 ID
                        # 클릭 이벤트에 함께 실려 오는 값 → 어떤 thread를 승인했는지 알 수 있게 JSON 문자열로 저장
                        "value": json.dumps({"thread_id": thread_id, "action": "APPROVE"}),
                    },
                    {
                        "type": "button",
                        "text": {"type": "plain_text", "text": "❌ 반려"},
                        "style": "danger",               # 빨간색 버튼
                        "action_id": "reject_action",
                        "value": json.dumps({"thread_id": thread_id, "action": "REJECT"}),
                    },
                ],
            },
        ]

        # 4) Webhook으로 전송
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:  # 5초 안에 응답 없으면 예외
                # text: 알림 미리보기/블록 미지원 환경용 대체 문구, blocks: 실제 카드 내용
                res = await client.post(target_webhook, json={"text": f"[{task_title}] 심사 요청", "blocks": blocks})
                # Slack Webhook은 성공 시 200을 반환 → 성공 여부와 상태 코드를 그대로 돌려줌
                return {"success": res.status_code == 200, "status_code": res.status_code}
        except Exception as exc:
            # 네트워크 오류, 타임아웃 등 → 서버가 죽지 않도록 실패 dict로 변환해 반환
            return {"success": False, "error": str(exc)}
