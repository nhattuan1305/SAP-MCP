# src/sap_mcp/adt/sform.py
"""Smart Form: đọc, vẽ bố cục trang, và ghi lại.

ADT không có endpoint cho Smart Form (đã tìm trong discovery), nên đi qua
ZCL_MCP_RUNNER như screen:
- SFORM_READ gọi FB_CONVERT_FORM_TO_XML: bản active, đúng định dạng XML mà
  SMARTFORMS tải về/tải lên.
- SFORM_WRITE làm như FB_UPLOAD_FORM nhưng không có hộp thoại: gắn transport
  trước (RS_CORR_INSERT, không popup), enqueue, xml_upload, check, store
  active, rồi FB_GENERATE_FORM và SSF_FUNCTION_MODULE_NAME.

Cây node trong XML (đo trên DEV 758): mỗi sf:NODE có NODETYPE, object trong
sf:OBJ (PAGE, WINDOW, TEXT, SECTION, GRAPHIC, EVENT...), node con trong
sf:SUCC/sf:item, vị trí trong sf:OUTATTR. Phần đọc duyệt cây một cách tổng
quát: loại node nào chưa biết vẫn hiện tên, loại và các thuộc tính đơn.
"""
import base64
import re
import xml.etree.ElementTree as ET

from ..transport.session import AdtSession
from . import query, runner
from .screen import _Canvas

SF = "{urn:sap-com:SmartForms:2000:internal-structure}"
IFR = "{urn:sap-com:sdixml-ifr:2000}"

_NAME = re.compile(r"[A-Z/][A-Z0-9_/]{0,29}")

# Paper sizes in cm (portrait). shortcut: only common formats, others fall
# back to the windows' bounding box; read TSP1D if forms use custom ones.
_PAPER = {"DINA4": (21.0, 29.7), "DINA5": (14.8, 21.0), "DINA3": (29.7, 42.0),
          "LETTER": (21.59, 27.94), "LEGAL": (21.59, 35.56)}

# Fields that are noise in a node summary: names, captions, units, layout.
_SKIP = {"NAME", "CAPTION", "T_CAPTION", "T_TEXT", "TEXT", "TEXT_AREA",
         "APPMODE", "STYLE_NAME", "PATTERN", "BORDER", "BGR_EXT", "CELLS"}


def check_name(name: str) -> str:
    form = (name or "").strip().upper()
    if not _NAME.fullmatch(form):
        raise ValueError(f"invalid Smart Form name: {name!r}")
    return form


def _t(e) -> str:
    return e.tag.replace(SF, "").replace(IFR, "")


def _get(e, path: str) -> str:
    """Text theo đường dẫn tên (bỏ namespace): 'NAME/INAME'."""
    cur = e
    for part in path.split("/"):
        cur = next((c for c in (cur if cur is not None else []) if _t(c) == part), None)
    return (cur.text or "").strip() if cur is not None else ""


def _child(e, tag: str):
    return next((c for c in e if _t(c) == tag), None) if e is not None else None


def _kids(e) -> list:
    """Children of e, or [] for None (an Element's own truth value is unusable)."""
    return list(e) if e is not None else []


# --- SAP calls ----------------------------------------------------------------

def read_xml(session: AdtSession, name: str, timeout: float | None = None) -> bytes:
    body = runner.run_action(session, "SFORM_READ", {"PROG": check_name(name)},
                             timeout=timeout)
    lines = body.splitlines()
    if not lines or lines[0].strip() != runner.OUT_SCREEN:
        raise ValueError(f"unrecognized output: {body[:200]}")
    return base64.b64decode("".join(lines[1:]))


def package(session: AdtSession, name: str) -> str | None:
    """Package của form theo TADIR; None nếu form chưa có."""
    rows = query.run_query(
        session, "SELECT devclass FROM tadir WHERE pgmid = 'R3TR' AND "
                 f"object = 'SSFO' AND obj_name = '{check_name(name)}'", 1)["rows"]
    return rows[0][0] if rows else None


