# src/sap_mcp/tools/workflow.py
"""Tool tổng hợp: so sánh, sao chép, format, và trao đổi file với đĩa."""
from ..adt import clone, compare, devtools, fileio
from ._registry import ToolContext, call


def register(mcp, ctx: ToolContext, tool) -> None:
    @tool("CompareSource")
    def compare_source(system: str, left_type: str, left_name: str,
                       right_type: str, right_name: str,
                       left_parent: str | None = None,
                       right_parent: str | None = None,
                       context: int = 3) -> str:
        """Unified diff giữa source của hai object bất kỳ."""
        return call(ctx, system, lambda s: compare.compare_source(
            s, left_type, left_name, right_type, right_name,
            left_parent, right_parent, context))

    @tool("CloneObject")
    def clone_object(system: str, object_type: str, source_name: str,
                     target_name: str, package: str,
                     transport: str | None = None,
                     activate: bool = True) -> str:
        """Sao chép object sang tên mới, đổi luôn tham chiếu tên trong source."""
        return call(ctx, system, lambda s: clone.clone_object(
            s, object_type, source_name, target_name, package, transport,
            activate))

    @tool("PrettyPrint")
    def pretty_print(system: str, source: str) -> str:
        """Format source ABAP theo thiết lập pretty printer của hệ."""
        return call(ctx, system, lambda s: devtools.pretty_print(s, source))

    @tool("ImportFromFile")
    def import_from_file(system: str, path: str, package: str | None = None,
                         transport: str | None = None, activate: bool = True,
                         parent: str | None = None) -> str:
        """Đĩa → SAP. Nhận diện object type theo đuôi file, tự tạo nếu chưa có.

        Đuôi hợp lệ: .prog.abap .clas.abap .intf.abap .fugr.abap .func.abap
        .incl.abap .ddls.asddls .ddlx.asddlxs .bdef.asbdef .srvd.srvdsrv
        """
        return call(ctx, system, lambda s: fileio.import_from_file(
            s, path, package, transport, activate, parent))

    @tool("ExportToFile")
    def export_to_file(system: str, object_type: str, name: str,
                       directory: str, parent: str | None = None) -> str:
        """SAP → đĩa. Đặt tên file theo quy ước abapGit."""
        return call(ctx, system, lambda s: fileio.export_to_file(
            s, object_type, name, directory, parent))
