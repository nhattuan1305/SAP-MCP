# src/sap_mcp/adt/diagnostics.py
"""Chẩn đoán runtime: short dump (ST22) và ABAP trace (SAT/ST05).

Ba thứ đã ĐO trên NW 758, ngược với những gì tài liệu và vibing-steampunk giả
định — mỗi cái đều làm hỏng tool một cách im lặng nếu làm theo:

1. Feed dump CHỈ nhận Accept `application/atom+xml;type=feed`. Gửi
   `application/atom+xml` (đúng thứ vsp gửi) bị 406.
2. `$filter` bị SAP BỎ QUA. Lọc theo user/exceptionType/program vẫn trả về
   nguyên danh sách, nên lọc phải làm ở phía Python. vsp dựng câu FQL rồi tin
   vào kết quả — tức là trả nhầm dump của người khác dưới đúng bộ lọc bạn hỏi.
3. `st05/trace/directory` KHÔNG trả danh sách trace, nó trả một URL Fiori.
   Câu SQL cụ thể lấy từ `dbAccesses` của ABAP trace, không lấy từ ST05.
"""
import html
import re
import urllib.parse

from ..transport.session import AdtSession
from . import uri as uri_mod
from .xmlutil import attrs, localname, parse

DUMPS = f"{uri_mod.ADT}/runtime/dumps"
DUMP = f"{uri_mod.ADT}/runtime/dump"
TRACES = f"{uri_mod.ADT}/runtime/traces/abaptraces"
TRACE_REQUESTS = f"{TRACES}/requests"
SQL_STATE = f"{uri_mod.ADT}/st05/trace/state"
SQL_DIRECTORY = f"{uri_mod.ADT}/st05/trace/directory"

# Xem chú thích số 1 ở đầu file. Đây không phải là chọn cho đẹp.
FEED = "application/atom+xml;type=feed"

# Nhãn SAP gắn cho hai <category> của một entry dump.
_CAT_ERROR = "ABAP runtime error"
_CAT_PROGRAM = "Terminated ABAP program"

# Vì $filter bị bỏ qua, muốn lọc thì phải kéo về rồi tự lọc. Mỗi entry nặng
# cỡ 20KB (SAP nhét cả đoạn HTML tóm tắt vào), nên phải có trần.
SCAN_CAP = 100

# Một dump đầy đủ là 180KB text. Đưa nguyên si cho agent là đốt sạch context
# mà phần cần đọc chỉ nằm trong vài nghìn ký tự đầu.
TEXT_CAP = 20000

SECTIONS = ("summary", "source", "full", "meta")


def _localpath(uri: str) -> str:
    """Đường dẫn HTTP từ một URI của ADT.

    SAP trả lẫn lộn `adt://SID/sap/bc/...` và `/sap/bc/...`. Đưa thẳng cái
    đầu vào httpx thì nổ 'unsupported protocol adt://'.
    """
    text = (uri or "").strip()
    stripped = re.sub(r"^adt://[^/]+", "", text)
    return stripped if stripped.startswith("/") else ""


def _quote_id(ident: str) -> str:
    """Id dump giữ nguyên phần đã percent-encode, chỉ mã hoá phần chưa.

    Id thật chứa khoảng trắng (SAP đệm tên user và client cho đủ chiều rộng).
    Trong feed nó đã là `%20`; mã hoá lại lần nữa thành `%2520` và SAP trả 404.
    """
    text = (ident or "").strip().rsplit("/", 1)[-1]
    if "%" in text:
        return text
    return urllib.parse.quote(text, safe="")


# --- short dump (ST22) ---

def _entries(data: bytes) -> list:
    root = parse(data)
    return [] if root is None else [e for e in root.iter()
                                    if localname(e.tag) == "entry"]


def parse_dump_entry(el) -> dict:
    row = {"id": "", "user": "", "error": "", "program": "", "time": "",
           "title": ""}
    for child in el:
        tag = localname(child.tag)
        a = attrs(child)
        if tag == "id":
            row["id"] = (child.text or "").strip()
        elif tag == "author":
            row["user"] = a.get("FullName", "") or (child.text or "").strip()
        elif tag == "category":
            if a.get("label") == _CAT_ERROR:
                row["error"] = a.get("term", "")
            elif a.get("label") == _CAT_PROGRAM:
                row["program"] = a.get("term", "")
        elif tag == "published":
            row["time"] = (child.text or "").strip()
        elif tag == "title":
            row["title"] = " ".join((child.text or "").split())
    return row


def _as_date(value: str) -> str:
    """'2026-08-06T11:29:54Z' và '2026-08-06' và '20260806' về cùng YYYYMMDD."""
    digits = re.sub(r"\D", "", value or "")
    return digits[:8]


