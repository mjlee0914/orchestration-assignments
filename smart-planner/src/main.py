"""
[앱 진입점] FastAPI 앱 생성 + 조립

- lifespan: 앱 시작 시 인프라 초기화(DB pool + checkpoint 테이블), 종료 시 해제
    (@asynccontextmanager: yield 전 = 시작, yield 후 = 종료)
- register_exception_handlers: 공통 에러 응답 포맷(400/422/500) 등록
- wire_dependencies: presentation의 placeholder 의존성을 실제 구현체로 교체 (DI 조립)
- include_router: Planner API + Slack Webhook 엔드포인트 등록

실행: smart-planner/ 에서  uv run uvicorn main:app --app-dir src --port 8000
    (mcp-server(8001), PostgreSQL, Langfuse가 먼저 켜져 있어야 함)
"""
from contextlib import asynccontextmanager
from fastapi import FastAPI
from planner.presentation.routers.v1.router import router as planner_router
from planner.presentation.routers.v1.slack_router import router as slack_router
from shared.core.exception_handlers import register_exception_handlers
from shared.core.logger import get_logger
from wiring import init_infrastructure, shutdown_infrastructure, wire_dependencies

logger = get_logger("main")

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("애플리케이션 시작: 전역 인프라 및 체크포인터 초기화...")
    await init_infrastructure()
    yield
    logger.info("애플리케이션 종료: 리소스 해제...")
    await shutdown_infrastructure()

app = FastAPI(
    title="워크플로우 오케스트레이션 실습",
    version="1.0.0",
    lifespan=lifespan,
)

register_exception_handlers(app)

# 의존성 조립 및 라우터 등록
wire_dependencies(app)
app.include_router(planner_router)
app.include_router(slack_router)