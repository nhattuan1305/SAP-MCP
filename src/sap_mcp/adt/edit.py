# src/sap_mcp/adt/edit.py
"""Chu trình ghi hoàn chỉnh: kiểm tra → khoá → ghi → nhả khoá → activate.

Mọi hàm ở đây trả CHUỖI (OK…/Error: …) chứ không ném, vì đây là ranh giới
nghiệp vụ mà tool gọi thẳng.
"""
from ..config.safety import check_write
from ..transport.errors import AdtError
from ..transport.session import AdtSession
from . import crud, devtools, source as source_mod, uri


def _format_check_errors(messages: list[dict]) -> str:
    lines = []
    for m in devtools.errors(messages):
        where = f" (dòng {m['line']})" if m["line"] else ""
        lines.append(f"  - {m['text']}{where}")
    return "\n".join(lines)


def _format_activation_errors(messages: list[dict]) -> str:
    lines = []
    for m in messages:
        where = f" (dòng {m['line']})" if m.get("line") else ""
        lines.append(f"  - {m['text']}{where}")
    return "\n".join(lines)


def _write(session: AdtSession, object_type: str, name: str, new_source: str,
           package: str, transport: str | None, activate: bool,
           parent: str | None, include: str | None, prefix: str) -> str:
    """Các bước 4–9 của spec §9. package đã được xác định trước."""
    code = uri.kind(object_type).code
    label = f"{code} {name.upper()}"

    gate = check_write(session.system, package, name, transport,
                       enforce_transport=True)
    if gate:
        return gate

    messages = devtools.syntax_check(session, object_type, name,
                                     source=new_source, parent=parent)
    if devtools.errors(messages):
        return (f"Error: {label} có lỗi cú pháp — KHÔNG ghi gì cả:\n"
                f"{_format_check_errors(messages)}")

    handle = crud.lock(session, object_type, name, parent)
    put_error = None
    try:
        source_mod.put_source(session, object_type, name, new_source, handle,
                              transport, parent, include)
    except AdtError as e:
        put_error = str(e)
    finally:
        unlocked = crud.unlock(session, object_type, name, handle, parent)

    if put_error:
        tail = ("" if unlocked else
                f" — object có thể còn bị khoá trên hệ {session.system.name!r}")
        return f"{put_error}{tail}"

    stranded = ("" if unlocked else
                f"\n  CẢNH BÁO: ghi xong nhưng KHÔNG nhả được lock trên {label}. "
                f"Object có thể đang bị khoá với người dùng khác — thử "
                f"UnlockObject, hoặc chờ lock tự hết hạn.")

    if not activate:
        return f"OK: {prefix} {label} (chưa activate){stranded}"

    act_errors = devtools.activate(session, [(object_type, name, parent)])
    if act_errors:
        return (f"Error: đã ghi {label} nhưng activate thất bại:\n"
                f"{_format_activation_errors(act_errors)}{stranded}")
    return f"OK: {prefix} {label} và đã activate{stranded}"


def write_source(session: AdtSession, object_type: str, name: str,
                 source: str, package: str | None = None,
                 transport: str | None = None, activate: bool = True,
                 parent: str | None = None, include: str | None = None) -> str:
    """Upsert: tạo object nếu chưa có, rồi ghi source và activate."""
    try:
        code = uri.kind(object_type).code
    except ValueError as e:
        return f"Error: {e}"

    try:
        already = crud.exists(session, object_type, name, parent)
    except AdtError as e:
        return str(e)

    created = False
    if already:
        target_package = package or source_mod.object_package(
            session, object_type, name, parent) or ""
        prefix = "đã ghi"
    else:
        if not package:
            return (f"Error: {code} {name.upper()} chưa tồn tại — cần tham số "
                    f"package để tạo mới")
        target_package = package
        gate = check_write(session.system, package, name, transport,
                           enforce_transport=True)
        if gate:
            return gate
        try:
            crud.create(session, object_type, name, package,
                        description=f"{code} {name.upper()}",
                        transport=transport, parent=parent)
        except (AdtError, ValueError) as e:
            return f"Error: không tạo được {code} {name.upper()}: {e}"
        created = True
        prefix = "đã tạo mới"

    try:
        result = _write(session, object_type, name, source, target_package,
                        transport, activate, parent, include, prefix)
    except AdtError as e:
        result = str(e)

    if created and not result.startswith("OK"):
        result += (f"\n  Lưu ý: vỏ {code} {name.upper()} rỗng ĐÃ được tạo trong "
                   f"{target_package.upper()} và vẫn còn trên hệ. Sửa lỗi rồi gọi "
                   f"lại WriteSource, hoặc dùng DeleteObject để xoá nó.")
    return result


def edit_source(session: AdtSession, object_type: str, name: str,
                old: str, new: str, transport: str | None = None,
                activate: bool = True, parent: str | None = None,
                include: str | None = None) -> str:
    """Thay chính xác một đoạn `old` bằng `new` trong source của object."""
    try:
        code = uri.kind(object_type).code
    except ValueError as e:
        return f"Error: {e}"
    label = f"{code} {name.upper()}"

    if not session.system.allow_write:
        return check_write(session.system, "", name)

    try:
        current = source_mod.get_source(session, object_type, name, parent,
                                        include)
    except AdtError as e:
        return str(e)

    occurrences = current.count(old)
    if occurrences == 0:
        return (f"Error: không tìm thấy đoạn cần thay trong {label} — "
                f"đọc lại source bằng get_source rồi copy đúng nguyên văn")
    if occurrences > 1:
        return (f"Error: đoạn cần thay xuất hiện {occurrences} lần trong "
                f"{label} — thêm ngữ cảnh xung quanh để `old` là duy nhất")

    try:
        package = source_mod.object_package(session, object_type, name,
                                            parent) or ""
        return _write(session, object_type, name, current.replace(old, new, 1),
                      package, transport, activate, parent, include, "đã sửa")
    except AdtError as e:
        return str(e)