def _matches(row: dict, user: str, error: str, program: str,
             since: str) -> bool:
    if user and user.upper() not in row["user"].upper():
        return False
    if error and error.upper() not in row["error"].upper():
        return False
    if program and program.upper() not in row["program"].upper():
        return False
    if since and _as_date(row["time"]) < _as_date(since):
        return False
    return True


def list_dumps(session: AdtSession, user: str = "", error: str = "",
               program: str = "", since: str = "", limit: int = 20) -> dict:
    """Short dump gần nhất. Lọc ở phía client — xem chú thích số 2 đầu file."""
    limit = max(1, min(int(limit), SCAN_CAP))
    filtering = bool(user or error or program or since)
    top = SCAN_CAP if filtering else limit
    resp = session.get(DUMPS, accept=FEED, params={"$top": str(top)},
                       action="đọc danh sách short dump")
    rows = [parse_dump_entry(e) for e in _entries(resp.content)]
    kept = [r for r in rows if _matches(r, user, error, program, since)]
    return {"rows": kept[:limit], "scanned": len(rows),
            "matched": len(kept), "capped": filtering and len(rows) >= SCAN_CAP}


_BREAKS = re.compile(r"(?i)</(p|div|tr|h\d)>|<br\s*/?>")
_SCRIPT_STYLE = re.compile(r"(?is)<(script|style)\b.*?</\1\s*>")
_TAGS = re.compile(r"(?s)<[^>]+>")


def html_to_text(raw: str) -> str:
    """Phần tóm tắt của dump là HTML. Giữ lại ranh giới dòng trước khi bỏ thẻ,
    nếu không cả bảng 'Short Text / ID / Value' dính thành một dòng dài vô nghĩa."""
    text = _SCRIPT_STYLE.sub(" ", raw)
    text = _BREAKS.sub("\n", text)
    text = _TAGS.sub(" ", text)
    text = html.unescape(text)
    lines = [" ".join(ln.split()) for ln in text.splitlines()]
    return "\n".join(ln for ln in lines if ln)


def _cap(text: str) -> tuple[str, bool]:
    if len(text) <= TEXT_CAP:
        return text, False
    return text[:TEXT_CAP].rstrip() + "\n…", True


def get_dump(session: AdtSession, dump_id: str,
             section: str = "summary") -> dict:
    """Một short dump: thuộc tính đầu + một phần nội dung.

    section: summary (mặc định, phần developer cần) | source (mã nguồn tại chỗ
    chết) | full (toàn văn, bị cắt) | meta (chỉ thuộc tính và mục lục).
    """
    part = (section or "summary").strip().lower()
    if part not in SECTIONS:
        raise ValueError(f"section không hợp lệ: {section!r} "
                         f"(hợp lệ: {', '.join(SECTIONS)})")
    ident = _quote_id(dump_id)
    if not ident:
        raise ValueError("thiếu id dump")
    resp = session.get(f"{DUMP}/{ident}", action="đọc short dump")
    root = parse(resp.content)
    if root is None:
        raise ValueError(f"SAP trả nội dung không đọc được cho dump {dump_id[:60]}")
    head = attrs(root)
    links, chapters = {}, []
    for el in root.iter():
        tag = localname(el.tag)
        a = attrs(el)
        if tag == "link":
            links[a.get("relation", "").rsplit("/", 1)[-1]] = a.get("uri", "")
        elif tag == "chapter":
            chapters.append(a.get("title", ""))

    out = {"error": head.get("error", ""), "user": head.get("author", ""),
           "program": head.get("terminatedProgram", ""),
           "time": head.get("datetime", ""), "title": head.get("title", ""),
           "instance": head.get("serverInstance", ""),
           "chapters": chapters, "section": part, "text": "",
           "truncated": False}
    if part == "meta":
        return out

    rel = {"summary": "summary", "source": "termination", "full": "contents"}[part]
    target = _localpath(links.get(rel, ""))
    if not target:
        out["text"] = f"(SAP không cung cấp phần {part!r} cho dump này)"
        return out
    body = session.get(target, action=f"đọc phần {part} của short dump").text
    text = html_to_text(body) if rel == "summary" else body
    out["text"], out["truncated"] = _cap(text.strip())
    return out


# --- ABAP trace (SAT/ATRA) ---

OBJECT_TYPES = ("any", "report", "transaction", "functionmodule", "url",
                "sharedobjectsarea", "sqlservice")
PROCESS_TYPES = ("any", "dialog", "batch", "rfc", "http", "smtp",
                 "sharedobjectsarea", "sqlservice")


