# src/sap_mcp/adt/fileio.py
"""Đưa source giữa đĩa và SAP mà không phải đi qua context của agent."""
import os

from ..transport.errors import AdtError
from ..transport.session import AdtSession
from . import edit, uri
from .source import get_source

# Đuôi file theo quy ước abapGit — giống bảng của vibing-steampunk.
EXTENSIONS = {
    ".prog.abap": "PROG",
    ".clas.abap": "CLAS",
    ".intf.abap": "INTF",
    ".fugr.abap": "FUGR",
    ".func.abap": "FUNC",
    ".incl.abap": "INCL",
    ".ddls.asddls": "DDLS",
    ".ddlx.asddlxs": "DDLX",
    ".bdef.asbdef": "BDEF",
    ".srvd.srvdsrv": "SRVD",
}

# Ngược lại: object type → đuôi file (lấy đuôi đầu tiên khớp).
SUFFIX = {code: ext for ext, code in reversed(list(EXTENSIONS.items()))}


def detect(path: str) -> tuple[str, str]:
    """(object_type, name) suy từ tên file. Ném ValueError nếu đuôi lạ."""
    base = os.path.basename(path).lower()
    for ext, code in EXTENSIONS.items():
        if base.endswith(ext):
            return code, base[: -len(ext)].upper()
    raise ValueError(
        f"không nhận ra đuôi file của {os.path.basename(path)!r}; "
        f"hợp lệ: {', '.join(sorted(EXTENSIONS))}")


def filename_for(object_type: str, name: str) -> str:
    """Tên file theo quy ước abapGit cho một object."""
    code = uri.kind(object_type).code
    if code not in SUFFIX:
        raise ValueError(f"chưa có quy ước tên file cho type {code}")
    return f"{name.lower()}{SUFFIX[code]}"


def export_to_file(session: AdtSession, object_type: str, name: str,
                   directory: str, parent: str | None = None) -> str:
    """SAP → đĩa. Trả đường dẫn file đã ghi."""
    if not os.path.isdir(directory):
        return f"Error: không thấy thư mục {directory!r}"
    try:
        filename = filename_for(object_type, name)
        source = get_source(session, object_type, name, parent)
    except (AdtError, ValueError) as e:
        return f"Error: {e}" if isinstance(e, ValueError) else str(e)
    path = os.path.join(directory, filename)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(source)
    return (f"OK: đã ghi {uri.kind(object_type).code} {name.upper()} "
            f"({len(source.splitlines())} dòng) ra {path}")


def import_from_file(session: AdtSession, path: str,
                     package: str | None = None,
                     transport: str | None = None, activate: bool = True,
                     parent: str | None = None) -> str:
    """Đĩa → SAP. Tự nhận diện type theo đuôi file, tự tạo nếu chưa có."""
    if not os.path.isfile(path):
        return f"Error: không thấy file {path!r}"
    try:
        object_type, name = detect(path)
    except ValueError as e:
        return f"Error: {e}"
    with open(path, encoding="utf-8") as f:
        source = f.read()
    return edit.write_source(session, object_type, name, source, package,
                             transport, activate, parent)
