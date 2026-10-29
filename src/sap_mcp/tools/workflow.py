from ..adt import clone, compare, devtools, fileio
from ._registry import ToolContext, call


def register(mcp, ctx: ToolContext, tool) -> None:
    @tool("CompareSource")
    def compare_source(system: str, left_type: str, left_name: str,
                       right_type: str, right_name: str,
                       left_parent: str | None = None,
                       right_parent: str | None = None,
                       context: int = 3) -> str:
        """Unified diff between the sources of any two objects."""
        return call(ctx, system, lambda s: compare.compare_source(
            s, left_type, left_name, right_type, right_name,
            left_parent, right_parent, context))

    @tool("CloneObject")
    def clone_object(system: str, object_type: str, source_name: str,
                     target_name: str, package: str,
                     transport: str | None = None,
                     activate: bool = True) -> str:
        """Copy an object to a new name, also renaming name references in the source. For a class, every non-empty include (local definitions/implementations, macros, test classes) is copied too."""
        return call(ctx, system, lambda s: clone.clone_object(
            s, object_type, source_name, target_name, package, transport,
            activate))

    @tool("PrettyPrint")
    def pretty_print(system: str, source: str) -> str:
        """Format ABAP source using the system's pretty printer settings.

        The source is also syntax-checked; errors are listed in a Warning
        above the formatted source.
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
        """Disk -> SAP. Detects the object type from the file extension and creates the object if it does not exist.

        Valid extensions: .prog.abap .clas.abap .intf.abap .fugr.abap .func.abap
        .incl.abap .ddls.asddls .ddlx.asddlxs .bdef.asbdef .srvd.srvdsrv
        A .clas.abap file also imports its sibling include files from the same
        directory; a single class include file (e.g. zcl_x.clas.testclasses.abap)
        writes only that include.
        """
        return call(ctx, system, lambda s: fileio.import_from_file(
            s, path, package, transport, activate, parent))

    @tool("ExportToFile")
    def export_to_file(system: str, object_type: str, name: str,
                       directory: str, parent: str | None = None) -> str:
        """SAP -> disk. Names files using abapGit conventions. A class also gets one file per non-empty include (.clas.testclasses.abap, .clas.locals_def.abap, .clas.locals_imp.abap, .clas.macros.abap). Creates the directory if it does not exist."""
        return call(ctx, system, lambda s: fileio.export_to_file(
            s, object_type, name, directory, parent))
