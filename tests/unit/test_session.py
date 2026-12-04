# tests/unit/test_session.py
import base64
import threading

import httpx
import pytest

from sap_mcp.config.registry import System
from sap_mcp.transport.errors import AdtError
from sap_mcp.transport.session import AdtSession, base_url, verify_option

SYS = System.from_dict("DEV", {
    "url": "https://sap.corp:44300/", "client": "100", "language": "EN",
    "username": "U1", "password": "P1"})


def session(handler) -> AdtSession:
    return AdtSession(SYS, transport=httpx.MockTransport(handler))


def test_base_url_strips_trailing_slash_and_path():
    assert base_url("https://sap.corp:44300/") == "https://sap.corp:44300"
    assert base_url("https://sap.corp:44300/sap/bc") == "https://sap.corp:44300"


def test_verify_option_prefers_ca_bundle():
    assert verify_option(System.from_dict("D", {"url": "u"})) is True
    assert verify_option(System.from_dict(
        "D", {"url": "u", "verify_ssl": False})) is False
    assert verify_option(System.from_dict(
        "D", {"url": "u", "ca_bundle": "/etc/ca.pem"})) == "/etc/ca.pem"


def test_get_adds_client_language_and_basic_auth():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization", "")
        seen["accept"] = request.headers.get("accept", "")
        return httpx.Response(200, text="REPORT ztest.")

    resp = session(handler).get("/sap/bc/adt/programs/programs/ZTEST/source/main",
                                accept="text/plain")
    assert resp.text == "REPORT ztest."
    assert "sap-client=100" in seen["url"]
    assert "sap-language=EN" in seen["url"]
    assert seen["accept"] == "text/plain"
    expected = base64.b64encode(b"U1:P1").decode()
    assert seen["auth"] == f"Basic {expected}"


def test_extra_params_are_merged():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        return httpx.Response(200, text="")

    session(handler).get("/sap/bc/adt/x", params={"maxResults": 5})
    assert "maxResults=5" in seen["url"] and "sap-client=100" in seen["url"]


def test_post_fetches_csrf_token_first():
    calls = []

    def handler(request):
        calls.append((request.method, request.url.path,
                      request.headers.get("x-csrf-token", "")))
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "TOK1"})
        return httpx.Response(200, text="ok")

    session(handler).post("/sap/bc/adt/activation")
    assert calls[0][2] == "fetch"
    assert calls[0][1] == "/sap/bc/adt/discovery"
    assert calls[1][2] == "TOK1"


def test_csrf_token_is_cached_across_calls():
    fetches = []

    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            fetches.append(1)
            return httpx.Response(200, headers={"x-csrf-token": "TOK1"})
        return httpx.Response(200, text="ok")

    s = session(handler)
    s.post("/sap/bc/adt/a")
    s.post("/sap/bc/adt/b")
    assert len(fetches) == 1


def test_post_retries_once_when_csrf_rejected():
    tokens_used = []
    fetch_count = []

    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            fetch_count.append(1)
            return httpx.Response(
                200, headers={"x-csrf-token": f"TOK{len(fetch_count)}"})
        token = request.headers.get("x-csrf-token", "")
        tokens_used.append(token)
        if token == "TOK1":
            return httpx.Response(403, headers={"x-csrf-token": "Required"})
        return httpx.Response(200, text="ok")

    resp = session(handler).post("/sap/bc/adt/activation")
    assert resp.status_code == 200
    assert tokens_used == ["TOK1", "TOK2"]


def test_csrf_retry_happens_only_once():
    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "TOK"})
        return httpx.Response(403, headers={"x-csrf-token": "Required"})

    with pytest.raises(AdtError) as exc:
        session(handler).post("/sap/bc/adt/activation")
    assert exc.value.status == 403


def test_stateful_header_toggles():
    seen = []

    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        seen.append(request.headers.get("x-sap-adt-sessiontype", ""))
        return httpx.Response(200, text="")

    s = session(handler)
    s.post("/sap/bc/adt/a", stateful=True)
    s.post("/sap/bc/adt/b")
    assert seen == ["stateful", "stateless"]


def test_put_sends_body_and_content_type():
    seen = {}

    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        seen["body"] = request.content
        seen["ct"] = request.headers.get("content-type", "")
        return httpx.Response(200)

    session(handler).put("/sap/bc/adt/x", body="REPORT z.",
                         content_type="text/plain; charset=utf-8")
    assert seen["body"] == b"REPORT z."
    assert seen["ct"].startswith("text/plain")


def test_non_2xx_raises_adt_error_with_action():
    def handler(request):
        return httpx.Response(404)

    with pytest.raises(AdtError) as exc:
        session(handler).get("/sap/bc/adt/x", action="đọc CLAS ZCL_A")
    assert exc.value.status == 404
    assert "ZCL_A" in str(exc.value)


def test_check_false_returns_response_without_raising():
    def handler(request):
        return httpx.Response(404)

    resp = session(handler).get("/sap/bc/adt/x", check=False)
    assert resp.status_code == 404


def test_network_failure_becomes_adt_error():
    def handler(request):
        raise httpx.ConnectError("no route to host")

    with pytest.raises(AdtError) as exc:
        session(handler).get("/sap/bc/adt/x")
    assert exc.value.status == 0
    assert "no route to host" in str(exc.value)


