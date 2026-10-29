# src/sap_mcp/adt/debugger.py
"""Giao thức ABAP debugger qua ADT REST.

MỌI lời gọi sau listen phải stateful=True. Đo trên NW 758: không stateful thì
getStack và getVariables trả 404, stepOver trả 400; bật stateful thì cả ba
trả 200. Đây chính là thứ vibing-steampunk tưởng là "REST không làm được" và
phải cài plugin ABAP để thay thế.
"""
import hashlib
import re
import urllib.parse
from xml.sax.saxutils import quoteattr

from ..transport.errors import AdtError
from ..transport.session import DISCOVERY, AdtSession
from . import uri as uri_mod
from .xmlutil import attrs, iter_named, localname, parse

BASE = f"{uri_mod.ADT}/debugger"
BREAKPOINTS = f"{BASE}/breakpoints"
LISTENERS = f"{BASE}/listeners"
STACK = f"{BASE}/stack"
WATCHPOINTS = f"{BASE}/watchpoints"

IDE_ID = "sap-mcp"

# Content type riêng cho getVariables; SAP đòi Accept trùng Content-Type.
VARIABLES_CT = ("application/vnd.sap.as+xml;charset=UTF-8;"
                "dataname=com.sap.adt.debugger.Variables")

STEP_TYPES = ("stepInto", "stepOver", "stepReturn", "stepContinue",
              "stepRunToLine", "stepJumpToLine")


def terminal_id(username: str) -> str:
    """ID terminal tất định theo user.

    Phải tất định: SAP gắn breakpoint external vào (user, terminalId, ideId).
    Nếu ID đổi mỗi lần khởi động, breakpoint cũ thành mồ côi — không xoá được
    mà vẫn bẫy debugger của người dùng thật.
    """
    digest = hashlib.sha1(username.strip().upper().encode("utf-8")).hexdigest()
    return f"sapmcp-{digest[:12]}"


def _breakpoint_element(bp: dict, client_id: int = 0) -> str:
    kind = (bp.get("kind") or "line").strip().lower()
    # SAP echoes clientId on its row (measured on 758): that, not the row
    # order, is how a returned id is matched to the breakpoint sent.
    head = f'<breakpoint clientId="{int(client_id)}"'
    if kind == "line":
        target = (bp.get("uri") or "").strip()
        if not target:
            raise ValueError("breakpoint kind='line' requires 'uri'")
        line = bp.get("line")
        if line:
            target = f"{target}#start={int(line)}"
        out = f'{head} kind="line" enabled="true" adtcore:uri={quoteattr(target)}'
        condition = (bp.get("condition") or "").strip()
        if condition:
            out += f' condition={quoteattr(condition)}'
        return out + "/>"
    if kind == "exception":
        cls = (bp.get("exception") or "").strip()
        if not cls:
            raise ValueError("breakpoint kind='exception' requires 'exception'")
        return (f'{head} kind="exception" enabled="true" '
                f'exceptionClass={quoteattr(cls.upper())}/>')
    if kind == "statement":
        stmt = (bp.get("statement") or "").strip()
        if not stmt:
            raise ValueError("breakpoint kind='statement' requires 'statement'")
        return (f'{head} kind="statement" enabled="true" '
                f'statement={quoteattr(stmt.upper())}/>')
    if kind == "message":
        msg_id = (bp.get("msg_id") or "").strip().upper()
        msg_ty = (bp.get("msg_type") or "").strip().upper()
        if not msg_id or not msg_ty:
            raise ValueError("breakpoint kind='message' requires msg_id "
                             "and msg_type (E/W/I/S/A/X)")
        return (f'{head} kind="message" enabled="true" '
                f'msgId={quoteattr(msg_id)} '
                f'msgNo={quoteattr((bp.get("msg_no") or "").strip())} '
                f'msgTy={quoteattr(msg_ty)}/>')
    raise ValueError(f"unsupported kind: {kind!r} "
                     f"(use line/statement/exception/message)")


