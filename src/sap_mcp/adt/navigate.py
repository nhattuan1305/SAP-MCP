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


def find_definition(session: AdtSession, object_type: str, name: str,
                    symbol: str = "", line: int = 0,
                    column: int = 0, occurrence: int = 1) -> dict:
    """Giải một ký hiệu tại một vị trí trong source thành object của nó."""
    base = uri_mod.root_path(object_type, name) + "/source/main"
    text = source_mod.get_source(session, object_type, name)
    if symbol.strip():
        row, col = locate(text, symbol, occurrence)
    else:
        row, col = int(line), int(column)
        if row < 1:
            raise ValueError("cần symbol, hoặc line >= 1")
    resp = session.request(
        "POST", ELEMENT_INFO, params={"uri": f"{base}#start={row},{col}"},
        # Source phải đi kèm: SAP phân tích cú pháp bản đang có trong body,
        # không đọc lại từ hệ. Thiếu nó thì không giải được ký hiệu nào.
        body=text, content_type="text/plain",
        action=f"tìm định nghĩa trong {name.upper()}")
    root = parse(resp.content)
    if root is None:
        return {"found": False, "at": (row, col)}
    head = attrs(root)
    doc, members = "", []
    for el in root:
        tag = localname(el.tag)
        if tag == "documentation" and not doc:
            doc = " ".join((el.text or "").split())
        elif tag == "elementInfo":
            a = attrs(el)
            members.append({"name": a.get("name", ""), "type": a.get("type", "")})
    found = bool(head.get("name"))
    return {"found": found, "name": head.get("name", ""),
            "type": head.get("type", ""), "doc": doc, "members": members,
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
    target = uri_mod.root_path(object_type, name)
    resp = session.request("POST", USAGE, params={"uri": target},
                           body=USAGE_BODY, content_type=USAGE_CT,
                           action=f"tìm nơi dùng {name.upper()}")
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
        info = {}
        for child in el:
            if localname(child.tag) == "adtObject":
                info = attrs(child)
        node = {"name": info.get("name", ""), "type": info.get("type", ""),
                "owner": info.get("responsible", ""), "uri": a.get("uri", ""),
                "parent": a.get("parentUri", ""),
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
