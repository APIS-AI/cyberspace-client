"""TestClient helpers shared by the client test suite.

``TestClient(app, client=(host, port))`` only exists on newer starlette
(>= 1.0). starlette 0.41.x hardcodes the ASGI scope client to
``("testclient", 50000)`` and rejects the keyword, which breaks every test
that needs a loopback (or remote) caller address.

``client_at`` works on both versions: it wraps the app in a thin ASGI
shim that forces ``scope["client"]`` before the app sees the request, then
hands the wrapper to a plain ``TestClient``. No starlette internals.
"""

from fastapi.testclient import TestClient


class _ClientAddressApp:
    def __init__(self, app, host: str, port: int):
        self.app = app
        self.host = host
        self.port = port

    async def __call__(self, scope, receive, send):
        if scope.get("type") in {"http", "websocket"}:
            scope = dict(scope)
            scope["client"] = (self.host, self.port)
        await self.app(scope, receive, send)


def client_at(app, host: str = "127.0.0.1", port: int = 50000, **kwargs) -> TestClient:
    """A TestClient whose request.client is (host, port), on any starlette version."""
    kwargs.setdefault("base_url", "http://127.0.0.1")
    return TestClient(_ClientAddressApp(app, host, port), **kwargs)
