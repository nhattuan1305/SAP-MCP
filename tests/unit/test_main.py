# tests/unit/test_main.py
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from sap_mcp.__main__ import require_token


def client(host_client=("10.0.0.5", 5000)):
    app = Starlette(routes=[Route("/", lambda r: PlainTextResponse("ok"))])
    return TestClient(require_token(app, "s3cret"), client=host_client)


def test_lan_request_needs_token():
    c = client()
    assert c.get("/").status_code == 401
    assert c.get("/", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert c.get("/", headers={"Authorization": "Bearer s3cret"}).text == "ok"


def test_local_browser_passes_without_token():
    c = client(("127.0.0.1", 5000))
    assert c.get("http://127.0.0.1:8766/").text == "ok"
    assert c.get("http://localhost:8766/").text == "ok"


def test_local_request_with_foreign_host_needs_token():
    # DNS rebinding: a page on evil.example resolves to 127.0.0.1.
    c = client(("127.0.0.1", 5000))
    assert c.get("http://evil.example:8766/").status_code == 401
