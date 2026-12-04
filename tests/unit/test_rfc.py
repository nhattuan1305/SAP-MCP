"""ADT qua RFC: transport gói request vào SADT_REST_RFC_ENDPOINT (thư viện giả)."""
import httpx
import pytest

from sap_mcp.config.registry import System
from sap_mcp.transport.rfc import RfcError, RfcTransport, _ErrorInfo
from sap_mcp.transport.session import AdtSession


def _system(**kw):
    return System.from_dict("DEV", {
        "url": "10.0.0.5", "username": "DEVUSER", "password": "pw",
        "rfc_sysnr": "03", "rfc_library": r"C:\sap\sapnwrfc.dll", **kw})


class FakeLib:
    def __init__(self, fail_code=None, reset_fails=False):
        self.opened, self.closed, self.calls, self.resets = [], [], [], []
        self.fail_code = fail_code
        self.reset_fails = reset_fails

    def reset(self, conn):
        if self.reset_fails:
            info = _ErrorInfo()
            info.code, info.message = 13, "invalid handle"
            raise RfcError(info)
        self.resets.append(conn)

    def open(self, params):
        self.opened.append(params)
        return len(self.opened)

    def close(self, conn):
        self.closed.append(conn)

    def call(self, conn, method, uri, headers, body):
        if self.fail_code is not None:
            code, self.fail_code = self.fail_code, None
            info = _ErrorInfo()
            info.code, info.message = code, "connection broken"
            raise RfcError(info)
        self.calls.append((conn, method, uri, dict(headers), body))
        return 200, [("Content-Type", "text/plain"), ("x-csrf-token", "T1")], b"ok"


def test_system_rfc_fields():
    s = _system(saprouter="/H/r1/S/3299")
    assert (s.rfc_sysnr, s.rfc_library) == ("03", r"C:\sap\sapnwrfc.dll")
    assert System.from_dict("DEV", {"url": "10.0.0.5"}).rfc_sysnr == ""
    with pytest.raises(ValueError):
        _system(rfc_sysnr="3")
    with pytest.raises(ValueError):
        _system(rfc_library="")


def test_request_goes_through_rfc():
    lib = FakeLib()
    transport = RfcTransport(_system(saprouter="/H/r1/S/3299"), lib=lib)
    with httpx.Client(base_url="https://10.0.0.5:44300", transport=transport,
                      auth=httpx.BasicAuth("DEVUSER", "pw")) as client:
        resp = client.post("/sap/bc/adt/x?sap-client=200", content=b"<a/>",
                           headers={"X-sap-adt-sessiontype": "stateful"})
    assert resp.status_code == 200 and resp.text == "ok"
    assert resp.headers["x-csrf-token"] == "T1"
    assert lib.opened == [{"ASHOST": "10.0.0.5", "SYSNR": "03", "CLIENT": "100",
                           "LANG": "EN", "USER": "DEVUSER", "PASSWD": "pw",
                           "NO_COMPRESSION": "1",
                           "SAPROUTER": "/H/r1/S/3299"}]
    conn, method, uri, headers, body = lib.calls[0]
    assert (method, uri, body) == ("POST", "/sap/bc/adt/x?sap-client=200", b"<a/>")
    assert headers["x-sap-adt-sessiontype"] == "stateful"
    assert "authorization" not in {k.lower() for k in headers}
    assert lib.closed == [conn]  # client.close() closes the RFC connection


def test_broken_connection_reopens_on_next_request():
    lib = FakeLib(fail_code=1)
    with httpx.Client(transport=RfcTransport(_system(), lib=lib)) as client:
        with pytest.raises(httpx.ConnectError, match="connection broken"):
            client.get("https://10.0.0.5/sap/bc/adt/discovery")
        assert client.get("https://10.0.0.5/sap/bc/adt/discovery").text == "ok"
    assert len(lib.opened) == 2


def test_session_uses_rfc_only_when_switched_on():
    assert isinstance(AdtSession(_system())._client._transport, RfcTransport)
    plain = System.from_dict("DEV", {"url": "10.0.0.5"})
    assert not isinstance(AdtSession(plain)._client._transport, RfcTransport)


def _send(client, sessiontype):
    return client.get("https://10.0.0.5/sap/bc/adt/x",
                      headers={"X-sap-adt-sessiontype": sessiontype})


def test_stateless_request_resets_server_context():
    # Without the reset each RunQuery leaves a subroutine pool behind in the
    # one ABAP session of the connection; the 37th dumps GENERATE_SUBPOOL_DIR_FULL.
    lib = FakeLib()
    with httpx.Client(transport=RfcTransport(_system(), lib=lib)) as client:
        for _ in range(3):
            _send(client, "stateless")
        client.get("https://10.0.0.5/sap/bc/adt/x")  # no header = stateless
    assert lib.resets == [1, 1, 1, 1]
    assert len(lib.opened) == 1


def test_stateful_requests_keep_context_until_a_stateless_one():
    # A lock lives in the ABAP session: a stateful sequence must not be reset.
    lib = FakeLib()
    with httpx.Client(transport=RfcTransport(_system(), lib=lib)) as client:
        _send(client, "stateful")
        _send(client, "stateful")
        assert lib.resets == []
        _send(client, "stateless")
    assert lib.resets == [1]


def test_failed_reset_drops_connection_but_keeps_response():
    lib = FakeLib(reset_fails=True)
    with httpx.Client(transport=RfcTransport(_system(), lib=lib)) as client:
        assert _send(client, "stateless").text == "ok"
        lib.reset_fails = False
        assert _send(client, "stateless").text == "ok"
    assert len(lib.opened) == 2 and lib.closed[0] == 1


class AbapFailLib(FakeLib):
    def __init__(self, code, **fields):
        super().__init__()
        self.fail = (code, fields)

    def call(self, conn, method, uri, headers, body):
        if self.fail:
            (code, fields), self.fail = self.fail, None
            info = _ErrorInfo()
            info.code = code
            for k, v in fields.items():
                setattr(info, k, v)
            raise RfcError(info)
        return super().call(conn, method, uri, headers, body)


def test_abap_message_becomes_the_500_page_http_would_return():
    # RunReport reads "(Message E 00 398)" from the ICF page; RFC must match.
    lib = AbapFailLib(4, message="Enter a company code", msg_class="00",
                      msg_type="E", msg_number="398")
    with httpx.Client(transport=RfcTransport(_system(), lib=lib)) as client:
        resp = _send(client, "stateless")
        assert resp.status_code == 500
        assert resp.text == ("Internal Server Error Enter a company code "
                             "(Message E 00 398)")
        # SAP closed the connection: the next request opens a new one.
        assert _send(client, "stateless").text == "ok"
    assert len(lib.opened) == 2


def test_runtime_error_becomes_500_and_reconnects():
    lib = AbapFailLib(3, message='Exception condition "CNTL_ERROR" triggered')
    with httpx.Client(transport=RfcTransport(_system(), lib=lib)) as client:
        resp = _send(client, "stateless")
        assert resp.status_code == 500 and "CNTL_ERROR" in resp.text
        assert _send(client, "stateless").text == "ok"
    assert len(lib.opened) == 2
