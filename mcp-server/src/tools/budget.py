# 예산 정산 도구
from fastmcp import FastMCP

def register_budget_tools(mcp: FastMCP) -> None:
    """예산 및 금융 정산 관련 도구를 FastMCP instnace에 등록한다."""

    @mcp.tool()
    def evaluate_budget(expenses: list[dict], limit: float) -> dict:
        """항목별 비용 목록을 정산하여 총 지출, 잔여 예산 및 초과 여부를 계산한다."""

        # get(key, default)
        # if key: return the key
        # if not key: return 0.0
        total_cost = sum(item.get("cost", 0.0) for item in expenses) 
        
        return {
            "total_cost": total_cost,
            "max_budget": limit,
            "remaining_budget": limit - total_cost,
            "is_exceeded": total_cost > limit,
            "item_count": len(expenses),
        }
