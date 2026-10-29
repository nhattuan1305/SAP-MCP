# src/sap_mcp/tools/search.py
"""Tool tìm object và grep regex trên source."""
from ..adt import search as search_mod
from . import format as fmt
from ._registry import ToolContext, call


def register(mcp, ctx: ToolContext, tool) -> None:
    @tool("SearchObject")
    def search_object(system: str, query: str, max_results: int = 20) -> str:
        """Tìm object ABAP theo tên/wildcard, ví dụ 'ZCL_ORDER*'.

        Transaction (TRAN) kèm luôn tên program nó gọi, nếu đọc được TSTC.
        Mỗi dòng có uri trong [ ]: đưa thẳng vào GetSource(uri=...) hoặc
        GrepObjects để đọc tiếp, không cần biết loại object.
        """
        return call(ctx, system, lambda s: fmt.objects(
            search_mod.search_objects(s, query, max_results)))

    @tool("GrepObjects")
    def grep_objects(system: str, uris: list[str], pattern: str,
                     ignore_case: bool = False) -> str:
        """Tìm regex trong source của nhiều object (uris từ SearchObject/GetPackage)."""
        return call(ctx, system, lambda s: fmt.grep_result(
            search_mod.grep_objects(s, uris, pattern, ignore_case)))

    @tool("GrepPackages")
    def grep_packages(system: str, packages: list[str], pattern: str,
                      recursive: bool = False, ignore_case: bool = False,
                      max_objects: int = 100) -> str:
        """Tìm regex trong nhiều package, tuỳ chọn đệ quy xuống subpackage."""
        def run(session):
            return fmt.grep_result(search_mod.merge_grep([
                search_mod.grep_package(session, package, pattern, recursive,
                                        ignore_case, max_objects)
                for package in packages]))

        return call(ctx, system, run)

    @tool("GrepObject", expert=True)
    def grep_object(system: str, uri: str, pattern: str,
                    ignore_case: bool = False) -> str:
        """Tìm regex trong source của MỘT object."""
        return call(ctx, system, lambda s: fmt.grep_result(
            search_mod.grep_objects(s, [uri], pattern, ignore_case)))

    @tool("GrepPackage", expert=True)
    def grep_package(system: str, package: str, pattern: str,
                     recursive: bool = False, ignore_case: bool = False,
                     max_objects: int = 100) -> str:
        """Tìm regex trong MỘT package."""
        return call(ctx, system, lambda s: fmt.grep_result(
            search_mod.grep_package(s, package, pattern, recursive,
                                    ignore_case, max_objects)))
