"""Một tên (FM, class, event, BAdI, enhancement) đang được đăng ký ở đâu.

BTE, BAdI và customer exit được gọi động, nên where-used của ADT không
thấy chúng. Đăng ký nằm rải ở nhiều bảng; module này hỏi hết một lượt.
"""
import re

from ..transport.errors import AdtError
from ..transport.session import AdtSession
from . import query

# (bảng, ý nghĩa, các cột được so với tên cần tìm). Mỗi bảng hỏi riêng và
# lỗi riêng: một bảng không có trên hệ (hoặc thiếu quyền) không chặn bảng khác.
SOURCES = (
    ("TBE34", "BTE P/S, của khách hàng (FIBF)", ("FUNCT", "EVENT")),
    ("TBE32", "BTE P/S, của partner", ("FUNCT", "EVENT")),
    ("TBE31", "BTE P/S, của SAP", ("FUNCT", "EVENT")),
    ("TPS34", "BTE process, của khách hàng (FIBF)", ("FUNCT", "PROCS")),
    ("TPS32", "BTE process, của partner", ("FUNCT", "PROCS")),
    ("TPS31", "BTE process, của SAP", ("FUNCT", "PROCS")),
    ("SXC_EXIT", "BAdI cổ điển: định nghĩa ↔ implementation",
     ("EXIT_NAME", "IMP_NAME")),
    ("SXC_CLASS", "BAdI cổ điển: implementation ↔ class",
     ("IMP_NAME", "IMP_CLASS")),
    ("ENHOBJ", "Enhancement implementation ↔ object bên trong",
     ("ENHNAME", "OBJ_NAME")),
    ("MODSAP", "Customer exit (SMOD) ↔ thành phần", ("NAME", "MEMBER")),
    ("MODACT", "Project CMOD ↔ enhancement", ("NAME", "MEMBER")),
)

_NAME = re.compile(r"[A-Z0-9_/*]{1,100}")


def registrations(session: AdtSession, name: str,
                  max_rows: int = query.DEFAULT_ROWS) -> list[dict]:
    """Mỗi bảng một dict: table, label, columns/rows hoặc error."""
    wanted = (name or "").strip().upper()
    if not _NAME.fullmatch(wanted):
        raise ValueError(f"tên không hợp lệ: {name!r}")
    if "*" in wanted:
        cond = "{col} LIKE '" + wanted.replace("*", "%") + "'"
    else:
        cond = "{col} = '" + wanted + "'"
    out = []
    for table, label, cols in SOURCES:
        where = " OR ".join(cond.format(col=c) for c in cols)
        hit = {"table": table, "label": label}
        try:
            result = query.run_query(
                session, f"SELECT * FROM {table} WHERE {where}", max_rows)
            hit.update(columns=result["columns"], rows=result["rows"],
                       total=result["total"], truncated=result["truncated"])
        except AdtError as e:
            hit["error"] = str(e)
        out.append(hit)
    return out
