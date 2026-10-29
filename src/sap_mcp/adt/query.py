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
    empty = {"total": 0, "columns": [], "rows": [], "sql": "", "seconds": 0.0,
             "truncated": False}
    if root is None:
        return empty
    head = {}
    columns, values = [], []
    for el in root:
        tag = localname(el.tag)
        if tag in ("totalRows", "executedQueryString", "queryExecutionTime"):
            head[tag] = (el.text or "").strip()
        elif tag == "columns":
            name, cells = "", []
            for child in el:
                if localname(child.tag) == "metadata":
                    a = attrs(child)
                    name = a.get("name", "")
                elif localname(child.tag) == "dataSet":
                    cells = [(c.text or "") for c in child]
            columns.append(name)
            values.append(cells)
    depth = max((len(c) for c in values), default=0)
    rows = [[col[i] if i < len(col) else "" for col in values]
            for i in range(depth)]
    try:
        total = int(head.get("totalRows") or 0)
    except ValueError:
        total = len(rows)
    try:
        seconds = float(head.get("queryExecutionTime") or 0)
    except ValueError:
        seconds = 0.0
    return {"total": total, "columns": columns, "rows": rows,
            "sql": head.get("executedQueryString", ""), "seconds": seconds,
            "truncated": len(rows) < total}


def run_query(session: AdtSession, sql: str,
              max_rows: int = DEFAULT_ROWS) -> dict:
    """Chạy một câu Open SQL SELECT và trả về bảng kết quả."""
    text = (sql or "").strip()
    if not text:
        raise ValueError("thiếu câu lệnh SQL")
    if not _STARTS_OK.match(text):
        raise ValueError(
            "chỉ chạy được SELECT (hoặc WITH). SAP từ chối mọi lệnh ghi ở "
            f"endpoint này, không có cách nào vòng qua: {text.split()[0]!r}")
    rows = max(1, min(int(max_rows), MAX_ROWS))
    resp = session.request("POST", FREESTYLE, params={"rowNumber": str(rows)},
                           body=wrap(text), content_type="text/plain",
                           action="chạy truy vấn SQL")
    return parse_table(resp.content)


def table_contents(session: AdtSession, table: str,
                   max_rows: int = DEFAULT_ROWS, where: str = "",
                   columns: str = "") -> dict:
    """Nội dung một bảng, không cần agent tự viết SQL."""
    name = (table or "").strip().upper()
    if not _TABLE.fullmatch(name):
        raise ValueError(f"tên bảng không hợp lệ: {table!r}")
    picked = (columns or "").strip() or "*"
    if picked != "*" and not re.fullmatch(r"[A-Za-z0-9_,~ /]+", picked):
        raise ValueError(f"danh sách cột không hợp lệ: {columns!r}")
    sql = f"SELECT {picked} FROM {name}"
    clause = (where or "").strip()
    if clause:
        # Dấu chấm phẩy là thứ duy nhất tách được câu; SAP chỉ cho SELECT nên
        # tệ nhất cũng chỉ là đọc, nhưng từ chối sớm vẫn rõ ràng hơn.
        if ";" in clause:
            raise ValueError("điều kiện WHERE không được chứa dấu ';'")
        sql += f" WHERE {clause}"
    return run_query(session, sql, max_rows)
