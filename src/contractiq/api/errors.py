"""Stable API errors. The message is safe to return to a client."""


class ApiError(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


def public_error_body(status_code: int, code: str, message: str) -> dict:
    return {"error": {"code": code, "message": message}}