def test_redirect_is_not_followed_on_write():
    calls = []

    def handler(request):
        calls.append((request.method, request.url.path,
                      request.headers.get("x-csrf-token", "")))
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        return httpx.Response(
            302, headers={"location": "https://sso.example.com/login"})

    with pytest.raises(AdtError) as exc:
        session(handler).put("/sap/bc/adt/x", body="REPORT z.")
    assert exc.value.status == 302
    # đúng 2 lần gọi: 1 lần lấy CSRF token, 1 lần PUT — KHÔNG có GET nào theo
    # sau redirect (httpx sẽ hạ cấp PUT->GET và mất body nếu tự đi theo 302).
    assert len(calls) == 2
    assert calls[1][:2] == ("PUT", "/sap/bc/adt/x")


def test_redirect_is_not_followed_on_read():
    calls = []

    def handler(request):
        calls.append(request.method)
        return httpx.Response(
            302, headers={"location": "https://sso.example.com/login"})

    with pytest.raises(AdtError) as exc:
        session(handler).get("/sap/bc/adt/x")
    assert exc.value.status == 302
    assert calls == ["GET"]


def test_token_fetch_network_failure_names_the_real_cause():
    def handler(request):
        if request.url.path == "/sap/bc/adt/discovery":
            raise httpx.ConnectError("connection refused")
        return httpx.Response(200, text="ok")

    with pytest.raises(AdtError) as exc:
        session(handler).post("/sap/bc/adt/activation")
    msg = str(exc.value)
    assert "/sap/bc/adt/discovery" in msg
    assert "connection refused" in msg
    assert "authorization" not in msg.lower()
    assert "403" not in msg


def test_plain_403_does_not_refetch_token():
    fetch_count = []

    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            fetch_count.append(1)
            return httpx.Response(200, headers={"x-csrf-token": "TOK"})
        # 403 KHÔNG kèm header x-csrf-token: Required -> không phải lỗi CSRF
        return httpx.Response(403)

    with pytest.raises(AdtError) as exc:
        session(handler).post("/sap/bc/adt/activation")
    assert exc.value.status == 403
    assert len(fetch_count) == 1


def test_per_call_timeout_is_passed_through():
    seen = {}

    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            return httpx.Response(200, headers={"x-csrf-token": "T"})
        seen["timeout"] = request.extensions.get("timeout")
        return httpx.Response(200, text="ok")

    s = session(handler)
    # Timeout mặc định dựng từ system.timeout (30.0): connect bị giới hạn ở
    # 10s để phát hiện host chết nhanh; read/write/pool giữ nguyên 30s cho
    # activation/ATC chạy lâu.
    default_timeout = s._client.timeout
    assert default_timeout.connect == 10.0
    assert default_timeout.read == SYS.timeout
    assert default_timeout.write == SYS.timeout
    assert default_timeout.pool == SYS.timeout

    s.post("/sap/bc/adt/x", timeout=1.5)
    assert seen["timeout"] == {"connect": 1.5, "read": 1.5, "write": 1.5,
                                "pool": 1.5}


def test_concurrent_token_fetch_happens_once():
    fetch_count = []
    fetch_lock = threading.Lock()

    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            with fetch_lock:
                fetch_count.append(1)
            return httpx.Response(200, headers={"x-csrf-token": "TOK"})
        return httpx.Response(200, text="ok")

    s = session(handler)
    threads = [threading.Thread(target=s.post, args=(f"/sap/bc/adt/{i}",))
               for i in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(fetch_count) == 1


def test_token_fetch_keeps_the_session_type_of_the_waiting_request():
    # A stateless GET ends the stateful session: refreshing the token between
    # lock and PUT must not drop the lock.
    seen = []

    def handler(request):
        if request.headers.get("x-csrf-token") == "fetch":
            seen.append(request.headers["x-sap-adt-sessiontype"])
            return httpx.Response(200, headers={"x-csrf-token": "TOK"})
        return httpx.Response(200)

    s = session(handler)
    s.put("/sap/bc/adt/programs/programs/zdemo/source/main", stateful=True)
    s._token = ""
    s.post("/sap/bc/adt/activation")
    assert seen == ["stateful", "stateless"]


def test_rfc_session_sends_no_csrf_fetch():
    from sap_mcp.transport.rfc import RfcTransport

    class Lib:
        def __init__(self):
            self.calls = []

        def open(self, params):
            return 1

        def close(self, conn):
            pass

        def reset(self, conn):
            pass

        def call(self, conn, method, uri, headers, body):
            self.calls.append((method, dict(headers).get("X-CSRF-Token")))
            return 200, [], b""

    lib = Lib()
    system = System.from_dict("DEV", {"url": "10.0.0.5", "rfc_sysnr": "03",
                                      "rfc_library": "sapnwrfc.dll"})
    s = AdtSession(system, transport=RfcTransport(system, lib=lib))
    s.post("/sap/bc/adt/programs/programs/zdemo", stateful=True)
    s.put("/sap/bc/adt/programs/programs/zdemo/source/main", stateful=True)
    assert [m for m, _ in lib.calls] == ["POST", "PUT"]
    assert all(tok is None for _, tok in lib.calls)
