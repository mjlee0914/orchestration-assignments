# orchestration-assignments

KANT AX1 부트캠프 **워크플로우 오케스트레이션** 실습 저장소입니다.
LangGraph로 만든 AI 여행 플래너가 **원격 MCP 서버(SSE)** 의 공용 도구(날씨·예산·Slack)를 호출하고, 예산이 크면 **사람의 승인(HITL, Human-in-the-Loop)** 을 받을 때까지 멈췄다가 다시 이어서 실행합니다.

| 폴더                               | 역할                                                       | 포트 |
| ---------------------------------- | ---------------------------------------------------------- | ---- |
| [`mcp-server/`](mcp-server/)       | 여러 에이전트가 같이 쓰는 **공용 FastMCP 도구 서버** (SSE) | 8001 |
| [`smart-planner/`](smart-planner/) | LangGraph 기반 **여행 플래너 API** (FastAPI)               | 8000 |

## 목차

- [아키텍처](#아키텍처)
- [기술 스택](#기술-스택)
- [폴더 구조](#폴더-구조)
- [빠른 시작](#빠른-시작)
- [API 요약](#api-요약)
- [mcp-server](#mcp-server) — Slack 승인 카드 예시
- [smart-planner](#smart-planner-실습-1-여행-플래너) — 강릉 당일치기 테스트 결과

## 아키텍처

```text
 사용자 (curl / Swagger)                         Slack
        │  POST /v1/planner/plans                  ▲  승인 카드 (Block Kit)
        ▼                                          │       │ 버튼 클릭
 ┌──────────────── smart-planner (8000) ─────────────────┐  │
 │  FastAPI router → Application Service → LangGraph      │◀─┘ POST /v1/slack/interactions
 │                                                        │
 │   START → planner ⇄ tools      (ReAct 루프)            │
 │             └→ human_approval  ⏸ interrupt → 승인 대기  │
 │                    ├ APPROVE / REJECT → END            │
 │                    └ MODIFY → planner (최대 4회)        │
 └───────┬───────────────────┬──────────────────┬─────────┘
         │ MCP (SSE)         │ checkpoint        │ trace
         ▼                   ▼                   ▼
  mcp-server (8001)     PostgreSQL (5432)    Langfuse (3000)
  · get_weather         AsyncPostgresSaver   LLM 호출·tool 실행
  · evaluate_budget     → 중단/재개,          기록 관찰
  · send_slack_approval   Time Travel 롤백
```

- **왜 MCP 서버를 따로 두었나?** 도구를 플래너 안에 넣으면 그 플래너만 쓸 수 있습니다. 별도 서버로 분리하면 다른 에이전트도 같은 도구를 "콘센트에 꽂듯" 재사용할 수 있습니다.
- **왜 PostgreSQL checkpointer인가?** HITL에서는 사람이 몇 분~몇 시간 뒤에 버튼을 누를 수 있습니다. 그래프 상태를 DB에 저장해 두어야 서버가 재시작되어도 `thread_id`로 멈춘 지점부터 다시 실행할 수 있습니다. 같은 기록으로 과거 시점으로 되돌리는 **rollback(Time Travel)** 도 가능합니다.
- **smart-planner 계층 구조**: `presentation`(HTTP) → `application`(유스케이스) → `domain`(상태·규칙) ← `infrastructure`(LangGraph, Slack). 구현체 연결은 [`wiring/`](smart-planner/src/wiring/)에서 FastAPI `dependency_overrides`로 조립합니다 (dependency injection).

## 기술 스택

- **Python 3.13**, [uv](https://docs.astral.sh/uv/) (패키지·가상환경 관리)
- **LangGraph** (`StateGraph`, `ToolNode`, `interrupt`) + `langgraph-checkpoint-postgres`
- **LangChain** (`init_chat_model`, OpenAI)
- **FastMCP** (SSE 서버) / `mcp` SDK `sse_client` (플래너 쪽 클라이언트)
- **FastAPI** + Uvicorn, Pydantic
- **PostgreSQL** (psycopg3), **Langfuse** (observability)
- **Slack** Incoming Webhook + Interactivity, [Open-Meteo](https://open-meteo.com/) 날씨 API

## 폴더 구조

```text
orchestration-assignments/
├── mcp-server/
│   ├── src/
│   │   ├── server.py              # FastMCP 인스턴스 생성 + SSE 실행
│   │   └── tools/                 # weather.py · budget.py · slack.py
│   └── docs/images/               # Slack 카드 스크린샷
└── smart-planner/
    ├── src/
    │   ├── main.py                # FastAPI 앱 + lifespan + 라우터 등록
    │   ├── planner/
    │   │   ├── presentation/      # router, Slack interaction router, schemas
    │   │   ├── application/       # PlannerApplicationService
    │   │   ├── domain/            # state, plan, enums, domain service
    │   │   └── infrastructure/    # langgraph(workflow·nodes·tools·engine), slack
    │   ├── shared/                # config, logger, 공통 예외/응답, DB·LLM·MCP·Langfuse
    │   └── wiring/                # 의존성 조립 (DI)
    └── docs/images/               # 테스트 결과 스크린샷
```

## 빠른 시작

### 1. 사전 준비

- Python 3.13, `uv`
- PostgreSQL 실행 중 (`localhost:5432`, DB 이름 `planner_db`)
- Langfuse 실행 중 (self-hosted `localhost:3000`) — 프로젝트를 만들고 API key 발급
- OpenAI API key, Slack Incoming Webhook URL

### 2. 환경 변수

각 폴더의 `.env.example`을 복사해 `.env`를 만들고 값을 채웁니다. (`.env`는 `.gitignore`에 포함되어 커밋되지 않습니다.)

```bash
cp mcp-server/.env.example mcp-server/.env
cp smart-planner/.env.example smart-planner/.env
```

| 파일                 | 변수                                                              | 설명                                               |
| -------------------- | ----------------------------------------------------------------- | -------------------------------------------------- |
| `mcp-server/.env`    | `SLACK_WEBHOOK_URL`                                               | Slack 승인 카드를 보낼 Incoming Webhook            |
|                      | `MCP_HOST`, `MCP_PORT`                                            | SSE 서버 주소 (기본 `0.0.0.0:8001`)                |
| `smart-planner/.env` | `OPENAI_API_KEY`, `LLM_PROVIDER`, `LLM_MODEL`, `REASONING_EFFORT` | LLM 설정                                           |
|                      | `DATABASE_URL`                                                    | checkpointer용 PostgreSQL 접속 URL                 |
|                      | `REMOTE_MCP_SSE_URL`                                              | mcp-server 주소 (기본 `http://localhost:8001/sse`) |
|                      | `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_BASE_URL` | Langfuse 연결                                      |
|                      | `LOGGING_MODE`, `LOGGER_NAME`                                     | 로거 설정                                          |

### 3. 의존성 설치 & 실행

```bash
# 터미널 1: 공용 MCP 서버 (8001)
cd mcp-server && uv sync
cd src && uv run python server.py

# 터미널 2: Planner API (8000)
cd smart-planner && uv sync
uv run uvicorn main:app --app-dir src --port 8000
```

실행 후 Swagger 문서: <http://localhost:8000/docs>

> Slack 버튼 클릭을 실제로 받으려면 Slack App의 **Interactivity Request URL**이 외부에서 접근 가능한 주소(예: ngrok)의 `/v1/slack/interactions`를 가리켜야 합니다. 로컬에서는 [아래 예시](#테스트-강릉-당일치기-gangneung_luna_mcp_01)처럼 curl로 Slack 요청을 흉내 낼 수 있습니다.

## API 요약

| Method | Path                                     | 설명                                                             |
| ------ | ---------------------------------------- | ---------------------------------------------------------------- |
| `POST` | `/v1/planner/plans`                      | 계획 생성. 검토가 필요하면 `WAITING_APPROVAL` + Slack 알림 (201) |
| `POST` | `/v1/planner/plans/{thread_id}/approval` | `APPROVE` / `MODIFY` / `REJECT` 로 재개 (수동 승인용)            |
| `POST` | `/v1/planner/plans/{thread_id}/rollback` | `steps_back` 만큼 과거 체크포인트에서 fork (Time Travel)         |
| `POST` | `/v1/slack/interactions`                 | Slack 버튼 클릭 이벤트 수신 → 그래프 재개                        |

모든 응답은 공통 `APIResponse` 포맷으로 감싸지고, 에러는 400 / 422 / 500 공통 핸들러로 처리됩니다.

---

## mcp-server

공용 도구 3개를 제공합니다.

| tool                               | 설명                                                         |
| ---------------------------------- | ------------------------------------------------------------ |
| `get_weather(city)`                | Open-Meteo로 좌표 조회 → 강수 확률. 60% 이상이면 `RAIN`      |
| `evaluate_budget(expenses, limit)` | 항목별 비용 합계, 잔여 예산, 초과 여부 계산                  |
| `send_slack_approval(...)`         | Block Kit 승인 카드(✅ 승인 / ❌ 반려 버튼)를 Slack으로 전송 |

### Slack 승인 카드 예시 (`send_slack_approval`)

[`mcp-server/src/tools/slack.py`](mcp-server/src/tools/slack.py)의 `send_slack_approval` tool이 Slack에 보내는 **Block Kit 카드**를 실제로 전송해 본 기록입니다.

> **Block Kit**: Slack 메시지를 JSON으로 구조화해 제목, 표, 구분선, 버튼 같은 UI를 넣는 규격입니다. `blocks` list의 순서가 곧 화면에 보이는 순서입니다.

#### ① 예시 입력

```python
send_slack_approval(
    task_title="제주 여행 예산 승인 요청",
    thread_id="trip-0412",
    metadata_fields={
        "요청자": "이명지",
        "총 비용": "850,000원",
        "예산 한도": "800,000원",
        "초과 여부": "초과",
    },
    summary_text="항공 32만 + 숙소 40만 + 렌터카 13만. 예산 5만원 초과.",
)
```

`webhook_url`을 생략했기 때문에 `.env`의 `SLACK_WEBHOOK_URL`을 사용합니다.

#### ② 코드가 만드는 `blocks` (JSON)

````json
[
  {
    "type": "header",
    "text": { "type": "plain_text", "text": "🔔 제주 여행 예산 승인 요청" }
  },
  {
    "type": "section",
    "fields": [
      { "type": "mrkdwn", "text": "*세션 ID:*\ntrip-0412" },
      { "type": "mrkdwn", "text": "*요청자:*\n이명지" },
      { "type": "mrkdwn", "text": "*총 비용:*\n850,000원" },
      { "type": "mrkdwn", "text": "*예산 한도:*\n800,000원" },
      { "type": "mrkdwn", "text": "*초과 여부:*\n초과" }
    ]
  },
  {
    "type": "section",
    "text": {
      "type": "mrkdwn",
      "text": "*작업 요약 내용:*\n```항공 32만 + 숙소 40만 + 렌터카 13만. 예산 5만원 초과....```"
    }
  },
  { "type": "divider" },
  {
    "type": "actions",
    "block_id": "approval_actions",
    "elements": [
      {
        "type": "button",
        "text": { "type": "plain_text", "text": "✅ 승인" },
        "style": "primary",
        "action_id": "approve_action",
        "value": "{\"thread_id\": \"trip-0412\", \"action\": \"APPROVE\"}"
      },
      {
        "type": "button",
        "text": { "type": "plain_text", "text": "❌ 반려" },
        "style": "danger",
        "action_id": "reject_action",
        "value": "{\"thread_id\": \"trip-0412\", \"action\": \"REJECT\"}"
      }
    ]
  }
]
````

실제 전송 body는 `{"text": "[제주 여행 예산 승인 요청] 심사 요청", "blocks": [...]}`입니다. `text`는 알림 팝업이나 모바일 푸시에 표시되는 대체 문구입니다.

#### ③ 실제 Slack 화면

전송 결과: `{'success': True, 'status_code': 200}`

![Slack 승인 카드 실제 화면](mcp-server/docs/images/slack-approval-card.png)

#### 블록 ↔ 화면 대응

| `blocks` 원소        | 화면에서 보이는 부분                                              |
| -------------------- | ----------------------------------------------------------------- |
| `header`             | 🔔 제주 여행 예산 승인 요청 (제목)                                |
| `section` + `fields` | 세션 ID / 요청자 / 총 비용 / 예산 한도 / 초과 여부 → **2열 격자** |
| `section` + `text`   | 작업 요약 내용 + 회색 코드블록 박스                               |
| `divider`            | 가로 구분선                                                       |
| `actions`            | ✅ 승인 / ❌ 반려 버튼                                            |

- **`fields`**는 독립된 블록이 아니라 `section` 블록의 속성입니다. `text`를 쓰면 긴 글 한 덩어리, `fields`를 쓰면 짧은 텍스트의 2열 표가 됩니다.
- **`mrkdwn`**이라서 `*라벨:*`은 굵게, `\n`은 줄바꿈으로 렌더링됩니다. 그래서 각 칸이 "라벨 / 값" 두 줄로 보입니다.
- fields가 5개라서 마지막 줄(초과 여부)은 한 칸만 채워집니다.
- 버튼의 **`value`는 화면에 보이지 않습니다.** 클릭 시 Slack이 서버로 보내는 이벤트에만 실려 갑니다.

#### 화면에서 발견한 것 (TODO)

- [ ] **`초과....` (점 4개)**: 코드가 `summary_text[:400]` 뒤에 항상 `...`를 붙여서, 짧은 요약에도 말줄임표가 생깁니다. 실제로 잘렸을 때만 붙이도록 고칠지 고민하기.
- [ ] **버튼 옆 ⚠️ 표시**: Incoming Webhook은 버튼을 _보여줄_ 수만 있고, 클릭을 _받으려면_ Slack App의 **Interactivity(Request URL)** 설정과 이를 받을 서버 endpoint가 필요합니다. HITL을 끝까지 구현하려면 다음 단계로 진행하기.
- [ ] **fields 개수 제한**: Slack `section`의 `fields`는 최대 10개입니다. 세션 ID가 1칸을 쓰므로 `metadata_fields`가 10개 이상이면 전송이 실패할 수 있습니다.

#### 직접 다시 확인하는 방법

- **전송 없이 미리보기**: [Block Kit Builder](https://app.slack.com/block-kit-builder)에 ②의 JSON을 `{"blocks": [...]}`로 감싸 붙여넣기 (Slack 로그인 필요)
- **실제 전송**: `FastMCP` 인스턴스 생성 → `register_slack_tools(mcp)` → `fastmcp.Client(mcp)`로 `call_tool("send_slack_approval", {...})` 호출 (`.env`에 `SLACK_WEBHOOK_URL` 필요)

## smart-planner (실습 1: 여행 플래너)

LangGraph + AsyncPostgresSaver + 원격 MCP(SSE) + Slack HITL + Langfuse로 만든 여행 일정 플래너입니다.

### 실행 방법

```bash
# 터미널 1: 공용 MCP 서버 (8001)
cd mcp-server/src && uv run python server.py

# 터미널 2: Planner API (8000)
cd smart-planner && uv run uvicorn main:app --app-dir src --port 8000
```

PostgreSQL(5432, `planner_db`)과 Langfuse(3000)가 먼저 떠 있어야 합니다.

### 테스트: 강릉 당일치기 (`gangneung_luna_mcp_01`)

**① 계획 생성 요청**

```bash
curl -X POST "http://localhost:8000/v1/planner/plans" \
  -H "Content-Type: application/json" \
  -d '{
    "thread_id": "gangneung_luna_mcp_01",
    "city": "Gangneung",
    "max_budget": 250000,
    "prompt": "해안 드라이브 코스와 오션뷰 횟집 방문이 포함된 당일치기 일정을 세워줘. 날씨와 예산을 공용 도구로 검증해줘."
  }'
```

→ 예산이 20만원 이상이라 `human_approval`에서 **interrupt** → `WAITING_APPROVAL` 응답 + Slack 승인 요청

**② Slack 승인 버튼 클릭 (localhost라 curl로 Slack 요청을 흉내)**

```bash
P='{"user":{"name":"director_kim"},"actions":[{"value":"{\"thread_id\":\"gangneung_luna_mcp_01\",\"action\":\"APPROVE\"}"}]}'
curl -X POST "http://localhost:8000/v1/slack/interactions" --data-urlencode "payload=$P"
```

→ resume → `CONFIRMED`

**③ 실행 결과** (PostgreSQL checkpoint에서 조회한 실제 실행 기록)

![강릉 당일치기 실행 결과](smart-planner/docs/images/gangneung-test-result.png)

| step | node             | 일어난 일                                                                 |
| ---- | ---------------- | ------------------------------------------------------------------------- |
| 0    | `planner`        | LLM이 `get_weather_mcp_tool`, `evaluate_budget_tool` 두 개를 한 번에 요청 |
| 1    | `tools`          | MCP SSE 호출 → 강릉 **비 94%**, 총 비용 **225,000원** (한도 내)           |
| 2    | `planner`        | 비 예보를 반영한 최종 일정 작성 (우천 시 실내 대안 포함)                  |
| 3    | `human_approval` | ⏸️ interrupt → 승인 대기                                                  |
| 4    | END              | ▶️ Slack @director_kim APPROVE → `human_approved = True`                  |

### 그 외 API 동작 확인

| 요청                                            | HTTP | 결과                                                |
| ----------------------------------------------- | ---- | --------------------------------------------------- |
| `POST /v1/planner/plans/{id}/approval` (MODIFY) | 200  | 재계획 → 다시 `WAITING_APPROVAL`                    |
| 끝난 세션에 다시 approval                       | 400  | `BAD_REQUEST` "현재 대기 중인 세션이 아닙니다."     |
| `POST /v1/planner/plans/{id}/rollback`          | 200  | 과거 체크포인트에서 fork + `restored_checkpoint_id` |
| 잘못된 action / 필수값 누락                     | 422  | `REQUEST_VALIDATION_ERROR`                          |

### 알게 된 한계 (TODO)

- [ ] 강릉이 비 94%인데도 `weather_risk`를 세팅하는 곳이 없어 Plan B 분기가 동작하지 않음 (LLM이 일정 안에서 알아서 반영함)
- [ ] rollback 응답 status가 항상 `CONFIRMED` (실제로는 다시 승인 대기일 수 있음)
- [ ] tool 실행 직전 체크포인트로 rollback하면 OpenAI 400 `No tool output found`
- [ ] MODIFY의 `override_budget`이 LLM 프롬프트에 전달되지 않음
- [ ] MODIFY 후 재승인 대기가 돼도 Slack 알림이 다시 가지 않음
