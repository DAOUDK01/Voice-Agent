"""Standardised API errors: {"error": {"code", "message", "fields"?}}."""
from flask import jsonify
from pydantic import ValidationError as PydanticValidationError
from werkzeug.exceptions import HTTPException


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, fields: dict | None = None, extra: dict | None = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.fields = fields
        self.extra = extra or {}

    def to_response(self):
        body = {"code": self.code, "message": self.message}
        if self.fields:
            body["fields"] = self.fields
        body.update(self.extra)
        return jsonify({"error": body}), self.status


def bad_request(message: str, fields: dict | None = None, code: str = "validation_error"):
    return ApiError(400, code, message, fields)


def not_found(what: str = "Resource"):
    return ApiError(404, "not_found", f"{what} not found")


def forbidden(message: str = "You do not have permission to perform this action"):
    return ApiError(403, "forbidden", message)


def conflict(code: str, message: str, extra: dict | None = None):
    return ApiError(409, code, message, extra=extra)


def pydantic_fields(exc: PydanticValidationError) -> dict:
    fields = {}
    for err in exc.errors():
        loc = ".".join(str(p) for p in err["loc"]) or "body"
        msg = err["msg"].removeprefix("Value error, ")
        fields.setdefault(loc, msg)
    return fields


def register_error_handlers(app):
    @app.errorhandler(ApiError)
    def _api_error(exc: ApiError):
        return exc.to_response()

    @app.errorhandler(PydanticValidationError)
    def _validation(exc):
        return ApiError(400, "validation_error", "Please correct the highlighted fields", pydantic_fields(exc)).to_response()

    @app.errorhandler(HTTPException)
    def _http(exc: HTTPException):
        code = {404: "not_found", 405: "method_not_allowed", 413: "payload_too_large"}.get(exc.code, "http_error")
        return jsonify({"error": {"code": code, "message": exc.description or exc.name}}), exc.code

    @app.errorhandler(Exception)
    def _unexpected(exc):  # never leak stack traces to clients
        app.logger.exception("Unhandled error")
        return jsonify({"error": {"code": "server_error", "message": "Something went wrong. Please try again."}}), 500