def build_breakpoints_body(breakpoints: list[dict], user: str,
                           terminal: str, ide: str = IDE_ID) -> str:
    """Payload POST /debugger/breakpoints. clientId = vị trí trong danh sách."""
    inner = "".join(_breakpoint_element(bp, i)
                    for i, bp in enumerate(breakpoints))
    return ('<?xml version="1.0" encoding="UTF-8"?>'
            '<dbg:breakpoints xmlns:dbg="http://www.sap.com/adt/debugger" '
            'xmlns:adtcore="http://www.sap.com/adt/core" '
            'debuggingMode="user" scope="external" '
            f'requestUser={quoteattr(user.upper())} '
            f'terminalId={quoteattr(terminal)} ideId={quoteattr(ide)}>'
            f'{inner}</dbg:breakpoints>')


def _identity(session: AdtSession) -> dict:
    user = session.system.username.upper()
    return {"scope": "external", "debuggingMode": "user", "requestUser": user,
            "terminalId": terminal_id(user), "ideId": IDE_ID}


def parse_breakpoints(data: bytes) -> list[dict]:
    out = []
    for el in iter_named(data, "breakpoint"):
        a = attrs(el)
        out.append({"id": a.get("id", ""), "uri": a.get("uri", ""),
                    "kind": a.get("kind", ""),
                    "client": a.get("clientId", ""),
                    "error": a.get("errorMessage", "")})
    return out


def set_breakpoints(session: AdtSession, breakpoints: list[dict]) -> list[dict]:
    """Đặt breakpoint external. Ném AdtError nếu SAP từ chối bất kỳ cái nào.

    SAP trả HTTP 200 kể cả khi thất bại — lỗi nằm ở thuộc tính errorMessage.
    Đây là ngoại lệ của mô hình lỗi trong dự án, nên phải đọc body.
    """
    if not breakpoints:
        raise ValueError("at least one breakpoint is required")
    user = session.system.username.upper()
    body = build_breakpoints_body(breakpoints, user, terminal_id(user))
    resp = session.post(BREAKPOINTS, body=body, content_type="application/xml",
                        action="setting breakpoint")
    rows = parse_breakpoints(resp.content)
    failed = [r["error"] for r in rows if r["error"]]
    if failed:
        raise AdtError(resp.status_code, "", "; ".join(failed),
                       session.system.name, "setting breakpoint")
    return rows


def delete_breakpoint(session: AdtSession, breakpoint_id: str) -> None:
    """Xoá một breakpoint theo id do set_breakpoints trả về."""
    ident = (breakpoint_id or "").strip()
    if not ident:
        raise ValueError("breakpoint id is missing")
    path = f"{BREAKPOINTS}/{urllib.parse.quote(ident, safe='')}"
    session.request("DELETE", path, params=_identity(session),
                    action=f"deleting breakpoint {ident[:40]}")

_START = re.compile(r"#start=(\d+)")


def _fields(data: bytes) -> dict:
    """Các phần tử con dạng <TEN>giá trị</TEN> của payload asx:abap."""
    root = parse(data)
    if root is None:
        return {}
    out = {}
    for el in root.iter():
        if len(el) == 0 and el.text is not None:
            out[localname(el.tag).upper()] = el.text.strip()
    return out


def parse_debuggee(data: bytes) -> dict | None:
    """Debuggee đã bị bắt, hoặc None nếu payload rỗng (listener hết giờ)."""
    if not data.strip():
        return None
    f = _fields(data)
    ident = f.get("DEBUGGEE_ID", "")
    if not ident:
        return None
    target = f.get("URI", "")
    # Số dòng LẤY TỪ URI: LINE_CURR là toạ độ include, không phải dòng nguồn.
    m = _START.search(target)
    return {"id": ident,
            "user": f.get("DEBUGGEE_USER", ""),
            "name": f.get("NAME", ""),
            "type": f.get("TYPE", ""),
            "uri": target,
            "line": int(m.group(1)) if m else 0,
            "program": f.get("PRG_CURR", ""),
            "attachable": f.get("IS_ATTACH_IMPOSSIBLE", "false").lower() != "true"}


def listen(session: AdtSession, seconds: int = 30) -> dict | None:
    """Chờ một debuggee dừng ở breakpoint. None nếu hết giờ.

    Long-poll: SAP giữ request tới `seconds` rồi trả body rỗng nếu không có ai.
    Timeout HTTP phải rộng hơn để httpx không cắt trước SAP.
    """
    user = session.system.username.upper()
    resp = session.post(LISTENERS, accept="application/vnd.sap.as+xml",
                        stateful=True,
                        params={"debuggingMode": "user",
                                "terminalId": terminal_id(user),
                                "ideId": IDE_ID, "requestUser": user,
                                "timeout": str(seconds)},
                        action="waiting for debuggee", timeout=seconds + 30)
    return parse_debuggee(resp.content)


