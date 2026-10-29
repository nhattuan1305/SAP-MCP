# src/sap_mcp/config/capabilities.py
"""Dò xem một hệ SAP cung cấp những ADT collection nào.

Một server phục vụ nhiều hệ khác release nên không thể ẩn tool theo hệ; thay vào
đó tool gọi require() và trả lỗi rõ ràng khi hệ thiếu collection cần thiết.
"""
import xml.etree.ElementTree as ET

from ..transport.errors import AdtError
from ..transport.session import AdtSession, DISCOVERY

# Tên feature (dùng trong code) → collection href phải có trong discovery.
# P2–P5 thêm dòng vào chính bảng này.
FEATURES = {
    "core": "/sap/bc/adt/programs/programs",
    "oo": "/sap/bc/adt/oo/classes",
    "ddic": "/sap/bc/adt/ddic/tables",
    "cds": "/sap/bc/adt/ddic/ddl/sources",
    "rap": "/sap/bc/adt/businessservices/bindings",
    "cts": "/sap/bc/adt/cts/transportrequests",
    "abapunit": "/sap/bc/adt/abapunit/testruns",
    "atc": "/sap/bc/adt/atc/runs",
    "datapreview": "/sap/bc/adt/datapreview/freestyle",
}

HINTS = {
    "cds": "CDS cần NW 7.40 SP08 trở lên",
    "rap": "RAP cần S/4HANA 1909 trở lên",
    "atc": "ATC cần NW 7.51 trở lên và phải được kích hoạt",
    "datapreview": "Data preview cần NW 7.51 trở lên",
}


def _localname(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def parse_discovery(data: bytes) -> set[str]:
    """Trả tập href của mọi <app:collection> trong service document."""
    if not data:
        return set()
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        return set()
    out = set()
    for el in root.iter():
        if _localname(el.tag) == "collection":
            href = (el.attrib.get("href") or "").strip()
            if href:
                out.add(href.rstrip("/"))
    return out


class Capabilities:
    def __init__(self):
        self._cache: dict[str, set[str]] = {}

    def collections(self, session: AdtSession) -> set[str]:
        name = session.system.name
        if name in self._cache:
            return self._cache[name]
        try:
            resp = session.get(DISCOVERY, accept="application/atomsvc+xml",
                               action="đọc ADT discovery")
        except AdtError:
            # Chỉ cache khi hỏi được thật. Một lần lỗi mạng/hệ đang khởi động
            # không được phép đóng băng "hệ này thiếu mọi feature" cho tới khi
            # admin sửa cấu hình — lần gọi sau phải thử lại.
            return set()
        found = parse_discovery(resp.content)
        self._cache[name] = found
        return found

    def has(self, session: AdtSession, feature: str) -> bool:
        href = FEATURES.get(feature)
        if href is None:
            return False
        return href.rstrip("/") in self.collections(session)

    def require(self, session: AdtSession, feature: str) -> str | None:
        """None nếu hệ có feature, ngược lại một câu lỗi giải thích được."""
        if feature not in FEATURES:
            return f"Error: không rõ feature {feature!r} (lỗi lập trình)"
        if self.has(session, feature):
            return None
        hint = HINTS.get(feature)
        tail = f" — {hint}" if hint else ""
        return (f"Error: hệ {session.system.name!r} không có ADT collection "
                f"{feature!r} ({FEATURES[feature]}){tail}")

    def missing(self, session: AdtSession) -> list[str]:
        """Danh sách feature hệ này không có — dùng cho GetConnectionInfo."""
        return sorted(f for f in FEATURES if not self.has(session, f))

    def invalidate(self, name: str) -> None:
        self._cache.pop(name, None)
