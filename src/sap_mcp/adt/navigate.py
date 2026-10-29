# src/sap_mcp/adt/navigate.py
"""Điều hướng mã nguồn: nhảy tới định nghĩa, và danh sách nơi sử dụng.

Hai endpoint, mỗi cái một cái bẫy riêng, cả hai đều đã đo trên NW 758:

* `navigation/target` — đường hiển nhiên để "go to definition", nhưng nó trả
  lại CHÍNH uri đầu vào khi không giải được, tức thành công giả. Thứ thật sự
  giải được ký hiệu là `abapsource/codecompletion/elementinfo`, và nó đòi
  TOÀN BỘ source trong body (nó phân tích cú pháp tại chỗ con trỏ đứng).
* `usageReferences` — chỉ nhận đúng một content type riêng; gửi
  `application/xml` bị 415.
"""
import re
from xml.sax.saxutils import escape

from ..transport.session import AdtSession
from . import source as source_mod
from . import uri as uri_mod
from .source import locate  # noqa: F401  — dùng chung với GetSource/SetBreakpoint
from .xmlutil import attrs, localname, parse

ELEMENT_INFO = f"{uri_mod.ADT}/abapsource/codecompletion/elementinfo"
USAGE = f"{uri_mod.ADT}/repository/informationsystem/usageReferences"

# Đã đo: application/xml -> 415, kèm đúng dòng này trong thông điệp lỗi.
USAGE_CT = "application/vnd.sap.adt.repository.usagereferences.request.v1+xml"

USAGE_BODY = ('<?xml version="1.0" encoding="UTF-8"?>'
              '<usagereferences:usageReferenceRequest '
              'xmlns:usagereferences="http://www.sap.com/adt/ris/usageReferences"/>')


def _group(session: AdtSession, object_type: str, name: str) -> str | None:
    """Function group of a FUNC (its URI needs it); None for other types."""
    if uri_mod.kind(object_type).code != "FUNC":
        return None
    return source_mod.function_group_of(session, name)


def find_definition(session: AdtSession, object_type: str, name: str,
                    symbol: str = "", line: int = 0,
                    column: int = 0, occurrence: int = 1) -> dict:
    """Giải một ký hiệu tại một vị trí trong source thành object của nó."""
    group = _group(session, object_type, name)
    base = uri_mod.root_path(object_type, name, group) + "/source/main"
    text = source_mod.get_source(session, object_type, name, group)
    if symbol.strip():
        row, col = locate(text, symbol, occurrence)
    else:
        row, col = int(line), int(column)
        if row < 1:
            raise ValueError("symbol, or line >= 1, is required")
    resp = session.request(
        "POST", ELEMENT_INFO, params={"uri": f"{base}#start={row},{col}"},
        # Source phải đi kèm: SAP phân tích cú pháp bản đang có trong body,
        # không đọc lại từ hệ. Thiếu nó thì không giải được ký hiệu nào.
        body=text, content_type="text/plain",
        action=f"finding definition in {name.upper()}")
    root = parse(resp.content)
    if root is None:
        return {"found": False, "at": (row, col)}
    head = attrs(root)
    doc, members, props = "", [], {}
    for el in root:
        tag = localname(el.tag)
        if tag == "documentation" and not doc:
            doc = " ".join((el.text or "").split())
        elif tag == "properties":
            # Variables carry their declared type here, e.g. abapType =
            # "TYPE STANDARD TABLE OF SCARR".
            for entry in el:
                props[attrs(entry).get("key", "")] = (entry.text or "").strip()
        elif tag == "elementInfo":
            a = attrs(el)
            # Internal tables list their keys (PRIMARY_KEY) here, without a type.
            is_key = any(attrs(e).get("key") == "keyKind" for e in el.iter())
            members.append({"name": a.get("name", ""),
                            "type": a.get("type") or ("table key" if is_key else "")})
    found = bool(head.get("name"))
    return {"found": found, "name": head.get("name", ""),
            "type": head.get("type", ""), "doc": doc, "members": members,
            "abap_type": props.get("abapType", ""),
            "at": (row, col), "symbol": symbol.strip()}


