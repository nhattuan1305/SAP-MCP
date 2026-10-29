# src/sap_mcp/adt/objectinfo.py
"""Một object từ bên ngoài: nằm trong transport nào, có những version nào, và
đứng ở đâu trong cây kế thừa. Ba endpoint, đều đã đo trên NW 758.
"""
from ..transport.errors import AdtError
from ..transport.session import AdtSession
from . import query
from . import source as source_mod
from . import uri as uri_mod
from .xmlutil import attrs, iter_named, localname, parse

TRANSPORTS = f"{uri_mod.ADT}/repository/informationsystem/objectproperties/transports"
HIERARCHY = f"{uri_mod.ADT}/abapsource/typehierarchy"


def transports(session: AdtSession, object_type: str, name: str,
               parent: str | None = None) -> list[dict]:
    """Transport request đang/đã chứa object: {number, description, owner,
    status, changed}. Status D = còn mở, R = đã release."""
    resp = session.get(TRANSPORTS, accept="*/*",
                       params={"uri": uri_mod.root_path(object_type, name, parent)},
                       action=f"reading transports of {name.upper()}")
    out = [{"number": a["number"], "description": a.get("description", ""),
            "owner": a.get("owner", ""), "status": a.get("status", ""),
            "changed": a.get("changedAt", "")}
           for a in (attrs(el) for el in iter_named(resp.content, "transport"))
           if a.get("number")]
    seen = {t["number"] for t in out}
    return out + [t for t in _released(session, object_type, name)
                  if t["number"] not in seen]


# E071 key of each kind; anything not listed is R3TR <code>.
_E071 = {"FUNC": ("LIMU", "FUNC"), "STRU": ("R3TR", "TABL"),
         "INCL": ("R3TR", "PROG")}


def _released(session: AdtSession, object_type: str, name: str) -> list[dict]:
    """Requests from E071/E070. The ADT endpoint only lists open requests
    (measured on 758: ZADDEDON in released S4HK901148 -> empty), so this adds
    the history. Best effort: no data preview authority -> []."""
    code = uri_mod.kind(object_type).code
    pgmid, obj = _E071.get(code, ("R3TR", code))
    lit = name.strip().upper().replace("'", "''")
    sql = ("SELECT e071~trkorr, e070~trstatus, e070~as4user, e070~as4date, "
           "e07t~as4text FROM e071 INNER JOIN e070 ON e070~trkorr = e071~trkorr "
           "LEFT OUTER JOIN e07t ON e07t~trkorr = e071~trkorr AND e07t~langu = 'E' "
           f"WHERE e071~pgmid = '{pgmid}' AND e071~object = '{obj}' "
           f"AND e071~obj_name = '{lit}' AND e070~strkorr = ' ' "
           "ORDER BY e070~as4date DESCENDING")
    try:
        rows = query.run_query(session, sql, query.MAX_ROWS)["rows"]
    except AdtError:
        return []
    out, seen = [], set()
    for number, status, owner, day, text in rows:
        if number in seen:
            continue
        seen.add(number)
        out.append({"number": number, "description": text, "owner": owner,
                    "status": status,
                    "changed": f"{day[:4]}-{day[4:6]}-{day[6:8]}" if day else ""})
    return out


def versions_path(object_type: str, name: str, parent: str | None = None,
                  include: str | None = None) -> str:
    code = uri_mod.kind(object_type).code
    root = uri_mod.root_path(object_type, name, parent)
    if code in ("CLAS", "INTF"):
        return f"{root}/includes/{(include or 'main').lower()}/versions"
    if code == "DDLS" or not uri_mod.kind(code).source_path:
        return f"{root}/versions"          # DDLS: 404 under source/main; DTEL/DOMA have no source
    return uri_mod.source_path(object_type, name, parent) + "/versions"


