# src/sap_mcp/adt/screen.py
"""Screen (dynpro) cổ điển: đọc, vẽ thành ô chữ, và tạo mới.

ADT REST không có endpoint nào cho dynpro (đã tìm trong discovery của 758),
nên cả hai chiều đi qua class trung gian ZCL_MCP_RUNNER (ACTION SCREEN_READ /
SCREEN_INSERT), gọi RPY_DYNPRO_READ / RPY_DYNPRO_INSERT. Dữ liệu là asXML của
CALL TRANSFORMATION id, bọc base64 hai chiều.

Những điều đã đo trên NW 758 với DEMO_DYNPRO_TABCONT_LOOP 0100:
- Field loại TEXT (nhãn), TEMPLATE (ô nhập/xuất, cờ INPUT_FLD/OUTPUT_FLD),
  CHECK, RADIO, PUSH, OKCODE. Dấu cách trong TEXT được lưu thành '_'.
- Vẽ theo VISLENGTH, không theo LENGTH ("Flight___" dài 9, hiện 4).
- Trong table control, COLUMN là số thứ tự cột; LINE = 1 cho cả tiêu đề lẫn
  dòng dữ liệu. Tiêu đề bảng (TC_TITLE) và cột chọn dòng (TC_SELCOL) có
  COLUMN = 0.
"""
import base64
import re
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

from ..transport.session import AdtSession
from . import query, runner

HEAD_TAGS = ("PROGRAM", "SCREEN", "LANGUAGE", "DESCRIPT", "TYPE", "NEXTSCREEN",
             "CURSOR_POS", "SCREEN_GRP", "LINES", "COLUMNS", "HOLD_DATA",
             "FIXED_FONT", "NO_COMPR", "NO_EXECUTE", "KEEP_SCPOS", "NO_TOOLBAR",
             "CTX_MENON", "FIORIENLARGEOFF")
CONT_TAGS = ("TYPE", "NAME", "ELEMENT_OF", "LINE", "COLUMN", "LENGTH", "HEIGHT",
             "LOOP_TYPE", "LOOP_BLOCK", "LOOP_DISP", "C_RESIZE_V", "C_RESIZE_H",
             "C_LINE_MIN", "C_COLN_MIN", "C_SCROLL_V", "C_SCROLL_H",
             "TC_TABTYPE", "TC_SEPAR_V", "TC_SEPAR_H", "TC_TITLE", "TC_HEADER",
             "TC_CONFIG", "TC_SEL_LNS", "TC_SEL_CLS", "TC_LSEL_CL", "TC_FIXCOL",
             "CU_CC_NAME", "SFW_SWITCHID", "SFW_SHOWHIDE", "TSVHEIGHT",
             "PROPERTIES")
# asXML spells '*_ENTRY' and '2_DIMENS' this way (seen in RPY_DYNPRO_READ).
FIELD_TAGS = ("CONT_TYPE", "CONT_NAME", "TYPE", "NAME", "TEXT", "DROPDOWN",
              "ICON_NAME", "ICON_QINFO", "ICON_QSPEC", "WITH_ICON", "ROLLING",
              "LINE", "COLUMN", "LENGTH", "VISLENGTH", "HEIGHT", "GROUP1",
              "GROUP2", "GROUP3", "GROUP4", "PUSH_FCODE", "PUSH_FTYPE",
              "CXT_MENON", "FORMAT", "FROM_DICT", "MODIFIC", "CONV_EXIT",
              "PARAM_ID", "SET_PARAM", "GET_PARAM", "UP_LOWER", "NO_TEMPL",
              "FOREIGNKEY", "INPUT_FLD", "OUTPUT_FLD", "OUTPUTONLY",
              "REQU_ENTRY", "POSS_ENTRY", "DROPFROM", "RIGHT_JUST",
              "LEAD_ZEROS", "_--2A_ENTRY", "NO_RESET", "FIXED_FONT", "BRIGHT",
              "INVISIBLE", "_--32_DIMENS", "LABELLEFT", "LABELRIGHT", "LTR",
              "BIDICTRL", "DBLCLICK", "MATCHCODE", "REF_FIELD", "TC_TITLE",
              "TC_HEADING", "TC_SELCOL", "BUTT_RIGHT", "DICT_I_FKY",
              "DICT_I_FKD", "DICT_I_SGN", "DICT_I_VAL", "SFW_SWITCHID",
              "SFW_SHOWHIDE", "PROPERTIES")
NUMERIC = {"LINES": 3, "COLUMNS": 3, "LINE": 3, "COLUMN": 3, "LENGTH": 3,
           "VISLENGTH": 3, "HEIGHT": 3, "LOOP_BLOCK": 3, "LOOP_DISP": 3,
           "C_LINE_MIN": 3, "C_COLN_MIN": 3, "TC_FIXCOL": 3}

# SAP's own names include %A_RADIO1, %#AUTOTEXT001 and *ITAB-MARK.
_NAME = re.compile(r"[A-Z_/%*][A-Z0-9_/\-%#]{0,131}")
_PROG = re.compile(r"[A-Z_/][A-Z0-9_/]{0,39}")


def _num(row: dict, key: str) -> int:
    try:
        return int(row.get(key) or 0)
    except ValueError:
        return 0


# --- read ------------------------------------------------------------------

def parse(xml: bytes) -> dict:
    """asXML của RPY_DYNPRO_READ → {header, containers, fields, flow}."""
    root = ET.fromstring(xml)
    values = root[0]

    def rows(tag):
        sec = values.find(tag)
        return [{c.tag: (c.text or "") for c in r} for r in (sec if sec is not None else [])]

    head = values.find("HEADER")
    return {"header": {c.tag: (c.text or "") for c in head} if head is not None else {},
            "containers": rows("CONTAINERS"), "fields": rows("FIELDS"),
            "flow": [r.get("LINE", "") for r in rows("FLOW")]}


