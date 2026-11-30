"""JSON-RPC 2.0 response builders.

The worker only ever *answers* host requests it does not know (this plugin
contributes no commands or UI slots), so an unknown method is the interesting
case: it is answered with method-not-found rather than silence, which keeps a
future host feature traceable in the log instead of looking like a hang.
"""

from __future__ import annotations

from typing import Any

ERR_METHOD_NOT_FOUND = -32601
ERR_INTERNAL = -32603


def result_response(msg_id: int, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def error_response(msg_id: int, exc: BaseException) -> dict[str, Any]:
    if isinstance(exc, LookupError):
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "error": {"code": ERR_METHOD_NOT_FOUND, "message": f"unknown method {str(exc)!r}"},
        }
    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "error": {"code": ERR_INTERNAL, "message": str(exc) or type(exc).__name__},
    }