def write_xml(session: AdtSession, name: str, xml: bytes, devclass: str,
              transport: str = "", replace: bool = False,
              timeout: float | None = None) -> dict:
    """Ghi XML thành form active rồi generate. Trả {fm, transport, messages}."""
    values = {"PROG": check_name(name), "DEVC": devclass.strip().upper()}
    if transport.strip():
        values["CORR"] = transport.strip().upper()
    if replace:
        values["REPLACE"] = "X"
    body = runner.run_action(session, "SFORM_WRITE", values, payload=xml,
                             timeout=timeout)
    lines = body.splitlines()
    if not lines or lines[0].strip() != runner.OUT_OK:
        raise ValueError(f"unrecognized output: {body[:200]}")
    out = {"fm": "", "transport": "", "messages": []}
    for line in lines[1:]:
        if line.startswith("FM "):
            out["fm"] = line[3:].strip()
        elif line.startswith("CORR "):
            out["transport"] = line[5:].strip()
        elif line.strip():
            out["messages"].append(line.strip())
    return out


# --- edit ---------------------------------------------------------------------

def apply_edits(xml: bytes, edits: list[dict] | None) -> tuple[bytes, list[str]]:
    """Thay chuỗi trong XML theo thứ tự; mỗi {old, new} phải khớp ít nhất 1 lần.

    Thay mọi chỗ khớp: SAP lưu cùng một đoạn text ở TEXT và T_TEXT, sửa một
    chỗ là hai bản lệch nhau. Kết quả phải còn là XML hợp lệ.
    """
    text = xml.decode("utf-8")
    report = []
    for i, e in enumerate(edits or [], 1):
        old, new = (e or {}).get("old", ""), (e or {}).get("new", "")
        if not old:
            raise ValueError(f"edit {i}: missing 'old'")
        n = text.count(old)
        if n == 0:
            raise ValueError(f"edit {i}: {old[:80]!r} not found in XML "
                             f"(copy the exact text from GetSmartForm as_xml=True)")
        text = text.replace(old, new)
        report.append(f"edit {i}: replaced {n} occurrence(s)")
    try:
        ET.fromstring(text.encode("utf-8"))
    except ET.ParseError as exc:
        raise ValueError(f"XML is invalid after editing: {exc}") from None
    return text.encode("utf-8"), report


def rename(xml: bytes, old: str, new: str) -> bytes:
    """Đổi tên form trong XML khi copy: HEADER và các bản dịch mang tên cũ."""
    return xml.replace(f"<FORMNAME>{old}</FORMNAME>".encode(),
                       f"<FORMNAME>{new}</FORMNAME>".encode())


def language(xml: bytes) -> str:
    return ET.fromstring(xml).get(SF + "language", "")


# --- parse --------------------------------------------------------------------

def _to_cm(value: str, unit: str, cpi: float, lpi: float) -> float:
    try:
        v = float(value or 0)
    except ValueError:
        return 0.0
    return v * {"CM": 1, "MM": 0.1, "IN": 2.54, "PT": 2.54 / 72,
                "TW": 2.54 / 1440, "CH": 2.54 / cpi, "LN": 2.54 / lpi
                }.get((unit or "CM").upper(), 1)


def _summary(obj) -> dict:
    """Thuộc tính đơn của một object, bỏ phần nhiễu; dùng cho mọi loại node."""
    out = {}
    for c in obj:
        tag = _t(c)
        if tag in _SKIP or tag.startswith("U_") or tag == "PROC_CTRL":
            continue
        items = all(_t(g) == "item" for g in c)
        if len(c) == 0:
            if (c.text or "").strip():
                out[tag] = c.text.strip()
        elif items and all(len(g) == 0 for g in c):   # lines, e.g. ABAP code
            lines = [(g.text or "").rstrip() for g in c]
            while lines and not lines[-1]:
                lines.pop()
            out[tag] = lines
        elif all(len(g) == 0 for g in c):           # small struct: flatten
            for g in c:
                if (g.text or "").strip():
                    out[f"{tag}.{_t(g)}"] = g.text.strip()
        elif items:                                 # rows: conditions, params
            out[tag] = "[" + "; ".join(_row(g) for g in c) + "]"
        else:
            out[tag] = f"[{len(c)}]"
    return out


