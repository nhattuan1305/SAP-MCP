# src/sap_mcp/adt/query.py
"""Đọc dữ liệu bảng bằng Open SQL, qua Data Preview của ADT.

Endpoint này là thứ Eclipse dùng cho "Data Preview" và cho ô SQL Console.
Nó **chỉ nhận SELECT** — chính SAP từ chối, không phải ta tự chặn:

    DELETE FROM t001 …  → 400 Invalid query string. Only SELECT statement is allowed.

Đó là lý do tool đọc dữ liệu không cần cờ allow_write: không có đường nào từ
đây ghi được vào hệ. Cái nó KHÔNG chặn là đọc — mọi bảng mà user SAP đang
cấu hình có quyền đều đọc được, kể cả bảng nhân sự. Quyền của chính user đó
là hàng rào duy nhất, nên đừng cấu hình một user vạn năng.

Payload trả về theo CỘT chứ không theo dòng: mỗi <columns> có metadata và một
<dataSet> chứa toàn bộ giá trị của cột đó. Phải chuyển vị mới ra bảng.
"""
import re
from decimal import Decimal, InvalidOperation

from ..transport.errors import AdtError
from ..transport.session import AdtSession
from . import uri as uri_mod
from .xmlutil import attrs, localname, parse

FREESTYLE = f"{uri_mod.ADT}/datapreview/freestyle"

DEFAULT_ROWS = 50
# Trần cứng: một agent hỏi 100k dòng sẽ tự đốt sạch context, và SAP phải nạp
# cả ngần ấy vào bộ nhớ work process trước khi trả về.
MAX_ROWS = 500

# Chỉ để báo lỗi SỚM và rõ hơn SAP. Hàng rào thật nằm ở phía SAP (xem đầu file)
# — đây không phải là thứ giữ an toàn cho hệ.
_STARTS_OK = re.compile(r"(?is)^\s*(select|with)\b")
_TABLE = re.compile(r"[A-Z_/][A-Z0-9_/]{0,29}")

# SAP chops the request body into 255-char lines before parsing, cutting
# whatever token sits on the boundary (measured on NW 758: 233 chars OK,
# 259 chars fails). A newline at whitespace outside literals avoids that.
LINE_MAX = 255
# One "word": quoted literals stay whole even when they contain spaces; a
# '"' comment runs to end of line; a stray quote is kept, never dropped.
_WORD = re.compile(r"\".*|(?:'(?:[^']|'')*'|`(?:[^`]|``)*`|[^\s'`\"]|['`])+")


def wrap(sql: str) -> str:
    """Xuống dòng để không dòng nào dài quá LINE_MAX.

    shortcut: a single word longer than LINE_MAX (e.g. a 300-char literal)
    still gets cut by SAP; split it with && if that ever shows up.
    """
    out = []
    for raw in sql.splitlines():
        if len(raw) <= LINE_MAX:
            out.append(raw)
            continue
        line = ""
        for word in _WORD.findall(raw):
            if line and len(line) + 1 + len(word) > LINE_MAX:
                out.append(line)
                line = word
            else:
                line = f"{line} {word}" if line else word
        out.append(line)
    return "\n".join(out)


def parse_table(data: bytes) -> dict:
    """Đổi payload theo-cột của Data Preview thành bảng theo-dòng."""
    root = parse(data)
    empty = {"total": 0, "columns": [], "types": [], "rows": [], "sql": "",
             "ms": 0.0, "truncated": False}
    if root is None:
        return empty
    head = {}
    columns, types, values = [], [], []
    for el in root:
        tag = localname(el.tag)
        if tag in ("totalRows", "executedQueryString", "queryExecutionTime"):
            head[tag] = (el.text or "").strip()
        elif tag == "columns":
            name, kind, cells = "", "", []
            for child in el:
                if localname(child.tag) == "metadata":
                    a = attrs(child)
                    name, kind = a.get("name", ""), a.get("type", "")
                elif localname(child.tag) == "dataSet":
                    cells = [(c.text or "") for c in child]
            columns.append(name)
            types.append(kind)
            values.append(cells)
    depth = max((len(c) for c in values), default=0)
    rows = [[col[i] if i < len(col) else "" for col in values]
            for i in range(depth)]
    try:
        total = int(head.get("totalRows") or 0)
    except ValueError:
        total = len(rows)
    # Milliseconds, not seconds: measured on DEV, MARD reports 107.063 while
    # the whole HTTP round trip took 0.54 s.
    try:
        ms = float(head.get("queryExecutionTime") or 0)
    except ValueError:
        ms = 0.0
    return {"total": total, "columns": columns, "types": types, "rows": rows,
            "sql": head.get("executedQueryString", ""), "ms": ms,
            "truncated": len(rows) < total}


def run_query(session: AdtSession, sql: str,
              max_rows: int = DEFAULT_ROWS) -> dict:
    """Chạy một câu Open SQL SELECT và trả về bảng kết quả."""
    text = (sql or "").strip()
    if not text:
        raise ValueError("SQL statement is missing")
    if not _STARTS_OK.match(text):
        raise ValueError(
            "only SELECT (or WITH) statements can be run. SAP rejects every "
            f"write statement on this endpoint and there is no way around it: "
            f"{text.split()[0]!r}")
    rows = max(1, min(int(max_rows), MAX_ROWS))
    resp = session.request("POST", FREESTYLE, params={"rowNumber": str(rows)},
                           body=wrap(text), content_type="text/plain",
                           action="running SQL query")
    result = parse_table(resp.content)
    if len(result["rows"]) < rows:
        # Fewer rows than asked for means SAP sent everything. totalRows is
        # not a row count for aggregates (measured on 758: COUNT( * ) = 43
        # comes back with totalRows 43), so trust it only when we hit the cap.
        result["total"], result["truncated"] = len(result["rows"]), False
    return result