def read(session: AdtSession, program: str, dynnr: str,
         timeout: float | None = None) -> dict:
    prog, nr = _check_ids(program, dynnr)
    try:
        body = runner.run_action(session, "SCREEN_READ",
                                 {"PROG": prog, "DYNNR": nr}, timeout=timeout)
    except ValueError as e:
        if "NOT_FOUND" not in str(e):
            raise
        raise ValueError(f"screen {nr} of program {prog} not found "
                         f"(call without a screen number to list its screens)") from None
    lines = body.splitlines()
    if not lines or lines[0].strip() != runner.OUT_SCREEN:
        raise ValueError(f"unrecognized output: {body[:200]}")
    return parse(base64.b64decode("".join(lines[1:])))


def list_screens(session: AdtSession, program: str) -> list[list[str]]:
    prog, _ = _check_ids(program, "0000")
    return query.run_query(
        session, f"SELECT dnum, type FROM d020s WHERE prog = '{prog}' "
                 f"ORDER BY dnum", query.MAX_ROWS)["rows"]


def program_exists(session: AdtSession, program: str) -> bool:
    # TRDIR, not TADIR: function group programs (SAPL...) have screens too.
    prog, _ = _check_ids(program, "0000")
    return bool(query.run_query(
        session, f"SELECT name FROM trdir WHERE name = '{prog}'", 1)["rows"])


def _check_ids(program: str, dynnr: str) -> tuple[str, str]:
    prog = (program or "").strip().upper()
    if not _PROG.fullmatch(prog):
        raise ValueError(f"invalid program name: {program!r}")
    nr = (dynnr or "").strip()
    if not re.fullmatch(r"\d{1,4}", nr):
        raise ValueError(f"screen number must be 1-4 digits: {dynnr!r}")
    return prog, nr.zfill(4)


# --- render ----------------------------------------------------------------

def _label(f: dict) -> str:
    return (f.get("TEXT") or "").replace("_", " ").rstrip()


def _glyph(f: dict, width: int) -> str:
    kind = f.get("TYPE", "")
    if kind == "TEXT":
        return _label(f)[:width]
    if kind == "CHECK":
        return ("☐ " + _label(f))[:max(width, 1)]
    if kind == "RADIO":
        return ("○ " + _label(f))[:max(width, 1)]
    if kind == "PUSH":
        text = ("◆ " if f.get("WITH_ICON") == "X" else "") + _label(f)
        return f"[{text}]" if len(text) + 2 <= width else text[:width]
    if kind == "PUSH_TMPL":
        return "[]"[:width]
    if kind == "TEMPLATE":
        if f.get("WITH_ICON") == "X":
            return ("◆" + "." * width)[:width]
        cell = ("." if f.get("OUTPUTONLY") == "X" else "_") * width
        return cell[:-1] + "▼" if f.get("DROPDOWN") and width > 1 else cell
    return "?" * width


class _Canvas:
    def __init__(self, height: int, width: int):
        self.w = width
        self.rows = [[" "] * width for _ in range(height + 1)]

    def put(self, line: int, col: int, text: str) -> None:
        if 0 <= line < len(self.rows):
            for i, ch in enumerate(text):
                if 0 <= col + i < self.w:
                    self.rows[line][col + i] = ch

    def box(self, line: int, col: int, width: int, height: int,
            title: str = "") -> None:
        width, height = max(width, 2), max(height, 2)
        top = "┌" + (f" {title} " if title else "").ljust(width - 2, "─")[:width - 2] + "┐"
        self.put(line, col, top)
        for r in range(1, height - 1):
            self.put(line + r, col, "│")
            self.put(line + r, col + width - 1, "│")
        self.put(line + height - 1, col, "└" + "─" * (width - 2) + "┘")


