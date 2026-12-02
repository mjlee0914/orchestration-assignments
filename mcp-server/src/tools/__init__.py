from fastmcp import FastMCP
from tools.budget import register_budget_tools
from tools.weather import register_weather_tools
from tools.slack import register_slack_tools

def register_all_tools(mcp: FastMCP) -> None:
    """모든 도메인 tools -> FastMCP 인스턴스에 일괄 바인딩한다."""
    register_budget_tools(mcp)
    register_slack_tools(mcp)
    register_weather_tools(mcp)