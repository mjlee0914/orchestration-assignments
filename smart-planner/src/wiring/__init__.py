"""
[wiring 패키지 입구] 앱 전체의 인프라 생명주기 + 의존성 조립을 한곳에 모음

- init_infrastructure / shutdown_infrastructure: main.py lifespan에서 호출 (DB pool 열기/닫기)
- wire_dependencies: 도메인별 wiring 함수를 일괄 호출 (지금은 planner만, 실습 2·3에서 추가)
- __all__: `from wiring import ...` 로 밖에 공개할 이름 목록
"""
from fastapi import FastAPI
from shared.infra.database import db_manager
from wiring.planner import wire_planner_dependencies

async def init_infrastructure() -> None:
    """애플리케이션 기동 시 전역 인프라(DB 커넥션 풀 등) 초기화"""
    await db_manager.initialize()

async def shutdown_infrastructure() -> None:
    """애플리케이션 종료 시 전역 인프라 안전 해제"""
    await db_manager.close()

def wire_dependencies(app: FastAPI) -> None:
    """모든 도메인의 DI 의존성을 일괄 등록"""
    # 여행 플래너 도메인 와이어링
    wire_planner_dependencies(app)
    

__all__ = [
    "init_infrastructure",
    "shutdown_infrastructure",
    "wire_dependencies",
]