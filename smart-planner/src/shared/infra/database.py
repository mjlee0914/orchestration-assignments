# PostgreSQL pool + checkpointer 담당
"""
[전체 흐름 한눈에]
import 시점   → db_manager = DatabaseManager()      (URL 정리, pool 자리만 확보)
앱 시작       → await db_manager.initialize()        (pool 열기 + checkpoint 테이블 준비)
요청마다      → async with db_manager.pool.connection() as conn:
                  checkpointer = db_manager.get_checkpointer(conn)
                  → 그래프 실행, state 저장/복원
앱 종료       → await db_manager.close()             (연결 전부 반납)
"""
# LangGraph 에서 checkpointer를 가져옴
# 그래프 실행시 마다 state를 PostgreSQL에 저장 (저장기록 쌓기)
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
# pool 안에서 DB connection 여러 개 만들어 두기 위함
from psycopg_pool import AsyncConnectionPool
from shared.core.config import settings
from shared.core.logger import get_logger

logger = get_logger(__file__)

# app 어디서든 DB가 필요하면 이 클래스를 통해 접근한다.
class DatabaseManager:
    """앱 전역 PostgreSQL 연결 pool 및 LangGraph 체크포인터 팩토리"""
    def __init__(self):
        self.db_url = settings.DATABASE_URL.replace("postgresql+psycopg://", "postgresql://")
        self.pool: AsyncConnectionPool | None = None

    # pool 열기 + 테이블 준비
    # 앱 시작시 한 번 호출됨
    # main.py lifespan에서 호출 예정
    async def initialize(self) -> None:
        logger.info("[DB] 전역 PostgreSQL pool 초기화 시작")
        self.pool = AsyncConnectionPool(
            # conninfo: 어느 DB에 접속할지 정한다 
            conninfo=self.db_url,
            # 연결 최대 20개까지 만들기
            # 요청이 몰려도 최대 20개까지
            max_size=20,
            # pool이 만드는 모든 연결에 적용할 옵션
            # autocommit True = SQL 실행 즉시 DB에 확정
            # checkpoint는 단계마다 저장되어야 하기 때문에 AsyncPostgresSaver가 이 설정을 요구함
            kwargs={"autocommit": True},
        )
        # pool 열어서 실제 DB 연결
        # await으로 인해 연결 완료때까지 기다림
        await self.pool.open()
        
        # 체크포인트 저장용 전역 테이블 셋업 (checkpoints, checkpoint_blobs, checkpoint_writes)
        # pool에서 연결 하나 빌리기
        # async with -> 블록 끝나면 연결을 자동으로 pool에 반납
        async with self.pool.connection() as conn:
            # 빌린 연결을 이용해서 checkpointer를 만들고, setup() 실행
            # setup()은 checkpoint 테이블 없으면 만들고 있으면 그냥 넘어감
            saver = AsyncPostgresSaver(conn)
            await saver.setup()
        logger.info("[DB] PostgresSaver 테이블 마이그레이션 완료")

    # 앱 종료시 호출
    # pool의 연결을 모두 닫아서 DB에 반납한다.
    async def close(self) -> None:
        if self.pool:
            await self.pool.close()
            logger.info("[DB] 전역 PostgreSQL pool 종료 완료")

    # 연결 하나를 받아 checkpointer를 만들어 돌려줌
    # ex)
    # pool에서 연결 빌리기 -> get_checkpointer로 checkpointer 생성 -> graph.compile(checkpointer=...)
    # ==> 같은 thread_id로 요청시 이전 state를 이어서 쓸 수 있음
    def get_checkpointer(self, conn) -> AsyncPostgresSaver:
        return AsyncPostgresSaver(conn)

# 파일이 다른 곳에서 import 될 때를 대비하여
# 인스턴스를 하나만 만들어 둠
# => 각자 DatabaseManager()만들면 pool이 여러개가 되어 연결이 낭비됨
# 이 파일이 import될 때에는 __init__만 실행됨 -> pool은 아직 None
db_manager = DatabaseManager()