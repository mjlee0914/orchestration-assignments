# orchestration-assignments

## mcp-server

### Slack 승인 카드 예시 (`send_slack_approval`)

[`mcp-server/src/tools/slack.py`](mcp-server/src/tools/slack.py)의 `send_slack_approval` tool이 Slack에 보내는 **Block Kit 카드**를 실제로 전송해 본 기록입니다.

> **Block Kit**: Slack 메시지를 JSON으로 구조화해 제목, 표, 구분선, 버튼 같은 UI를 넣는 규격이에요. `blocks` list의 순서가 곧 화면에 보이는 순서예요.

#### ① 예시 입력

```python
send_slack_approval(
    task_title="제주 여행 예산 승인 요청",
    thread_id="trip-0412",
    metadata_fields={
        "요청자": "명지",
        "총 비용": "850,000원",
        "예산 한도": "800,000원",
        "초과 여부": "초과",
    },
    summary_text="항공 32만 + 숙소 40만 + 렌터카 13만. 예산 5만원 초과.",
)
```

`webhook_url`을 생략했기 때문에 `.env`의 `SLACK_WEBHOOK_URL`을 사용해요.

#### ② 코드가 만드는 `blocks` (JSON)

```json
[
  {"type": "header", "text": {"type": "plain_text", "text": "🔔 제주 여행 예산 승인 요청"}},
  {"type": "section", "fields": [
    {"type": "mrkdwn", "text": "*세션 ID:*\ntrip-0412"},
    {"type": "mrkdwn", "text": "*요청자:*\n명지"},
    {"type": "mrkdwn", "text": "*총 비용:*\n850,000원"},
    {"type": "mrkdwn", "text": "*예산 한도:*\n800,000원"},
    {"type": "mrkdwn", "text": "*초과 여부:*\n초과"}
  ]},
  {"type": "section", "text": {"type": "mrkdwn",
    "text": "*작업 요약 내용:*\n```항공 32만 + 숙소 40만 + 렌터카 13만. 예산 5만원 초과....```"}},
  {"type": "divider"},
  {"type": "actions", "block_id": "approval_actions", "elements": [
    {"type": "button", "text": {"type": "plain_text", "text": "✅ 승인"}, "style": "primary",
     "action_id": "approve_action", "value": "{\"thread_id\": \"trip-0412\", \"action\": \"APPROVE\"}"},
    {"type": "button", "text": {"type": "plain_text", "text": "❌ 반려"}, "style": "danger",
     "action_id": "reject_action", "value": "{\"thread_id\": \"trip-0412\", \"action\": \"REJECT\"}"}
  ]}
]
```

실제 전송 body는 `{"text": "[제주 여행 예산 승인 요청] 심사 요청", "blocks": [...]}`예요. `text`는 알림 팝업이나 모바일 푸시에 표시되는 대체 문구예요.

#### ③ 실제 Slack 화면

전송 결과: `{'success': True, 'status_code': 200}`

![Slack 승인 카드 실제 화면](mcp-server/docs/images/slack-approval-card.png)

#### 블록 ↔ 화면 대응

| `blocks` 원소 | 화면에서 보이는 부분 |
|---|---|
| `header` | 🔔 제주 여행 예산 승인 요청 (제목) |
| `section` + `fields` | 세션 ID / 요청자 / 총 비용 / 예산 한도 / 초과 여부 → **2열 격자** |
| `section` + `text` | 작업 요약 내용 + 회색 코드블록 박스 |
| `divider` | 가로 구분선 |
| `actions` | ✅ 승인 / ❌ 반려 버튼 |

- **`fields`**는 독립된 블록이 아니라 `section` 블록의 속성이에요. `text`를 쓰면 긴 글 한 덩어리, `fields`를 쓰면 짧은 텍스트의 2열 표가 돼요.
- **`mrkdwn`**이라서 `*라벨:*`은 굵게, `\n`은 줄바꿈으로 렌더링돼요. 그래서 각 칸이 "라벨 / 값" 두 줄로 보여요.
- fields가 5개라서 마지막 줄(초과 여부)은 한 칸만 차요.
- 버튼의 **`value`는 화면에 보이지 않아요.** 클릭 시 Slack이 서버로 보내는 이벤트에만 실려 가요.

#### 화면에서 발견한 것 (TODO)

- [ ] **`초과....` (점 4개)**: 코드가 `summary_text[:400]` 뒤에 항상 `...`를 붙여서, 짧은 요약에도 말줄임표가 생겨요. 실제로 잘렸을 때만 붙이도록 고칠지 고민하기.
- [ ] **버튼 옆 ⚠️ 표시**: Incoming Webhook은 버튼을 *보여줄* 수만 있고, 클릭을 *받으려면* Slack App의 **Interactivity(Request URL)** 설정과 이를 받을 서버 endpoint가 필요해요. HITL을 끝까지 구현하려면 다음 단계로 진행하기.
- [ ] **fields 개수 제한**: Slack `section`의 `fields`는 최대 10개예요. 세션 ID가 1칸을 쓰므로 `metadata_fields`가 10개 이상이면 전송이 실패할 수 있어요.

#### 직접 다시 확인하는 방법

- **전송 없이 미리보기**: [Block Kit Builder](https://app.slack.com/block-kit-builder)에 ②의 JSON을 `{"blocks": [...]}`로 감싸 붙여넣기 (Slack 로그인 필요)
- **실제 전송**: `FastMCP` 인스턴스 생성 → `register_slack_tools(mcp)` → `fastmcp.Client(mcp)`로 `call_tool("send_slack_approval", {...})` 호출 (`.env`에 `SLACK_WEBHOOK_URL` 필요)
