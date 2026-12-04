"""Cổng an toàn: mọi thao tác ghi phải đi qua check_write().

Kiểm tra namespace ở đây chỉ dựa trên CÚ PHÁP tên object cộng với một danh
sách đen các tiền tố mà SAP giữ riêng đã biết — nó không thể xác thực quyền
sở hữu thật sự của một namespace /XXX/ bất kỳ chỉ từ chuỗi ký tự. Namespace
không khớp danh sách đen thì được coi là do khách hàng đăng ký.
"""
import fnmatch
import re

from .registry import System

# Namespace do SAP đăng ký giữ riêng theo quy ước phổ biến nhất: bắt đầu bằng
# /SAP.../ hoặc bằng một chữ số (/0.../, /1.../). Đây KHÔNG phải danh sách đầy
# đủ mọi namespace SAP đã đăng ký (ví dụ /ORACLE/ không khớp quy ước này — xem
# _SAP_NAMESPACE_EXTRA).
_SAP_NAMESPACE = re.compile(r"^/(?:SAP[A-Z0-9_]*|[01][A-Z0-9_]*)/", re.IGNORECASE)

# Một số namespace SAP giữ riêng cho bên thứ ba (DB vendor, add-on...) không
# theo quy ước /SAP.../ hay /[01].../ ở trên (ví dụ /ORACLE/ dùng cho DBA
# Cockpit Oracle). Bổ sung tại đây khi phát hiện namespace giữ riêng khác mà
# _SAP_NAMESPACE không bắt được.
_SAP_NAMESPACE_EXTRA = {"ORACLE"}

# Z*, Y*, $* (local) hoặc namespace khách hàng /XXX/… — đây cũng chỉ là kiểm
# tra cú pháp; mọi /XXX/ không nằm trong danh sách đen ở trên được coi là
# namespace khách hàng, kể cả khi thực tế nó có thể do SAP giữ riêng.
# L/SAPL + Z/Y: include (LZFGTOP, LZFGF01) và main program (SAPLZFG) của
# function group khách hàng ZFG — SAP sinh tên này, không đổi được.
_CUSTOM_NS = re.compile(r"^(?:(?:(?:SAP)?L)?[ZY]|\$|/[A-Z0-9_]{1,8}/)", re.IGNORECASE)

# Tên object ABAP hợp lệ: tiền tố namespace /XXX/ tùy chọn, theo sau là tối đa
# 40 ký tự chữ/số/underscore/$ (object local như $TMP dùng dấu $). Khớp toàn
# bộ chuỗi — không chỉ tiền tố — để chặn khoảng trắng, xuống dòng, dấu gạch
# ngang... lọt qua rồi bị đưa thẳng vào URL ADT.
_VALID_NAME = re.compile(r"^(?:/[A-Z0-9_]{1,8}/)?[A-Z0-9_$]{1,40}$", re.IGNORECASE)

DEFAULT_WRITE_PACKAGES = ["Z*", "Y*", "$TMP"]


def is_local_package(package: str) -> bool:
    """Package local ($TMP, $FOO) — không gắn transport request."""
    return package.strip().startswith("$")


def write_disabled_message(system: System) -> str:
    """Câu từ chối duy nhất khi hệ tắt ghi — dùng chung để hai nơi không lệch nhau."""
    return (f"Error: writing is disabled on system {system.name!r} "
            f"(set allow_write=true in systems.json)")


def delete_disabled_message(system: System) -> str:
    return (f"Error: deleting is disabled on system {system.name!r} "
            f"(set allow_delete=true in systems.json or in the web admin)")


def debug_disabled_message(system: System) -> str:
    """Câu từ chối duy nhất khi hệ tắt debugger."""
    return (f"Error: the debugger is disabled on system {system.name!r} "
            f"(set allow_debug=true in systems.json). Group D tools can run "
            f"arbitrary ABAP, so they are disabled by default.")


def _is_sap_reserved_namespace(name: str) -> bool:
    """True nếu tên nằm trong namespace mà SAP giữ riêng (theo quy ước hoặc
    theo danh sách bổ sung _SAP_NAMESPACE_EXTRA)."""
    if _SAP_NAMESPACE.match(name):
        return True
    m = re.match(r"^/([A-Z0-9_]{1,8})/", name, re.IGNORECASE)
    return bool(m) and m.group(1).upper() in _SAP_NAMESPACE_EXTRA


def gate_name(object_type: str, name: str) -> str:
    """Name to pass to check_write. Customer lock objects are EZ*/EY*, so
    gate the Z*/Y* part; ESFLIGHT (-> SFLIGHT) is still SAP standard."""
    name = (name or "").strip()
    if (object_type or "").strip().upper() == "ENQU" and name[:1].upper() == "E":
        return name[1:]
    return name


def check_write(system: System, package: str, object_name: str,
                transport: str | None = None,
                enforce_transport: bool = True) -> str | None:
    """Trả câu lỗi đầu tiên vi phạm, hoặc None nếu được phép ghi.

    enforce_transport=True (mặc định) fail-safe: quên truyền cờ này không
    được phép âm thầm tắt kiểm tra transport. Chỉ đặt enforce_transport=False
    khi transport được truyền thẳng xuống ADT và ADT tự chịu trách nhiệm gắn
    nó vào request (ví dụ create_object).
    """
    if not system.allow_write:
        return write_disabled_message(system)

    name = (object_name or "").strip()
    if not name:
        return "Error: object name is missing"
    if _is_sap_reserved_namespace(name):
        return (f"Error: {name!r} is in an SAP-reserved namespace — "
                f"this server never modifies SAP objects")
    if not _CUSTOM_NS.match(name):
        return (f"Error: {name!r} is in the SAP standard namespace — "
                f"this server never modifies SAP standard objects")
    if not _VALID_NAME.match(name):
        return f"Error: {name!r} is not a valid ABAP object name"

    pkg = (package or "").strip().upper()
    if not pkg:
        return "Error: could not determine the target package"
    patterns = system.write_packages or DEFAULT_WRITE_PACKAGES
    # patterns là các glob fnmatch, không phải tiền tố: ["Z"] chỉ khớp đúng
    # tên "Z", hầu như luôn phải viết ["Z*"] để khớp mọi package bắt đầu bằng Z.
    if not any(fnmatch.fnmatch(pkg, p.upper()) for p in patterns):
        return f"Error: package {pkg!r} is not in write_packages {patterns}"

    if system.write_objects is not None:
        upper = name.upper()
        if not any(fnmatch.fnmatch(upper, p.upper())
                   for p in system.write_objects):
            return (f"Error: object {name!r} is not in write_objects "
                    f"{system.write_objects}")

    if (enforce_transport and system.require_transport
            and not is_local_package(pkg) and not (transport or "").strip()):
        return (f"Error: package {pkg} is transportable — the transport parameter "
                f"is required (use ListTransports or CreateTransport to get a "
                f"request number)")

    return None
