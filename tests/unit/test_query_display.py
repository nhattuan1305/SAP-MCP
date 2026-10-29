# tests/unit/test_query_display.py
"""What the agent sees from RunQuery: row totals, amounts, cut cells."""
import httpx

from sap_mcp.adt import query
from sap_mcp.config.registry import System
from sap_mcp.tools import format as fmt
from sap_mcp.transport.session import AdtSession


def table(columns, rows, types=None, total=None):
    """Data Preview payload (column-wise), with optional per-column type."""
    types = types or [""] * len(columns)
    cols = "".join(
        f'<dp:columns><dp:metadata dp:name="{c}" dp:type="{types[i]}"/>'
        f"<dp:dataSet>"
        + "".join(f"<dp:data>{r[i]}</dp:data>" for r in rows)
        + "</dp:dataSet></dp:columns>"
        for i, c in enumerate(columns))
    return (f'<dp:tableData xmlns:dp="http://www.sap.com/adt/dataPreview">'
            f"<dp:totalRows>{len(rows) if total is None else total}"
            f"</dp:totalRows>{cols}</dp:tableData>")


def session(answer):
    sent = []

    def handler(r):
        if r.method == "GET":
            return httpx.Response(200, headers={"x-csrf-token": "t"})
        sql = r.content.decode()
        sent.append(sql)
        status, body = answer(sql)
        return httpx.Response(status, text=body)

    system = System.from_dict("DEV", {"url": "https://sap:44300"})
    return AdtSession(system, transport=httpx.MockTransport(handler)), sent


def test_count_is_one_row_not_the_counted_value():
    # Measured on 758: SELECT COUNT( * ) answers totalRows = the count itself.
    s, _ = session(lambda sql: (200, table(["CNT"], [["43"]], total=43)))
    r = query.run_query(s, "SELECT COUNT( * ) AS cnt FROM t001")
    assert (r["total"], r["truncated"]) == (1, False)
    assert "1/1 rows" in fmt.table_data(r) and "more rows available" not in fmt.table_data(r)


def test_total_is_kept_when_the_row_cap_is_hit():
    rows = [[str(i)] for i in range(5)]
    s, _ = session(lambda sql: (200, table(["N"], rows, total=4268)))
    r = query.run_query(s, "SELECT n FROM x", max_rows=5)
    assert (r["total"], r["truncated"]) == (4268, True)


ACDOCA = ("SELECT RBUKRS, RWCUR, WSL FROM ACDOCA WHERE RBUKRS = '1710'"
          "   INTO TABLE @DATA(LT_RESULT) UP TO 50 ROWS .")


def amounts_answer(sql):
    low = sql.lower()
    if "from dd03l" in low:
        return 200, table(["FIELDNAME", "DECIMALS", "REFFIELD"],
                          [["WSL", "000002", "RWCUR"]])
    if "from tcurx" in low:
        return 200, table(["CURRKEY", "CURRDEC"], [["JPY", "0"], ["KWD", "3"]])
    return 200, (table(["RBUKRS", "RWCUR", "WSL"],
                       [["1710", "JPY", "1230.00"], ["1010", "EUR", "12.50"],
                        ["2000", "KWD", "123.45-"]],
                       types=["C", "C", "P"])
                 .replace("<dp:totalRows>", f"<dp:executedQueryString>{ACDOCA}"
                          "</dp:executedQueryString><dp:totalRows>"))


def test_amounts_follow_the_currency_decimals():
    s, sent = session(amounts_answer)
    r = query.display_amounts(s, query.run_query(s, "SELECT ..."))
    assert [row[2] for row in r["rows"]] == ["123000", "12.50", "-12.345"]
    assert "tabname IN ( 'ACDOCA' )" in sent[1] and "fieldname IN ( 'WSL' )" in sent[1]
    assert "currkey IN ( 'EUR', 'JPY', 'KWD' )" in sent[2]
    out = fmt.table_data(r)
    assert "WSL (by RWCUR)" in out and "JPY: 0 decimals" in out


def test_amount_without_its_currency_column_gets_a_warning():
    def answer(sql):
        if "from dd03l" in sql.lower():
            return amounts_answer(sql)
        return 200, table(["WSL"], [["1230.00"]], types=["P"]).replace(
            "<dp:totalRows>", "<dp:executedQueryString>SELECT WSL FROM ACDOCA"
            "</dp:executedQueryString><dp:totalRows>")

    s, sent = session(answer)
    r = query.display_amounts(s, query.run_query(s, "SELECT wsl FROM acdoca"))
    assert r["rows"] == [["1230.00"]]                   # left as stored
    assert any("lacks its currency column RWCUR" in n for n in r["notes"])
    assert not any("tcurx" in q.lower() for q in sent)


def test_no_numeric_column_means_no_extra_query():
    s, sent = session(lambda sql: (200, table(["BUKRS"], [["1000"]], ["C"])))
    query.display_amounts(s, query.run_query(s, "SELECT bukrs FROM t001"))
    assert len(sent) == 1


def test_lookup_failure_keeps_the_result():
    def answer(sql):
        if "from dd03l" in sql.lower():
            return 403, "no authority"
        return amounts_answer(sql)

    s, _ = session(answer)
    r = query.display_amounts(s, query.run_query(s, "SELECT ..."))
    assert r["rows"][0][2] == "1230.00"


def test_cut_cells_are_marked():
    out = fmt.table_data({"columns": ["TXT"], "rows": [["x" * 60]], "total": 1})
    assert "x" * 39 + "…" in out and "x" * 41 not in out


def test_references_are_capped_with_a_summary():
    usages = [{"name": f"M{i}", "container": f"P{i % 3}",
               "container_type": "CLAS/OC"} for i in range(250)]
    out = fmt.references({"usages": usages, "total": 250, "nodes": 300}, 20)
    assert out.count("→ M") == 20
    assert "230 more usages" in out and "P0 (84)" in out
