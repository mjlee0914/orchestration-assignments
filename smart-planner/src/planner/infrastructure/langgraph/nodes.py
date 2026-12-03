from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langgraph.types import interrupt
from planner.domain.enums import ApprovalAction
from planner.domain.state import PlannerWorkflowState
from planner.infrastructure.langgraph.tools import PLANNER_MCP_TOOLS
from shared.infra.llm import get_llm

# [노드 = 그래프의 한 단계]
#   state를 받아 "바뀐 부분만" dict로 반환 → LangGraph가 reducer 규칙에 따라 state에 합친다
#   (messages: add_messages로 이어 붙임 / review_comments: merge_feedback으로 누적 / 나머지: 덮어쓰기)

def planner_agent_node(state: PlannerWorkflowState) -> dict:
    """
    [LLM의 결정 지점]
    gpt-6-luna 모델에 2개의 원격 MCP 도구를 바인딩한다.
    LLM은 맥락에 따라 스스로 tool_calls를 생성한다.
    """
    # bind_tools: tools.py의 docstring/Field 설명을 LLM에게 전달 → LLM이 tool 선택 + 인자 채우기
    #   LLM은 tool_calls로 "불러 달라"고 요청만 하고, 실제 실행은 그래프의 ToolNode가 한다
    #   tools.py의 tool이 async 전용이라 그래프 전체는 ainvoke로 실행해야 함
    llm = get_llm().bind_tools(PLANNER_MCP_TOOLS)

    # MODIFY로 받은 "가장 최근" 심사관 지시사항을 system prompt에 넣음
    #   → 사람 피드백이 다음 계획에 반영되는 고리
    feedback_prompt = ""
    if state.get("review_comments"):
        feedback_prompt = f"\n[심사관 수정 요구사항]: {state['review_comments'][-1]}\n이를 최우선 반영하세요."

    sys_msg = f"""
    당신은 여행 플래너입니다.
    1) 여행자의 날씨를 확인하려면 원격 'get_weather_mcp_tool'을 호출하세요.
    2) 일정의 총 비용을 정산하고 예산 초과 여부를 확인하려면 'evaluate_budget_tool'을 호출하세요.
    필요한 도구를 모두 호출하여 결과를 확인한 후 최종 일정을 작성하세요.
    {feedback_prompt}
    """

    ai_msg = llm.invoke([SystemMessage(content=sys_msg)] + state["messages"])

    # 사람 검토가 필요한 조건 (둘 다 만족)
    #   1) tool_calls 없음 = tool을 다 쓰고 "최종 일정"을 냈다 (tool_calls 있으면 아직 중간 단계)
    #   2) 예산 20만원 이상 OR 날씨 위험(weather_risk)
    #   ※ weather_risk를 True로 바꾸는 곳은 이 파일에 없음 → 그래프의 다른 곳에서 세팅되는지 확인
    needs_review = (
        not getattr(ai_msg, "tool_calls", None)
        and (state.get("max_budget", 0) >= 200000 or state.get("weather_risk", False))
    )

    return {
        "messages": [ai_msg],
        "requires_human_review": needs_review,
        "iteration_count": state.get("iteration_count", 0) + 1,
    }

def human_approval_node(state: PlannerWorkflowState) -> dict:
    """interrupt()를 호출하여 실행을 중단하고 외부 slack 응답(Command)를 대기한다."""
    raw_content = state["messages"][-1].content

    # 리스트 블록 대응
    #   content가 문자열이 아니라 [{"type": "text", "text": "..."}] 같은 list로 올 수 있음 → text만 뽑아 합침
    if isinstance(raw_content, list):
        last_plan = "\n".join(
            item["text"] for item in raw_content if isinstance(item, dict) and "text" in item
        )
    else:
        last_plan = str(raw_content)

    # [HITL 핵심] interrupt(): 그래프를 여기서 멈추고 state를 checkpointer에 저장
    #   - 넘긴 dict는 호출한 쪽에 r["__interrupt__"][0].value 로 전달됨 (승인자에게 보여줄 정보)
    #   - 나중에 같은 thread_id로 Command(resume={...})를 보내면 그 값이 decision_payload로 들어오며 재개
    #     예) {"action": "MODIFY", "comment": "숙소 더 싸게", "override_budget": 250000}
    decision_payload = interrupt({
        "task": "PLAN_APPROVAL_REQUIRED",
        "current_plan": last_plan,
        "city": state["city"],
        "max_budget": state["max_budget"],
    })
    action = decision_payload.get("action")
    comment = decision_payload.get("comment", "")
    new_budget = decision_payload.get("override_budget")

    # 결정별 state 변화
    #   APPROVE : approved=True,  review=False → 종료 쪽으로
    #   MODIFY  : approved=False, review=True  → 예산 갱신 + 지시사항 누적 → agent가 다시 계획
    #   REJECT  : approved=False, review=False → 반려 종료
    #   ApprovalAction enum으로 비교한다. StrEnum이라 resume으로 문자열 "APPROVE"가 들어와도 같게 비교됨
    if action == ApprovalAction.APPROVE:
        return {
            "human_approved": True,
            "requires_human_review": False,
            "messages": [AIMessage(content=f"[승인 완료]: {comment or '원안 승인'}")],
        }

    elif action == ApprovalAction.MODIFY:
        return {
            "human_approved": False,
            "requires_human_review": True,
            "max_budget": new_budget if new_budget else state["max_budget"],
            "review_comments": [comment],
            "messages": [AIMessage(content=f"[심사관 지시사항]: {comment}")],
        }

    else:
        return {
            "human_approved": False,
            "requires_human_review": False,
            "messages": [AIMessage(content=f"[반려 처리]: {comment or '거절됨'}")],
        }
    