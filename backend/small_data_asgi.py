# Experimental only: cancellation can release the gate while a worker thread is still writing. Do not integrate.

from backend.small_data_gate import Busy


class Admission:
    def __init__(self, app, gate):
        self.app = app
        self.gate = gate

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        entered = False
        try:
            with self.gate.acquire():
                entered = True
                await self.app(scope, receive, send)
        except Busy:
            if entered:
                raise
            body = b"Another operation is running."
            await send({"type": "http.response.start", "status": 503, "headers": [(b"content-type", b"text/plain"), (b"content-length", str(len(body)).encode()), (b"retry-after", b"1")]})
            await send({"type": "http.response.body", "body": body})
