"""DeleteObject flow: SAP's own deletion check, then the deletion, then a verify.

The caller runs the safety gates (check_write, allow_delete) first.
"""
import httpx

from ..transport.errors import AdtError
from ..transport.session import AdtSession
from . import crud, uri
from .source import function_group_of


def delete_object(session: AdtSession, object_type: str, name: str,
                  transport: str | None = None,
                  parent: str | None = None) -> str:
    """Delete one object if SAP's deletion check allows it. Returns OK/Error text."""
    code = uri.kind(object_type).code
    label = f"{code} {name.upper()}"
    if code == "FUNC" and not parent:
        parent = function_group_of(session, name)
    try:
        verdict = crud.check_deletion(session, code, name, parent)
    except AdtError as e:
        if isinstance(e.__cause__, httpx.TimeoutException):
            return (f"Error: SAP did not finish the deletion check of {label} "
                    f"in time (its where-used list is probably very large). "
                    f"Nothing was deleted")
        return str(e)

    errors = [t for kind, t in verdict["messages"] if kind == "E"]
    warnings = [t for kind, t in verdict["messages"] if kind == "W"]
    if not verdict["ok"]:
        reasons = errors + warnings or [
            f"still used by {verdict['strong']} other objects"
            if verdict["strong"] else "SAP gave no reason"]
        lines = "\n".join(f"  - {r}" for r in reasons)
        return f"Error: SAP refuses to delete {label}. Nothing was deleted:\n{lines}"

    result = crud.delete(session, code, name, transport, parent)
    if crud.exists(session, code, name, parent):
        return f"Error: SAP reported {label} as deleted, but it still exists"

    head = f"OK: deleted {label}"
    recorded = transport or verdict["transport"]
    if recorded:
        head += f" (recorded in transport {recorded.upper()})"
    warnings += [t for kind, t in result["messages"]
                 if kind == "W" and t not in warnings]
    notes = [f"  Warning: {t}" for t in warnings]
    if verdict["weak"] and not warnings:
        notes.append(f"  Warning: {verdict['weak']} other objects still "
                     f"reference it (weak references) and may need fixing")
    return "\n".join([head, *notes])
