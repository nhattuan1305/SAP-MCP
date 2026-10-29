"""Một tên (FM, class, event, BAdI, enhancement) đang được đăng ký ở đâu.

BTE, BAdI và customer exit được gọi động, nên where-used của ADT không
thấy chúng. Đăng ký nằm rải ở nhiều bảng; module này hỏi hết một lượt.
"""
import re

from ..transport.errors import AdtError
from ..transport.session import AdtSession
from . import query

# (bảng, ý nghĩa, {cột được so với tên cần tìm: độ dài cột}). Mỗi bảng hỏi
# riêng và lỗi riêng: một bảng không có trên hệ (hoặc thiếu quyền) không chặn
# bảng khác. Độ dài lấy từ DD03L trên NW 758: SAP từ chối CẢ câu SQL khi giá
# trị so sánh dài hơn cột ("not a valid value for C(8,0)"), nên cột ngắn hơn
# tên cần tìm phải bị bỏ khỏi WHERE — tên đó không thể nằm trong cột ấy.
SOURCES = (
    ("TBE34", "BTE P/S, customer (FIBF)", {"FUNCT": 30, "EVENT": 8}),
    ("TBE32", "BTE P/S, partner", {"FUNCT": 30, "EVENT": 8}),
    ("TBE31", "BTE P/S, SAP", {"FUNCT": 30, "EVENT": 8}),
    ("TPS34", "BTE process, customer (FIBF)", {"FUNCT": 30, "PROCS": 8}),
    ("TPS32", "BTE process, partner", {"FUNCT": 30, "PROCS": 8}),
    ("TPS31", "BTE process, SAP", {"FUNCT": 30, "PROCS": 8}),
    ("SXC_EXIT", "Classic BAdI: definition ↔ implementation",
     {"EXIT_NAME": 20, "IMP_NAME": 20}),
    ("SXC_CLASS", "Classic BAdI: implementation ↔ class",
     {"IMP_NAME": 20, "IMP_CLASS": 30}),
    ("ENHOBJ", "Enhancement implementation ↔ contained object",
     {"ENHNAME": 30, "OBJ_NAME": 120}),
    ("MODSAP", "Customer exit (SMOD) ↔ component", {"NAME": 8, "MEMBER": 100}),
    ("MODACT", "Project CMOD ↔ enhancement", {"NAME": 8, "MEMBER": 100}),
)

_NAME = re.compile(r"[A-Z0-9_/*]{1,100}")


def registrations(session: AdtSession, name: str,
                  max_rows: int = query.DEFAULT_ROWS) -> list[dict]:
    """Mỗi bảng một dict: table, label, columns/rows hoặc error."""
    wanted = (name or "").strip().upper()
    if not _NAME.fullmatch(wanted):
        raise ValueError(f"invalid name: {name!r}")
    if "*" in wanted:
        cond = "{col} LIKE '" + wanted.replace("*", "%") + "'"
    else:
        cond = "{col} = '" + wanted + "'"
    # Đo trên NW 758: '00001120%' trên cột CHAR 8 vẫn chạy — SAP chỉ đếm phần
    # chữ, không đếm ký tự đại diện.
    size = len(wanted.replace("*", ""))
    out = []
    for table, label, cols in SOURCES:
        fit = [c for c, leng in cols.items() if size <= leng]
        hit = {"table": table, "label": label}
        if not fit:
            hit.update(columns=[], rows=[], total=0, truncated=False)
            out.append(hit)
            continue
        where = " OR ".join(cond.format(col=c) for c in fit)
        try:
            result = query.run_query(
                session, f"SELECT * FROM {table} WHERE {where}", max_rows)
            hit.update(columns=result["columns"], rows=result["rows"],
                       total=result["total"], truncated=result["truncated"])
        except AdtError as e:
            hit["error"] = str(e)
        out.append(hit)
    return out