def _in(values) -> str:
    return ", ".join("'" + v.replace("'", "''") + "'" for v in values)


_FROM = re.compile(r"\b(?:FROM|JOIN)\s+([A-Z_/][A-Z0-9_/]*)", re.IGNORECASE)


def _shift(value: str, places: int, decimals: int) -> str:
    text = value.strip()
    sign = "-" if text.endswith("-") else ""    # ABAP writes the sign last
    try:
        number = Decimal(sign + text.rstrip("-"))
    except InvalidOperation:
        return value
    return f"{number.scaleb(places).quantize(Decimal(1).scaleb(-decimals)):f}"


def display_amounts(session: AdtSession, result: dict) -> dict:
    """Đổi cột số tiền (CURR) sang đúng số lẻ của currency, như SE16/FB03.

    Data Preview trả giá trị LƯU trong DB: SAP cất mọi số tiền theo số lẻ của
    trường DDIC (thường 2), nên currency không có 2 số lẻ bị lệch — đo trên
    DEV: 123.000 JPY về thành 1230.00. Số lẻ thật nằm ở TCURX, cột currency
    đi kèm nằm ở DD03L-REFFIELD.

    Chỉ dành cho kết quả đưa tới agent; code nội bộ cần giá trị thô thì gọi
    run_query trực tiếp. Tra không được thì trả nguyên kết quả: đây là phần
    làm đẹp, không được làm hỏng câu truy vấn.

    shortcut: matched by column name only, so an alias or an aggregate
    (SUM( wsl ) AS total) is left as stored; parse the select list if
    agents start summing amounts.
    """
    columns = result.get("columns") or []
    numeric = [c for c, t in zip(columns, result.get("types") or []) if t == "P"]
    tables = sorted({t.upper() for t in _FROM.findall(result.get("sql") or "")})
    if not numeric or not tables or not result.get("rows"):
        return result
    try:
        amounts = run_query(
            session,
            f"SELECT fieldname, decimals, reffield FROM dd03l "
            f"WHERE tabname IN ( {_in(tables)} ) AND fieldname IN "
            f"( {_in(numeric)} ) AND datatype = 'CURR' AND as4local = 'A'",
            MAX_ROWS)["rows"]
    except AdtError:
        return result
    notes, plan = [], {}
    for field, decimals, ref in amounts:
        if field in plan:
            continue
        if ref in columns:
            plan[field] = (columns.index(field), columns.index(ref),
                           int(decimals or 2), ref)
        else:
            notes.append(
                f"Column {field} is an amount (CURR) but the SELECT lacks its "
                f"currency column {ref or '?'}, so it shows the value as stored "
                f"in the DB; currencies without 2 decimals (JPY, VND...) will be "
                f"off. Add {ref} to the SELECT.")
    keys = sorted({row[r] for _, r, _, _ in plan.values()
                   for row in result["rows"] if row[r]})
    if not plan or not keys:
        result["notes"] = notes
        return result
    try:
        places = {k: int(d) for k, d in run_query(
            session, f"SELECT currkey, currdec FROM tcurx "
                     f"WHERE currkey IN ( {_in(keys)} )", MAX_ROWS)["rows"]}
    except AdtError:
        result["notes"] = notes
        return result
    changed: dict[str, set] = {}
    for field, (col, ref_col, ddic_dec, ref) in plan.items():
        for row in result["rows"]:
            dec = places.get(row[ref_col], 2)    # no TCURX row = 2 decimals
            if dec != ddic_dec and row[col]:
                row[col] = _shift(row[col], ddic_dec - dec, dec)
                changed.setdefault(f"{field} (by {ref})", set()).add(
                    f"{row[ref_col]}: {dec} decimals")
    for what, currencies in changed.items():
        notes.append(f"Converted amounts in column {what} to the currency's "
                     f"actual decimals, as SE16/FB03 display them: "
                     f"{', '.join(sorted(currencies))}.")
    result["notes"] = notes
    return result


def table_contents(session: AdtSession, table: str,
                   max_rows: int = DEFAULT_ROWS, where: str = "",
                   columns: str = "") -> dict:
    """Nội dung một bảng, không cần agent tự viết SQL."""
    name = (table or "").strip().upper()
    if not _TABLE.fullmatch(name):
        raise ValueError(f"invalid table name: {table!r}")
    picked = (columns or "").strip() or "*"
    if picked != "*" and not re.fullmatch(r"[A-Za-z0-9_,~ /]+", picked):
        raise ValueError(f"invalid column list: {columns!r}")
    sql = f"SELECT {picked} FROM {name}"
    clause = (where or "").strip()
    if clause:
        # Dấu chấm phẩy là thứ duy nhất tách được câu; SAP chỉ cho SELECT nên
        # tệ nhất cũng chỉ là đọc, nhưng từ chối sớm vẫn rõ ràng hơn.
        if ";" in clause:
            raise ValueError("the WHERE condition must not contain ';'")
        sql += f" WHERE {clause}"
    return run_query(session, sql, max_rows)
