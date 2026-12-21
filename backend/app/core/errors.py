from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.services.scoring import CricketError


class ApiError(HTTPException):
    def __init__(self, status: int, code: str, message: str, *, headers: dict[str, str] | None = None):
        super().__init__(status, message, headers)
        self.code = code


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(CricketError)
    async def cricket_error(_: Request, exc: CricketError) -> JSONResponse:
        return JSONResponse({"error": {"code": exc.code, "message": str(exc)}}, exc.status)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = exc.code if isinstance(exc, ApiError) else "http_error"
        return JSONResponse(
            {"error": {"code": code, "message": exc.detail}}, exc.status_code, exc.headers
        )

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_: Request, exc: RequestValidationError) -> JSONResponse:
        fields: dict[str, str] = {}
        for error in exc.errors():
            if len(error["loc"]) == 2 and error["loc"][1] in {"name", "email", "password"}:
                field = error["loc"][1]
                if error["type"] == "missing":
                    message = "This field is required."
                elif field == "email":
                    message = "Enter a valid email address."
                elif field == "name":
                    message = "Enter a name between 1 and 100 characters."
                else:
                    message = "Check the password length."
                fields[field] = message

        return JSONResponse(
            {"error": {
                "code": "validation_error",
                "message": "Check the submitted information and try again.",
                "fields": fields,
            }},
            status_code=422,
        )

    @app.exception_handler(OperationalError)
    async def database_unavailable(_: Request, __: OperationalError) -> JSONResponse:
        return JSONResponse(
            {"error": {"code": "database_unavailable", "message": "Database unavailable. Try again shortly."}},
            status_code=503,
        )

    @app.exception_handler(Exception)
    async def unexpected_error(_: Request, __: Exception) -> JSONResponse:
        return JSONResponse(
            {"error": {"code": "internal_error", "message": "An unexpected error occurred."}},
            status_code=500,
        )
