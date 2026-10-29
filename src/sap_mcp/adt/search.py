# src/sap_mcp/adt/search.py
"""Tìm object, duyệt package, và grep regex trên source."""
import re

from ..transport.errors import AdtError
from ..transport.session import AdtSession
from . import query, uri
from .source import get_by_uri
from .xmlutil import attrs, iter_named, localname, parse

# Trần số object cho một lần duyệt package. Mỗi subpackage là một request
# tuần tự, nên đây vừa là trần độ dài kết quả vừa là trần số vòng gọi SAP.
DEFAULT_MAX_OBJECTS = 500


def _has_source(node_type: str, node_uri: str = "") -> bool:
    """Node type từ nodestructure là dạng 'CLAS/OC' — tra bảng uri.KINDS
    thay vì giữ một bản chép tay thứ hai của cùng sự thật."""
    code = (node_type or "").split("/")[0].upper()
    if code == "ENHO":
        # Hook and BAdI implementations share node type ENHO/XH; only hooks
        # (.../enhoxhh/...) have source, BAdIs answer /source/main with 500.
        return "/enhoxhh/" in node_uri.lower()
    kind = uri.KINDS.get(code)
    return bool(kind and kind.source_path)


def search_objects(session: AdtSession, query: str,
                   max_results: int = 20) -> list[dict]:
    """Quick search theo tên/wildcard, ví dụ 'ZCL_ORDER*'."""
    resp = session.get(f"{uri.ADT}/repository/informationsystem/search",
                       params={"operation": "quickSearch", "query": query,
                               "maxResults": max_results},
                       action=f"searching {query!r}")
    out = []
    for el in iter_named(resp.content, "objectReference"):
        a = attrs(el)
        if not a.get("name"):
            continue
        out.append({"name": a["name"], "type": a.get("type", ""),
                    "uri": a.get("uri", ""),
                    "package": a.get("packageName", ""),
                    "description": a.get("description", "")})
    _add_tcode_programs(session, out)
    return out


def _add_tcode_programs(session: AdtSession, rows: list[dict]) -> None:
    """Attach each transaction's program from TSTC. Best effort: search
    still works for users without data-preview authorization."""
    trans = [r for r in rows if r["type"].startswith("TRAN")]
    codes = [r["name"] for r in trans]
    if not codes:
        return
    listed = ", ".join("'" + c.replace("'", "''") + "'" for c in codes)
    try:
        table = query.run_query(
            session, f"SELECT tcode, pgmna FROM tstc WHERE tcode IN ( {listed} )",
            len(codes))
    except AdtError:
        return
    programs = {tcode: program for tcode, program in table["rows"] if program}
    for r in trans:   # a FUGR or MSAG may share the transaction's name
        if r["name"] in programs:
            r["program"] = programs[r["name"]]


def parse_nodestructure(data: bytes) -> list[dict]:
    """Nội dung một package từ repository/nodestructure."""
    root = parse(data)
    if root is None:
        return []
    out = []
    for el in root.iter():
        if localname(el.tag) != "SEU_ADT_REPOSITORY_OBJ_NODE":
            continue
        fields = {localname(c.tag): (c.text or "").strip() for c in el}
        if not fields.get("OBJECT_NAME"):
            continue
        out.append({"type": fields.get("OBJECT_TYPE", ""),
                    "name": fields["OBJECT_NAME"],
                    "uri": fields.get("OBJECT_URI", ""),
                    "description": fields.get("DESCRIPTION", "")})
    return out


def list_package(session: AdtSession, package: str,
                 recursive: bool = False,
                 max_objects: int = DEFAULT_MAX_OBJECTS,
                 keep=None) -> list[dict]:
    """Object và subpackage trong một package.

    Dừng ở max_objects: recursive=True trên một package lớn vừa bắn hàng trăm
    request tuần tự, vừa trả về nhiều hơn bất kỳ agent nào đọc nổi.
    `keep` filters what counts toward that cap; subpackages are still walked.
    """
    limit = max(1, int(max_objects))
    result: list[dict] = []
    visited: set[str] = set()

    def fetch(pkg: str) -> None:
        pkg = pkg.upper()
        if pkg in visited or len(result) >= limit:
            return
        visited.add(pkg)
        resp = session.post(f"{uri.ADT}/repository/nodestructure",
                            accept=uri.AS_XML,
                            params={"parent_type": "DEVC/K",
                                    "parent_name": pkg,
                                    "withShortDescriptions": "true"},
                            action=f"listing package {pkg}")
        nodes = parse_nodestructure(resp.content)
        if not nodes and not visited - {pkg}:
            _require(session, "DEVC", pkg)
        subpackages = []
        for obj in nodes:
            if len(result) >= limit:
                return
            if recursive and obj["type"] == "DEVC/K":
                subpackages.append(obj["name"])
            if keep and not keep(obj):
                continue
            # On NW 758 SAP shifts the descriptions of a mixed-type package by
            # a few rows ($TMP on DEV: ZCL_MCP_RUNNER got a package's text),
            # with or without withShortDescriptions. A wrong label misleads
            # more than none; SearchObject returns correct ones.
            obj["description"] = ""
            obj["package"] = pkg
            result.append(obj)
        # Đi xuống SAU khi liệt kê hết tầng này: đệ quy ngay giữa vòng lặp làm
        # trần cắt mất phần còn lại của chính package đang đọc, và kết quả phụ
        # thuộc vào thứ tự SAP trả về.
        for child in subpackages:
            fetch(child)

    fetch(package)
    return result


