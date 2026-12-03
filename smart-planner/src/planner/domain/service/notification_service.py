"""
Protocol: 알림 서비스는 [이런 메서드를 가진 것]이라는 약속
- 규격(Interface)만 정하므로 본문은 ... (구현 x)
- 실제 구현은 infrastructure 계층에서 한다
- 상속하지 않아도 됨 + 모양만 맞으면 모두 이 Protocol 따른다고 인정
    -> 오리처럼 걷고 꽥꽥대면 다 오리다 "Duck Typing"
- domain은 "알림을 보낸다"라는 사실만 알고, 슬랙인지 이메일인지는 모른다
    -> DIP(의존성 역전): 객체지향 설계 5원칙(SOLID) 중 하나 
        - 고수준 모듈이나 저수준 모듈이나 둘 다 추상화 인터페이스/클래스에 의존한다

@runtime_checkable: 실행 중 isinstance 검사를 허용
- Protocol은 주로 정적 타입 검사기(Mypy, Pyright 등)에서 쓰임 
- -> 데코레이터 없이 혼자 정의하면 런타임 검사시 에러가 발생한다
- @runtime_checkable을 붙이면 명시적인 상속 없이도 
- 해당 프로토콜의 속성(메서드/변수) 갖고 있는지 런타임에 검사 가능
- 한계: isinstance()검사는 그 "이름"의 메서드나 속성 존재 여부만 확인
- -> 따로 타입 검증등은 하지 않고, 메서드가 아닌 같은 이름의 변수여도 통과
"""

from typing import Protocol, runtime_checkable


# 규격 포함:
# 1. 메서드 이름: send_approval_request
# 2. async method
# 3. send_approval_request의 인자들(이름, 개수, 타입) *인자수 안맞으면 규격 위반
# 4. return bool 해야 한다.
# -> infrastructure 계층의 Slack 구현 클래스가 이 규격대로 메서드 가져야 함.
@runtime_checkable
class NotificationDomainService(Protocol):
    """외부 알림(Slack 등) 발송 도메인 프로토콜"""
    async def send_approval_request(
            self,
            thread_id: str,
            city: str,
            max_budget: float,
            plan_summary: str,
    ) -> bool: ...

