from ..adt import cds, ddic, exits, navigate, query, users
from ..transport.errors import AdtError
from . import format as fmt
from ._registry import ToolContext, call

_QUERY_HINT = ("\n(Hint: if you are unsure of a table/column name, call GetTableStructure. "
               "If the error is in another language, call again with system 'SYS:EN'.)")


def _hinted(out: str) -> str:
    return out + _QUERY_HINT if out.startswith("Error") else out


def register(mcp, ctx: ToolContext, tool) -> None:

    @tool("RunQuery")
    def run_query(system: str, sql: str,
                  max_rows: int = query.DEFAULT_ROWS) -> str:
        """Run a read-only Open SQL SELECT and return the result rows (max 500).

        Use for joins, aggregates (COUNT, SUM, GROUP BY) or any query beyond
        one table. Prefer GetTableContents for plain rows of one table; call
        GetTableStructure first when unsure of column names.

        SELECT (or WITH) only; SAP rejects any write statement here. Use ABAP
        Open SQL syntax, not native SQL, e.g.
        SELECT bukrs, butxt FROM t001 WHERE land1 = 'DE'
        Rejected by SAP: literals containing line breaks, a column/alias twice
        in the SELECT list. Data is client-dependent: system 'DEV:200' reads
        client 200. CURR amounts get the currency's real decimals when the
        matching currency column is selected too (e.g. WSL with RWCUR).
        """
        return _hinted(call(ctx, system, lambda s: fmt.table_data(
            query.display_amounts(s, query.run_query(s, sql, max_rows)),
            f", increase max_rows (limit {query.MAX_ROWS})")))

    @tool("GetTableStructure")
    def get_table_structure(system: str, table: str) -> str:
        """Column list of a DDIC table, structure, view or CDS view/entity: key, type, length, data element, check table, description; plus whether its data is client-dependent.

        Use before RunQuery/GetTableContents to get exact column names, or
        when the user asks which fields a table has. Prefer
        GetSource(object_type="DDLS") for a CDS view's full definition,
        GetTableContents for the data itself.
        """
        return call(ctx, system, lambda s: fmt.table_structure(
            ddic.table_structure(s, table), system))

    @tool("FindExitRegistrations")
    def find_exit_registrations(system: str, name: str,
                                max_rows: int = query.DEFAULT_ROWS) -> str:
        """Find where a name is registered as a BTE (business transaction event), classic BAdI, enhancement or customer exit (SMOD/CMOD), in both directions.

        Use when code runs but FindReferences shows no caller, or the user
        asks which BTE/BAdI/exit calls a function module or class, or what is
        attached to an event. Prefer GetTypeHierarchy for implementations of
        a kernel BAdI interface, FindReferences for static callers.

        name: function module, class, BTE event/process, BAdI definition or
        implementation, enhancement; '*' wildcard allowed, e.g. 'Z_FI_*'.
        Searches TBE31/32/34, TPS31/32/34, SXC_EXIT, SXC_CLASS, ENHOBJ,
        MODSAP, MODACT. Results are client-specific.
        """
        return call(ctx, system, lambda s: fmt.registrations(
            exits.registrations(s, name, max_rows), name))

    @tool("GetTableContents")
    def get_table_contents(system: str, table: str,
                           max_rows: int = query.DEFAULT_ROWS,
                           where: str = "", columns: str = "") -> str:
        """Read rows of one table or view without writing SQL; returns a result table (max 500 rows).

        Use to look at data in a single table, e.g. "show T001 for country
        DE". Prefer RunQuery for joins, aggregates or counting.
        where: Open SQL condition without the WHERE keyword, e.g.
        "land1 = 'DE'". columns: comma-separated list, default *.
        Data is client-dependent: system 'DEV:200' reads client 200.
        """
        return _hinted(call(ctx, system, lambda s: fmt.table_data(
            query.display_amounts(
                s, query.table_contents(s, table, max_rows, where, columns)),
            f", increase max_rows (limit {query.MAX_ROWS})")))

    @tool("FindDefinition")
    def find_definition(system: str, object_type: str, name: str,
                        symbol: str = "", line: int = 0, column: int = 0,
                        occurrence: int = 1) -> str:
        """Resolve a symbol in an object's source (variable, type, class, method, function module); returns its kind, name, declared type, short description and components (go to definition, F3).

        Use when the user asks what something in the code is, what type a
        variable has, or which methods a referenced class offers. Pass
        `symbol` (its `occurrence`-th appearance outside comments is used) or
        line/column. Prefer GetSource to read the body, FindReferences for
        where-used.
        """
        return call(ctx, system, lambda s: fmt.definition(
            navigate.find_definition(s, object_type, name, symbol, line,
                                     column, occurrence)))

    @tool("FindReferences")
    def find_references(system: str, object_type: str, name: str,
                        max_results: int = 100, snippets: bool = True) -> str:
        """Where-used list of an object (class, interface, program, function module, table, data element, ...): total count, places with the most usages, and the code line at each usage.

        Use when the user asks who calls or uses something, what breaks if it
        changes, or whether it is still needed. Only static usages are found:
        if nothing calls it but it still runs (BTE, BAdI, customer exit,
        CALL FUNCTION with a variable), use FindExitRegistrations. Prefer
        GrepObjects/GrepPackages to search arbitrary text.
        max_results caps the usages shown; snippets=False skips the code
        lines (they usually make GetSource on each caller unnecessary).
        """
        def run(s):
            result = navigate.find_references(s, object_type, name)
            code = {}
            if snippets:
                shown = (result.get("usages") or [])[:max(1, int(max_results))]
                try:
                    code = navigate.usage_snippets(s, [u["ident"] for u in shown])
                except AdtError:
                    code = {}
            return fmt.references(result, max_results, code)
        return call(ctx, system, run)

    @tool("GetCdsDependencies")
    def get_cds_dependencies(system: str, ddls: str, max_lines: int = 300) -> str:
        """Whole SQL dependency tree of a CDS view, as Eclipse's Dependency Analyzer shows it: every FROM/JOIN source on every level, with its type and whether it has an access control (DCL).

        Use when the user asks what a CDS view reads from, which tables are
        behind it, why it is slow, or what a change to a base view affects
        upwards. Associations are not part of the tree (they are not SQL
        sources until used). Prefer GetSource(object_type="DDLS") for the
        view's own definition, FindReferences for who uses the view.
        ddls: the DDL source name (usually the CDS view name).
        """
        return call(ctx, system, lambda s: fmt.cds_dependencies(
            cds.dependency_tree(s, ddls), max(1, int(max_lines))))

    @tool("GetAnnotationChain")
    def get_annotation_chain(system: str, entity: str, element: str = "",
                             variant: str = "") -> str:
        """Annotations in effect on a CDS entity or one of its elements, each with the object it comes from (the CDS itself, a base view, a metadata extension, a data element); overridden values are listed apart.

        Use when the user asks why a Fiori field has a certain label, why it
        is (not) shown or searchable, or which metadata extension wins.
        Prefer GetSource(object_type="DDLX") to read one metadata extension.
        element: field name as written in the CDS; empty = entity-level only.
        variant: metadata extension variant, if the app uses one.
        """
        label = entity.strip().upper() + (f".{element.strip()}" if element.strip() else "")
        return call(ctx, system, lambda s: fmt.annotation_chain(
            cds.annotation_chain(s, entity, element, variant), label,
            element.strip()))

    @tool("FindUser")
    def find_user(system: str, query: str = "", max_results: int = 20) -> str:
        """Find SAP users whose user id or full name contains the query (case and Vietnamese accents ignored); returns user id and full name.

        Use when the user names a person and a user id is needed (dump,
        transport owner, trace or breakpoint user), or asks who a user id
        is. Empty query lists all users (cut at max_results).
        """
        return call(ctx, system, lambda s: fmt.users(
            *users.find_users(s, query), query, max(1, int(max_results))))
