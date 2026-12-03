from dataclasses import dataclass, field
from datetime import datetime, timezone
from planner.domain.enums import ApprovalAction, PlanStatus, WeatherCondition


# @dataclass로 반복 코드(__init__, __repr__, __eq__)를 자동으로 만든다
# frozen=True: Value Object의 경우 만든 뒤 수정 불가
# 사용자가 slack에서 승인/반려 클릭 -> ApprovalDecision 생성
# 이 결정이 그래프를 거치는 동안 바뀌지 않기 위해 freeze 시킴
@dataclass(frozen=True)
class ApprovalDecision:
    """Human in the Loop - 승인/반려 결정 값 객체"""
    action: ApprovalAction
    comment: str | None = None
    override_budget: float | None = None

# Itinerary는 승인 받으면 status 값 등 상태가 변한다 -> frozen X
@dataclass
class Itinerary:
    """여행 일정 도메인 엔티티"""
    thread_id: str
    city: str
    max_budget: float
    weather: WeatherCondition = WeatherCondition.CLEAR
    status: PlanStatus = PlanStatus.DRAFT

    # = datetime.now(...)로 바로 쓰면 클래스 정의시 딱 한번만 시간 계산
    # -> 모든 일정이 같은 시간을 가질 우려
    # BUT default_factory는 객체 만들 때마다 함수 새로 호출
    # -> 각 일정이 자기가 생성된 시각을 가진다.
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))