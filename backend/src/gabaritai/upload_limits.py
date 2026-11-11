import json
from uuid import uuid4

from starlette.types import ASGIApp, Message, Receive, Scope, Send

MAX_BATCH_BYTES = 50 * 1024 * 1024
MAX_BATCH_FILES = 20
MULTIPART_MARGIN_BYTES = 1024 * 1024
MAX_BATCH_REQUEST_BYTES = MAX_BATCH_BYTES + MULTIPART_MARGIN_BYTES


class BatchBodyLimitMiddleware:
    def __init__(self, app: ASGIApp, single_upload_limit: int):
        self.app = app
        self.single_upload_limit = single_upload_limit

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        if scope["method"] == "POST" and scope["path"].endswith("/submissions/batch"):
            limit = MAX_BATCH_REQUEST_BYTES
            message = "O envio excede o limite total de 50 MiB."
        elif scope["method"] == "PATCH" and scope["path"].endswith("/replace-image"):
            limit = self.single_upload_limit
            message = "O arquivo excede o limite individual de envio."
        else:
            await self.app(scope, receive, send)
            return

        content_length = next(
            (
                value.decode("latin-1")
                for key, value in scope["headers"]
                if key == b"content-length"
            ),
            None,
        )
        if content_length and content_length.isdigit() and int(content_length) > limit:
            await self._send_too_large(send, message)
            return

        received = 0

        async def bounded_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise BatchBodyTooLarge
            return message

        try:
            await self.app(scope, bounded_receive, send)
        except BatchBodyTooLarge:
            await self._send_too_large(send, message)

    @staticmethod
    async def _send_too_large(send: Send, message: str) -> None:
        request_id = str(uuid4())
        body = json.dumps(
            {
                "code": "UPLOAD_TOO_LARGE",
                "message": message,
                "details": [],
                "request_id": request_id,
            }
        ).encode()
        await send(
            {
                "type": "http.response.start",
                "status": 413,
                "headers": [(b"content-type", b"application/json")],
            }
        )
        await send({"type": "http.response.body", "body": body})


class BatchBodyTooLarge(Exception):
    pass
