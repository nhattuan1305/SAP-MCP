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
        where = f" (line {m['line']})" if m["line"] else ""
        lines.append(f"  - {m['text']}{where}")
    return "\n".join(lines)


def _format_activation_errors(messages: list[dict]) -> str:
    lines = []
    for m in messages:
        where = f" (line {m['line']})" if m.get("line") else ""
        lines.append(f"  - {m['text']}{where}")
    return "\n".join(lines)


_INCLUDE_BODY = ('<?xml version="1.0" encoding="UTF-8"?>'
                 '<class:abapClassInclude '
                 'xmlns:class="http://www.sap.com/adt/oo/classes" '
                 'xmlns:adtcore="http://www.sap.com/adt/core" '
                 'adtcore:name="dummy" class:includeType={kind}/>')


def _ensure_class_include(session: AdtSession, name: str, include: str,
                          transport: str | None) -> None:
    """Tạo include của class nếu chưa có (thường là testclasses).

    Class mới tạo chưa có include test: ghi thẳng vào thì SAP trả 500 "CCAU
    does not have any inactive version", còn check cú pháp trên include chưa
    có chỉ ra một cảnh báo — lỗi thật lọt qua. Đo trên NW 758.
    """
    try:
        source_mod.get_source(session, "CLAS", name, include=include)
        return
    except AdtError as e:
        if e.status != 404:
            raise
    from xml.sax.saxutils import quoteattr
    handle = crud.lock(session, "CLAS", name)
    params = {"lockHandle": handle}
    if transport:
        params["corrNr"] = transport
    try:
        session.post(uri.root_path("CLAS", name) + "/includes",
                     body=_INCLUDE_BODY.format(kind=quoteattr(include.lower())),
                     content_type="application/*", params=params,
                     stateful=True,
                     action=f"creating include {include} for CLAS {name.upper()}")
    finally:
        crud.unlock(session, "CLAS", name, handle)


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

    if include and include.lower() != "main" and code == "CLAS":
        try:
            _ensure_class_include(session, name, include, transport)
        except AdtError as e:
            return str(e)

    messages = devtools.syntax_check(session, object_type, name,
                                     source=new_source, parent=parent,
                                     include=include)
    if devtools.errors(messages):
        return (f"Error: {label} has syntax errors. Nothing was written:\n"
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
                f". The object may still be locked on system {session.system.name!r}")
        return f"{put_error}{tail}"

    stranded = ("" if unlocked else
                f"\n  WARNING: the source was written but the lock on {label} "
                f"could NOT be released. The object may be locked for other "
                f"users. Try UnlockObject, or wait for the lock to expire.")

    if not activate:
        return f"OK: {prefix} {label} (not activated){stranded}"

    act_errors = devtools.activate(session, [(object_type, name, parent)])
    if act_errors:
        return (f"Error: wrote {label} but activation failed:\n"
                f"{_format_activation_errors(act_errors)}{stranded}")
    return f"OK: {prefix} {label} and activated it{stranded}"


def write_source(session: AdtSession, object_type: str, name: str,
                 source: str, package: str | None = None,
                 transport: str | None = None, activate: bool = True,
                 parent: str | None = None, include: str | None = None,
                 description: str | None = None) -> str:
    """Upsert: tạo object nếu chưa có, rồi ghi source và activate."""
    try:
        code = uri.kind(object_type).code
    except ValueError as e:
        return f"Error: {e}"
    label = f"{code} {name.upper()}"

    try:
        already = crud.exists(session, object_type, name, parent)
    except AdtError as e:
        return str(e)

    if already:
        # The object's own package wins over the argument. FUNC and INCL
        # metadata carry no packageRef, so the argument is the fallback.
        target_package = source_mod.object_package(
            session, object_type, name, parent) or package or ""
        try:
            return _write(session, object_type, name, source, target_package,
                          transport, activate, parent, include, "wrote")
        except AdtError as e:
            return str(e)

    if not package:
        return (f"Error: {label} does not exist. The package parameter is "
                f"required to create it")
    gate = check_write(session.system, package, name, transport,
                       enforce_transport=True)
    if gate:
        return gate
    # No syntax check before the create: an object that doesn't exist yet has
    # no attributes, so SAP reports false errors (DEV: "fixed point arithmetic
    # flag" for DEMO_DYNPRO_TABCONT_LOOP) or none at all (CLAS). Bad code is
    # caught by the check in _write and the new object is rolled back.
    try:
        crud.create(session, object_type, name, package,
                    description=description or label,
                    transport=transport, parent=parent)
    except (AdtError, ValueError) as e:
        return f"Error: could not create {label}: {e}"

    try:
        result = _write(session, object_type, name, source, package,
                        transport, activate, parent, include, "created")
    except AdtError as e:
        result = str(e)
    if result.startswith("OK"):
        return result
    return result + rollback_note(session, object_type, name, package,
                                  transport, parent)


def rollback_note(session: AdtSession, object_type: str, name: str,
                  package: str, transport: str | None,
                  parent: str | None = None) -> str:
    """Delete an object created by this call after a later step failed."""
    label = f"{uri.kind(object_type).code} {name.upper()}"
    try:
        crud.delete(session, object_type, name, transport, parent)
        return f"\n  Rolled back: the new {label} was deleted again. Nothing was left behind."
    except (AdtError, ValueError) as e:
        return (f"\n  WARNING: the new {label} WAS created in {package.upper()} "
                f"and could not be deleted again ({e}). Remove it with "
                f"DeleteObject.")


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

    # Gate before reading: a standard object must be refused up front.
    package = source_mod.object_package(session, object_type, name,
                                        parent) or ""
    gate = check_write(session.system, package, name, transport,
                       enforce_transport=True)
    if gate:
        return gate

    try:
        current = source_mod.get_source(session, object_type, name, parent,
                                        include)
    except AdtError as e:
        return str(e)

    # SAP returns CRLF, agents send LF: a multi-line `old` never matched.
    current = current.replace("\r\n", "\n")
    old, new = old.replace("\r\n", "\n"), new.replace("\r\n", "\n")
    occurrences = current.count(old)
    if occurrences == 0:
        return (f"Error: the text to replace was not found in {label}. "
                f"Re-read the source with GetSource and copy it verbatim")
    if occurrences > 1:
        return (f"Error: the text to replace occurs {occurrences} times in "
                f"{label}. Add surrounding context so that `old` is unique")

    try:
        return _write(session, object_type, name, current.replace(old, new, 1),
                      package, transport, activate, parent, include, "edited")
    except AdtError as e:
        return str(e)