def render(screen: dict) -> str:
    """Screen thành ô chữ theo đúng LINE/COLUMN, kèm bảng phần tử và flow logic."""
    head = screen["header"]
    lines, cols = _num(head, "LINES") or 24, _num(head, "COLUMNS") or 83
    canvas = _Canvas(lines, min(cols, 200) + 2)
    notes = []
    for c in screen["containers"]:
        kind, name = c.get("TYPE", ""), c.get("NAME", "")
        if kind in ("SCREEN", "RADIOGROUP"):     # radios draw themselves
            continue
        top, left = _num(c, "LINE"), _num(c, "COLUMN")
        width, height = _num(c, "LENGTH"), _num(c, "HEIGHT")
        if kind == "TABLE_CTRL":
            _table_control(canvas, c, [f for f in screen["fields"]
                                       if f.get("CONT_NAME") == name])
            notes.append((top, f"← table control {name}"))
        elif kind == "STRIP_CTRL":
            canvas.box(top, left, width, height, "")
            tabs = sorted((f for f in screen["fields"]
                           if f.get("CONT_NAME") == name),
                          key=lambda f: _num(f, "COLUMN"))
            label = "".join(f"[{_label(f)}]" for f in tabs)
            canvas.put(top + 1, left + 1, label[:max(width - 2, 0)])
            notes.append((top, f"← tabstrip {name} ({len(tabs)} tab)"))
        else:
            canvas.box(top, left, width, height, f"{kind} {name}")
    # Frames first: they enclose other elements and must not paint over them.
    for f in sorted(screen["fields"], key=lambda f: f.get("TYPE") != "FRAME"):
        if f.get("CONT_TYPE") in ("TABLE_CTRL", "STRIP_CTRL") \
                or f.get("TYPE") == "OKCODE":
            continue
        width = _num(f, "VISLENGTH") or _num(f, "LENGTH")
        if f.get("TYPE") == "FRAME":
            canvas.box(_num(f, "LINE"), _num(f, "COLUMN"), width,
                       _num(f, "HEIGHT"), _label(f))
            continue
        canvas.put(_num(f, "LINE"), _num(f, "COLUMN"), _glyph(f, width))
    used = max([i for i, r in enumerate(canvas.rows) if "".join(r).strip()] or [0])
    note_at = dict(notes)
    out = [f"Screen {head.get('PROGRAM', '')} {head.get('SCREEN', '')} "
           f"({lines}x{cols}, type {head.get('TYPE', '')}) - "
           f"{head.get('DESCRIPT', '')}"]
    rows = ["".join(canvas.rows[i]).rstrip() for i in range(used + 1)]
    i = 1
    while i <= used:
        same = i
        while (same + 1 <= used and rows[same + 1] == rows[i]
               and same + 1 not in note_at):
            same += 1
        tail = f"  {note_at[i]}" if i in note_at else ""
        out.append(f"{i:>3} {rows[i]}{tail}")
        if same - i >= 2:          # a run of identical rows: show it once
            out.append(f"    ⋮ (lines {i + 1}-{same} same as line {i})")
            i = same + 1
        else:
            i += 1
    okcode = [f["NAME"] for f in screen["fields"] if f.get("TYPE") == "OKCODE"]
    out.append(f"\nOK code: {okcode[0] if okcode else '(none)'}")
    out.append("\nElements (TYPE NAME line,column length [in/out] container):")
    for c in screen["containers"]:
        if c.get("TYPE") not in ("SCREEN", "RADIOGROUP"):
            out.append(f"  {c.get('TYPE', ''):<8} {c.get('NAME', '')} "
                       f"{_num(c, 'LINE')},{_num(c, 'COLUMN')} box "
                       f"{_num(c, 'LENGTH')}x{_num(c, 'HEIGHT')}")
    for f in screen["fields"]:
        if f.get("TYPE") == "OKCODE":
            continue
        io = "/".join(w for w, on in (("in", f.get("INPUT_FLD") == "X"),
                                      ("out", f.get("OUTPUT_FLD") == "X")) if on)
        if f.get("CONT_TYPE") == "TABLE_CTRL":
            where = f" in {f.get('CONT_NAME')} column {_num(f, 'COLUMN')}"
        elif f.get("CONT_TYPE") == "STRIP_CTRL":
            where = (f" tab {_num(f, 'COLUMN')} of {f.get('CONT_NAME')}"
                     f" → area {f.get('REF_FIELD', '')}")
        else:
            where = f" {_num(f, 'LINE')},{_num(f, 'COLUMN')}"
        extra = " column heading" if f.get("TC_HEADING") == "X" else ""
        extra += " table title" if f.get("TC_TITLE") == "X" else ""
        extra += " row selection column" if f.get("TC_SELCOL") == "X" else ""
        text = f" \"{_label(f)}\"" if f.get("TYPE") in ("TEXT", "PUSH") else ""
        fcode = f" fcode={f['PUSH_FCODE']}" if f.get("PUSH_FCODE") else ""
        out.append(f"  {f.get('TYPE', ''):<8} {f.get('NAME', '')}{text}{where} "
                   f"len {_num(f, 'VISLENGTH')}{f' [{io}]' if io else ''}"
                   f"{extra}{fcode}")
    out.append("\nFlow logic:")
    out.extend(f"  {line}" for line in screen["flow"])
    return "\n".join(out)


def _table_control(canvas: _Canvas, c: dict, fields: list[dict]) -> None:
    top, left, width = _num(c, "LINE"), _num(c, "COLUMN"), _num(c, "LENGTH")
    height = _num(c, "HEIGHT")
    title = next((_label(f) for f in fields if f.get("TC_TITLE") == "X"), "")
    canvas.box(top, left, width, height, title)
    columns: dict[int, dict] = {}
    for f in fields:
        col = _num(f, "COLUMN")
        if col < 1:
            continue
        slot = columns.setdefault(col, {})
        slot["head" if f.get("TC_HEADING") == "X" else "cell"] = f
    has_sel = any(f.get("TC_SELCOL") == "X" for f in fields)
    x = left + 1 + (2 if has_sel else 0)
    heads, cells = [], []
    for col in sorted(columns):
        slot = columns[col]
        cell = slot.get("cell") or slot.get("head") or {}
        w = max(_num(cell, "VISLENGTH"), 1)
        heads.append((x, _label(slot.get("head", {}))[:w]))
        cells.append((x, cell, w))
        x += w + 1
    canvas.put(top + 1, left + 1, (" " * (2 if has_sel else 0)))
    for pos, text in heads:
        canvas.put(top + 1, pos, text)
    for r in range(2, min(height - 1, 4)):
        if has_sel:
            canvas.put(top + r, left + 1, "☐")
        for pos, cell, w in cells:
            canvas.put(top + r, pos, _glyph(cell, w))


# --- create ----------------------------------------------------------------

def _row(tags: tuple, values: dict) -> dict:
    out = {}
    for tag in tags:
        v = values.get(tag, "")
        if tag in NUMERIC:
            v = str(int(v or 0)).zfill(NUMERIC[tag])
        out[tag] = str(v)
    return out


def _bool(v) -> str:
    return "X" if v in (True, "X", "x", "true", 1) else ""


