"""Quick fix của ADT (Ctrl+1 trong Eclipse): hỏi SAP cách sửa một chỗ trong
source, rồi áp dụng một đề xuất.

Luồng (lấy từ ADT-MCP, đã chạy trên hệ thật):
1. POST quickfixes/evaluation?uri=<source path>#start=<line>,<col> với body là
   source -> danh sách đề xuất, mỗi đề xuất có uri và userContent.
2. POST <uri của đề xuất> với proposalRequest (source + vị trí + userContent)
   -> các đoạn thay thế (delta), mỗi delta nhắm vào một source (có thể là
   object khác, vd. include của behavior pool).
Dòng đếm từ 1, cột từ 0, end không tính.
"""
import re
import urllib.parse
from xml.sax.saxutils import escape, quoteattr

from ..config.safety import check_write
from ..transport.errors import AdtError
from ..transport.session import AdtSession
from . import crud, devtools, source as source_mod, uri as uri_mod
from .xmlutil import attrs, localname, parse

EVALUATION = f"{uri_mod.ADT}/quickfixes/evaluation"
_POS = re.compile(r"#start=(\d+),(\d+)(?:;end=(\d+),(\d+))?$")
_CLASS_TARGET = re.compile(
    r"^/sap/bc/adt/oo/classes/([^/]+)/(?:includes/(\w+)|source/main)$",
    re.IGNORECASE)


def source_path(object_type: str, name: str, parent: str | None,
                include: str | None) -> str:
    if include and uri_mod.kind(object_type).code == "CLAS":
        return uri_mod.class_include_path(name, include)
    return uri_mod.source_path(object_type, name, parent)


def parse_proposals(data: bytes) -> list[dict]:
    """evaluation -> [{uri, type, name, description, user_content}]."""
    root = parse(data)
    out = []
    if root is None:
        return out
    for res in root.iter():
        if localname(res.tag) != "evaluationResult":
            continue
        ref, uc = {}, ""
        for el in res:
            if localname(el.tag) == "objectReference":
                ref = attrs(el)
            elif localname(el.tag) == "userContent":
                uc = el.text or ""
        out.append({"uri": ref.get("uri", ""), "type": ref.get("type", ""),
                    "name": ref.get("name", ""),
                    "description": " ".join(re.sub(
                        r"<[^>]+>", " ", ref.get("description", "")).split()),
                    "user_content": uc})
    return out


def parse_deltas(data: bytes) -> list[dict]:
    """Kết quả một đề xuất -> [{uri, start, end, content}]; end None = chèn."""
    root = parse(data)
    out = []
    if root is None:
        return out
    for unit in root.iter():
        if localname(unit.tag) != "unit":
            continue
        content, ref = "", {}
        for el in unit:
            if localname(el.tag) == "content":
                content = (el.text or "").replace("\r\n", "\n")
            elif localname(el.tag) == "objectReference":
                ref = attrs(el)
        target = ref.get("uri", "")
        m = _POS.search(target)
        if not m:
            continue
        out.append({"uri": target[:m.start()],
                    "start": (int(m[1]), int(m[2])),
                    "end": (int(m[3]), int(m[4])) if m[3] else None,
                    "content": content})
    return out


def apply_deltas(text: str, deltas: list[dict]) -> str:
    """Áp các delta vào một source, từ vị trí cuối lên để vị trí trước còn đúng."""
    lines = text.split("\n")

    def offset(pos):
        line, col = pos
        if not 1 <= line <= len(lines) + 1:
            raise ValueError(f"position {line},{col} is outside the source")
        return sum(len(x) + 1 for x in lines[:line - 1]) + col

    spans = sorted(((offset(d["start"]), offset(d["end"] or d["start"]),
                     d["content"]) for d in deltas), reverse=True)
    for start, end, content in spans:
        text = text[:start] + content + text[end:]
    return text


def _evaluate(session: AdtSession, path: str, text: str, line: int,
              col: int) -> list[dict]:
    resp = session.post(EVALUATION, params={"uri": f"{path}#start={line},{col}"},
                        body=text, content_type="application/*",
                        accept="application/*",
                        action=f"asking for quick fixes at line {line}")
    return parse_proposals(resp.content)


def proposals(session: AdtSession, object_type: str, name: str, line: int,
              column: int | None = None, parent: str | None = None,
              include: str | None = None,
              source: str | None = None) -> tuple[str, str, list[dict]]:
    """(source path, source đã dùng, đề xuất). source=None: bản đã lưu."""
    if not parent and uri_mod.kind(object_type).code == "FUNC":
        parent = source_mod.function_group_of(session, name)
    path = source_path(object_type, name, parent, include)
    text = source if source is not None else session.get(
        path, accept="text/plain", params={"version": "workingArea"},
        action=f"reading {name.upper()}").text
    text = text.replace("\r\n", "\n")
    lines = text.split("\n")
    if not 1 <= line <= len(lines):
        raise ValueError(f"the source has {len(lines)} lines, no line {line}")
    # SAP chỉ trả lời khi vị trí nằm trên đúng từ lỗi; không có cột thì thử
    # đầu mọi từ trên dòng, như khi bấm vào đó.
    cols = ([column] if column is not None else
            [m.start() + 1 for m in re.finditer(r"\w+", lines[line - 1])] or [0])
    found, seen = [], set()
    for col in cols:
        for p in _evaluate(session, path, text, line, col):
            if (p["type"], p["name"]) not in seen:
                seen.add((p["type"], p["name"]))
                found.append(dict(p, col=col))
    return path, text, found


