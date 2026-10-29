# src/sap_mcp/adt/devtools.py
"""Kiểm tra cú pháp, kích hoạt object, liệt kê object chưa activate."""
import base64
import re
from xml.sax.saxutils import quoteattr

from ..transport.errors import AdtError
from ..transport.session import AdtSession
from . import uri
from .source import get_source
from .xmlutil import attrs, iter_named, localname

ERROR_SEVERITIES = ("E", "A", "X")


def parse_check_messages(data: bytes) -> list[dict]:
    """Thông điệp của một check-run: {type, line, text}."""
    out = []
    for el in iter_named(data, "checkMessage"):
        a = attrs(el)
        m = re.search(r"start=(\d+)", a.get("uri", ""))
        out.append({
            "type": (a.get("type") or "").upper()[:1],
            "line": m.group(1) if m else "",
            "text": a.get("shortText") or (el.text or "").strip(),
        })
    return out


def errors(messages: list[dict]) -> list[dict]:
    return [m for m in messages if m["type"] in ERROR_SEVERITIES]


def warnings(messages: list[dict]) -> list[dict]:
    return [m for m in messages if m["type"] == "W"]


def syntax_check(session: AdtSession, object_type: str, name: str,
                 source: str | None = None, parent: str | None = None,
                 version: str = "active",
                 include: str | None = None) -> list[dict]:
    """Check cú pháp. source=None thì đọc bản hiện tại trên hệ.

    Source LUÔN được gửi kèm dưới dạng artifact base64: check-run kiểm tra nội
    dung được cung cấp, không phải bản đã lưu. Thiếu artifact thì SAP trả rỗng —
    một 'OK' giả.
    """
    root = uri.root_path(object_type, name, parent)
    if source is None:
        source = get_source(session, object_type, name, parent)
    # A class include checked under source/main is parsed as the global class
    # itself: "You may not define the global class LTC_X" (measured on 758).
    target = (uri.class_include_path(name, include)
              if include and uri.kind(object_type).code == "CLAS"
              else root + "/source/main")
    encoded = base64.b64encode(source.encode("utf-8")).decode("ascii")
    body = (
        f'<?xml version="1.0" encoding="UTF-8"?>'
        f'<chkrun:checkObjectList '
        f'xmlns:chkrun="http://www.sap.com/adt/checkrun" '
        f'xmlns:adtcore="http://www.sap.com/adt/core">'
        f'<chkrun:checkObject adtcore:uri={quoteattr(root)} '
        f'chkrun:version={quoteattr(version)}>'
        f'<chkrun:artifacts>'
        f'<chkrun:artifact chkrun:contentType="text/plain; charset=utf-8" '
        f'chkrun:uri={quoteattr(target)}>'
        f'<chkrun:content>{encoded}</chkrun:content>'
        f'</chkrun:artifact></chkrun:artifacts>'
        f'</chkrun:checkObject></chkrun:checkObjectList>')
    resp = session.post(f"{uri.ADT}/checkruns", accept="application/*",
                        body=body, content_type="application/*",
                        params={"reporters": "abapCheckRun"},
                        action=f"checking syntax of {name.upper()}")
    return parse_check_messages(resp.content)


def parse_activation(data: bytes) -> list[dict]:
    """Thông điệp lỗi của activation: {text, line, object}. Rỗng = thành công."""
    out = []
    for el in iter_named(data, "msg"):
        a = attrs(el)
        severity = (a.get("type") or a.get("severity") or "").upper()[:1]
        if severity not in ERROR_SEVERITIES:
            continue
        # DDIC activation puts the text in <shortText><txt>…</txt></shortText>.
        txt = " ".join((t.text or "").strip() for t in el.iter()
                       if localname(t.tag) == "txt" and t.text)
        out.append({"text": a.get("shortText") or (el.text or "").strip() or txt,
                    "line": a.get("line", ""),
                    "object": a.get("objDescr", "")})
    return out


