# src/sap_mcp/adt/cts.py
"""Transport request (CTS) — bắt buộc cho mọi package transportable on-prem."""
from xml.sax.saxutils import quoteattr

from ..transport.errors import AdtError
from ..transport.session import AdtSession
from . import uri
from .xmlutil import attrs, iter_named, localname

BASE = f"{uri.ADT}/cts/transportrequests"


def parse_transports(data: bytes) -> list[dict]:
    """Danh sách TR: {number, description, type, status, target, owner}."""
    out = []
    for el in iter_named(data, "request"):
        a = attrs(el)
        if not a.get("number"):
            continue
        owner = a.get("createdBy") or a.get("owner") or ""
        if not owner:
            for child in el:
                if localname(child.tag) == "task":
                    ta = attrs(child)
                    owner = ta.get("owner") or ta.get("createdBy") or ""
                    if owner:
                        break
        out.append({"number": a["number"],
                    "description": a.get("desc", ""),
                    "type": a.get("type", ""),
                    "status": a.get("status", ""),
                    "target": a.get("target", ""),
                    "owner": owner})
    return out


def list_transports(session: AdtSession) -> list[dict]:
    """TR đang mở (modifiable) của user đăng nhập, trong client hiện tại."""
    # requestType/requestStatus, not trfunction/trstatus: on DEV (758) the
    # latter are ignored and SAP answers an empty tree for a user with open TRs.
    resp = session.get(BASE,
                       params={"requestType": "K", "requestStatus": "D",
                               "targets": "true",
                               "user": session.system.username.upper()},
                       action="listing transport requests")
    return parse_transports(resp.content)


def build_transport_body(description: str, req_type: str = "K",
                         owner: str = "", target: str = "") -> str:
    task = f'<tm:task tm:owner={quoteattr(owner)}/>' if owner else ""
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<tm:root xmlns:tm="http://www.sap.com/cts/adt/tm" '
            f'tm:useraction="newrequest">\n'
            f'  <tm:request tm:desc={quoteattr(description)} '
            f'tm:type={quoteattr(req_type)} tm:target={quoteattr(target)} '
            f'tm:cts_project="">\n    {task}\n  </tm:request>\n</tm:root>')


def create_transport(session: AdtSession, description: str,
                     req_type: str = "K") -> str:
    """Tạo TR mới, trả số TR."""
    body = build_transport_body(description, req_type,
                                session.system.username.upper())
    # Without this Accept SAP answers 406 (measured on DEV, 758).
    resp = session.post(BASE, body=body, content_type="text/plain",
                        accept="application/vnd.sap.adt.transportorganizer.v1+xml",
                        action=f"creating transport {description!r}")
    for el in iter_named(resp.content, "request"):
        number = attrs(el).get("number")
        if number:
            return number
    raise AdtError(resp.status_code, "", "SAP returned no transport number",
                   session.system.name, "creating transport")


def release_transport(session: AdtSession, number: str) -> None:
    """Release một TR. Ném AdtError nếu SAP từ chối."""
    tr = number.strip().upper()
    session.post(f"{BASE}/{tr}/newreleasejobs",
                 accept="application/vnd.sap.adt.transportorganizer.v1+xml",
                 action=f"releasing transport {tr}")


def get_transport(session: AdtSession, number: str) -> dict:
    """Chi tiết một TR kèm danh sách object nằm trong đó."""
    tr = number.strip().upper()
    resp = session.get(f"{BASE}/{tr}", action=f"reading transport {tr}")
    rows = parse_transports(resp.content)
    header = rows[0] if rows else {"number": tr, "description": "", "type": "",
                                   "status": "", "target": "", "owner": ""}
    objects = []
    for el in iter_named(resp.content, "abap_object"):
        a = attrs(el)
        if a.get("obj_name"):
            objects.append({"name": a["obj_name"],
                            "type": a.get("obj_type", ""),
                            "description": a.get("obj_desc", "")})
    return {**header, "objects": objects}


def delete_transport(session: AdtSession, number: str) -> None:
    """Xoá một TR còn modifiable."""
    tr = number.strip().upper()
    session.delete(f"{BASE}/{tr}", action=f"deleting transport {tr}")