def build(spec: dict, language: str = "E") -> dict:
    """JSON của agent → {header, containers, fields, flow} cho RPY_DYNPRO_INSERT.

    elements: {type: text|input|output|checkbox|button, name, line, column,
               text?, length?, format?, dict?, required?, fcode?}
    table_controls: {name, line, column, length, height, title?,
                     selection_field?, columns: [{name, heading, length,
                     format?, dict?, input?}]}
    """
    # "header" as GetScreen(as_json=True) returns it; explicit keys win.
    head = {k.upper(): v for k, v in (spec.get("header") or {}).items()}
    prog, nr = _check_ids(spec.get("program") or head.get("PROGRAM", ""),
                          str(spec.get("screen") or head.get("SCREEN", "")))
    lines = int(spec.get("lines") or head.get("LINES") or 24)
    cols = int(spec.get("columns") or head.get("COLUMNS") or 83)
    header = _row(HEAD_TAGS, {
        **{k: v for k, v in head.items() if k in HEAD_TAGS},
        "PROGRAM": prog, "SCREEN": nr, "LANGUAGE": language,
        "DESCRIPT": (spec.get("description") or head.get("DESCRIPT") or prog)[:60],
        "TYPE": (spec.get("type") or head.get("TYPE") or "N").upper(),
        "NEXTSCREEN": str(spec.get("next_screen") or head.get("NEXTSCREEN")
                          or nr).zfill(4),
        "LINES": lines, "COLUMNS": cols})
    containers = [_row(CONT_TAGS, {"TYPE": "SCREEN", "NAME": "SCREEN"})]
    fields = []
    for e in spec.get("elements") or []:
        fields.append(_row(FIELD_TAGS, _element(e)))
    for tc in spec.get("table_controls") or []:
        c, fs = _table(tc)
        containers.append(_row(CONT_TAGS, c))
        fields.extend(_row(FIELD_TAGS, f) for f in fs)
    for group in spec.get("radio_groups") or []:
        c, fs = _radio_group(group)
        containers.append(_row(CONT_TAGS, c))
        fields.extend(_row(FIELD_TAGS, f) for f in fs)
    for area in spec.get("subscreens") or []:
        containers.append(_row(CONT_TAGS, _subscreen(area, "SCREEN")))
    for cc in spec.get("custom_controls") or []:
        # An empty frame; ABAP puts a control in it by name, e.g.
        # NEW cl_gui_custom_container( container_name = 'CC_ALV' ) for an ALV
        # grid. Same attributes as BCALV_GRID_DEMO 0100 on 758.
        containers.append(_row(CONT_TAGS, {
            "TYPE": "CUST_CTRL", "NAME": _name(cc.get("name")),
            "ELEMENT_OF": "SCREEN", "LINE": int(cc.get("line") or 0),
            "COLUMN": int(cc.get("column") or 0),
            "LENGTH": int(cc.get("length") or 0),
            "HEIGHT": int(cc.get("height") or 0),
            "C_RESIZE_V": "X", "C_RESIZE_H": "X",
            "C_LINE_MIN": 1, "C_COLN_MIN": 1}))
    for ts in spec.get("tabstrips") or []:
        cs, fs = _tabstrip(ts)
        containers.extend(_row(CONT_TAGS, c) for c in cs)
        fields.extend(_row(FIELD_TAGS, f) for f in fs)
    # Pass-through rows with SAP's own attribute names, e.g. taken from
    # GetScreen(as_json=True) of any screen: new element kinds (splitter, step
    # loop, …) need no code here. Typed elements above stay the easy path.
    containers.extend(_row(CONT_TAGS, _raw(r, CONT_TAGS, "raw_containers"))
                      for r in spec.get("raw_containers") or [])
    fields.extend(_row(FIELD_TAGS, _raw(r, FIELD_TAGS, "raw_fields"))
                  for r in spec.get("raw_fields") or [])
    if spec.get("okcode"):
        fields.append(_row(FIELD_TAGS, {
            "CONT_TYPE": "SCREEN", "CONT_NAME": "SCREEN", "TYPE": "OKCODE",
            "NAME": _name(spec["okcode"]), "TEXT": "_" * 20, "LENGTH": 20,
            "VISLENGTH": 20, "HEIGHT": 1, "FORMAT": "CHAR", "INPUT_FLD": "X"}))
    flow = [part for ln in (spec.get("flow_logic") or "").splitlines()
            for part in _wrap(ln.rstrip())]
    screen = {"header": header, "containers": containers, "fields": fields,
              "flow": flow}
    validate(screen, spec)
    return screen


FLOW_WIDTH = 72    # RPY_DYFLOW-LINE is CHAR 72


def _wrap(line: str) -> list[str]:
    """Split a long flow logic line at blanks, as a statement may span lines.

    One line over 72 characters fails the whole insert with an opaque
    CX_XSLT_DESERIALIZATION_ERROR (measured on DEV), so never send one.
    """
    if len(line) <= FLOW_WIDTH:
        return [line]
    body = line.lstrip()
    indent = line[:len(line) - len(body)]
    if body.startswith(("*", '"')):
        # Comment: every piece must stay a comment.
        lead, more, words, note = body[0] + " ", indent, body[1:].split(), ""
    else:
        code, note, quoted = body, "", False
        for i, ch in enumerate(body):
            if ch == "'":
                quoted = not quoted
            elif ch == '"' and not quoted:
                code, note = body[:i], body[i:]
                break
        # A 'quoted literal' is one word even with blanks inside.
        lead, more, words = "", indent + "  ", re.findall(r"(?:'[^']*'|\S)+", code)
    out, cur = [], []
    for w in words:
        head = (more if out else indent) + lead
        if cur and len(head + " ".join(cur + [w])) > FLOW_WIDTH:
            out.append(head + " ".join(cur))
            cur = []
        cur.append(w)
    out.append((more if out else indent) + lead + " ".join(cur))
    if note:
        out += _wrap(indent + note)
    for piece in out:
        if len(piece) > FLOW_WIDTH:
            raise ValueError(f"flow logic: a word longer than {FLOW_WIDTH} characters "
                             f"cannot be wrapped: {line.strip()!r}")
    return out