def activate_refs(session: AdtSession,
                  refs: list[tuple[str, str]]) -> list[dict]:
    """Activate theo (uri, name) — dùng khi đã có sẵn URI từ ADT."""
    if not refs:
        return []
    parts = [f'<adtcore:objectReference adtcore:uri={quoteattr(path)} '
             f'adtcore:name={quoteattr(name.upper())}/>' for path, name in refs]
    body = (f'<?xml version="1.0" encoding="UTF-8"?>'
            f'<adtcore:objectReferences '
            f'xmlns:adtcore="http://www.sap.com/adt/core">'
            f'{"".join(parts)}</adtcore:objectReferences>')
    names = ", ".join(name.upper() for _uri, name in refs)
    resp = session.post(f"{uri.ADT}/activation", body=body,
                        content_type="application/xml",
                        params={"method": "activate",
                                "preauditRequested": "true"},
                        action=f"activating {names}")
    return parse_activation(resp.content)


def activate(session: AdtSession,
             refs: list[tuple[str, str, str | None]]) -> list[dict]:
    """Activate nhiều object trong MỘT lời gọi để SAP tự giải phụ thuộc.

    refs: danh sách (object_type, name, parent). Trả danh sách lỗi (rỗng = OK).
    """
    return activate_refs(
        session,
        [(uri.root_path(object_type, name, parent), name)
         for object_type, name, parent in refs])


def inactive_objects(session: AdtSession) -> list[dict]:
    """Object đang inactive của user hiện tại."""
    resp = session.get(f"{uri.ADT}/activation/inactiveobjects",
                       action="listing inactive objects")
    out = []
    for el in iter_named(resp.content, "ref"):
        a = attrs(el)
        if a.get("name"):
            out.append({"name": a["name"], "type": a.get("type", ""),
                        "uri": a.get("uri", "")})
    return out


def pretty_print(session: AdtSession, source: str) -> str:
    """Format source theo thiết lập pretty printer của hệ."""
    resp = session.post(f"{uri.ADT}/abapsource/prettyprinter",
                        accept="text/plain", body=source,
                        content_type="text/plain; charset=utf-8",
                        action="formatting source")
    return resp.text


PRETTY_CHECK_PROGRAM = "ZMCP_PRETTY_PRINT_CHECK"


def standalone_errors(session: AdtSession, source: str) -> list[dict]:
    """Syntax errors of source that belongs to no object (PrettyPrint input).

    A global class or interface is checked under its own name (no messages if
    it does not exist yet). Anything else is checked as a program that does
    not exist; a fragment gets a REPORT line in front, so names it uses from
    elsewhere are reported too. A check that cannot run returns no errors.
    """
    code = [line for line in source.splitlines()
            if line.strip() and not line.lstrip().startswith(("*", '"'))]
    head = " ".join(code).split(".")[0].upper().split()
    kind, name, text = "PROG", PRETTY_CHECK_PROGRAM, source
    if head[:1] == ["CLASS"] and "DEFINITION" in head and "PUBLIC" in head:
        kind, name = "CLAS", head[1]
    elif head[:1] == ["INTERFACE"] and "PUBLIC" in head:
        kind, name = "INTF", head[1]
    elif head[:1] not in (["REPORT"], ["PROGRAM"]):
        text = f"REPORT {PRETTY_CHECK_PROGRAM}.\n{source}"
    try:
        found = errors(syntax_check(session, kind, name, source=text))
    except (AdtError, ValueError):
        return []
    if text is source:
        return found
    for m in found:
        if m["line"].isdigit() and int(m["line"]) > 1:
            m["line"] = str(int(m["line"]) - 1)
    return found


def package_pending(session: AdtSession, package: str) -> list[tuple]:
    """(uri, tên) của object inactive thuộc package, chưa activate gì."""
    from .search import list_package

    in_package = {o["name"].upper() for o in list_package(session, package)}
    return [(o["uri"], o["name"]) for o in inactive_objects(session)
            if o["name"].upper() in in_package and o["uri"]]


def activate_package(session: AdtSession, package: str) -> dict:
    """Activate mọi object inactive thuộc một package.

    Trả {"activated": [tên…], "errors": [thông điệp…]}.
    """
    pending = package_pending(session, package)
    if not pending:
        return {"activated": [], "errors": []}
    errors = activate_refs(session, pending)
    return {"activated": [name for _uri, name in pending], "errors": errors}
