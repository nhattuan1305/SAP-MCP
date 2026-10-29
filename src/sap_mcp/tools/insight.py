from ..adt import ddic, exits, navigate, query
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
        """Run an Open SQL SELECT statement and return the result table.

        SELECT (or WITH) only. SAP itself rejects any write statement at this
        endpoint, so there is no way to modify data from here.

        Use SAP Open SQL syntax, not the database's native SQL. Example:
        SELECT bukrs, butxt FROM t001 WHERE land1 = 'DE'

        If unsure of column names, call GetTableStructure first. SAP rejects:
        literals containing line breaks, and a column/alias appearing twice in
        the SELECT list. Maximum 500 rows; to count, use COUNT( * ) / GROUP BY.
        Data is client-dependent: system 'DEV:200' reads client 200 of DEV.
        Amounts (CURR) are converted to the currency's real decimal places
        when the SELECT includes the matching currency column (e.g. WSL
        together with RWCUR); otherwise the result carries a note.
        """
        return _hinted(call(ctx, system, lambda s: fmt.table_data(
            query.display_amounts(s, query.run_query(s, sql, max_rows)),
            f", increase max_rows (limit {query.MAX_ROWS})")))

    @tool("GetTableStructure")
    def get_table_structure(system: str, table: str) -> str:
        """Columns of a DDIC table/structure/view or CDS view/entity: key, type,
        length, data element, check table, description (English preferred).
        Shows whether the table is client-dependent. Call it before RunQuery
        so you don't have to guess column names.
        """
        return call(ctx, system, lambda s: fmt.table_structure(
            ddic.table_structure(s, table), system))

    @tool("FindExitRegistrations")
    def find_exit_registrations(system: str, name: str,
                                max_rows: int = query.DEFAULT_ROWS) -> str:
        """Where a name is registered as a BTE / BAdI / customer exit.

        Where-used (FindReferences) does NOT see these dynamic calls. name can
        be a function module, class, BTE event/process, BAdI definition or
        implementation, or enhancement. The tool queries both directions in
        TBE31/32/34, TPS31/32/34, SXC_EXIT, SXC_CLASS, ENHOBJ, MODSAP, MODACT.
        Accepts '*' as a wildcard, e.g. 'Z_FI_*'.
        """
        return call(ctx, system, lambda s: fmt.registrations(
            exits.registrations(s, name, max_rows), name))

    @tool("GetTableContents")
    def get_table_contents(system: str, table: str,
                           max_rows: int = query.DEFAULT_ROWS,
                           where: str = "", columns: str = "") -> str:
        """Contents of a table, without writing SQL yourself.

        where takes an Open SQL condition without the WHERE keyword, e.g.
        "land1 = 'DE'". columns is a comma-separated list, default *.
        """
        return _hinted(call(ctx, system, lambda s: fmt.table_data(
            query.display_amounts(
                s, query.table_contents(s, table, max_rows, where, columns)),
            f", increase max_rows (limit {query.MAX_ROWS})")))

    @tool("FindDefinition")
    def find_definition(system: str, object_type: str, name: str,
                        symbol: str = "", line: int = 0, column: int = 0,
                        occurrence: int = 1) -> str:
        """What the symbol at a position in the source is, and where it is defined.

        The simplest way is to pass `symbol`: the server finds its
        `occurrence`-th appearance in the source (skipping comment lines) and
        resolves it there. Or pass line/column directly if you know them.

        Returns the kind, name, short description and list of components.
        Use GetSource to read the body.
        """
        return call(ctx, system, lambda s: fmt.definition(
            navigate.find_definition(s, object_type, name, symbol, line,
                                     column, occurrence)))

    @tool("FindReferences")
    def find_references(system: str, object_type: str, name: str,
                        max_results: int = 100, snippets: bool = True) -> str:
        """Where this object is used (where-used list).

        SAP also returns grouping nodes (package, function group) to build a
        tree; only entries that carry usage information count as real usages.
        Shows up to max_results usages, plus the total count and the places
        with the most usages. snippets=True also prints the code line at each
        usage (line number: code), which is usually enough to avoid calling
        GetSource on each object.

        Only static calls are found. If nothing calls it but the code still
        runs (BTE, BAdI, customer exit, CALL FUNCTION (variable)), use
        FindExitRegistrations.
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