_ALIASES = {"*_ENTRY": "_--2A_ENTRY", "2_DIMENS": "_--32_DIMENS"}


def _raw(row: dict, tags: tuple, what: str) -> dict:
    """One row as given, keys = SAP column names (RPY_DYFATC / RPY_DYCATT)."""
    out = {}
    for key, value in (row or {}).items():
        tag = _ALIASES.get(str(key).upper(), str(key).upper())
        if tag not in tags:
            raise ValueError(f"{what}: attribute does not exist in SAP: {key!r}")
        out[tag] = "" if value is None else str(value)
    for key in ("TYPE", "NAME"):
        if not out.get(key) and not (key == "NAME" and out.get("TYPE") == "OKCODE"):
            raise ValueError(f"{what}: every row needs {key}")
    return out


def to_json(screen: dict) -> dict:
    """Compact form for editing: only non-empty attributes, numbers as int."""
    def slim(row):
        out = {}
        for k, v in row.items():
            if v in ("", None) or (k in NUMERIC and not int(v or 0)):
                continue
            out[{v2: k2 for k2, v2 in _ALIASES.items()}.get(k, k)] = (
                int(v) if k in NUMERIC else v)
        return out
    return {"header": slim(screen["header"]),
            "raw_containers": [slim(c) for c in screen["containers"]
                               if c.get("TYPE") != "SCREEN"],
            "raw_fields": [slim(f) for f in screen["fields"]],
            "flow_logic": "\n".join(screen["flow"]).rstrip()}


def _name(raw) -> str:
    name = (raw or "").strip().upper()
    if not _NAME.fullmatch(name):
        raise ValueError(f"invalid element name: {raw!r}")
    return name


def _template(e: dict, length: int) -> dict:
    out_only = e.get("type") == "output"
    return {"TYPE": "TEMPLATE", "TEXT": "_" * length, "LENGTH": length,
            "VISLENGTH": length, "HEIGHT": 1,
            "FORMAT": (e.get("format") or "CHAR").upper(),
            "FROM_DICT": _bool(e.get("dict")),
            "INPUT_FLD": "" if out_only or e.get("input") is False else "X",
            "OUTPUT_FLD": "X", "OUTPUTONLY": "X" if out_only else "",
            "REQU_ENTRY": "X" if e.get("required") else ""}


def _element(e: dict) -> dict:
    kind = (e.get("type") or "").lower()
    base = {"CONT_TYPE": "SCREEN", "CONT_NAME": "SCREEN", "NAME": _name(e.get("name")),
            "LINE": int(e.get("line") or 0), "COLUMN": int(e.get("column") or 0)}
    text = str(e.get("text") or "")
    if kind == "text":
        if not text:
            raise ValueError(f"{base['NAME']}: text element needs 'text'")
        stored = text.replace(" ", "_")
        return {**base, "TYPE": "TEXT", "TEXT": stored, "LENGTH": len(stored),
                "VISLENGTH": len(stored), "HEIGHT": 1, "FORMAT": "CHAR",
                "REQU_ENTRY": "N"}
    if kind in ("input", "output"):
        length = int(e.get("length") or 0)
        if length < 1:
            raise ValueError(f"{base['NAME']}: {kind} field needs 'length'")
        return {**base, **_template(e, length)}
    fcode = str(e.get("fcode") or "").upper()[:20]
    if kind == "checkbox":
        # Label sits right of the box, 2 columns more (DEMO_DYNPRO_CHECK_RADIO).
        stored = text.replace(" ", "_")
        width = len(stored) + 2 if stored else 1
        return {**base, "TYPE": "CHECK", "TEXT": stored, "LENGTH": width,
                "VISLENGTH": width, "HEIGHT": 1, "FORMAT": "CHAR",
                "INPUT_FLD": "X", "OUTPUT_FLD": "X", "PUSH_FCODE": fcode}
    if kind == "button":
        icon = str(e.get("icon") or "").strip().upper()
        if not (text or icon) or not fcode:
            raise ValueError(f"{base['NAME']}: button needs 'text' (or 'icon') "
                             f"and 'fcode'")
        stored = text.replace(" ", "_")
        # An icon takes 4 columns ahead of the text (DEMO_DYNPRO_STATUS_ICONS).
        need = len(stored) + (4 if icon else 0)
        width = max(int(e.get("length") or 0), need)
        return {**base, "TYPE": "PUSH", "TEXT": stored, "LENGTH": need,
                "VISLENGTH": width, "HEIGHT": 1, "FORMAT": "CHAR",
                "PUSH_FCODE": fcode, "ICON_NAME": icon,
                "WITH_ICON": "X" if icon else "",
                "PUSH_FTYPE": "E" if e.get("exit_command") else ""}
    if kind == "dropdown":
        # A listbox: values come from VRM_SET_VALUES in PBO; picking one fires
        # the fcode if given (DEMO_DYNPRO_DROPDOWN_LISTBOX).
        length = int(e.get("length") or 0)
        if length < 1:
            raise ValueError(f"{base['NAME']}: dropdown needs 'length'")
        row = {**base, **_template({**e, "type": "input"}, length)}
        row.update(DROPDOWN="L", PUSH_FCODE=fcode,
                   VISLENGTH=max(int(e.get("visible_length") or 0), length + 2))
        return row
    if kind == "icon":
        # Output field showing an icon (+ text) set in PBO, e.g. via ICON_CREATE.
        length = int(e.get("length") or 0) or 4
        row = {**base, **_template({**e, "type": "output"}, length)}
        row.update(WITH_ICON="X", OUTPUTONLY="",
                   VISLENGTH=max(int(e.get("visible_length") or 0), 4))
        return row
    if kind == "frame":
        width, height = int(e.get("length") or 0), int(e.get("height") or 0)
        if width < 4 or height < 3:
            raise ValueError(f"{base['NAME']}: frame needs length >= 4 and height >= 3")
        stored = text.replace(" ", "_")
        return {**base, "TYPE": "FRAME", "TEXT": stored,
                "LENGTH": len(stored) or 1, "VISLENGTH": width,
                "HEIGHT": height, "FORMAT": "CHAR"}
    raise ValueError(f"unsupported element type: {kind!r} (text/input/output/"
                     f"checkbox/button/dropdown/icon/frame; for radio use "
                     f"radio_groups)")