def start_trace(session: AdtSession, object_name: str,
                object_type: str = "any", process_type: str = "") -> dict:
    """Đặt một yêu cầu đo, GIỚI HẠN vào một object cụ thể.

    object_name là bắt buộc, và đó là điều đã phải đo mới biết: một yêu cầu
    trace KHÔNG giới hạn sẽ tóm ngay chính lời gọi HTTP vừa tạo ra nó. Bản đo
    thu được toàn ICFSERVICE/HTTP_HEADER_REG — tức là đo bộ máy ADT, không đo
    code của bạn — mà nhìn vào thì vẫn ra một bảng số liệu trông rất thật.
    Có giới hạn thì lời gọi tạo yêu cầu không khớp, và bản đo rơi đúng vào lần
    chạy sau đó: T001, DDFTX, VARID… đúng bảng mà report đọc.

    SAP trả 200 cho mọi POST, kể cả khi không tạo gì — nên đọc lại danh sách
    yêu cầu để biết sự thật.
    """
    name = (object_name or "").strip().upper()
    if not name:
        raise ValueError(
            "start_trace cần object_name — yêu cầu trace không giới hạn sẽ đo "
            "chính lời gọi tạo ra nó, không đo code của bạn")
    kind = (object_type or "any").strip().lower()
    if kind not in OBJECT_TYPES:
        raise ValueError(f"object_type không hợp lệ: {object_type!r} "
                         f"(hợp lệ: {', '.join(OBJECT_TYPES)})")
    params = {"objectType": kind, "objectName": name}
    process = (process_type or "").strip().lower()
    if process:
        if process not in PROCESS_TYPES:
            raise ValueError(f"process_type không hợp lệ: {process_type!r} "
                             f"(hợp lệ: {', '.join(PROCESS_TYPES)})")
        params["processType"] = process

    before = {r["id"] for r in list_trace_requests(session)}
    session.request("POST", TRACE_REQUESTS, params=params,
                    action="đặt yêu cầu ABAP trace")
    after = list_trace_requests(session)
    fresh = [r for r in after if r["id"] not in before]
    return {"created": fresh, "pending": after, "scope": f"{kind}:{name}"}


def list_trace_requests(session: AdtSession) -> list[dict]:
    resp = session.get(TRACE_REQUESTS, accept=FEED,
                       action="đọc yêu cầu ABAP trace")
    out = []
    for el in _entries(resp.content):
        row = {"id": "", "time": ""}
        for child in el:
            tag = localname(child.tag)
            if tag == "id":
                row["id"] = (child.text or "").strip()
            elif tag == "published":
                row["time"] = (child.text or "").strip()
        out.append(row)
    return out


def list_traces(session: AdtSession, limit: int = 20) -> list[dict]:
    """Các bản đo đã ghi được."""
    resp = session.get(TRACES, accept=FEED, action="đọc danh sách ABAP trace")
    out = []
    for el in _entries(resp.content):
        row = {"id": "", "title": "", "time": ""}
        for child in el:
            tag = localname(child.tag)
            if tag == "id":
                row["id"] = (child.text or "").strip()
            elif tag == "title":
                row["title"] = " ".join((child.text or "").split())
            elif tag == "published":
                row["time"] = (child.text or "").strip()
        out.append(row)
    return out[:max(1, int(limit))]


def _trace_path(trace_id: str) -> str:
    target = _localpath(trace_id)
    if target:
        return target
    ident = (trace_id or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9]{8,64}", ident):
        raise ValueError(f"id trace không hợp lệ: {trace_id!r}")
    return f"{TRACES}/{ident}"


def db_accesses(session: AdtSession, trace_id: str) -> dict:
    """Thống kê truy cập CSDL của một bản đo, theo bảng.

    Lấy từ ABAP trace chứ không từ ST05: `st05/trace/directory` trên NW 758
    chỉ trả một URL Fiori, không trả bản ghi nào.

    Số liệu chỉ đúng khi yêu cầu trace được giới hạn vào object cần đo — xem
    start_trace. Bảng toàn ICFSERVICE/HTTP_HEADER_REG là dấu hiệu bản đo rơi
    vào một request khác chứ không phải code của bạn.
    """
    resp = session.get(f"{_trace_path(trace_id)}/dbAccesses",
                       action="đọc truy cập CSDL của ABAP trace")
    root = parse(resp.content)
    if root is None:
        return {"total_time": 0, "rows": []}
    rows = []
    for el in root.iter():
        if localname(el.tag) != "dbAccess":
            continue
        a = attrs(el)
        timing = {}
        for child in el:
            if localname(child.tag) == "accessTime":
                timing = attrs(child)
        rows.append({
            "table": a.get("tableName", ""),
            "statement": a.get("statement", ""),
            "type": a.get("type", ""),
            "count": int(a.get("totalCount") or 0),
            "buffered": int(a.get("bufferedCount") or 0),
            "total_us": int(timing.get("total") or 0),
            "db_us": int(timing.get("database") or 0),
            "ratio": timing.get("ratioOfTraceTotal", ""),
        })
    rows.sort(key=lambda r: r["total_us"], reverse=True)
    return {"total_time": int(attrs(root).get("totalDbTime") or 0), "rows": rows}


