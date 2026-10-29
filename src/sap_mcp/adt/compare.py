# src/sap_mcp/adt/compare.py
"""So sánh source của hai object bất kỳ."""
import difflib

from ..transport.session import AdtSession
from . import uri
from .source import get_source


def compare_source(session: AdtSession, left_type: str, left_name: str,
                   right_type: str, right_name: str,
                   left_parent: str | None = None,
                   right_parent: str | None = None,
                   context: int = 3) -> str:
    """Unified diff giữa hai object. Chuỗi rỗng nghĩa là giống hệt nhau."""
    left_label = f"{uri.kind(left_type).code} {left_name.upper()}"
    right_label = f"{uri.kind(right_type).code} {right_name.upper()}"
    left = get_source(session, left_type, left_name, left_parent)
    right = get_source(session, right_type, right_name, right_parent)
    diff = list(difflib.unified_diff(
        left.splitlines(keepends=True), right.splitlines(keepends=True),
        fromfile=left_label, tofile=right_label, n=context))
    if not diff:
        return f"The two objects are identical: {left_label} and {right_label}"
    return "".join(diff)