def _radio_group(g: dict) -> tuple[dict, list[dict]]:
    """Buttons stacked downward from (line, column), one RADIOGROUP container
    around them (DEMO_DYNPRO_CHECK_RADIO). Picking one fires fcode if given."""
    buttons = g.get("buttons") or []
    if len(buttons) < 2:
        raise ValueError("radio group needs at least 2 buttons")
    top, left = int(g.get("line") or 0), int(g.get("column") or 0)
    names = [_name(b.get("name")) for b in buttons]
    group = _name(g.get("name") or f"%A_{names[0]}")
    texts = [str(b.get("text") or n).replace(" ", "_")
             for b, n in zip(buttons, names)]
    width = max(len(t) for t in texts) + 2
    fcode = str(g.get("fcode") or "").upper()[:20]
    container = {"TYPE": "RADIOGROUP", "NAME": group, "ELEMENT_OF": "SCREEN",
                 "LINE": top, "COLUMN": left, "LENGTH": width,
                 "HEIGHT": len(buttons)}
    fields = [{"CONT_TYPE": "RADIOGROUP", "CONT_NAME": group, "TYPE": "RADIO",
               "NAME": n, "TEXT": t, "LINE": top + i, "COLUMN": left,
               "LENGTH": width, "VISLENGTH": width, "HEIGHT": 1,
               "FORMAT": "CHAR", "INPUT_FLD": "X", "OUTPUT_FLD": "X",
               "PUSH_FCODE": fcode}
              for i, (n, t) in enumerate(zip(names, texts))]
    return container, fields


def _table(tc: dict) -> tuple[dict, list[dict]]:
    name = _name(tc.get("name"))
    sel = tc.get("selection_field")
    container = {"TYPE": "TABLE_CTRL", "NAME": name, "ELEMENT_OF": "SCREEN",
                 "LINE": int(tc.get("line") or 0),
                 "COLUMN": int(tc.get("column") or 0),
                 "LENGTH": int(tc.get("length") or 0),
                 "HEIGHT": int(tc.get("height") or 0),
                 "C_RESIZE_V": "X", "C_RESIZE_H": "X", "C_SCROLL_V": "X",
                 "C_SCROLL_H": "X", "TC_TABTYPE": "ENTRY", "TC_SEPAR_V": "X",
                 "TC_SEPAR_H": "X", "TC_TITLE": "X" if tc.get("title") else "",
                 "TC_HEADER": "X",
                 "TC_SEL_LNS": "MULTIPLE" if sel else "NONE",
                 "TC_SEL_CLS": "NONE", "TC_LSEL_CL": "X" if sel else ""}
    base = {"CONT_TYPE": "TABLE_CTRL", "CONT_NAME": name, "LINE": 1}
    fields = []
    if tc.get("title"):
        stored = str(tc["title"]).replace(" ", "_")
        fields.append({**base, "TYPE": "TEXT", "NAME": f"{name}_TITLE"[:30],
                       "TEXT": stored, "LENGTH": len(stored),
                       "VISLENGTH": max(container["LENGTH"] - 1, len(stored)),
                       "HEIGHT": 1, "FORMAT": "CHAR", "REQU_ENTRY": "N",
                       "TC_TITLE": "X"})
    if sel:
        fields.append({**base, "TYPE": "CHECK", "NAME": _name(sel), "LENGTH": 1,
                       "VISLENGTH": 1, "HEIGHT": 1, "FORMAT": "CHAR",
                       "INPUT_FLD": "X", "OUTPUT_FLD": "X", "TC_SELCOL": "X"})
    columns = tc.get("columns") or []
    if not columns:
        raise ValueError(f"table control {name} needs at least one column")
    for i, col in enumerate(columns, 1):
        cname = _name(col.get("name"))
        length = int(col.get("length") or 0)
        if length < 1:
            raise ValueError(f"{name}: column {cname} needs 'length'")
        heading = str(col.get("heading") or cname).replace(" ", "_")
        # A dict-bound heading takes the DDIC label and drops ours (seen on
        # 758: "Price" came back as "Airfare"), so an own heading is unbound.
        # It then needs its own name: two elements named SFLIGHT-CARRID, one
        # bound and one not, fail generation ("defined differently"). The
        # heading belongs to its column by COLUMN, not by name.
        own = bool(col.get("heading")) and bool(col.get("dict"))
        fields.append({**base, "TYPE": "TEXT",
                       "NAME": f"{name}_H{i:02}"[:132] if own else cname,
                       "COLUMN": i, "TEXT": heading, "LENGTH": len(heading),
                       "VISLENGTH": length, "HEIGHT": 1, "FORMAT": "CHAR",
                       "FROM_DICT": _bool(col.get("dict") and not own),
                       "REQU_ENTRY": "N", "TC_HEADING": "X"})
        kind = "input" if col.get("input") else "output"
        fields.append({**base, "NAME": cname, "COLUMN": i,
                       **_template({**col, "type": kind}, length)})
    return container, fields


