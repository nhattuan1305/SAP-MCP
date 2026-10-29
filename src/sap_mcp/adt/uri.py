"""Bảng khai báo object type ABAP — nguồn duy nhất dựng URI ADT.

Thêm một object type ở phase sau = thêm MỘT dòng vào KINDS.
"""
import re
from dataclasses import dataclass

ADT = "/sap/bc/adt"

# repository/nodestructure CHỈ chấp nhận content type riêng của SAP; gửi
# 'application/xml' bị trả 406 "The message content is not acceptable".
AS_XML = "application/vnd.sap.as+xml"

CLASS_INCLUDES = ("definitions", "implementations", "macros", "testclasses")

# Tên object phải là định danh ABAP: tiền tố namespace /XXX/ tùy chọn, rồi
# chữ/số/underscore/$ ($TMP là package local). Khớp TOÀN BỘ chuỗi để '?',
# '#', '/', khoảng trắng, '..' không lọt vào URL ADT.
_VALID_NAME = re.compile(r"^(?:/[A-Z0-9_]{1,8}/)?[A-Z0-9_$]{1,40}$", re.IGNORECASE)


@dataclass(frozen=True)
class ObjectKind:
    code: str            # "PROG"
    adt_type: str        # "PROG/P" — dùng trong payload create/activate
    collection: str      # "programs/programs"
    source_path: str     # "/source/main"; "" nghĩa là không có source
    content_type: str    # content-type khi POST create
    creatable: bool
    parent_param: str | None = None   # "function_group" cho FUNC
    child_segment: str | None = None  # "fmodules" cho FUNC


def _k(code, adt_type, collection, source=True,
       content_type="application/*", creatable=True, parent=None,
       child_segment=None):
    return ObjectKind(code, adt_type, collection,
                      "/source/main" if source else "",
                      content_type, creatable, parent, child_segment)


KINDS: dict[str, ObjectKind] = {
    "PROG": _k("PROG", "PROG/P", "programs/programs"),
    "INCL": _k("INCL", "PROG/I", "programs/includes"),
    "CLAS": _k("CLAS", "CLAS/OC", "oo/classes"),
    "INTF": _k("INTF", "INTF/OI", "oo/interfaces"),
    "FUGR": _k("FUGR", "FUGR/F", "functions/groups", source=False),
    "FUNC": _k("FUNC", "FUGR/FF", "functions/groups",
               parent="function_group", child_segment="fmodules"),
    "DDLS": _k("DDLS", "DDLS/DF", "ddic/ddl/sources"),
    "DDLX": _k("DDLX", "DDLX/EX", "ddic/ddlx/sources"),
    "BDEF": _k("BDEF", "BDEF/BDO", "bo/behaviordefinitions",
               content_type="application/vnd.sap.adt.blues.v1+xml"),
    "SRVD": _k("SRVD", "SRVD/SRV", "ddic/srvd/sources"),
    "SRVB": _k("SRVB", "SRVB/SVB", "businessservices/bindings",
               source=False),
    "DEVC": _k("DEVC", "DEVC/K", "packages", source=False),
    # creatable=True trên TABL/DTEL/DOMA là CÓ CHỦ ĐÍCH: Task 10's crud.py
    # tạo được shell rỗng cho các type này. Cái P1 KHÔNG hỗ trợ là ghi
    # free-form source cho DDIC (STRU/VIEW/MSAG/TRAN không tạo được ở P1).
    "TABL": _k("TABL", "TABL/DT", "ddic/tables",
               content_type="application/vnd.sap.adt.tables.v2+xml"),
    "STRU": _k("STRU", "TABL/DS", "ddic/structures", creatable=False),
    "VIEW": _k("VIEW", "VIEW/DV", "ddic/views", creatable=False),
    "MSAG": _k("MSAG", "MSAG/N", "messageclass", source=False,
               creatable=False),
    "TRAN": _k("TRAN", "TRAN/T", "vit/wb/object_type/TRAN/object_name",
               source=False, creatable=False),
    "DTEL": _k("DTEL", "DTEL/DE", "ddic/dataelements", source=False),
    "DOMA": _k("DOMA", "DOMA/DD", "ddic/domains", source=False),
    # Source-code enhancement (hook implementation) only; BAdI
    # implementations live under .../enhoxhb/ and have no source.
    "ENHO": _k("ENHO", "ENHO/XHH", "enhancements/enhoxhh", creatable=False),
}

ALIASES = {
    "CLASS": "CLAS", "INTERFACE": "INTF", "PROGRAM": "PROG",
    "REPORT": "PROG", "INCLUDE": "INCL", "STRUCT": "STRU",
    "STRUCTURE": "STRU", "TABLE": "TABL", "PACKAGE": "DEVC",
    "FUNCTION": "FUNC",
}


def kind(object_type: str) -> ObjectKind:
    code = (object_type or "").strip().upper()
    code = ALIASES.get(code, code)
    if code not in KINDS:
        raise ValueError(
            f"object_type {object_type!r} không hợp lệ; "
            f"hợp lệ: {', '.join(sorted(KINDS))}")
    return KINDS[code]


def root_path(object_type: str, name: str, parent: str | None = None) -> str:
    """Đường dẫn gốc của object (không có /source/main) — dùng cho lock/activate."""
    k = kind(object_type)
    obj = (name or "").strip().upper()
    if not obj:
        raise ValueError("thiếu tên object")
    if not _VALID_NAME.match(obj):
        raise ValueError(f"tên object {name!r} không hợp lệ cho URL ADT")
    if k.parent_param:
        parent_val = (parent or "").strip().upper()
        if not parent_val:
            raise ValueError(
                f"{k.code} bắt buộc có {k.parent_param} (tên function group)")
        if not _VALID_NAME.match(parent_val):
            raise ValueError(f"tên object {parent!r} không hợp lệ cho URL ADT")
        return (f"{ADT}/{k.collection}/{parent_val}"
                f"/{k.child_segment}/{obj}")
    return f"{ADT}/{k.collection}/{obj}"


def source_path(object_type: str, name: str, parent: str | None = None) -> str:
    """Đường dẫn source chính của object."""
    k = kind(object_type)
    if not k.source_path:
        raise ValueError(f"{k.code} không có source đọc trực tiếp được")
    return root_path(object_type, name, parent) + k.source_path


def class_include_path(class_name: str, include: str) -> str:
    """Đường dẫn một include của class (definitions/implementations/…)."""
    inc = (include or "").strip().lower()
    if inc == "main":
        return source_path("CLAS", class_name)
    if inc not in CLASS_INCLUDES:
        raise ValueError(
            f"include {include!r} không hợp lệ; hợp lệ: main, "
            f"{', '.join(CLASS_INCLUDES)}")
    return f"{root_path('CLAS', class_name)}/includes/{inc}"
