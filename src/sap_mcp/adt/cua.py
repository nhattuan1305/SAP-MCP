# src/sap_mcp/adt/cua.py
"""GUI status và title (CUA) của một program: đọc, và thêm status mới.

ADT REST không có endpoint cho CUA, nên đi qua ZCL_MCP_RUNNER (ACTION
CUA_READ / CUA_WRITE) với RS_CUA_INTERNAL_FETCH / RS_CUA_INTERNAL_WRITE.
FM ghi chỉ nhận TOÀN BỘ giao diện của program (mọi status, function, menu,
phím, title), nên: đọc hết → gộp status mới vào ở đây → ghi lại hết.

Mô hình, đọc từ DEMO_DYNPRO_GUI_STATUS trên NW 758:
- STA: một status trỏ tới bộ phím PFKCODE, toolbar BUTCODE, menu ACTCODE.
- PFK: phím → function (03 = F3 Back, 15 = Shift+F3 Exit, 12 = F12 Cancel;
  nút toolbar cần một phím trống: F5–F9, Shift/Ctrl+F1–F12; 71+ SAP giữ).
- BUT: nút trên application toolbar, trỏ tới một số phím của PFK.
- FUN: function với chữ, icon (TEXT_NAME = tên icon, ICON_ID = '@0W@').
- STAF: function nào bật trong status nào. TIT: title (SET TITLEBAR).
- ADM: số đếm mã đã dùng cho menu bar/menu/bộ phím.
"""
import base64
import re
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

from ..transport.session import AdtSession
from . import query, runner

ROW_TAGS = {"STA": "RSMPE_STAT", "FUN": "RSMPE_FUNT", "MEN": "RSMPE_MEN",
            "MTX": "RSMPE_MNLT", "ACT": "RSMPE_ACT", "BUT": "RSMPE_BUT",
            "PFK": "RSMPE_PFK", "SET": "RSMPE_STAF", "DOC": "RSMPE_ATRT",
            "TIT": "RSMPE_TITT", "BIV": "RSMPE_BUTS"}
TABLES = {  # table tag in the asXML → its columns, in RS_CUA_INTERNAL_* order
    "STA": ("CODE", "MODAL", "ACTCODE", "PFKCODE", "BUTCODE", "INT_NOTE",
            "CTXCODE"),
    "FUN": ("CODE", "TEXTNO", "TYPE", "MODIF", "TEXT_TYPE", "TEXT_NAME",
            "ICON_ID", "FUN_TEXT", "ICON_TEXT", "INFO_TEXT", "PATH",
            "SFW_SWITCHID", "SFW_SHOWHIDE", "USAGE"),
    "MEN": ("CODE", "NO", "REF_TYPE", "REF_CODE", "REF_NO"),
    "MTX": ("CODE", "TEXT_TYPE", "TEXT_NAME", "INC_PROG", "INC_STATUS",
            "SFW_SWITCHID", "SFW_SHOWHIDE", "TEXT", "PATH", "INT_NOTE"),
    "ACT": ("CODE", "NO", "MENUCODE"),
    "BUT": ("PFK_CODE", "CODE", "NO", "PFNO"),
    "PFK": ("CODE", "PFNO", "FUNCODE", "FUNNO"),
    "SET": ("STATUS", "FUNCTION", "ACTIVE_VIEW"),
    "DOC": ("OBJ_TYPE", "OBJ_CODE", "SUB_CODE", "MODAL", "NORM", "INT_NOTE"),
    "TIT": ("CODE", "TEXT"),
    "BIV": ("OBJ_CODE", "SUB_CODE", "FCODE"),
}
ADM_TAGS = ("ACTCODE", "MENCODE", "PFKCODE", "DEFAULTACT", "DEFAULTPFK",
            "MOD_LANGU")
# Standard keys of a dialog status (SE41 "Standard toolbar").
KEYS = {"back": "03", "exit": "15", "cancel": "12", "save": "11"}
# Keys a toolbar button may take: F5–F9, then Shift/Ctrl/Ctrl+Shift+F1–F12.
# 71+ are SAP's own (71 Find, 80–84 paging, 86 Print): a button there is hidden.
FREE_KEYS = [f"{n:02}" for n in (*range(5, 10), *range(13, 49))]
_CODE = re.compile(r"[A-Z0-9_%/]{1,20}")
_PROG = re.compile(r"[A-Z_/][A-Z0-9_/]{0,39}")


