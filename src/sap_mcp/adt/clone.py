# src/sap_mcp/adt/clone.py
"""Sao chép một object sang tên mới, đổi luôn tham chiếu trong source."""
import re

from ..config.safety import check_write
from ..transport.errors import AdtError
from ..transport.session import AdtSession
from . import crud, edit, uri
from .source import get_source


def rename_in_source(source: str, old_name: str, new_name: str) -> str:
    """Đổi mọi lần xuất hiện của old_name (không phân biệt hoa thường, trọn từ).

    Giữ nguyên kiểu chữ của từng lần xuất hiện: `zcl_a` → `zcl_b`,
    `ZCL_A` → `ZCL_B`. `zcl_ab` không bị đụng vì có ranh giới từ.
    """
    pattern = re.compile(rf"\b{re.escape(old_name)}\b", re.IGNORECASE)

    def swap(match: re.Match) -> str:
        return new_name.lower() if match.group(0).islower() else new_name.upper()

    return pattern.sub(swap, source)


def clone_object(session: AdtSession, object_type: str, source_name: str,
                 target_name: str, package: str,
                 transport: str | None = None, activate: bool = True) -> str:
    """Sao chép object sang tên mới trong `package`."""
    try:
        code = uri.kind(object_type).code
    except ValueError as e:
        return f"Error: {e}"

    gate = check_write(session.system, package, target_name, transport,
                       enforce_transport=True)
    if gate:
        return gate

    try:
        if crud.exists(session, object_type, target_name):
            return (f"Error: {code} {target_name.upper()} đã tồn tại — "
                    f"chọn tên khác hoặc xoá trước")
        original = get_source(session, object_type, source_name)
    except AdtError as e:
        return str(e)

    cloned = rename_in_source(original, source_name.upper(),
                              target_name.upper())
    result = edit.write_source(session, object_type, target_name, cloned,
                               package=package, transport=transport,
                               activate=activate)
    if result.startswith("OK"):
        return (f"OK: đã sao chép {code} {source_name.upper()} → "
                f"{target_name.upper()} trong {package.upper()}")
    return result
