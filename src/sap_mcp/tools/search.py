from ..adt import search as search_mod
from . import format as fmt
from ._registry import ToolContext, call


def register(mcp, ctx: ToolContext, tool) -> None:
    @tool("SearchObject")
    def search_object(system: str, query: str, max_results: int = 20) -> str:
        """Find ABAP repository objects by name or name pattern ('ZCL_DEMO*', '*SALES*'); returns type, name, description and uri per object.

        Use when you know (part of) a name but not the exact object, its type
        or its package. Transactions (TRAN) also show the program they start.
        Pass the uri in [ ] to GetSource(uri=...) or GrepObjects.
        Prefer GrepObjects/GrepPackages to search text inside source code,
        GetPackage to list one package, FindReferences for where-used.
        """
        return call(ctx, system, lambda s: fmt.objects(
            search_mod.search_objects(s, query, max_results)))

    @tool("GrepObjects")
    def grep_objects(system: str, uris: list[str], pattern: str,
                     ignore_case: bool = False) -> str:
        """Search a regex in the source code of several known objects; returns object:line: text per match.

        Use to find where a statement, variable, table or text occurs when
        the candidate objects are known (uris from SearchObject or
        GetPackage). Prefer GrepPackages to scan whole packages,
        FindReferences for a complete where-used list of an object."""
        return call(ctx, system, lambda s: fmt.grep_result(
            search_mod.grep_objects(s, uris, pattern, ignore_case)))

    @tool("GrepPackages")
    def grep_packages(system: str, packages: list[str], pattern: str,
                      recursive: bool = False, ignore_case: bool = False,
                      max_objects: int = 100) -> str:
        """Search a regex in the source code of every object in one or more packages; returns object:line: text per match.

        Use when the user asks where some code, text or pattern occurs in a
        package or application area. recursive=True includes subpackages;
        max_objects caps the objects scanned per package (truncation is
        reported). Prefer GrepObjects for a known set of objects,
        FindReferences for where-used of an object."""
        def run(session):
            return fmt.grep_result(search_mod.merge_grep([
                search_mod.grep_package(session, package, pattern, recursive,
                                        ignore_case, max_objects)
                for package in packages]))

        return call(ctx, system, run)

    @tool("GrepObject", expert=True)
    def grep_object(system: str, uri: str, pattern: str,
                    ignore_case: bool = False) -> str:
        """Search a regex in the source of ONE object, given by uri.

        Expert-mode shortcut for GrepObjects with a single uri. Prefer
        GrepObjects."""
        return call(ctx, system, lambda s: fmt.grep_result(
            search_mod.grep_objects(s, [uri], pattern, ignore_case)))

    @tool("GrepPackage", expert=True)
    def grep_package(system: str, package: str, pattern: str,
                     recursive: bool = False, ignore_case: bool = False,
                     max_objects: int = 100) -> str:
        """Search a regex in the source of every object in ONE package.

        Expert-mode shortcut for GrepPackages with a single package. Prefer
        GrepPackages."""
        return call(ctx, system, lambda s: fmt.grep_result(
            search_mod.grep_package(s, package, pattern, recursive,
                                    ignore_case, max_objects)))
