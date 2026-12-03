# [LangGraph 도구 바인딩]
# 공용 원격 FastMCP 서버(mcp-server)가 SSE로 제공하는 
# evaluate_budget, get_weather를 
# LangChain 도구로 바인딩한다.
import json
from langchain_core.tools import tool
from pydantic import BaseModel, Field
from shared.core.config import settings
from shared.infra.remote_mcp import RemoteMCPSessionFactory

# [LLM에게 주는 설명 2종류]
#   - docstring        : 이 tool을 "언제" 쓰나   → tool.description
#   - Field(description): 각 인자에 "뭘" 넣나   → args_schema
#   나중에 llm.bind_tools(PLANNER_MCP_TOOLS) 하면 LLM이 이 정보를 보고 tool을 고르고 인자를 채운다.

# [흐름] LangChain tool → connect_sse() → mcp-server tool 실행 → JSON 텍스트 → json.loads → dict 반환
#   name / arguments 키는 mcp-server tool의 실제 이름·파라미터와 같아야 한다 (evaluate_budget: expenses, limit / get_weather: city)

# [주의] slack_sse_adapter와 달리 try/except 없음
#   → mcp-server가 꺼져 있으면 예외가 그대로 올라감 → 그래프 실행 전에 mcp-server(8001) 먼저 켜기
#   (LangGraph ToolNode는 tool 에러를 메시지로 바꿔 LLM에게 돌려주는 기능이 있어 그쪽에서 처리되기도 함)

# LLM이 evaluate_budget_tool을 부를 때 채워야 할 인자 규격
class BudgetToolInput(BaseModel):
    expenses: list[dict] = Field(
        description="일정 항목 및 비용 목록 [{'name': str, 'cost': float}]"
    )
    limit: float = Field(description="최대 가용 예산 한도")

# @tool -> 함수를 LLM이 읽는 tool 설명서로 바꾼다
# LLM은 이 tool이 어떤 일을 하는지 docstring으로 판단하여 언제 부를지 결정한다.
# 설명이 없으면 LLM이 tool을 고를 수 없어서 LangChain이 정의하는 시점에 막는다.
@tool("evaluate_budget_tool", args_schema=BudgetToolInput)
async def evaluate_budget_tool(
    expenses: list[dict],
    limit: float
) -> dict:
    """원격 공용 FastMCP 서버를 호출하여 일정 항목별 비용 합산 및 예산 초과 여부를 정산한다."""
    async with RemoteMCPSessionFactory.connect_sse(settings.REMOTE_MCP_SSE_URL) as session:
        result = await session.call_tool(
            name="evaluate_budget",
            arguments={"expenses": expenses, "limit": limit}
        )
        return json.loads(result.content[0].text)

class WeatherToolInput(BaseModel):
    city: str = Field(description="기상 정보를 조회할 도시명 (ex: Seoul, Gangneung)")

@tool("get_weather_mcp_tool", args_schema=WeatherToolInput)
async def get_weather_mcp_tool(city: str) -> dict:
    """원격 공용 FastMCP 서버를 호출하여 실시간 강수 확률 및 날씨 상태를 조회한다."""
    async with RemoteMCPSessionFactory.connect_sse(settings.REMOTE_MCP_SSE_URL) as session:
        result = await session.call_tool(
            name="get_weather",
            arguments={"city": city}
        )
        return json.loads(result.content[0].text)

# 그래프에서 bind_tools / ToolNode에 한 번에 넘기기 위한 tool 목록
PLANNER_MCP_TOOLS = [evaluate_budget_tool, get_weather_mcp_tool]