def _prog(program: str) -> str:
    prog = (program or "").strip().upper()
    if not _PROG.fullmatch(prog):
        raise ValueError(f"invalid program name: {program!r}")
    return prog


def _code(raw, what: str) -> str:
    code = str(raw or "").strip().upper()
    if not _CODE.fullmatch(code):
        raise ValueError(f"invalid {what}: {raw!r} (max 20 characters A-Z0-9_)")
    return code


# --- read ------------------------------------------------------------------

def parse(xml: bytes) -> dict:
    values = ET.fromstring(xml)[0]
    out = {"ADM": {}}
    for sec in values:
        if sec.tag == "ADM":
            out["ADM"] = {c.tag: (c.text or "") for c in sec}
        else:
            out[sec.tag] = [{c.tag: (c.text or "") for c in row} for row in sec]
    for tag in TABLES:
        out.setdefault(tag, [])
    return out


def read(session: AdtSession, program: str, timeout: float | None = None) -> dict:
    body = runner.run_action(session, "CUA_READ", {"PROG": _prog(program)},
                             timeout=timeout)
    lines = body.splitlines()
    if not lines or lines[0].strip() != runner.OUT_SCREEN:
        raise ValueError(f"unrecognized output: {body[:200]}")
    return parse(base64.b64decode("".join(lines[1:])))


def render(cua: dict, program: str, status: str = "") -> str:
    """Status (hoặc mọi status) thành chữ: phím, toolbar, menu, title."""
    funs = {}
    for f in cua["FUN"]:
        funs.setdefault(f["CODE"], f)

    def label(code: str) -> str:
        f = funs.get(code, {})
        icon = f" {f['TEXT_NAME']}" if f.get("TEXT_NAME", "").startswith("ICON_") else ""
        return f"{code} \"{f.get('FUN_TEXT', '')}\"{icon}"

    wanted = [s for s in cua["STA"] if not status or s["CODE"] == status.upper()]
    if not cua["STA"]:
        return f"{program.upper()} has no GUI status yet."
    if not wanted:
        names = ", ".join(s["CODE"] for s in cua["STA"]) or "(none)"
        return f"{program.upper()}: no status {status.upper()}. Available: {names}"
    out = [f"GUI of {program.upper()}"]
    for st in wanted:
        out.append(f"\nStatus {st['CODE']} (type {st['MODAL'] or 'D'})"
                   f"{' — ' + st['INT_NOTE'] if st['INT_NOTE'] else ''}")
        keys = {p["PFNO"]: p["FUNCODE"] for p in cua["PFK"]
                if p["CODE"] == st["PFKCODE"]}
        buttons = sorted((b for b in cua["BUT"] if b["PFK_CODE"] == st["PFKCODE"]
                          and b["CODE"] == st["BUTCODE"]), key=lambda b: b["NO"])
        if buttons:
            out.append("  Toolbar: " + " | ".join(
                label(keys.get(b["PFNO"], "?")) for b in buttons))
        std = [f"{name}={keys[no]}" for name, no in
               (("F3", "03"), ("Shift+F3", "15"), ("F12", "12"), ("Ctrl+S", "11"))
               if no in keys]
        if std:
            out.append("  Standard keys: " + ", ".join(std))
        others = [f"{no}→{label(fc)}" for no, fc in sorted(keys.items())
                  if no not in ("03", "15", "12", "11")]
        if others:
            out.append("  Other keys: " + ", ".join(others))
        menus = [a["MENUCODE"] for a in sorted(cua["ACT"], key=lambda a: a["NO"])
                 if a["CODE"] == st["ACTCODE"]]
        texts = {m["CODE"]: m["TEXT"] for m in cua["MTX"]}
        for code in menus:
            items = [m["REF_CODE"] for m in sorted(cua["MEN"], key=lambda m: m["NO"])
                     if m["CODE"] == code and m["REF_TYPE"] == "F"]
            out.append(f"  Menu {texts.get(code, code)}: {', '.join(items) or '(empty)'}")
        active = [s["FUNCTION"] for s in cua["SET"] if s["STATUS"] == st["CODE"]]
        out.append(f"  Active functions ({len(active)}): {', '.join(active)}")
    if cua["TIT"]:
        out.append("\nTitle: " + "; ".join(f"{t['CODE']} \"{t['TEXT']}\""
                                         for t in cua["TIT"]))
    return "\n".join(out)