def attach(session: AdtSession, debuggee_id: str) -> None:
    """Gắn vào một debuggee đã bị bắt. Sau đây mọi lời gọi phải cùng session."""
    ident = (debuggee_id or "").strip()
    if not ident:
        raise ValueError("debuggee_id is missing")
    session.post(BASE, stateful=True,
                 params={"method": "attach", "debuggeeId": ident,
                         "dynproDebugging": "true", "debuggingMode": "user",
                         "requestUser": session.system.username.upper()},
                 action=f"attach debuggee {ident[:16]}")


def get_stack(session: AdtSession) -> list[dict]:
    """Call stack hiện tại. Số dòng lấy từ URI, không từ trường LINE."""
    resp = session.get(STACK, stateful=True,
                       params={"method": "getStack", "emode": "_",
                               "semanticURIs": "true"},
                       action="reading call stack")
    root = parse(resp.content)
    if root is None:
        return []
    out = []
    for el in root.iter():
        if localname(el.tag).upper().replace("_", "") != "STACKENTRY":
            continue
        # NW 758 trả <dbg:stack><stackEntry programName=… line=…
        # adtcore:uri=…/></dbg:stack>: dữ liệu nằm ở ATTRIBUTE, không phải ở
        # phần tử con. Đọc cả hai dạng để không phụ thuộc vào một biến thể
        # payload duy nhất.
        f = {localname(c.tag).upper(): (c.text or "").strip() for c in el}
        for key, value in attrs(el).items():
            f.setdefault(key.upper(), value)
        target = f.get("URI", "")
        m = _START.search(target)
        out.append({"program": f.get("PROGRAM") or f.get("PROGRAMNAME", ""),
                    "include": f.get("INCLUDE") or f.get("INCLUDENAME", ""),
                    "line": int(m.group(1)) if m else int(f.get("LINE") or 0),
                    "event": f.get("EVENT") or f.get("EVENTNAME", ""),
                    "event_type": f.get("EVENTTYPE", ""),
                    "uri": target})
    return out


def get_variables(session: AdtSession, names: list[str]) -> list[dict]:
    """Giá trị các biến trong phiên debug, theo tên.

    Phải nêu đích danh tên biến. '@ROOT' mà Eclipse dùng KHÔNG trả về gì
    trên NW 758 (đã đo), nên đừng hứa với agent là có đường liệt kê.
    """
    wanted = [n.strip() for n in (names or []) if n and n.strip()]
    if not wanted:
        raise ValueError("at least one variable name is required, e.g. ['LV_TOTAL']")
    inner = "".join(f"<STPDA_ADT_VARIABLE><ID>{quoteattr(n)[1:-1]}</ID>"
                    f"</STPDA_ADT_VARIABLE>" for n in wanted)
    body = ('<?xml version="1.0" encoding="UTF-8"?>'
            '<asx:abap xmlns:asx="http://www.sap.com/abapxml" version="1.0">'
            f'<asx:values><DATA>{inner}</DATA></asx:values></asx:abap>')
    resp = session.post(BASE, stateful=True, params={"method": "getVariables"},
                        body=body, content_type=VARIABLES_CT,
                        accept=VARIABLES_CT, action="reading variables")
    root = parse(resp.content)
    if root is None:
        return []
    out = []
    for el in root.iter():
        if localname(el.tag).upper() != "STPDA_ADT_VARIABLE":
            continue
        f = {localname(c.tag).upper(): (c.text or "").strip() for c in el}
        if not f.get("NAME"):
            continue
        out.append({"name": f.get("NAME", ""), "value": f.get("VALUE", ""),
                    # NW 758 gui DECLARED_TYPE_NAME; DECLARED_TYPE la ten cu, giu
                    # lam duong lui cho release khac.
                    "type": (f.get("DECLARED_TYPE_NAME")
                             or f.get("DECLARED_TYPE", "")),
                    "meta": f.get("META_TYPE", "")})
    return out