def _child_attrs(el, name: str) -> dict:
    """Thuộc tính của một phần tử con. Hitlist để TOÀN BỘ số liệu ở thuộc tính
    chứ không ở text — đọc text sẽ ra rỗng hết."""
    for child in el:
        if localname(child.tag) == name:
            return attrs(child)
    return {}


def _int(value) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0


HITLIST_ROWS = 25


def hitlist(session: AdtSession, trace_id: str,
            limit: int = HITLIST_ROWS) -> dict:
    """Hồ sơ thời gian theo lời gọi — phần "hiệu năng" thật sự của bản đo.

    Một bản đo có vài trăm dòng và ~130KB XML; trả nguyên si là vô dụng với
    agent. Ở đây lấy N dòng tốn thời gian nhất, đã cộng dồn theo lời gọi.
    """
    resp = session.get(f"{_trace_path(trace_id)}/hitlist",
                       action="đọc hitlist của ABAP trace")
    root = parse(resp.content)
    if root is None:
        return {"total_gross": 0, "entries": 0, "rows": []}
    rows = []
    for el in root.iter():
        if localname(el.tag) != "entry":
            continue
        a = attrs(el)
        gross = _child_attrs(el, "grossTime")
        # traceEventNetTime và proceduralNetTime là HAI CÁCH ĐO CÙNG MỘT THỨ,
        # không phải hai phần cộng lại. Cộng chúng là báo gấp đôi thời gian.
        net = _child_attrs(el, "traceEventNetTime")
        rows.append({
            "what": " ".join(a.get("description", "").split()),
            "calling": _child_attrs(el, "callingProgram").get("context", ""),
            "called": _child_attrs(el, "calledProgram").get("context", ""),
            "hits": _int(a.get("hitCount")),
            "depth": _int(a.get("recursionDepth")),
            "gross_us": _int(gross.get("time")),
            "net_us": _int(net.get("time")),
            "percent": net.get("percentage", ""),
        })
    total = sum(r["net_us"] for r in rows)
    rows.sort(key=lambda r: (r["net_us"], r["gross_us"]), reverse=True)
    return {"total_net": total, "entries": len(rows),
            "rows": rows[:max(1, int(limit))]}


def delete_trace(session: AdtSession, trace_id: str) -> None:
    """Xoá một bản đo. Trace tích lại chiếm chỗ trên hệ, phải dọn được."""
    session.request("DELETE", _trace_path(trace_id), action="xoá ABAP trace")


def delete_trace_request(session: AdtSession, request_id: str) -> None:
    target = _localpath(request_id) or f"{TRACE_REQUESTS}/{_quote_id(request_id)}"
    session.request("DELETE", target, action="xoá yêu cầu ABAP trace")


# --- ST05 ---

_SQL_FLAGS = ("sqlOn", "bufOn", "enqOn", "rfcOn", "httpOn", "apcOn", "amcOn",
              "authOn")


def sql_trace_state(session: AdtSession) -> dict:
    """Trạng thái trace của ST05: loại nào đang bật, lọc theo ai.

    Hữu ích kể cả khi ta không bật/tắt được từ đây: một trace bị bỏ quên ở
    trạng thái bật làm chậm cả hệ, mà nhìn từ bên ngoài thì không thấy gì.
    """
    resp = session.get(SQL_STATE, action="đọc trạng thái SQL trace")
    root = parse(resp.content)
    out = {"instance": "", "host": "", "types": {}, "filter": {},
           "changed_by": "", "changed_at": "", "ui": ""}
    if root is not None:
        for el in root.iter():
            tag = localname(el.tag)
            text = (el.text or "").strip()
            if tag in _SQL_FLAGS:
                out["types"][tag] = text.lower() == "true"
            elif tag in ("traceUser", "transactionCode", "program",
                         "rfcFunction", "url", "wpId"):
                if text:
                    out["filter"][tag] = text
            elif tag in ("instance", "host"):
                out[tag] = out[tag] or text
            elif tag == "modificationUser":
                out["changed_by"] = text
            elif tag == "modificationDateTime":
                out["changed_at"] = text
    # Bản ghi trace không phục vụ qua REST trên NW 758 — chỉ có đường sang
    # Fiori. Trả luôn link đó còn hơn im lặng để agent tưởng là không có gì.
    try:
        directory = parse(session.get(SQL_DIRECTORY,
                                      action="đọc thư mục SQL trace").content)
        if directory is not None:
            for el in directory.iter():
                if localname(el.tag) == "uri" and (el.text or "").strip():
                    out["ui"] = el.text.strip()
    except Exception:  # noqa: BLE001 — thiếu link không phải lý do để hỏng tool
        pass
    return out
