# src/sap_mcp/adt/source.py
"""Đọc source ABAP và ghi source thô (PUT). Composite nằm ở adt/edit.py."""
import re
from urllib.parse import urlsplit

from ..transport.errors import AdtError
from ..transport.session import AdtSession
from . import query, uri
from .xmlutil import attrs, iter_named, localname, parse

# Số dòng lấy mỗi bên khi cắt cửa sổ quanh một ký hiệu.
DEFAULT_CONTEXT = 40


def locate(text: str, symbol: str, occurrence: int = 1) -> tuple[int, int]:
    """(dòng, cột) của lần xuất hiện thứ N của `symbol`. Cả hai đếm từ 1/0.

    Bỏ qua dòng chú thích: một ký hiệu nhắc trong comment không phải chỗ để
    hỏi định nghĩa hay đặt breakpoint, mà nó lại hay đứng ngay trước chỗ
    dùng thật.
    """
    wanted = (symbol or "").strip()
    if not wanted:
        raise ValueError("symbol is missing")
    pattern = re.compile(re.escape(wanted), re.IGNORECASE)
    seen = 0
    for row, line in enumerate(text.split("\n"), 1):
        if line.lstrip().startswith("*"):
            continue
        for m in pattern.finditer(line):
            if line[:m.start()].count('"') % 2:      # trong comment cuối dòng
                continue
            seen += 1
            if seen >= max(1, int(occurrence)):
                return row, m.start()
    raise ValueError(
        f"{wanted!r} not found in source"
        + (f" (only {seen} occurrence(s))" if seen else ""))


def window(text: str, from_line: int = 0, to_line: int = 0, around: str = "",
           occurrence: int = 1, context: int = DEFAULT_CONTEXT) -> str:
    """Cắt một cửa sổ dòng khỏi source.

    Trả về nguyên văn khi cửa sổ phủ hết source — người gọi không cần biết
    mình có bị cắt hay không, chỉ cần chuỗi trả về luôn đúng với những gì nó
    tuyên bố.
    """
    lines = text.split("\n")
    total = len(lines)
    if around.strip():
        row, _ = locate(text, around, occurrence)
        span = max(0, int(context))
        start, end = max(1, row - span), min(total, row + span)
    else:
        start = max(1, int(from_line) or 1)
        end = min(total, int(to_line) or total)
    if start > total:
        raise ValueError(f"source has only {total} lines, there is no line {start}")
    if end < start:
        raise ValueError(f"empty line range: from {start} to {end}")
    if start == 1 and end == total:
        return text
    # Nói rõ đây là một đoạn. Agent đọc source rồi ghi lại là chu trình bình
    # thường của server này (GetSource → UpdateSource); ghi đè cả object bằng
    # một cửa sổ 80 dòng sẽ XOÁ phần còn lại. Cảnh báo viết dưới dạng chú
    # thích ABAP để nếu có bị dán vào đâu thì cũng không làm hỏng cú pháp.
    head = (f"* [sap-mcp] lines {start}–{end} / {total}. THIS IS AN EXCERPT, "
            f"not the whole object. Do not overwrite the object with it.")
    return "\n".join([head] + lines[start - 1:end])


def _path(object_type: str, name: str, parent: str | None,
          include: str | None) -> str:
    if include and uri.kind(object_type).code == "CLAS":
        return uri.class_include_path(name, include)
    return uri.source_path(object_type, name, parent)


def function_group_of(session: AdtSession, function: str) -> str:
    """Function group chứa một function module, tra từ TFDIR."""
    fm = (function or "").strip().upper().replace("'", "''")
    rows = query.run_query(
        session, f"SELECT pname FROM tfdir WHERE funcname = '{fm}'", 1)["rows"]
    if not rows or not rows[0][0]:
        raise ValueError(f"function module {function!r} not found in TFDIR")
    # Main program is SAPL<group>, or /NS/SAPL<group> for namespaced groups.
    return rows[0][0].replace("SAPL", "", 1)


def get_source(session: AdtSession, object_type: str, name: str,
               parent: str | None = None, include: str | None = None) -> str:
    """Source của một object. include chỉ dùng cho CLAS.

    FUNC không có parent thì tự tra function group từ TFDIR.
    """
    if not parent and uri.kind(object_type).code == "FUNC":
        parent = function_group_of(session, name)
    path = _path(object_type, name, parent, include)
    action = f"reading {uri.kind(object_type).code} {name.upper()}"
    return session.get(path, accept="text/plain", action=action).text


def get_by_uri(session: AdtSession, object_uri: str) -> str:
    """Source theo ADT URI trả về từ search/list_package."""
    path = urlsplit(object_uri).path
    if not path.startswith("/sap/bc/adt/"):
        raise AdtError(0, "", f"URI {object_uri!r} is not an ADT URI",
                       session.system.name, "reading by URI")
    # Class includes (.../classes/X/includes/definitions) are already source;
    # program includes (/programs/includes/X) are not and need /source/main.
    # A version's content uri (…/versions/<ts>/<n>/content) is source as is.
    if ("/source/" not in path and not path.endswith("/content")
            and not re.search(r"/classes/[^/]+/includes/", path)):
        path = path.rstrip("/") + "/source/main"
    return session.get(path, accept="text/plain",
                       action=f"reading {path}").text