def step(session: AdtSession, step_type: str, target_uri: str = "") -> None:
    """Bước một lần trong phiên debug."""
    kind = (step_type or "").strip()
    if kind not in STEP_TYPES:
        raise ValueError(f"invalid step_type: {kind!r} "
                         f"(valid: {', '.join(STEP_TYPES)})")
    params = {"method": kind}
    if kind in ("stepRunToLine", "stepJumpToLine"):
        if not (target_uri or "").strip():
            raise ValueError(f"{kind} requires a target uri")
        params["uri"] = target_uri.strip()
    session.post(BASE, stateful=True, params=params, action=f"debug {kind}")


def set_variable(session: AdtSession, name: str, value: str) -> str:
    """Đổi giá trị một biến tại điểm đang dừng; trả giá trị SAP nhận.

    Đo trên NW 758: POST ?method=setVariableValue, giá trị nằm trong body
    dạng text. Chương trình chạy tiếp với giá trị mới (12 → 99 hiện ra ở
    output cuối cùng).
    """
    var = (name or "").strip().upper()
    if not var:
        raise ValueError("variable name is missing")
    resp = session.post(BASE, stateful=True,
                        params={"method": "setVariableValue",
                                "variableName": var},
                        body=str(value), content_type="text/plain",
                        action=f"changing value of {var}")
    return (resp.text or "").strip()


def parse_watchpoints(data: bytes) -> list[dict]:
    out = []
    for el in iter_named(data, "watchpoint"):
        a = attrs(el)
        f = {localname(c.tag): (c.text or "").strip() for c in el}
        out.append({"id": a.get("id", ""), "variable": a.get("variableName", ""),
                    "procedure": a.get("procedure", ""),
                    "condition": f.get("condition", ""),
                    "old": f.get("oldValue", ""), "current": f.get("currentValue", "")})
    return out


def set_watchpoint(session: AdtSession, variable: str,
                   condition: str = "") -> list[dict]:
    """Dừng khi biến đổi giá trị (và condition đúng); sống theo phiên debug.

    Đặt sau khi đã attach, rồi stepContinue. Trả toàn bộ watchpoint đang có.
    """
    var = (variable or "").strip().upper()
    if not var:
        raise ValueError("variable name is missing, e.g. 'LV_TOTAL'")
    session.post(WATCHPOINTS, stateful=True, accept="*/*",
                 params={"variableName": var,
                         "condition": (condition or "").strip()},
                 action=f"setting watchpoint on {var}")
    resp = session.get(WATCHPOINTS, stateful=True, accept="*/*",
                       action="reading watchpoints")
    return parse_watchpoints(resp.content)


def is_attached(session: AdtSession) -> bool:
    """True nếu phiên debug còn sống.

    Đường thả KHÔNG cho biết nó có thành công hay không qua status code, nên
    đây là cách duy nhất để xác nhận: getStack trả 404 nghĩa là đã thả thật.
    """
    resp = session.get(STACK, stateful=True,
                       params={"method": "getStack", "emode": "_"},
                       action="checking debug session", check=False)
    return resp.status_code == 200


def release(session: AdtSession) -> bool:
    """Thả debuggee bằng cách KẾT THÚC PHIÊN STATEFUL. Không bao giờ ném lỗi.

    Một request stateless bất kỳ trên đúng session này là đủ: SAP huỷ phiên
    debug, debuggee chạy trọn vẹn tới hết, và bên đang treo ở classrun nhận
    được kết quả đúng. O(1), không dump.

    Vì sao KHÔNG dùng hai cách hiển nhiên hơn (đã đo trên NW 758):

    - `stepContinue` chỉ chạy tới lần dừng KẾ TIẾP, không phải tới hết. Với
      breakpoint trong vòng lặp phải gọi đúng số vòng, và chính lời gọi làm
      chương trình kết thúc lại trả 500 vì phiên debug chết dưới chân nó.
    - `terminateDebuggee` không bao giờ trả 2xx: chưa có phiên → 404; đang
      attach → 500 và debuggee VẪN SỐNG; đã bắt chưa attach → 500 kèm dump.

    Gọi trong finally và lúc tắt server — debuggee bị bỏ treo giữ một work
    process của hệ, cùng lý do unlock() không được phép ném.
    """
    try:
        # stateful=False chính là hành động giết phiên, không phải chi tiết
        # phụ. Endpoint nào cũng được; discovery là cái rẻ nhất.
        session.get(DISCOVERY, stateful=False, action="ending debug session",
                    check=False)
        return True
    except Exception:  # noqa: BLE001
        return False