def versions(session: AdtSession, object_type: str, name: str,
             parent: str | None = None,
             include: str | None = None) -> list[dict] | None:
    """Version đã lưu, mới nhất trước: {id, author, date, content}. content là
    uri đọc được bằng GetSource(uri=...). None: the type has no version
    history in ADT (VIEW answers 404, measured on 758)."""
    try:
        resp = session.get(versions_path(object_type, name, parent, include),
                           accept="application/atom+xml;type=feed",
                           action=f"reading versions of {name.upper()}")
    except AdtError as e:
        if e.status == 404 and not uri_mod.kind(object_type).source_path:
            return None
        raise
    out = []
    for entry in iter_named(resp.content, "entry"):
        row = {"id": "", "author": "", "date": "", "content": "", "title": ""}
        for child in entry:
            tag = localname(child.tag)
            if tag == "id":
                row["id"] = (child.text or "").strip()
            elif tag == "updated":
                row["date"] = (child.text or "").strip()
            elif tag == "title":
                row["title"] = (child.text or "").strip()
            elif tag == "content":
                row["content"] = attrs(child).get("src", "")
            elif tag == "author":
                row["author"] = "".join((c.text or "").strip() for c in child)
        out.append(row)
    return out


def type_hierarchy(session: AdtSession, name: str, object_type: str = "CLAS",
                   direction: str = "sub") -> dict:
    """Cây kế thừa của một class/interface.

    direction='sub': class con / class implement interface; 'super': class cha
    và interface. SAP cần source trong body và vị trí con trỏ đặt TRÊN tên
    type ở dòng định nghĩa — đặt ở chữ cái đầu thì nó giải token trước đó.
    """
    kind = {"sub": "subTypes", "super": "superTypes"}.get(
        (direction or "sub").strip().lower())
    if not kind:
        raise ValueError("direction must be 'sub' or 'super'")
    code = uri_mod.kind(object_type).code
    if code not in ("CLAS", "INTF"):
        raise ValueError("type hierarchy is only available for CLAS or INTF")
    text = source_mod.get_source(session, object_type, name)
    row, col = source_mod.locate(text, name.strip())
    target = (f"{uri_mod.root_path(object_type, name)}/source/main"
              f"#start={row},{col + 1}")
    resp = session.post(HIERARCHY, params={"uri": target, "type": kind},
                        body=text, content_type="text/plain", accept="*/*",
                        action=f"reading type hierarchy of {name.upper()}")
    root = parse(resp.content)
    entries = []
    for el in (root.iter() if root is not None else []):
        if localname(el.tag) != "entry":
            continue
        a = attrs(el)
        entries.append({"name": a.get("name", ""), "type": a.get("type", ""),
                        "uri": a.get("uri", ""), "parent": a.get("parentUri", ""),
                        "description": a.get("description", ""),
                        "abstract": a.get("isAbstract") == "true",
                        "final": a.get("isFinal") == "true"})
    return {"name": name.upper(), "direction": direction, "entries": entries}


def interface_structure(session: AdtSession, name: str) -> list[dict]:
    """Outline of an interface (methods, attributes, events). Same payload as
    a class outline; the root element is the interface itself."""
    resp = session.get(uri_mod.root_path("INTF", name) + "/objectstructure",
                       params={"version": "active",
                               "withShortDescriptions": "true"},
                       action=f"reading structure of {name.upper()}")
    root = parse(resp.content)
    return [{"name": a["name"], "type": a.get("type", ""),
             "visibility": a.get("visibility", "")}
            for a in (attrs(el) for el in (root.iter() if root is not None else [])
                      if el is not root
                      and localname(el.tag) == "objectStructureElement")
            if a.get("name")]


def interface_info(session: AdtSession, name: str) -> dict:
    """Interface metadata in the shape of source.class_info."""
    resp = session.get(uri_mod.root_path("INTF", name),
                       action=f"reading metadata of {name.upper()}")
    head = next((attrs(el) for el in iter_named(resp.content, "abapInterface")), {})
    package = next((attrs(el).get("name", "")
                    for el in iter_named(resp.content, "packageRef")), "")
    return {"name": f"{head.get('name', name.upper())} (interface)",
            "description": head.get("description", ""),
            "visibility": "public", "package": package, "superclass": "",
            "interfaces": [], "includes": [],
            "members": interface_structure(session, name)}