def find_references(session: AdtSession, object_type: str,
                    name: str) -> dict:
    """Danh sách nơi sử dụng (where-used) của một object.

    Payload là một CÂY HAI TẦNG, và phân loại sai ở đây thì con số vô nghĩa:

    * nút cha — không có usageInformation, `adtObject` có cả type và
      responsible: object chứa chỗ dùng (function group, class, package).
    * nút con — có usageInformation, `adtObject` chỉ có name: đúng thành phần
      dùng tới. `gradeDirect` là dùng THẬT; `gradeComponent` là thành phần của
      CHÍNH object đang tra (public section, từng method của nó) — SAP trả kèm
      để dựng cây, tính vào là một class không ai gọi bỗng có 7 chỗ dùng.
    """
    target = uri_mod.root_path(object_type, name,
                               _group(session, object_type, name))
    resp = session.request("POST", USAGE, params={"uri": target},
                           body=USAGE_BODY, content_type=USAGE_CT,
                           action=f"finding usages of {name.upper()}")
    root = parse(resp.content)
    if root is None:
        return {"total": 0, "title": "", "usages": [], "own_components": 0,
                "nodes": 0}
    head = attrs(root)
    nodes, by_uri = [], {}
    for el in root.iter():
        if localname(el.tag) != "referencedObject":
            continue
        a = attrs(el)
        info, ident = {}, ""
        for child in el:
            if localname(child.tag) == "adtObject":
                info = attrs(child)
            elif localname(child.tag) == "objectIdentifier":
                ident = (child.text or "").strip()
        node = {"name": info.get("name", ""), "type": info.get("type", ""),
                "owner": info.get("responsible", ""), "uri": a.get("uri", ""),
                "parent": a.get("parentUri", ""), "ident": ident,
                "grade": a.get("usageInformation", "")}
        if node["uri"] and not node["grade"]:
            by_uri[node["uri"]] = node
        nodes.append(node)

    usages, components, container = [], 0, {}
    for node in nodes:
        if not node["grade"]:
            container = node          # nút cha gần nhất, cho ca thiếu parentUri
            continue
        if "gradeComponent" in node["grade"]:
            components += 1
            continue
        owner = by_uri.get(node["parent"]) or container
        usages.append({**node, "container": owner.get("name", ""),
                       "container_type": owner.get("type", ""),
                       "container_owner": owner.get("responsible", "")
                       or owner.get("owner", "")})
    try:
        total = int(head.get("numberOfResults") or 0)
    except ValueError:
        total = 0
    return {"total": total, "title": head.get("resultDescription", ""),
            "usages": usages, "own_components": components,
            "nodes": len(nodes)}


SNIPPETS = f"{uri_mod.ADT}/repository/informationsystem/usageSnippets"


def usage_snippets(session: AdtSession, idents: list[str]) -> dict[str, list]:
    """Dòng code tại mỗi chỗ dùng: {objectIdentifier: [(dòng, code)]}.

    Một lời gọi cho cả lô, identifier lấy từ find_references (đo trên 758:
    30 chỗ dùng của RFC_READ_TABLE về đủ, kèm số dòng trong #start=).
    """
    wanted = [i for i in idents if i]
    if not wanted:
        return {}
    ids = "".join(f'<usagereferences:objectIdentifier optional="false">'
                  f"{escape(i)}</usagereferences:objectIdentifier>"
                  for i in wanted)
    body = ('<?xml version="1.0" encoding="ASCII"?>'
            '<usagereferences:usageSnippetRequest xmlns:usagereferences='
            '"http://www.sap.com/adt/ris/usageReferences">'
            f"<usagereferences:objectIdentifiers>{ids}"
            "</usagereferences:objectIdentifiers>"
            "<usagereferences:affectedObjects/>"
            "</usagereferences:usageSnippetRequest>")
    resp = session.post(SNIPPETS, body=body.encode("ascii", "xmlcharrefreplace"),
                        content_type="application/*", accept="application/*",
                        action="reading code lines of usages")
    root = parse(resp.content)
    out: dict[str, list] = {}
    for obj in (root.iter() if root is not None else []):
        if localname(obj.tag) != "codeSnippetObject":
            continue
        ident, lines = "", []
        for el in obj.iter():
            tag = localname(el.tag)
            if tag == "objectIdentifier":
                ident = (el.text or "").strip()
            elif tag == "codeSnippet":
                m = re.search(r"start=(\d+)", attrs(el).get("uri", ""))
                code = next((c.text or "" for c in el
                             if localname(c.tag) == "content"), "")
                lines.append((int(m.group(1)) if m else 0, code.strip()))
        if ident:
            out[ident] = lines
    return out
