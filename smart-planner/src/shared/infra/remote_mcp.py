# MCP SSE session
from contextlib import asynccontextmanager # 함수를 async with로 쓸 수 있게 만드는 데코레이터
from typing import AsyncGenerator
from mcp import ClientSession
from mcp.client.sse import sse_client
from shared.core.logger import get_logger

logger = get_logger(__file__)

class RemoteMCPSessionFactory:
    """공용 FastMCP 원격 SSE endpoint 세션 생성 매니저"""

    @staticmethod # 바깥 (나중에 적용)
    @asynccontextmanager # 안쪽 (먼저 적용)
    async def connect_sse(endpoint_url: str) -> AsyncGenerator[ClientSession, None]:
        # [Postman 수동 실습과 비교]
        #   Postman 탭 1: GET /sse → session_id 받기       ↔  sse_client(url=...)
        #   Postman 탭 2: initialize 보내기               ↔  await session.initialize()
        #   Postman 탭 2: tools/call 보내기               ↔  session.call_tool(...)  (yield 이후 사용하는 쪽)
        #   Postman 탭 1 닫기                             ↔  async with 블록이 끝날 때 자동
        #   Postman에서는 탭 1을 닫으면 session이 사라져 404(Could not find session)가 났다.
        #   여기서는 yield 동안 연결을 열어 두고, 다 쓰면 자동으로 닫으므로 닫기를 깜빡할 일이 없다.

        # [자동으로 닫히는 원리: 역할 분담]
        #   - 실제로 닫는 것(🔒): 안쪽 async with sse_client / async with ClientSession
        #   - 신호 전달(📢): @asynccontextmanager — 바깥 async with가 끝나면 yield 다음부터 재개시킴
        #   - yield(⏸️): 사용하는 동안 함수가 일시정지해 있는 지점
        #   닫히는 순서: 사용하는 쪽 블록 종료 → yield 이후 재개 → ClientSession 닫힘 → SSE 연결 닫힘
        #   에러가 나도: 예외가 yield 자리로 던져져 안쪽 async with가 정리(닫기)를 마친 뒤 예외를 다시 올림
        #   (try/finally를 자동으로 써 주는 것과 같음)

        # ─── ① 들어갈 때 (yield 전) ───────────────
        logger.debug("[Remote MCP] SSE endpoint 연결 시도: %s", endpoint_url)
        # [Postman 탭 1] GET /sse → session_id 발급 (SSE 연결 유지)
        async with sse_client(url=endpoint_url) as (read_stream, write_stream):  # SSE 연결
            async with ClientSession(read_stream=read_stream, write_stream=write_stream) as session:
                # [Postman 탭 2] POST /messages/?session_id=... 로 initialize 전송
                await session.initialize()  # MCP 핸드셰이크
                logger.debug("[Remote MCP] finished SSE session handshake: %s", endpoint_url)

                # ─── ② 사용: yield 값이 `as session`으로 전달됨 ──
                # [Postman 탭 2] 이후 tools/call 전송은 사용하는 쪽(tools.py 등)에서 session.call_tool(...)로 수행
                yield session

        # ─── ③ 나올 때 (yield 후) ─────────────────
        #   async with 블록이 끝나면서 session 종료 → SSE 연결 종료 (자동)
        #   [Postman 탭 1 닫기]에 해당