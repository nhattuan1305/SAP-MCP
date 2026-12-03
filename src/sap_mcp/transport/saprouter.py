"""Đi tới hệ SAP qua SAProuter.

SAProuter không hiểu HTTP: client phải gửi một gói NI route trước, router trả
NI_PONG thì từ đó socket chuyển thẳng byte (talk mode NI_RAW_IO) tới
host:port đích, và TLS + HTTP chạy trên đó như kết nối thường. Định dạng gói
lấy theo pysap (SAPRouter.py). saprouttab phải cho phép route native ('P',
không phải 'S') tới port HTTP(S) của ICM.
"""
import re
import struct

import httpcore
import httpx

_HOP = re.compile(r"/[hH]/([\w.\-]+)(?:/[sS]/(\w+))?(?:/[wWpP]/([^/]+))?")
_NI_VERSION = 40
_RAW_IO = 1


def parse_route(route: str) -> list[tuple[str, str, str]]:
    """'/H/host/S/3299[/W/pass]...' -> [(host, port, password), ...]."""
    route = route.strip()
    matches = list(_HOP.finditer(route))
    if not matches or "".join(m.group(0) for m in matches) != route:
        raise ValueError(f"invalid SAProuter string {route!r}: "
                         "use /H/<host>/S/<port>, e.g. /H/192.0.2.10/S/3299")
    hops = [(m[1], m[2] or "3299", m[3] or "") for m in matches]
    if not hops[0][1].isdigit():
        raise ValueError(f"SAProuter port {hops[0][1]!r} must be a number")
    return hops


def route_packet(hops: list[tuple[str, str, str]]) -> bytes:
    """Gói NI route (kèm 4 byte độ dài NI) cho các hop, hop cuối là đích."""
    entries = [f"{h}\0{p}\0{w}\0".encode() for h, p, w in hops]
    body = (b"NI_ROUTE\0" + bytes([2, _NI_VERSION, len(hops), _RAW_IO])
            + b"\0\0" + bytes([len(hops) - 1])
            + struct.pack(">II", sum(map(len, entries)), len(entries[0]))
            + b"".join(entries))
    return struct.pack(">I", len(body)) + body


def _error_text(reply: bytes) -> str:
    """Lấy 'error' và 'detail' từ khối *ERR* của NI_RTERR."""
    if b"*ERR*" not in reply:
        return repr(reply[:60])
    f = reply[reply.index(b"*ERR*"):].split(b"\0")
    text = " - ".join(x.decode("latin-1") for x in f[2:3] + f[9:10] if x)
    return text or "unknown router error"


def _read_exact(stream, n: int, timeout) -> bytes:
    buf = b""
    while len(buf) < n:
        chunk = stream.read(n - len(buf), timeout)
        if not chunk:
            raise httpcore.ConnectError(
                "SAProuter closed the connection during the route request")
        buf += chunk
    return buf


class RouterBackend(httpcore.SyncBackend):
    """Mở TCP tới SAProuter đầu tiên rồi xin route tới host:port httpx muốn."""

    def __init__(self, hops: list[tuple[str, str, str]]):
        self._hops = hops

    def connect_tcp(self, host, port, timeout=None, local_address=None,
                    socket_options=None):
        router_host, router_port, _ = self._hops[0]
        stream = super().connect_tcp(router_host, int(router_port), timeout,
                                     local_address, socket_options)
        try:
            stream.write(route_packet(self._hops + [(host, str(port), "")]),
                         timeout)
            (length,) = struct.unpack(">I", _read_exact(stream, 4, timeout))
            reply = _read_exact(stream, length, timeout)
        except BaseException:
            stream.close()
            raise
        if reply.startswith(b"NI_PONG"):
            return stream
        stream.close()
        raise httpcore.ConnectError(
            f"SAProuter refused the route to {host}:{port}: {_error_text(reply)}")


def router_transport(route: str, verify) -> httpx.HTTPTransport:
    transport = httpx.HTTPTransport(verify=verify)
    # httpx không có chỗ public để đổi network backend: thay pool nó vừa dựng.
    transport._pool = httpcore.ConnectionPool(
        ssl_context=httpx.create_ssl_context(verify=verify),
        network_backend=RouterBackend(parse_route(route)))
    return transport