# --- add a status ----------------------------------------------------------

def _next(counter: str, width: int) -> str:
    return str(int(counter or 0) + 1).zfill(width)


def drop_status(cua: dict, status: str) -> dict:
    """Bản giao diện bỏ status này cùng bộ phím, toolbar, menu bar chỉ nó dùng."""
    import copy
    new = copy.deepcopy(cua)
    status = _code(status, "status name")
    old = next((s for s in new["STA"] if s["CODE"] == status), None)
    if old is None:
        return new
    new["STA"] = [s for s in new["STA"] if s["CODE"] != status]
    new["SET"] = [r for r in new["SET"] if r["STATUS"] != status]
    pfk = {old.get("PFKCODE", "")} - {s.get("PFKCODE", "") for s in new["STA"]}
    act = {old.get("ACTCODE", "")} - {s.get("ACTCODE", "") for s in new["STA"]}
    menus = {a["MENUCODE"] for a in new["ACT"] if a["CODE"] in act}
    new["ACT"] = [a for a in new["ACT"] if a["CODE"] not in act]
    menus -= {a["MENUCODE"] for a in new["ACT"]} | {
        m.get("REF_CODE") for m in new["MEN"]
        if m.get("REF_TYPE") == "M" and m["CODE"] not in menus}
    new["MEN"] = [m for m in new["MEN"] if m["CODE"] not in menus]
    new["MTX"] = [m for m in new["MTX"] if m["CODE"] not in menus]
    new["PFK"] = [p for p in new["PFK"] if p["CODE"] not in pfk]
    new["BUT"] = [b for b in new["BUT"] if b["PFK_CODE"] not in pfk]
    new["BIV"] = [b for b in new["BIV"] if b.get("OBJ_CODE") not in pfk]
    owned = {"A": act, "P": pfk, "B": pfk}      # codes of other types may clash
    new["DOC"] = [d for d in new["DOC"]
                  if d.get("OBJ_CODE") not in owned.get(d.get("OBJ_TYPE"), ())]
    return new


