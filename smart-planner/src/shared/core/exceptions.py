from typing import Generic, TypeVar
from fastapi import status

T = TypeVar("T")

class SharedException(Exception, Generic[T]):
    """앱 전역 비즈니스 예외를 다루는 기본 예외 클래스"""

    def __init__(
            self,
            message: str,
            status_code: int = status.HTTP_400_BAD_REQUEST,
            error_code: str = "BAD_REQUEST",
            errors: T | None = None,
    ):
        # [값의 흐름] raise 하는 쪽 → (자식 예외) → SharedException → Exception
        #   message는 raise 시점에만 알 수 있으므로 파라미터(입구)로 받아 위로 전달한다.
        #   (부모에서 "받아오는" 게 아니라 부모에게 "넘겨주는" 것)

        # 우리 코드용: exception_handlers.py가 exc.message 등으로 꺼내 API 응답 JSON을 만든다.
        self.message = message
        self.status_code = status_code
        self.error_code = error_code
        self.errors: T | None = errors

        # Python 기본 기능용: 부모(Exception)의 __init__을 호출해 message를 self.args에 저장.
        #   __init__을 재정의하면 부모 초기화가 자동 실행되지 않으므로 직접 호출해야 한다.
        #   생략하면 str(exc)가 ''가 되고 traceback/로그에 메시지가 안 보인다.
        super().__init__(message)

class BadRequestException(SharedException[T]):
    def __init__(
            self,
            message: str,
            error_code: str = "BAD_REQUEST",
            errors: T | None = None
    ):
        super().__init__(
            message=message,
            status_code=status.HTTP_400_BAD_REQUEST,
            error_code=error_code,
            errors=errors
        )

class NotFoundException(SharedException[None]):
    def __init__(
            self,
            message: str = "리소스를 찾을 수 없습니다.",
            error_code: str = "NOT_FOUND"
    ):
        super().__init__(
            message=message,
            status_code=status.HTTP_404_NOT_FOUND,
            error_code=error_code,
            errors=None
        )
