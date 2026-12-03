from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from shared.core.exceptions import SharedException
from shared.core.logger import get_logger
from shared.core.schemas import APIResponse

logger = get_logger(__name__)

def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(SharedException)
    async def shared_exception_handler(request: Request, exc: SharedException):
        logger.warning("비즈니스 예외 [%s]: %s (path: %s)", exc.error_code, exc.message, request.url.path)
        return JSONResponse(
            status_code=exc.status_code,
            content=APIResponse.fail(code=exc.error_code, message=exc.message, errors=exc.errors).model_dump(mode="json"),
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        errors_map: dict[str, list[str]] = {}
        for err in exc.errors():
            loc = ".".join(str(item) for item in err["loc"] if item != "body")
            errors_map.setdefault(loc or "non_field_errors", []).append(err["msg"])
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=APIResponse.fail(code="REQUEST_VALIDATION_ERROR", message="요청 입력값 검증 실패", errors=errors_map).model_dump(mode="json"),
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        logger.exception("시스템 오류 발생: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=APIResponse.fail(code="INTERNAL_SERVER_ERROR", message="서버 내부 오류가 발생했습니다.").model_dump(mode="json"),
        )