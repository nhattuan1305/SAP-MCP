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
    def __init__(self, fail_code=None):
        self.opened, self.closed, self.calls = [], [], []
        self.fail_code = fail_code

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
