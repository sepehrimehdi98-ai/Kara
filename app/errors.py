from typing import Any

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException


class InvalidField(BaseModel):
    location: list[str | int]
    code: str


class ErrorResponse(BaseModel):
    detail: str
    request_id: str | None = None
    errors: list[InvalidField] | None = None


def error_response(request: Request, status: int, detail: str, **kwargs: Any) -> JSONResponse:
    error = ErrorResponse(detail=detail, request_id=getattr(request.state, "request_id", None),
                          errors=kwargs.get("errors"))
    return JSONResponse(error.model_dump(exclude_none=True), status_code=status, headers=kwargs.get("headers"))


async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
    detail = exc.detail if isinstance(exc.detail, str) else "Request failed"
    return error_response(request, exc.status_code, detail, headers=exc.headers)


async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = [InvalidField(location=list(issue["loc"]), code=issue["type"]) for issue in exc.errors()]
    return error_response(request, 422, "Request validation failed", errors=errors)
