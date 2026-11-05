from ..adt import clone, compare, devtools, fileio
from ._registry import ToolContext, call


def register(mcp, ctx: ToolContext, tool) -> None:
    @tool("CompareSource")
    def compare_source(system: str, left_type: str, left_name: str,
                       right_type: str, right_name: str,
                       left_parent: str | None = None,
                       right_parent: str | None = None,
                       context: int = 3) -> str:
        """Unified diff between the active sources of two objects on one system.

        Use when the user asks how two programs, classes or function modules
        differ, e.g. a Z copy vs its standard original, or a clone vs its
        source. Not for older versions of one object: get the version uri from
        GetObjectInfo and read it with GetSource.
        left_parent/right_parent: function group of a FUNC. context:
        unchanged lines shown around each change."""
        return call(ctx, system, lambda s: compare.compare_source(
            s, left_type, left_name, right_type, right_name,
            left_parent, right_parent, context))

    @tool("CloneObject")
    def clone_object(system: str, object_type: str, source_name: str,
                     target_name: str, package: str,
                     transport: str | None = None,
                     activate: bool = True) -> str:
        """Copy a program, class, interface or other source object to a new name in a package, rename references to the old name inside the source, and activate the copy.

        Use when the user asks to copy, duplicate or make a Z copy of an
        object. For a class every non-empty include (local definitions and
        implementations, macros, test classes) is copied too. Prefer GetSource
        + WriteSource when the copy also needs other changes. transport is
        required for a non-local package."""
        return call(ctx, system, lambda s: clone.clone_object(
            s, object_type, source_name, target_name, package, transport,
            activate))

    @tool("PrettyPrint")
    def pretty_print(system: str, source: str) -> str:
        """Format ABAP source text with the system's pretty printer settings and return it; nothing is saved.

        Use when the user asks to format or beautify ABAP, or before writing
        generated code. Syntax errors found are listed in a Warning above the
        formatted source. Prefer SyntaxCheck to check a saved object.
        """
        def run(session):
            formatted = devtools.pretty_print(session, source)
            found = devtools.standalone_errors(session, source)
            if not found:
                return formatted
            lines = "\n".join(
                f"  - {m['text']}" + (f" (line {m['line']})" if m["line"] else "")
                for m in found)
            return (f"Warning: the source has syntax errors (formatted "
                    f"anyway):\n{lines}\n\n{formatted}")

        return call(ctx, system, run)

    @tool("ImportFromFile")
    def import_from_file(system: str, path: str, package: str | None = None,
                         transport: str | None = None, activate: bool = True,
                         parent: str | None = None) -> str:
        """Upload source from a local file into SAP: detects the object type from the abapGit file extension, creates the object if missing, writes and activates it.

        Use when the code is on disk (abapGit files, ExportToFile output).
        Prefer WriteSource when the source is in the chat.
        Extensions: .prog.abap .clas.abap .intf.abap .fugr.abap .func.abap
        .incl.abap .ddls.asddls .ddlx.asddlxs .bdef.asbdef .srvd.srvdsrv
        A .clas.abap file also imports its sibling include files from the same
        directory; a single include file (e.g. zcl_demo.clas.testclasses.abap)
        writes only that include. package is required for a new object;
        transport for a non-local package.
        """
        return call(ctx, system, lambda s: fileio.import_from_file(
            s, path, package, transport, activate, parent))

    @tool("ExportToFile")
    def export_to_file(system: str, object_type: str, name: str,
                       directory: str, parent: str | None = None) -> str:
        """Save an object's source from SAP to local files named by abapGit conventions; creates the directory if needed.

        Use when the user asks to download, export or back up source to disk,
        or to edit locally and re-import with ImportFromFile. Prefer GetSource
        to just read the code in the chat. A class also gets one file per
        non-empty include (.clas.testclasses.abap, .clas.locals_def.abap,
        .clas.locals_imp.abap, .clas.macros.abap)."""
        return call(ctx, system, lambda s: fileio.export_to_file(
            s, object_type, name, directory, parent))
