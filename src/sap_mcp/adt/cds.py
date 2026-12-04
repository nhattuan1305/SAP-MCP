"""CDS: cây phụ thuộc SQL (Dependency Analyzer) và annotation đang có hiệu lực.

Hai thứ Eclipse có mà SAP GUI không có. Endpoint và hình dạng XML lấy từ
ADT-MCP, đã chạy trên hệ thật.
"""
from ..transport.session import AdtSession
from . import crud, uri as uri_mod
from .xmlutil import attrs, localname, parse

DEPENDENCIES = f"{uri_mod.ADT}/ddic/ddl/dependencies/graphdata"
ANNOTATION_CHAIN = f"{uri_mod.ADT}/ddic/ddlx/annotation/chain"


def _properties(el) -> dict:
    out = {}
    for child in el:
        if localname(child.tag) == "properties":
            for entry in child:
                out[attrs(entry).get("key", "")] = (entry.text or "").strip()
    return out


def parse_dependency_graph(data: bytes) -> dict | None:
    """graphdata -> {name, type, relation, dcl, children} lồng nhau."""
    root = parse(data)
    if root is None or localname(root.tag) != "elementInfo":
        return None

    def node(el) -> dict:
        props = _properties(el)
        kids = [node(c) for c in el if localname(c.tag) == "elementInfo"]
        return {"name": props.get("ENTITY_NAME") or attrs(el).get("name", ""),
                "type": props.get("TYPE", ""),
                "relation": props.get("RELATION", ""),
                "dcl": props.get("HAS_DCL") == "X",
                # RELATED_OBJECTS_TREE liệt kê access control..., không phải
                # nguồn SQL; HAS_DCL đã nói phần cần biết.
                "children": [k for k in kids
                             if not k["type"].startswith("RELATED_OBJECTS")]}

    return node(root)


def dependency_tree(session: AdtSession, ddls: str) -> dict:
    name = ddls.strip().upper()
    # SAP answers a missing view with "Dependencies can only be calculated
    # for CDS views", which reads like a wrong object type.
    if not crud.exists(session, "DDLS", name):
        raise ValueError(f"CDS view (DDLS) {name} not found")
    resp = session.get(DEPENDENCIES, params={"ddlsourceName": name},
                       action=f"reading the dependency tree of {name}")
    tree = parse_dependency_graph(resp.content)
    if tree is None:
        raise ValueError(f"SAP returned no dependency graph for {name}")
    return tree


def parse_annotation_chain(data: bytes) -> list[dict]:
    """[{name, value, source, element, active}] theo thứ tự SAP trả.
    active=False: giá trị bị đè (vd. nhãn data element bị CDS hay metadata
    extension thay)."""
    root = parse(data)
    out = []
    if root is None:
        return out
    for el in root.iter():
        if localname(el.tag) != "elementInfo" or not attrs(el).get("name"):
            continue  # the outer wrapper has no name
        p = {}
        for e in el.iter():
            if localname(e.tag) == "entry":
                p[attrs(e).get("key")] = (e.text or "").strip()
        out.append({
            "name": attrs(el)["name"],
            "value": p.get("ANNOTATION_VALUE", ""),
            "source": " ".join(x for x in (p.get("SOURCE_TYPE", "").split("/")[0],
                                           p.get("SOURCE_NAME", "")) if x),
            "element": p.get("ELEMENT", ""),
            "active": p.get("IS_ACTIVE") == "X",
        })
    return out


def annotation_chain(session: AdtSession, entity: str, element: str = "",
                     variant: str = "") -> list[dict]:
    name = entity.strip().upper()
    uri_mod.root_path("DDLS", name)
    params = {"entity": name}
    if element.strip():
        params["element"] = element.strip()
    if variant.strip():
        params["variant"] = variant.strip()
    resp = session.get(ANNOTATION_CHAIN, params=params,
                       action=f"reading the annotations of {name}")
    return parse_annotation_chain(resp.content)

