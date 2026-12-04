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
    # source/main of a FUGR is its main program SAPL<group>.
    "FUGR": _k("FUGR", "FUGR/F", "functions/groups"),
    "FUNC": _k("FUNC", "FUGR/FF", "functions/groups",
               parent="function_group", child_segment="fmodules"),
    "FUGR/I": _k("FUGR/I", "FUGR/I", "functions/groups",
                 parent="function_group", child_segment="includes"),
    # Measured on DEV (758): these collections answer 406 to "application/*".
    "DDLS": _k("DDLS", "DDLS/DF", "ddic/ddl/sources",
               content_type="application/vnd.sap.adt.ddlSource+xml"),
    "DDLX": _k("DDLX", "DDLX/EX", "ddic/ddlx/sources",
               content_type="application/vnd.sap.adt.ddic.ddlx.v1+xml"),
    "BDEF": _k("BDEF", "BDEF/BDO", "bo/behaviordefinitions",
               content_type="application/vnd.sap.adt.blues.v1+xml"),
    "SRVD": _k("SRVD", "SRVD/SRV", "ddic/srvd/sources",
               content_type="application/vnd.sap.adt.ddic.srvd.v1+xml"),
    "SRVB": _k("SRVB", "SRVB/SVB", "businessservices/bindings",
               source=False, content_type=(
                   "application/vnd.sap.adt.businessservices."
                   "servicebinding.v2+xml")),
    "DCLS": _k("DCLS", "DCLS/DL", "acm/dcl/sources",
               content_type="application/vnd.sap.adt.dclSource+xml"),
    "DEVC": _k("DEVC", "DEVC/K", "packages", source=False),
    # creatable=True trên TABL/DTEL/DOMA là CÓ CHỦ ĐÍCH: Task 10's crud.py
    # tạo được shell rỗng cho các type này. Cái P1 KHÔNG hỗ trợ là ghi
    # free-form source cho DDIC (VIEW/MSAG/TRAN không tạo được ở P1).
    "TABL": _k("TABL", "TABL/DT", "ddic/tables",
               content_type="application/vnd.sap.adt.tables.v2+xml"),
    "STRU": _k("STRU", "TABL/DS", "ddic/structures",
               content_type="application/vnd.sap.adt.structures.v2+xml"),
    # Measured on DEV (758): ddic/views/v_t001/source/main answers 404.
    "VIEW": _k("VIEW", "VIEW/DV", "ddic/views", source=False,
               creatable=False),
    "MSAG": _k("MSAG", "MSAG/N", "messageclass", source=False,
               creatable=False),
    # Measured on DEV (758): .../object_type/TRAN/... answers 400 "No URI-Mapping".
    "TRAN": _k("TRAN", "TRAN/T", "vit/wb/object_type/trant/object_name",
               source=False, creatable=False),
    "DTEL": _k("DTEL", "DTEL/DE", "ddic/dataelements", source=False,
               content_type="application/vnd.sap.adt.dataelements.v2+xml"),
    "DOMA": _k("DOMA", "DOMA/DD", "ddic/domains", source=False,
               content_type="application/vnd.sap.adt.domains.v2+xml"),
    "TTYP": _k("TTYP", "TTYP/DA", "ddic/tabletypes", source=False,
               content_type="application/vnd.sap.adt.tabletype.v1+xml"),
    # Form-based on 758: the collection is called "sources" but has no
    # source/main (404), the whole object is one XML document. Not
    # creatable as an empty shell: SAP needs the primary table on create,
    # so only WriteLockObject creates it.
    "ENQU": _k("ENQU", "ENQU/DL", "ddic/lockobjects/sources", source=False,
               content_type="application/vnd.sap.adt.lockobjects.v1+xml",
               creatable=False),
    # Source-code enhancement (hook implementation) only; BAdI
    # implementations live under .../enhoxhb/ and have no source.
    "ENHO": _k("ENHO", "ENHO/XHH", "enhancements/enhoxhh", creatable=False),
    # BAdI enhancement implementation: same TADIR type ENHO, own collection,
    # no source. Written by WriteBadiImplementation; listed here so lock,
    # activate and DeleteObject reach it (GET on enhoxhh dumps for it).
    "ENHO/XHB": _k("ENHO/XHB", "ENHO/XHB", "enhancements/enhoxhb",
                   source=False, creatable=False),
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
            f"invalid object_type {object_type!r}; "
            f"valid values: {', '.join(sorted(KINDS))}")
    return KINDS[code]


def include_group(include: str) -> str | None:
    """Function group of an include named L<group><3 chars> or /NS/L<group>..."""
    m = re.fullmatch(r"(/[A-Z0-9_]+/)?L([A-Z0-9_]+)[A-Z0-9_$]{3}",
                     (include or "").strip().upper())
    return f"{m.group(1) or ''}{m.group(2)}" if m else None


def main_program_group(program: str) -> str | None:
    """Function group of a main program SAPL<group> or /NS/SAPL<group>."""
    m = re.fullmatch(r"(/[A-Z0-9_]+/)?SAPL([A-Z0-9_]+)",
                     (program or "").strip().upper())
    return f"{m.group(1) or ''}{m.group(2)}" if m else None


def function_group_target(object_type: str, name: str,
                          parent: str | None = None) -> tuple[str, str, str | None]:
    """INCL L<group>xxx -> (FUGR/I, name, group); PROG/INCL SAPL<group> ->
    (FUGR, group, None). SAP reserves L.../SAPL... for function groups and
    refuses them under programs/ ("Program names L... are reserved")."""
    code = kind(object_type).code
    if code in ("PROG", "INCL") and (group := main_program_group(name)):
        return "FUGR", group, None
    if code == "INCL" and (group := include_group(name)):
        return "FUGR/I", name, group
    return object_type, name, parent


def root_path(object_type: str, name: str, parent: str | None = None) -> str:
    """Đường dẫn gốc của object (không có /source/main) — dùng cho lock/activate."""
    object_type, name, parent = function_group_target(object_type, name, parent)
    k = kind(object_type)
    obj = (name or "").strip().upper()
    if not obj:
        raise ValueError("object name is missing")
    if not _VALID_NAME.match(obj):
        raise ValueError(f"object name {name!r} is not valid in an ADT URL")
    if k.parent_param:
        parent_val = (parent or "").strip().upper()
        if not parent_val:
            raise ValueError(
                f"{k.code} requires {k.parent_param} (the function group name)")
        if not _VALID_NAME.match(parent_val):
            raise ValueError(f"object name {parent!r} is not valid in an ADT URL")
        return (f"{ADT}/{k.collection}/{parent_val}"
                f"/{k.child_segment}/{obj}")
    return f"{ADT}/{k.collection}/{obj}"


def source_path(object_type: str, name: str, parent: str | None = None) -> str:
    """Đường dẫn source chính của object."""
    k = kind(function_group_target(object_type, name, parent)[0])
    if not k.source_path:
        raise ValueError(f"{k.code} has no directly readable source")
    return root_path(object_type, name, parent) + k.source_path


def class_include_path(class_name: str, include: str) -> str:
    """Đường dẫn một include của class (definitions/implementations/…)."""
    inc = (include or "").strip().lower()
    if inc == "main":
        return source_path("CLAS", class_name)
    if inc not in CLASS_INCLUDES:
        raise ValueError(
            f"invalid include {include!r}; valid values: main, "
            f"{', '.join(CLASS_INCLUDES)}")
    return f"{root_path('CLAS', class_name)}/includes/{inc}"
