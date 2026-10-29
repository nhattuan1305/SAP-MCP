from ..adt import search as search_mod
from . import format as fmt
from ._registry import ToolContext, call


def register(mcp, ctx: ToolContext, tool) -> None:
    @tool("SearchObject")
    def search_object(system: str, query: str, max_results: int = 20) -> str:
        """Search ABAP objects by name/wildcard, e.g. 'ZCL_ORDER*'.

        Transactions (TRAN) also show the program they call, if TSTC is readable.
        Each line has a uri in [ ]: pass it directly to GetSource(uri=...) or
        GrepObjects to keep reading, without needing to know the object type.
        """
        return call(ctx, system, lambda s: fmt.objects(
            search_mod.search_objects(s, query, max_results)))

    @tool("GrepObjects")
    def grep_objects(system: str, uris: list[str], pattern: str,
                     ignore_case: bool = False) -> str:
        """Search a regex in the source of several objects (uris from SearchObject/GetPackage)."""
        return call(ctx, system, lambda s: fmt.grep_result(
            search_mod.grep_objects(s, uris, pattern, ignore_case)))

    @tool("GrepPackages")
    def grep_packages(system: str, packages: list[str], pattern: str,
                      recursive: bool = False, ignore_case: bool = False,
                      max_objects: int = 100) -> str:
        """Search a regex across several packages, optionally recursing into subpackages."""
        def run(session):
            return fmt.grep_result(search_mod.merge_grep([
                search_mod.grep_package(session, package, pattern, recursive,
                                        ignore_case, max_objects)
                for package in packages]))

        return call(ctx, system, run)

    @tool("GrepObject", expert=True)
    def grep_object(system: str, uri: str, pattern: str,
                    ignore_case: bool = False) -> str:
        """Search a regex in the source of ONE object."""
        return call(ctx, system, lambda s: fmt.grep_result(
            search_mod.grep_objects(s, [uri], pattern, ignore_case)))

    @tool("GrepPackage", expert=True)
    def grep_package(system: str, package: str, pattern: str,
                     recursive: bool = False, ignore_case: bool = False,
                     max_objects: int = 100) -> str:
        """Search a regex in ONE package."""
        return call(ctx, system, lambda s: fmt.grep_result(
            search_mod.grep_package(s, package, pattern, recursive,
                                    ignore_case, max_objects)))