def _row(item) -> str:
    f = {_t(g): (g.text or "").strip() for g in item if len(g) == 0}
    if "COP" in f:                                  # condition: OP1 COP OP2
        return " ".join(v for v in (f.get("LOP"), f.get("OP1"), f.get("COP"),
                                    f.get("OP2")) if v)
    return ",".join(f"{k}={v}" for k, v in f.items() if v and k != "ICON")


def parse(xml: bytes) -> dict:
    """XML của Smart Form → {header, interface, globals, pages}."""
    root = ET.fromstring(xml)
    head = {_t(c): (c.text or "").strip() for c in _kids(_child(root, "HEADER"))}

    def table(tag):
        return [{_t(f): (f.text or "").strip() for f in item}
                for item in _kids(_child(root, tag))]

    var = next(iter(_kids(_child(root, "VARHEADER"))), None)
    cpi = float(_get(var, "CPI") or 10) or 10
    lpi = float(_get(var, "LPI") or 6) or 6
    by_id = {o.get("ID").strip(): o for o in root.iter() if o.get("ID")}

    def node(n) -> dict:
        obj_box = _child(n, "OBJ")
        obj = obj_box[0] if obj_box is not None and len(obj_box) else None
        ref = obj.get("IDREF", "").strip() if obj is not None else ""
        if ref and ref in by_id:
            obj = by_id[ref]
        out = {"type": _get(n, "NODETYPE"), "kind": _t(obj) if obj is not None else "",
               "name": _get(obj, "NAME/INAME"), "caption": _get(obj, "CAPTION"),
               "fields": _summary(obj) if obj is not None and not ref else {},
               "shared": bool(ref), "children": []}
        if obj is not None and _t(obj) == "TEXT":
            out["lines"] = [_get(i, "TDLINE") for i in _kids(_child(obj, "TEXT"))]
        cond = _child(n, "COND")
        if cond is not None and len(cond):
            out["cond"] = {k: v for k, v in _summary(cond[0]).items()}
        oa = _child(_child(n, "OUTATTR"), "OUTATTR")
        if oa is not None and _get(oa, "WWIDTH"):
            out["box"] = [_to_cm(_get(oa, k), _get(oa, "U_" + k), cpi, lpi)
                          for k in ("WLEFT", "WTOP", "WWIDTH", "WHEIGHT")]
        kids = []
        for item in _kids(_child(n, "SUCC")):
            kids += [c for c in item if _t(c) == "NODE"]
        if obj is not None and not ref:
            for pc in obj.iter(SF + "PROC_CTRL"):
                kids += [c for c in pc if _t(c) == "NODE"]
        for k in kids:
            child = node(k)
            # Technical roots (RP page tree, RC window body) add nothing to read.
            out["children"] += child["children"] if child["type"] in ("RP", "RC") else [child]
        return out

    pages = []
    for pt in root.iter(SF + "PAGETREE"):
        for n in pt:
            if _t(n) == "NODE":
                pages += node(n)["children"]
    return {"header": head, "interface": table("INTERFACE"),
            "globals": table("GDATA"), "types": table("GTYPES"),
            "pageformat": _get(var, "PAGEFORMAT"), "pages": pages}


# --- render -------------------------------------------------------------------