def _proposal_body(path: str, text: str, line: int, p: dict) -> str:
    where = quoteattr(f"{path}#start={line},{p['col']}")
    return ('<?xml version="1.0" encoding="UTF-8"?>'
            '<quickfixes:proposalRequest '
            'xmlns:quickfixes="http://www.sap.com/adt/quickfixes" '
            'xmlns:adtcore="http://www.sap.com/adt/core"><input>'
            f'<content>{escape(text)}</content>'
            f'<adtcore:objectReference adtcore:uri={where}/></input>'
            f'<userContent>{escape(p["user_content"])}</userContent>'
            '</quickfixes:proposalRequest>')


def _same(a: str, b: str) -> bool:
    """SAP trả uri chữ thường, ta dựng chữ hoa; tên có namespace bị encode."""
    return urllib.parse.unquote(a).lower() == urllib.parse.unquote(b).lower()


def _target_object(target: str, own_path: str, own: tuple) -> tuple:
    """(object_type, name, parent, include) mà một delta ghi vào."""
    if _same(target, own_path):
        return own
    m = _CLASS_TARGET.match(target)
    if m:
        return ("CLAS", urllib.parse.unquote(m[1]).upper(), None,
                (m[2] or "main").lower())
    raise ValueError(f"the quick fix edits {target}, which this tool cannot write")


def apply(session: AdtSession, object_type: str, name: str, line: int,
          number: int, column: int | None = None, parent: str | None = None,
          include: str | None = None, source: str | None = None,
          transport: str | None = None, activate: bool = True) -> str:
    if not session.system.allow_write:
        return check_write(session.system, "", name)
    if not parent and uri_mod.kind(object_type).code == "FUNC":
        parent = source_mod.function_group_of(session, name)
    path, text, found = proposals(session, object_type, name, line, column,
                                  parent, include, source)
    if not 1 <= number <= len(found):
        return (f"Error: apply must be 1..{len(found)}" if found else
                f"Error: no quick fix at line {line}")
    p = found[number - 1]
    resp = session.post(p["uri"], body=_proposal_body(path, text, line, p),
                        content_type="application/xml",
                        accept="application/xml", bare=True,
                        action=f"computing quick fix '{p['name']}'")
    deltas = parse_deltas(resp.content)
    if not deltas:
        return f"Error: SAP returned no edit for '{p['name']}'"

    own = (object_type, name, parent, include)
    by_target: dict[str, list[dict]] = {}
    for d in deltas:
        by_target.setdefault(d["uri"], []).append(d)
    # Tính hết source mới và kiểm quyền ghi TRƯỚC khi ghi gì: một quick fix
    # sửa hai include mà ghi được một thì class nằm dở dang.
    plans = []
    for target, ds in by_target.items():
        obj = _target_object(target, path, own)
        base = text if _same(target, path) else session.get(
            target, accept="text/plain", params={"version": "workingArea"},
            action=f"reading {target}").text.replace("\r\n", "\n")
        package = source_mod.object_package(session, obj[0], obj[1], obj[2]) or ""
        gate = check_write(session.system, package, obj[1], transport,
                           enforce_transport=True)
        if gate:
            return gate
        plans.append((obj, apply_deltas(base, ds)))

    # Không check cú pháp từng include: definitions và implementations chỉ
    # đúng khi cả hai đã ghi. Activate cuối cùng mới là chỗ kiểm.
    written = []
    for (otype, oname, oparent, oinclude), new in plans:
        handle = crud.lock(session, otype, oname, oparent)
        try:
            source_mod.put_source(session, otype, oname, new, handle,
                                  transport, oparent, oinclude)
        except AdtError as e:
            done = f" Already written: {', '.join(written)}." if written else ""
            return f"{e}{done}"
        finally:
            crud.unlock(session, otype, oname, handle, oparent)
        written.append(f"{otype} {oname.upper()}"
                       + (f" ({oinclude})" if oinclude and oinclude != "main" else ""))

    out = f"OK: applied '{p['name']}', wrote {', '.join(written)}"
    if not activate:
        return out + " (not activated)"
    objects = list(dict.fromkeys((o[0], o[1], o[2]) for o, _ in plans))
    errors = devtools.activate(session, objects)
    if errors:
        lines = "\n".join(f"  - {e['text']}" for e in errors)
        return f"{out}, but activation failed:\n{lines}"
    return out + " and activated"