def get_class_include(session: AdtSession, class_name: str,
                      include: str) -> str:
    return session.get(uri.class_include_path(class_name, include),
                       accept="text/plain",
                       action=f"reading include {include} of {class_name.upper()}").text


def class_sources(session: AdtSession, class_name: str) -> dict[str, str]:
    """{include: source} of a class: main plus every include with real code.

    Missing includes (404) and ones holding only the generated `*"*` template
    are skipped, like abapGit. Order is a safe write order (macros before
    implementations, test classes last).
    """
    parts = {"main": get_source(session, "CLAS", class_name)}
    for inc in ("definitions", "macros", "implementations", "testclasses"):
        try:
            text = get_class_include(session, class_name, inc)
        except AdtError as e:
            if e.status == 404:
                continue
            raise
        if any(line.strip() and not line.startswith('*"*')
               for line in text.splitlines()):
            parts[inc] = text
    return parts


def object_package(session: AdtSession, object_type: str, name: str,
                   parent: str | None = None) -> str | None:
    """Package chứa object, đọc từ adtcore:packageRef. None nếu không lấy được."""
    code = uri.kind(object_type).code
    try:
        # FUNC and INCL metadata carry no packageRef (measured on DEV, 758);
        # their package is the one of the TADIR entry that owns them.
        if code == "FUNC":
            return _tadir_package(session, "FUGR",
                                  parent or function_group_of(session, name))
        if code == "INCL":
            group = _include_group(name)
            return (_tadir_package(session, "PROG", name)
                    or (group and _tadir_package(session, "FUGR", group)))
        resp = session.get(uri.root_path(object_type, name, parent))
    except (AdtError, ValueError):
        return None
    for el in iter_named(resp.content, "packageRef"):
        pkg = attrs(el).get("name")
        if pkg:
            return pkg
    return None


def _tadir_package(session: AdtSession, obj: str, name: str) -> str | None:
    value = name.strip().upper().replace("'", "''")
    rows = query.run_query(
        session, f"SELECT devclass FROM tadir WHERE pgmid = 'R3TR' AND "
                 f"object = '{obj}' AND obj_name = '{value}'", 1)["rows"]
    if not rows:
        return None
    return rows[0][0].strip() or None


def _include_group(include: str) -> str | None:
    """Function group of an include named L<group><3 chars> or /NS/L<group>..."""
    m = re.fullmatch(r"(/[A-Z0-9_]+/)?L([A-Z0-9_]+)[A-Z0-9_$]{3}",
                     include.strip().upper())
    return f"{m.group(1) or ''}{m.group(2)}" if m else None


def object_structure(session: AdtSession, class_name: str) -> list[dict]:
    """Outline của một class: method, attribute, kèm visibility.

    Phần tử gốc của payload chính là class, không phải một thành viên —
    nó trùng local name với các phần tử con nên phải bỏ qua tường minh.
    """
    path = uri.root_path("CLAS", class_name) + "/objectstructure"
    resp = session.get(path,
                       params={"version": "active",
                               "withShortDescriptions": "true"},
                       action=f"reading structure of {class_name.upper()}")
    root = parse(resp.content)
    if root is None:
        return []
    out = []
    for el in root.iter():
        if el is root or localname(el.tag) != "objectStructureElement":
            continue
        a = attrs(el)
        if a.get("name"):
            out.append({"name": a["name"], "type": a.get("type", ""),
                        "visibility": a.get("visibility", "")})
    return out


def put_source(session: AdtSession, object_type: str, name: str, source: str,
               lock_handle: str, transport: str | None = None,
               parent: str | None = None, include: str | None = None) -> None:
    """Ghi source. Bắt buộc có lock_handle từ crud.lock()."""
    path = _path(object_type, name, parent, include)
    params = {"lockHandle": lock_handle}
    if transport:
        params["corrNr"] = transport
    session.put(path, body=source, content_type="text/plain; charset=utf-8",
                params=params, stateful=True,
                action=f"writing {uri.kind(object_type).code} {name.upper()}")


def class_info(session: AdtSession, class_name: str) -> dict:
    """Metadata một class: superclass, interface, include, method/attribute."""
    resp = session.get(uri.root_path("CLAS", class_name),
                       action=f"reading metadata of {class_name.upper()}")
    root = resp.content
    head = {}
    for el in iter_named(root, "abapClass"):
        head = attrs(el)
        break
    info = {
        "name": head.get("name", class_name.upper()),
        "description": head.get("description", ""),
        "final": head.get("final") == "true",
        "abstract": head.get("abstract") == "true",
        "visibility": head.get("visibility", ""),
        "package": "",
        "superclass": "",
        "interfaces": [],
        "includes": [],
    }
    for el in iter_named(root, "packageRef"):
        info["package"] = attrs(el).get("name", "")
        break
    for el in iter_named(root, "superClassRef"):
        info["superclass"] = attrs(el).get("name", "")
        break
    for el in iter_named(root, "interface"):
        name = attrs(el).get("name")
        if name:
            info["interfaces"].append(name)
    for el in iter_named(root, "include"):
        kind_name = attrs(el).get("includeType")
        if kind_name:
            info["includes"].append(kind_name)
    info["members"] = object_structure(session, class_name)
    return info
