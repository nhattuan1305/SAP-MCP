# src/sap_mcp/adt/clone.py
"""Sao chép một object sang tên mới, đổi luôn tham chiếu trong source."""
import re

from ..config.safety import check_write
from ..transport.errors import AdtError
from ..transport.session import AdtSession
from . import crud, devtools, edit, uri
from .source import class_sources, get_source


def rename_in_source(source: str, old_name: str, new_name: str) -> str:
    """Đổi mọi lần xuất hiện của old_name (không phân biệt hoa thường, trọn từ).

    Giữ nguyên kiểu chữ của từng lần xuất hiện: `zcl_a` → `zcl_b`,
    `ZCL_A` → `ZCL_B`. `zcl_ab` không bị đụng vì có ranh giới từ.
    """
    pattern = re.compile(rf"\b{re.escape(old_name)}\b", re.IGNORECASE)

    def swap(match: re.Match) -> str:
        return new_name.lower() if match.group(0).islower() else new_name.upper()

    return pattern.sub(swap, source)


def write_class(session: AdtSession, name: str, parts: dict[str, str],
                package: str | None = None, transport: str | None = None,
                activate: bool = True) -> str:
    """Write every include of a class ({include: source}, main first), then
    activate the class once so the includes can see each other."""
    label = f"CLAS {name.upper()}"
    done = []
    for include, text in parts.items():
        result = edit.write_source(
            session, "CLAS", name, text, package=package, transport=transport,
            activate=False, include=None if include == "main" else include)
        if not result.startswith("OK"):
            if done:
                result += (f"\n  Note: {', '.join(done)} of {label} were "
                           f"already written (inactive)")
            return result
        done.append(include)
    written = ", ".join(done)
    if not activate:
        return f"OK: wrote {label} ({written}) (not activated)"
    try:
        errors = devtools.activate(session, [("CLAS", name, None)])
    except AdtError as e:
        return str(e)
    if errors:
        lines = "\n".join(f"  - {m['text']}"
                          + (f" (line {m['line']})" if m.get("line") else "")
                          for m in errors)
        return (f"Error: wrote {label} ({written}) but activation "
                f"failed:\n{lines}")
    return f"OK: wrote {label} ({written}) and activated it"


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
            return (f"Error: {code} {target_name.upper()} already exists. "
                    f"Choose another name or delete it first")
        if code == "CLAS":
            originals = class_sources(session, source_name)
        else:
            originals = {"main": get_source(session, object_type, source_name)}
    except AdtError as e:
        return str(e)

    cloned = {inc: rename_in_source(text, source_name.upper(),
                                    target_name.upper())
              for inc, text in originals.items()}
    if code == "CLAS":
        result = write_class(session, target_name, cloned, package, transport,
                             activate)
    else:
        result = edit.write_source(session, object_type, target_name,
                                   cloned["main"], package=package,
                                   transport=transport, activate=activate)
    if result.startswith("OK"):
        parts = f" ({', '.join(cloned)})" if code == "CLAS" else ""
        return (f"OK: copied {code} {source_name.upper()} → "
                f"{target_name.upper()} in {package.upper()}{parts}")
    return result