def _subscreen(area: dict, parent: str) -> dict:
    return {"TYPE": "SUBSCREEN", "NAME": _name(area.get("name")),
            "ELEMENT_OF": parent, "LINE": int(area.get("line") or 0),
            "COLUMN": int(area.get("column") or 0),
            "LENGTH": int(area.get("length") or 0),
            "HEIGHT": int(area.get("height") or 0),
            "C_LINE_MIN": 3, "C_COLN_MIN": 3,
            "C_SCROLL_V": "X", "C_SCROLL_H": "X"}


def _tabstrip(ts: dict) -> tuple[list[dict], list[dict]]:
    """Tabstrip = STRIP_CTRL + one SUBSCREEN area inside + one PUSH per tab.

    Layout copied from DEMO_DYNPRO_TABSTRIP_SERVER on 758: the area sits 2
    lines below and 1 column right of the strip, 3 smaller each way; a tab's
    COLUMN is its position and REF_FIELD names the area it shows.
    """
    name = _name(ts.get("name"))
    area = _name(ts.get("area") or f"{name}_SUB")
    top, left = int(ts.get("line") or 0), int(ts.get("column") or 0)
    width, height = int(ts.get("length") or 0), int(ts.get("height") or 0)
    tabs = ts.get("tabs") or []
    if not tabs:
        raise ValueError(f"tabstrip {name} needs at least one tab")
    strip = {"TYPE": "STRIP_CTRL", "NAME": name, "ELEMENT_OF": "SCREEN",
             "LINE": top, "COLUMN": left, "LENGTH": width, "HEIGHT": height,
             "C_LINE_MIN": 4, "C_COLN_MIN": 7}
    inner = _subscreen({"name": area, "line": top + 2, "column": left + 1,
                        "length": width - 3, "height": height - 3}, name)
    fields = []
    for i, tab in enumerate(tabs, 1):
        text = str(tab.get("text") or "")
        fcode = str(tab.get("fcode") or tab.get("name") or "").upper()
        if not text or not fcode:
            raise ValueError(f"tabstrip {name}: tab {i} needs 'text' and 'fcode'")
        stored = text.replace(" ", "_")
        fields.append({"CONT_TYPE": "STRIP_CTRL", "CONT_NAME": name,
                       "TYPE": "PUSH", "NAME": _name(tab.get("name") or fcode),
                       "TEXT": stored, "LINE": 1, "COLUMN": i,
                       "LENGTH": len(stored), "VISLENGTH": len(stored),
                       "HEIGHT": 1, "FORMAT": "CHAR", "REQU_ENTRY": "N",
                       "PUSH_FCODE": fcode[:20], "REF_FIELD": area})
    return [strip, inner], fields


def validate(screen: dict, spec: dict | None = None) -> None:
    """Chặn trước những gì SAP sẽ từ chối, kèm vị trí cụ thể."""
    head = screen["header"]
    lines, cols = _num(head, "LINES"), _num(head, "COLUMNS")
    if not (1 <= lines <= 200 and 1 <= cols <= 255):
        raise ValueError(f"invalid screen size {lines}x{cols}")
    taken: dict[tuple[int, int], str] = {}

    def claim(name, top, left, width, height=1):
        if top < 1 or left < 1 or top + height - 1 > lines \
                or left + width - 1 > cols:
            raise ValueError(f"{name} at {top},{left} (width {width}, height "
                             f"{height}) does not fit in screen {lines}x{cols}")
        for r in range(top, top + height):
            for c in range(left, left + width):
                if (r, c) in taken:
                    raise ValueError(f"{name} overlaps {taken[(r, c)]} at "
                                     f"line {r}, column {c}")
                taken[(r, c)] = name

    for c in screen["containers"]:
        if c["TYPE"] == "TABLE_CTRL":
            claim(c["NAME"], _num(c, "LINE"), _num(c, "COLUMN"),
                  _num(c, "LENGTH"), _num(c, "HEIGHT"))
            inside = [f for f in screen["fields"] if f["CONT_NAME"] == c["NAME"]
                      and f["TYPE"] == "TEMPLATE"]
            need = sum(_num(f, "VISLENGTH") + 1 for f in inside) + 3
            if need > _num(c, "LENGTH"):
                raise ValueError(f"table control {c['NAME']} is "
                                 f"{_num(c, 'LENGTH')} wide but its columns need {need}")
            if _num(c, "HEIGHT") < 4:
                raise ValueError(f"table control {c['NAME']} must be at least 4 lines high")
            # SAP's own demos use both forms: LOOP WITH CONTROL tc in PBO and
            # PAI (TABCONT_LOOP), or LOOP AT itab ... WITH CONTROL tc in PBO
            # and a bare LOOP AT itab in PAI (TABCONT_LOOP_AT).
            pbo, _, pai = "\n".join(screen["flow"]).upper().partition(
                "PROCESS AFTER INPUT")
            if not re.search(rf"WITH\s+CONTROL\s+{re.escape(c['NAME'])}\b", pbo) \
                    or not re.search(r"^\s*LOOP\b", pai, re.MULTILINE):
                raise ValueError(
                    f"flow logic needs LOOP ... WITH CONTROL {c['NAME']} in "
                    f"PROCESS BEFORE OUTPUT and a LOOP in PROCESS AFTER INPUT")
    for c in screen["containers"]:
        if c["TYPE"] in ("STRIP_CTRL", "CUST_CTRL") or (
                c["TYPE"] == "SUBSCREEN" and c["ELEMENT_OF"] == "SCREEN"):
            claim(c["NAME"], _num(c, "LINE"), _num(c, "COLUMN"),
                  _num(c, "LENGTH"), _num(c, "HEIGHT"))
        if c["TYPE"] == "STRIP_CTRL" and (_num(c, "HEIGHT") < 5
                                          or _num(c, "LENGTH") < 10):
            raise ValueError(f"tabstrip {c['NAME']} is too small (needs height >= 5, width >= 10)")
        if c["TYPE"] == "SUBSCREEN":
            # Chained form counts too: CALL SUBSCREEN: area1 ..., area2 ...
            flow = "\n".join(screen["flow"]).upper()
            uses = re.findall(rf"\b{re.escape(c['NAME'])}\b", flow)
            if "CALL SUBSCREEN" not in re.sub(r"\s+", " ", flow) or len(uses) < 2:
                raise ValueError(
                    f"flow logic must have CALL SUBSCREEN {c['NAME']} in PBO "
                    f"(... INCLUDING sy-repid <screen number variable>) and in PAI")
    for f in screen["fields"]:
        if f["CONT_TYPE"] not in ("SCREEN", "RADIOGROUP") or f["TYPE"] == "OKCODE":
            continue
        if f["TYPE"] == "FRAME":
            # A frame encloses other elements: check it fits, never overlap.
            top, left = _num(f, "LINE"), _num(f, "COLUMN")
            if top < 1 or left < 1 or top + _num(f, "HEIGHT") - 1 > lines \
                    or left + _num(f, "VISLENGTH") - 1 > cols:
                raise ValueError(f"frame {f['NAME']} does not fit in screen {lines}x{cols}")
            continue
        claim(f["NAME"], _num(f, "LINE"), _num(f, "COLUMN"),
              _num(f, "VISLENGTH"))
    flow = "\n".join(screen["flow"]).upper()
    if "PROCESS BEFORE OUTPUT" not in flow or "PROCESS AFTER INPUT" not in flow:
        raise ValueError("flow logic needs both PROCESS BEFORE OUTPUT and "
                         "PROCESS AFTER INPUT")