def add_status(cua: dict, spec: dict, icons: dict[str, str]) -> dict:
    """Gộp một status mới (và title) vào giao diện đã đọc; trả bản mới.

    spec = {status, description?, back?, exit?, cancel?, save? (fcode cho
    phím chuẩn; mặc định BACK/EXIT/CANCEL), buttons: [{fcode, text, icon?}],
    title_code?, title?}. icons: tên icon → mã '@xx@' (bảng ICON).
    """
    import copy
    new = copy.deepcopy(cua)
    status = _code(spec.get("status"), "status name")
    if any(s["CODE"] == status for s in new["STA"]):
        raise ValueError(f"status {status} already exists: choose another name, "
                         f"or pass replace=True to replace it")
    adm = new["ADM"]
    pfk = _next(adm.get("PFKCODE"), 6)
    act = _next(adm.get("ACTCODE"), 6)
    men = _next(adm.get("MENCODE"), 6)
    adm.update(PFKCODE=pfk, ACTCODE=act, MENCODE=men)
    known = {f["CODE"] for f in new["FUN"]}

    def function(code, text, icon="", exit_type=False):
        if code in known:
            return
        known.add(code)
        icon = (icon or "").strip().upper()
        if icon and icon not in icons:
            raise ValueError(f"icon {icon} not found in table ICON")
        new["FUN"].append({"CODE": code, "TEXTNO": "001",
                           "TYPE": "E" if exit_type else "", "TEXT_TYPE": "S",
                           "TEXT_NAME": icon, "ICON_ID": icons.get(icon, ""),
                           "FUN_TEXT": text[:40],
                           "ICON_TEXT": text[:40] if icon else ""})

    keys = []
    defaults = {"back": ("BACK", "Back"), "exit": ("EXIT", "Exit"),
                "cancel": ("CANCEL", "Cancel"), "save": ("", "Save")}
    for name, (default, text) in defaults.items():
        code = spec.get(name, default)
        if not code:
            continue
        code = _code(code, f"function for key {name}")
        function(code, text, exit_type=name in ("exit", "cancel"))
        keys.append((KEYS[name], code))
    if len(spec.get("buttons") or []) > 35:
        raise ValueError("application toolbar allows at most 35 buttons")
    used = {k for k, _ in keys}
    free = [n for n in FREE_KEYS if n not in used]
    buttons = []
    for i, b in enumerate(spec.get("buttons") or [], 1):
        code = _code(b.get("fcode"), f"fcode of button {i}")
        text = str(b.get("text") or code)
        function(code, text, b.get("icon", ""))
        keys.append((free[0], code))
        buttons.append(free.pop(0))
    new["PFK"] += [{"CODE": pfk, "PFNO": no, "FUNCODE": code, "FUNNO": "001"}
                   for no, code in keys]
    new["BUT"] += [{"PFK_CODE": pfk, "CODE": "0001", "NO": f"{n:02}", "PFNO": no}
                   for n, no in enumerate(buttons, 1)]
    # A one-menu menu bar with every function: SE41 refuses a dialog status
    # without a menu bar, and the menu makes the buttons reachable by keyboard.
    new["ACT"].append({"CODE": act, "NO": "01", "MENUCODE": men})
    new["MTX"].append({"CODE": men, "TEXT_TYPE": "S",
                       "TEXT": str(spec.get("menu") or "Edit")[:40]})
    new["MEN"] += [{"CODE": men, "NO": f"{n:02}", "REF_TYPE": "F",
                    "REF_CODE": code, "REF_NO": "001"}
                   for n, (_, code) in enumerate(keys, 1)]
    note = str(spec.get("description") or status)[:60]
    new["STA"].append({"CODE": status, "MODAL": "D", "ACTCODE": act,
                       "PFKCODE": pfk, "BUTCODE": "0001" if buttons else "",
                       "INT_NOTE": note})
    new["SET"] += [{"STATUS": status, "FUNCTION": code} for _, code in keys]
    new["DOC"] += [{"OBJ_TYPE": "A", "OBJ_CODE": act, "MODAL": "D", "INT_NOTE": note},
                   {"OBJ_TYPE": "P", "OBJ_CODE": pfk, "MODAL": "D", "INT_NOTE": note}]
    if buttons:
        new["DOC"].append({"OBJ_TYPE": "B", "OBJ_CODE": pfk, "SUB_CODE": "0001",
                           "MODAL": "D", "INT_NOTE": note})
    if spec.get("title"):
        code = _code(spec.get("title_code") or status, "title code")
        new["TIT"] = [t for t in new["TIT"] if t["CODE"] != code]
        new["TIT"].append({"CODE": code, "TEXT": str(spec["title"])[:60]})
    return new


def to_xml(cua: dict) -> bytes:
    adm = "".join(f"<{t}>{escape(cua['ADM'].get(t, ''))}</{t}>" for t in ADM_TAGS)
    body = "".join(
        f"<{tag}>" + "".join(
            f"<{ROW_TAGS[tag]}>" + "".join(
                f"<{c}>{escape(str(r.get(c, '')))}</{c}>" for c in cols)
            + f"</{ROW_TAGS[tag]}>"
            for r in cua.get(tag, [])) + f"</{tag}>"
        for tag, cols in TABLES.items())
    return ('<?xml version="1.0" encoding="utf-8"?>'
            '<asx:abap version="1.0" xmlns:asx="http://www.sap.com/abapxml">'
            f"<asx:values><ADM>{adm}</ADM>{body}</asx:values></asx:abap>"
            ).encode("utf-8")


def icon_ids(session: AdtSession, names: list[str]) -> dict[str, str]:
    wanted = sorted({n.strip().upper() for n in names if n and n.strip()})
    if not wanted:
        return {}
    for n in wanted:
        if not re.fullmatch(r"ICON_[A-Z0-9_]{1,40}", n):
            raise ValueError(f"invalid icon name: {n!r}")
    lit = ", ".join(f"'{n}'" for n in wanted)
    rows = query.run_query(session, f"SELECT name, id FROM icon WHERE name IN "
                                    f"( {lit} )", query.MAX_ROWS)["rows"]
    return {r[0]: r[1] for r in rows}


def write(session: AdtSession, program: str, cua: dict,
          timeout: float | None = None) -> None:
    body = runner.run_action(session, "CUA_WRITE", {"PROG": _prog(program)},
                             payload=to_xml(cua), timeout=timeout)
    if body.strip() != runner.OUT_OK:
        raise ValueError(f"unrecognized output: {body[:200]}")