def _line(n: dict) -> str:
    bits = [f"{n['type']} {n['kind'] or '-'} {n['name']}"]
    if n["caption"]:
        bits.append(f"\"{n['caption']}\"")
    if n.get("box"):
        x, y, w, h = n["box"]
        bits.append(f"@ x={x:.2f} y={y:.2f} w={w:.2f} h={h:.2f} cm")
    if n["shared"]:
        bits.append("(reused, same content as its first occurrence)")
    fields = {k: v for k, v in n["fields"].items() if isinstance(v, str)}
    if fields:
        bits.append(" ".join(f"{k}={v}" for k, v in list(fields.items())[:12]))
    if n.get("cond"):
        bits.append("IF " + " ".join(f"{k}={v}" for k, v in n["cond"].items()))
    return "  ".join(bits)


def _tree(n: dict, depth: int, out: list) -> None:
    out.append("  " * depth + _line(n))
    for line in n.get("lines", []):
        out.append("  " * (depth + 1) + "│ " + line)
    for key, lines in n["fields"].items():
        if isinstance(lines, list):
            out.append("  " * (depth + 1) + f"{key}:")
            out += ["  " * (depth + 1) + "│ " + line for line in lines]
    for c in n["children"]:
        _tree(c, depth + 1, out)


def _draw(page: dict, paper: tuple[float, float] | None) -> list[str]:
    """Trang giấy thành ô chữ: 1 cột = 0.5 cm, 1 dòng = 1 cm."""
    wins = [w for w in page["children"] if w.get("box")]
    if paper is None:
        paper = (max([w["box"][0] + w["box"][2] for w in wins] or [21]),
                 max([w["box"][1] + w["box"][3] for w in wins] or [29.7]))
    cols, rows = int(paper[0] * 2) + 1, int(paper[1]) + 1
    canvas = _Canvas(rows, cols + 1)
    canvas.box(0, 0, cols + 1, rows + 1)
    for w in wins:
        x, y, ww, hh = w["box"]
        canvas.box(round(y), round(x * 2), max(round(ww * 2), 2),
                   max(round(hh), 2), w["name"])
    out = []
    for line in ("".join(r).rstrip() for r in canvas.rows):
        if len(out) >= 2 and out[-2] == line and out[-1] == "  ⋮":
            continue                   # a run of identical rows: show it once
        out.append("  ⋮" if out and out[-1] == line else line)
    return out


def render(form: dict) -> str:
    head = form["header"]
    out = [f"Smart Form {head.get('FORMNAME', '')} — {head.get('CAPTION', '')}",
           f"package {head.get('DEVCLASS', '')}, original language "
           f"{head.get('MASTERLANG', '')}, paper {form['pageformat'] or '?'}"]
    own = [p for p in form["interface"] if p.get("STANDARD") != "X"]
    if own:
        out.append("\nInterface (I=import, E=export, T=tables, X=exception):")
        for p in own:
            out.append(f"  {p.get('IOTYPE', '')} {p.get('NAME', '')} "
                       f"{p.get('TYPING', '')} {p.get('TYPENAME', '')}"
                       f"{' optional' if p.get('OPTIONAL') == 'X' else ''}")
    if form["globals"]:
        out.append("\nGlobal data:")
        out += [f"  {g.get('NAME', '')} {g.get('TYPING', '')} {g.get('TYPENAME', '')}"
                for g in form["globals"]]
    paper = _PAPER.get(form["pageformat"])
    for page in form["pages"]:
        landscape = page["fields"].get("PAGEORTN") == "L"
        size = (paper[1], paper[0]) if paper and landscape else paper
        out.append(f"\nPage {page['name']} \"{page['caption']}\" "
                   f"→ next page {page['fields'].get('NEXTPAGE.INAME', '')}"
                   f"{' (landscape)' if landscape else ''}")
        out += ["  " + r for r in _draw(page, size)]
        out.append("  Node tree (type, object, name, position cm, attributes):")
        for w in page["children"]:
            _tree(w, 2, out)
    return "\n".join(out)