_VAR_FIELDS = ("TEMPLATE", "CHECK", "RADIO", "OKCODE")
_DECL = re.compile(r"\s*(DATA|CLASS-DATA|STATICS|CONSTANTS|PARAMETERS?|SELECT-OPTIONS|"
                   r"RANGES|TABLES)\b")
_INCLUDE = re.compile(r"\s*INCLUDE\s+([A-Z0-9_/]+)(?:\s+IF\s+FOUND)?\s*$")


def undeclared_fields(session: AdtSession, screen: dict) -> list[str] | None:
    """Non-dictionary screen fields with no global declaration in the program.

    shortcut: scans the source of the program and its INCLUDEs for any
    DATA/PARAMETERS/TABLES/... statement naming the field; a local declaration
    also counts, macros are not expanded. None = source not readable (e.g. a
    function group SAPL... program), so nothing was checked.
    """
    from . import source
    names = {f["NAME"].split("-")[0] for f in screen["fields"]
             if f["TYPE"] in _VAR_FIELDS and f.get("FROM_DICT") != "X"
             and f["NAME"][:1] not in ("%", "*", "")}
    if not names:
        return []
    declared, todo, seen = set(), [("PROG", screen["header"]["PROGRAM"])], set()
    while todo:
        kind, name = todo.pop()
        if name in seen:
            continue
        seen.add(name)
        try:
            text = source.get_source(session, kind, name)
        except Exception:  # noqa: BLE001 — unreadable: do not guess
            return None
        code = "\n".join(ln.split('"')[0] for ln in text.upper().splitlines()
                         if not ln.startswith("*"))
        for stmt in code.split("."):
            if _DECL.match(stmt):
                declared.update(re.findall(r"[A-Z_/][A-Z0-9_/]*", stmt))
            elif (inc := _INCLUDE.match(stmt)) and inc.group(1) not in ("TYPE", "STRUCTURE"):
                todo.append(("INCL", inc.group(1)))
    return sorted(names - declared)


def to_xml(screen: dict) -> bytes:
    def block(tag, row_tag, rows, tags):
        inner = "".join(f"<{row_tag}>" + "".join(
            f"<{t}>{escape(r.get(t, ''))}</{t}>" for t in tags) + f"</{row_tag}>"
            for r in rows)
        return f"<{tag}>{inner}</{tag}>"
    head = "".join(f"<{t}>{escape(screen['header'].get(t, ''))}</{t}>"
                   for t in HEAD_TAGS)
    flow = "".join(f"<RPY_DYFLOW><LINE>{escape(line)}</LINE></RPY_DYFLOW>"
                   for line in screen["flow"])
    return ('<?xml version="1.0" encoding="utf-8"?>'
            '<asx:abap version="1.0" xmlns:asx="http://www.sap.com/abapxml">'
            f"<asx:values><HEADER>{head}</HEADER>"
            + block("CONTAINERS", "RPY_DYCATT", screen["containers"], CONT_TAGS)
            + block("FIELDS", "RPY_DYFATC", screen["fields"], FIELD_TAGS)
            + f"<FLOW>{flow}</FLOW></asx:values></asx:abap>").encode("utf-8")


def insert(session: AdtSession, screen: dict, transport: str = "",
           timeout: float | None = None, replace: bool = False) -> None:
    values = {"CORR": transport.strip().upper()} if transport.strip() else {}
    if replace:
        values["REPLACE"] = "X"
    body = runner.run_action(session, "SCREEN_INSERT", values,
                             payload=to_xml(screen), timeout=timeout)
    if body.strip() != runner.OUT_OK:
        raise ValueError(f"unrecognized output: {body[:200]}")
