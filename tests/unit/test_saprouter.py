"""SAProuter: route string, gói NI route, và đi HTTP qua một router giả."""
import socket
import struct
import threading

import httpx
import pytest

from sap_mcp.config.registry import System
from sap_mcp.transport.saprouter import parse_route, route_packet, router_transport


def test_parse_route():
    assert parse_route("/H/192.0.2.10/S/3299") == [("192.0.2.10", "3299", "")]
    assert parse_route(" /H/r1/W/secret/H/r2/S/3298 ") == [
        ("r1", "3299", "secret"), ("r2", "3298", "")]
    for bad in ("", "192.0.2.10:3299", "/H/r1/S/3299/X/y", "/H/r1/S/sapdp99"):
        with pytest.raises(ValueError):
            parse_route(bad)


def test_system_validates_saprouter():
    s = System.from_dict("DEV", {"url": "10.0.0.5", "saprouter": "/H/r1/S/3299"})
    assert s.saprouter == "/H/r1/S/3299"
    assert System.from_dict("DEV", {"url": "10.0.0.5"}).to_dict() == {
        "url": "https://10.0.0.5:44300"}
    with pytest.raises(ValueError):
        System.from_dict("DEV", {"url": "10.0.0.5", "saprouter": "r1:3299"})


def test_route_packet_layout():
    pkt = route_packet([("r1", "3299", ""), ("10.0.0.5", "8000", "")])
    hop1, hop2 = b"r1\x003299\x00\x00", b"10.0.0.5\x008000\x00\x00"
    body = (b"NI_ROUTE\x00\x02\x28\x02\x01\x00\x00\x01"
            + struct.pack(">II", len(hop1 + hop2), len(hop1)) + hop1 + hop2)
    assert pkt == struct.pack(">I", len(body)) + body


def _recv_exact(conn, n):
    buf = b""
    while len(buf) < n:
        buf += conn.recv(n - len(buf))
    return buf


def _fake_router(reply: bytes):
    """Router giả: nhận gói route, trả `reply`, rồi trả lời HTTP thô."""
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    seen = {}

    def serve():
        conn, _ = srv.accept()
        with conn:
            (n,) = struct.unpack(">I", _recv_exact(conn, 4))
            seen["route"] = _recv_exact(conn, n)
            conn.sendall(struct.pack(">I", len(reply)) + reply)
            if reply.startswith(b"NI_PONG"):
                data = b""
                while b"\r\n\r\n" not in data:
                    data += conn.recv(4096)
                seen["http"] = data
                conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n"
                             b"Connection: close\r\n\r\nok")
        srv.close()

    threading.Thread(target=serve, daemon=True).start()
    return srv.getsockname()[1], seen


def test_http_goes_through_router():
    port, seen = _fake_router(b"NI_PONG\x00")
    with httpx.Client(transport=router_transport(f"/H/127.0.0.1/S/{port}", True),
                      timeout=5) as client:
        resp = client.get("http://10.0.0.5:8000/sap/bc/adt/discovery")
    assert resp.text == "ok"
    assert b"10.0.0.5\x008000\x00" in seen["route"]
    assert seen["http"].startswith(b"GET /sap/bc/adt/discovery HTTP/1.1")


def test_router_refusal_is_reported():
    err = (b"NI_RTERR\x00\x02\x00\x00\xff\xff\xff\xa2\x00\x00\x00\x30"
           b"*ERR*\x001\x00route permission denied\x00-94\x00NI\x00"
           b"\x00\x00nirout.cpp\x00\x00from 192.0.2.1 to 10.0.0.5:8000\x00*ERR*\x00")
    port, _ = _fake_router(err)
    with httpx.Client(transport=router_transport(f"/H/127.0.0.1/S/{port}", True),
                      timeout=5) as client:
        with pytest.raises(httpx.ConnectError, match="route permission denied"):
            client.get("http://10.0.0.5:8000/")