def grep_source(name: str, source: str, pattern: str,
                ignore_case: bool = False) -> list[dict]:
    """Khớp regex trên một source, trả {name, line, text}."""
    try:
        rx = re.compile(pattern, re.IGNORECASE if ignore_case else 0)
    except re.error as e:
        raise ValueError(f"invalid regex {pattern!r}: {e}") from e
    out = []
    for idx, line in enumerate(source.splitlines(), start=1):
        if rx.search(line):
            out.append({"name": name, "line": idx, "text": line.strip()})
    return out


def _name_from_uri(object_uri: str) -> str:
    return object_uri.split("?")[0].rstrip("/").split("/source")[0] \
        .rstrip("/").rsplit("/", 1)[-1].upper()


def grep_objects(session: AdtSession, uris: list[str], pattern: str,
                 ignore_case: bool = False) -> dict:
    """Grep nhiều object theo ADT URI.

    Unreadable objects go to `failed` instead of being skipped silently: an
    empty result on a bad URI looks exactly like "the code never uses this".
    """
    grep_source("", "", pattern, ignore_case)   # fail fast on a bad regex
    hits: list[dict] = []
    failed: list[dict] = []
    for object_uri in uris:
        try:
            source = get_by_uri(session, object_uri)
        except AdtError as e:
            failed.append({"uri": object_uri,
                           "error": f"HTTP {e.status} {e.message}".strip()})
            continue
        hits.extend(grep_source(_name_from_uri(object_uri), source, pattern,
                                ignore_case))
    return {"hits": hits, "scanned": len(uris) - len(failed),
            "failed": failed, "capped": []}


def merge_grep(results: list[dict]) -> dict:
    """Gộp kết quả grep của nhiều package thành một."""
    out = {"hits": [], "scanned": 0, "failed": [], "capped": []}
    for r in results:
        for key in out:
            out[key] += r[key]
    return out


def grep_package(session: AdtSession, package: str, pattern: str,
                 recursive: bool = False, ignore_case: bool = False,
                 max_objects: int = 100) -> dict:
    """Grep mọi object có source trong một package.

    Grep tối đa max_objects object CÓ SOURCE. The cap counts source objects
    only: SAP lists nodes grouped by type, so a package with 900 transactions
    used to fill a node cap before reaching a single program. Hitting the cap
    is recorded in `capped` so the caller knows coverage is partial.
    """
    limit = max(1, int(max_objects))
    try:
        objects = list_package(
            session, package, recursive, limit + 1,   # +1 tells "more exist"
            keep=lambda o: bool(o["uri"]) and _has_source(o["type"], o["uri"]))
    except ValueError as e:   # missing package: report it, other packages go on
        return {"hits": [], "scanned": 0, "capped": [],
                "failed": [{"uri": f"package {package.upper()}", "error": str(e)}]}
    result = grep_objects(session, [o["uri"] for o in objects[:limit]],
                          pattern, ignore_case)
    if len(objects) > limit:
        result["capped"] = [package.upper()]
    return result


def function_group(session: AdtSession, group: str) -> list[dict]:
    """Function module trong một function group."""
    resp = session.post(f"{uri.ADT}/repository/nodestructure",
                        accept=uri.AS_XML,
                        params={"parent_type": "FUGR/F",
                                "parent_name": group.upper(),
                                "withShortDescriptions": "true"},
                        action=f"listing function group {group.upper()}")
    rows = parse_nodestructure(resp.content)
    if not rows:
        _require(session, "FUGR", group)
    return rows


def _require(session: AdtSession, object_type: str, name: str) -> None:
    """An empty listing looks the same for an empty and a missing object
    (nodestructure answers 200 with no body); only the object's own URI tells."""
    label = {"DEVC": "package", "FUGR": "function group"}[object_type]
    try:
        session.get(uri.root_path(object_type, name),
                    action=f"checking {label} {name.upper()}")
    except AdtError as e:
        if e.status == 404:
            raise ValueError(f"{label} {name.upper()} not found") from e
        raise
