"""Normalized errors for SearXNG MCP responses."""

from typing import Any, Optional


class SearxngError(Exception):
    """Base error for SearXNG or URL fetch operations."""

    def __init__(
        self,
        message: str,
        error_code: str = "SEARXNG_ERROR",
        retryable: bool = False,
        original_error: Optional[Any] = None,
    ):
        self.message = message
        self.error_code = error_code
        self.retryable = retryable
        self.original_error = original_error
        super().__init__(message)

    def to_dict(self) -> dict:
        return {
            "error_code": self.error_code,
            "error_message": self.message,
            "retryable": self.retryable,
            "original_provider_error": str(self.original_error) if self.original_error else None,
        }
