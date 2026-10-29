"""Cấu trúc bảng DDIC, đọc thẳng từ bảng DD03L/DD0xT qua Data Preview.

Không dùng endpoint ddic/tables của ADT: nó chỉ trả source dạng
`define table`, không có cho view/pool/cluster, và không cho mô tả cột.
DD03L có cho mọi bảng, và đi cùng đường với RunQuery nên quyền cần là một.
"""
from ..transport.errors import AdtError
from ..transport.session import AdtSession
from . import query


def _in(values) -> str:
    return ", ".join("'" + v.replace("'", "''") + "'" for v in values)


def _languages(session: AdtSession) -> list[str]:
    """Mã ngôn ngữ 1 ký tự của SAP, tiếng Anh trước, rồi ngôn ngữ đăng nhập."""
    iso = (session.system.language or "EN").upper()
    if iso == "EN":
        return ["E"]
    try:
        rows = query.run_query(
            session, f"SELECT spras FROM t002 WHERE laiso = {_in([iso])}", 1)["rows"]
    except AdtError:
        rows = []
    return ["E"] + [r[0] for r in rows if r and r[0] and r[0] != "E"]


def _texts(session: AdtSession, table: str, key: str, where: str,
           langs: list[str]) -> dict[str, str]:
    """{key: mô tả}, ưu tiên tiếng Anh. Không đọc được thì trả rỗng — mô tả
    chỉ là phụ, không được làm hỏng cả cấu trúc bảng."""
    # shortcut: capped at MAX_ROWS texts; a table with >250 distinct data
    # elements in two languages loses some descriptions, chunk the IN list then.
    sql = (f"SELECT {key}, ddlanguage, ddtext FROM {table} WHERE {where} "
           f"AND ddlanguage IN ( {_in(langs)} ) AND as4local = 'A'")
    try:
        rows = query.run_query(session, sql, query.MAX_ROWS)["rows"]
    except AdtError:
        return {}
    best: dict[str, str] = {}
    for k, lang, text in rows:
        if text and (k not in best or lang == "E"):
            best[k] = text
    return best


def table_structure(session: AdtSession, table: str) -> dict:
    """Cột của một bảng/structure: khoá, kiểu, độ dài, data element, mô tả."""
    name = (table or "").strip().upper()
    if not query._TABLE.fullmatch(name):
        raise ValueError(f"tên bảng không hợp lệ: {table!r}")
    lit = _in([name])
    fields = query.run_query(
        session,
        "SELECT fieldname, keyflag, datatype, leng, decimals, rollname, "
        f"checktable, precfield FROM dd03l WHERE tabname = {lit} "
        "AND as4local = 'A' ORDER BY position", query.MAX_ROWS)["rows"]
    if not fields:
        raise ValueError(
            f"không thấy {name} trong DDIC (DD03L). Kiểm tra tên bằng "
            f"SearchObject('{name}*'); nếu là database view thì cột nằm ở DD27S")
    langs = _languages(session)
    head = _texts(session, "dd02t", "tabname", f"tabname = {lit}", langs)
    by_field = _texts(session, "dd03t", "fieldname", f"tabname = {lit}", langs)
    elements = sorted({f[5] for f in fields if f[5]})
    by_element = (_texts(session, "dd04t", "rollname",
                         f"rollname IN ( {_in(elements)} )", langs)
                  if elements else {})
    rows = []
    for fieldname, key, dtype, leng, dec, element, check, prec in fields:
        if fieldname.startswith("."):          # .INCLUDE / .APPEND row
            rows.append([fieldname, "", "", "", "", prec, "", ""])
            continue
        text = by_element.get(element) or by_field.get(fieldname, "")
        rows.append([fieldname, "X" if key == "X" else "", dtype,
                     leng.lstrip("0") or "0", dec.lstrip("0"), element,
                     check, text])
    return {
        "name": name,
        "description": head.get(name, ""),
        # Bảng theo client có trường khoá kiểu CLNT (gần như luôn là MANDT).
        "client_dependent": any(f[1] == "X" and f[2] == "CLNT" for f in fields),
        "columns": ["FIELD", "KEY", "TYPE", "LEN", "DEC", "DATA ELEMENT",
                    "CHECK TABLE", "DESCRIPTION"],
        "rows": rows,
    }
