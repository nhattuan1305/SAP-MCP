# src/sap_mcp/adt/fileio.py
"""Đưa source giữa đĩa và SAP mà không phải đi qua context của agent."""
import os

from ..transport.errors import AdtError
from ..transport.session import AdtSession
from . import edit, uri
from .clone import write_class
from .source import class_sources, get_source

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

# Class include → abapGit file part: zcl_x.clas.<part>.abap
CLASS_FILES = {"definitions": "locals_def", "implementations": "locals_imp",
               "macros": "macros", "testclasses": "testclasses"}


def class_include_of(path: str) -> tuple[str, str] | None:
    """(class name, include) for a class include file, else None."""
    base = os.path.basename(path).lower()
    for include, part in CLASS_FILES.items():
        ext = f".clas.{part}.abap"
        if base.endswith(ext):
            return base[: -len(ext)].upper(), include
    return None


def detect(path: str) -> tuple[str, str]:
    """(object_type, name) suy từ tên file. Ném ValueError nếu đuôi lạ."""
    base = os.path.basename(path).lower()
    included = class_include_of(base)
    if included:
        return "CLAS", included[0]
    for ext, code in EXTENSIONS.items():
        if base.endswith(ext):
            return code, base[: -len(ext)].upper()
    raise ValueError(
        f"unrecognized file extension of {os.path.basename(path)!r}; "
        f"valid: {', '.join(sorted(EXTENSIONS))}")


def filename_for(object_type: str, name: str) -> str:
    """Tên file theo quy ước abapGit cho một object."""
    code = uri.kind(object_type).code
    if code not in SUFFIX:
        raise ValueError(f"no file naming convention for type {code}")
    return f"{name.lower()}{SUFFIX[code]}"


def export_to_file(session: AdtSession, object_type: str, name: str,
                   directory: str, parent: str | None = None) -> str:
    """SAP → đĩa. Trả đường dẫn file đã ghi. Thư mục chưa có thì tự tạo.

    A class also gets one file per non-empty include (abapGit naming).
    """
    try:
        filename = filename_for(object_type, name)
        if uri.kind(object_type).code == "CLAS":
            parts = class_sources(session, name)
        else:
            parts = {"main": get_source(session, object_type, name, parent)}
    except (AdtError, ValueError) as e:
        return f"Error: {e}" if isinstance(e, ValueError) else str(e)
    os.makedirs(directory, exist_ok=True)
    written = []
    for include, source in parts.items():
        fname = (filename if include == "main" else
                 f"{name.lower()}.clas.{CLASS_FILES[include]}.abap")
        path = os.path.join(directory, fname)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(source)
        written.append(f"{path} ({len(source.splitlines())} lines)")
    label = f"{uri.kind(object_type).code} {name.upper()}"
    if len(written) == 1:
        return f"OK: wrote {label} to {written[0]}"
    return (f"OK: wrote {label} to {len(written)} files:\n  "
            + "\n  ".join(written))


def import_from_file(session: AdtSession, path: str,
                     package: str | None = None,
                     transport: str | None = None, activate: bool = True,
                     parent: str | None = None) -> str:
    """Đĩa → SAP. Tự nhận diện type theo đuôi file, tự tạo nếu chưa có.

    A main class file brings its sibling include files from the same
    directory; a single include file writes only that include.
    """
    if not os.path.isfile(path):
        return f"Error: file {path!r} not found"
    try:
        object_type, name = detect(path)
    except ValueError as e:
        return f"Error: {e}"
    with open(path, encoding="utf-8") as f:
        source = f.read()
    included = class_include_of(path)
    if included:
        return edit.write_source(session, "CLAS", name, source, package,
                                 transport, activate, include=included[1])
    if object_type != "CLAS":
        return edit.write_source(session, object_type, name, source, package,
                                 transport, activate, parent)
    parts = {"main": source}
    prefix = os.path.basename(path)[: -len(".clas.abap")]
    for include in ("definitions", "macros", "implementations", "testclasses"):
        sibling = os.path.join(os.path.dirname(path),
                               f"{prefix}.clas.{CLASS_FILES[include]}.abap")
        if os.path.isfile(sibling):
            with open(sibling, encoding="utf-8") as f:
                parts[include] = f.read()
    return write_class(session, name, parts, package, transport, activate)
