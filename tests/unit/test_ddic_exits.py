# tests/unit/test_ddic_exits.py
import httpx

from sap_mcp.adt import ddic, exits
from sap_mcp.config.capabilities import Capabilities
from sap_mcp.config.registry import System, SystemRegistry
from sap_mcp.tools import format as fmt
from sap_mcp.tools._registry import ToolContext, call, resolve_system
from sap_mcp.transport.pool import SessionPool
from sap_mcp.transport.session import AdtSession


def table(columns, rows):
    """Data Preview payload (column-wise) for the given rows."""
    cols = "".join(
        f'<dp:columns><dp:metadata dp:name="{c}"/><dp:dataSet>'
        + "".join(f"<dp:data>{r[i]}</dp:data>" for r in rows)
        + "</dp:dataSet></dp:columns>"
        for i, c in enumerate(columns))
    return (f'<dp:tableData xmlns:dp="http://www.sap.com/adt/dataPreview">'
            f"<dp:totalRows>{len(rows)}</dp:totalRows>{cols}</dp:tableData>")


def session(answer, language="EN"):
    """Session whose Data Preview answers via answer(sql) -> (status, body)."""
    sent = []

    def handler(r):
        if r.method == "GET":                       # CSRF token fetch
            return httpx.Response(200, headers={"x-csrf-token": "t"})
        sql = r.content.decode()
        sent.append(sql)
        status, body = answer(sql)
        return httpx.Response(status, text=body)

    system = System.from_dict("DEV", {"url": "https://sap:44300",
                                      "language": language})
    return AdtSession(system, transport=httpx.MockTransport(handler)), sent


# --- HỆ:CLIENT:NGÔN_NGỮ ---

def ctx(tmp_path):
    reg = SystemRegistry(str(tmp_path / "s.json"))
    reg.upsert(System.from_dict("DEV", {"url": "https://sap:44300",
                                        "client": "400", "language": "JA"}))
    seen = []

    def handler(r):
        seen.append(dict(r.url.params))
        return httpx.Response(200, text="ok")

    pool = SessionPool(transport_factory=lambda s: httpx.MockTransport(handler))
    return ToolContext(registry=reg, pool=pool, caps=Capabilities()), seen


def test_system_suffix_overrides_client_and_language(tmp_path):
    c, _ = ctx(tmp_path)
    assert resolve_system(c, "DEV").client == "400"
    s = resolve_system(c, "DEV:410")
    assert (s.name, s.client, s.language) == ("DEV:410", "410", "JA")
    s = resolve_system(c, "DEV:en")
    assert (s.client, s.language) == ("400", "EN")
    s = resolve_system(c, "DEV:410:EN")
    assert (s.client, s.language) == ("410", "EN")
    assert c.registry.get("DEV").client == "400"     # configured system untouched


def test_system_suffix_rejects_garbage(tmp_path):
    c, _ = ctx(tmp_path)
    assert "invalid suffix" in resolve_system(c, "DEV:41")
    assert "QAS" in resolve_system(c, "QAS:410")


def test_system_suffix_reaches_the_http_request(tmp_path):
    c, seen = ctx(tmp_path)
    call(c, "DEV:410:EN", lambda s: s.get("/sap/bc/adt/x").text)
    call(c, "DEV", lambda s: s.get("/sap/bc/adt/x").text)
    assert seen[0]["sap-client"] == "410" and seen[0]["sap-language"] == "EN"
    assert seen[1]["sap-client"] == "400" and seen[1]["sap-language"] == "JA"


# --- GetTableStructure ---

def ddic_answer(sql):
    s = sql.lower()
    if "from t002" in s:
        return 200, table(["SPRAS"], [["J"]])
    if "from dd03l" in s:
        return 200, table(
            ["FIELDNAME", "KEYFLAG", "DATATYPE", "LENG", "DECIMALS",
             "ROLLNAME", "CHECKTABLE", "PRECFIELD"],
            [["MANDT", "X", "CLNT", "000003", "000000", "MANDT", "T000", ""],
             ["BUKRS", "X", "CHAR", "000004", "000000", "BUKRS", "T001", ""],
             ["ZZFLAG", "", "CHAR", "000001", "000000", "", "", ""],
             [".INCLUDE", "", "", "000000", "000000", "", "", "ZSTR_X"]])
    if "from dd02t" in s:
        return 200, table(["TABNAME", "DDLANGUAGE", "DDTEXT"],
                          [["ZTAB", "J", "テーブル"], ["ZTAB", "E", "My table"]])
    if "from dd04t" in s:
        return 200, table(["ROLLNAME", "DDLANGUAGE", "DDTEXT"],
                          [["BUKRS", "E", "Company Code"], ["MANDT", "J", "クライアント"]])
    if "from dd03t" in s:
        return 200, table(["FIELDNAME", "DDLANGUAGE", "DDTEXT"],
                          [["ZZFLAG", "J", "フラグ"]])
    return 500, "unexpected"


def test_table_structure_merges_fields_and_texts():
    s, sent = session(ddic_answer, language="JA")
    t = ddic.table_structure(s, "ztab")
    assert t["description"] == "My table"              # English preferred
    assert t["client_dependent"] is True
    rows = {r[0]: r for r in t["rows"]}
    assert rows["BUKRS"][1:5] == ["X", "CHAR", "4", ""]
    assert rows["BUKRS"][7] == "Company Code"
    assert rows["MANDT"][7] == "クライアント"           # falls back to logon language
    assert rows["ZZFLAG"][7] == "フラグ"                # no data element -> DD03T
    assert rows[".INCLUDE"][5] == "ZSTR_X"
    assert any("ddlanguage IN ( 'E', 'J' )" in q for q in sent)
    out = fmt.table_structure(t, "DEV")
    assert "Client-dependent: YES" in out and "rows —" not in out


def test_table_structure_unknown_table_says_so():
    s, _ = session(lambda sql: (200, table(["FIELDNAME"], [])))
    try:
        ddic.table_structure(s, "ZNOPE")
    except ValueError as e:
        assert "ZNOPE" in str(e) and "SearchObject" in str(e)
    else:
        raise AssertionError("expected ValueError")


def test_table_structure_falls_back_to_cds_elements():
    def answer(sql):
        s = sql.lower()
        if "from dd03l" in s:
            return 200, table(["FIELDNAME"], [])
        if "from dd03nd" in s:
            return 200, table(
                ["FIELDNAME", "KEYFLAG", "DATATYPE", "LENG", "DECIMALS",
                 "ROLLNAME", "CHECKTABLE"],
                [["PRODUCT", "X", "CHAR", "000040", "000000", "MATNR", ""],
                 ["CALCFIELD", "", "DEC", "000005", "000002", "", ""]])
        if "from ddddlsrct" in s:
            return 200, table(["DDLNAME", "DDLANGUAGE", "DDTEXT"],
                              [["I_PRODUCT", "E", "Product"]])
        if "from dd04t" in s:
            return 200, table(["ROLLNAME", "DDLANGUAGE", "DDTEXT"],
                              [["MATNR", "E", "Product Number"]])
        if "from dd02b" in s:
            return 200, table(["CLIDEP"], [["X"]])
        return 500, "unexpected"

    s, _ = session(answer)
    t = ddic.table_structure(s, "i_product")
    assert t["cds"] and t["client_dependent"] and t["description"] == "Product"
    assert t["rows"][0] == ["PRODUCT", "X", "CHAR", "40", "", "MATNR", "",
                            "Product Number"]
    assert t["rows"][1][4] == "2" and t["rows"][1][7] == ""
    out = fmt.table_structure(t, "DEV")
    assert out.startswith("CDS view/entity I_PRODUCT") and "DD03ND" in out


def test_table_structure_rejects_bad_name():
    s, sent = session(ddic_answer)
    try:
        ddic.table_structure(s, "T001'; x")
    except ValueError:
        assert not sent
    else:
        raise AssertionError("expected ValueError")


def test_table_structure_survives_missing_text_tables():
    def answer(sql):
        if "from dd03l" in sql.lower():
            return ddic_answer(sql)
        return 403, "no authority"

    s, sent = session(answer)
    t = ddic.table_structure(s, "ZTAB")
    assert t["description"] == "" and len(t["rows"]) == 4
    assert not any("t002" in q.lower() for q in sent)  # EN needs no lookup


# --- FindExitRegistrations ---

def test_registrations_queries_every_table_and_keeps_going_on_errors():
    def answer(sql):
        if "FROM TBE34" in sql:
            return 200, table(["EVENT", "FUNCT"], [["00001120", "Z_FI_PROCESS_00001120"]])
        if "FROM ENHOBJ" in sql:
            return 404, "table unknown"
        return 200, table(["X"], [])

    s, sent = session(answer)
    hits = exits.registrations(s, "z_fi_process_00001120")
    assert len(sent) == len(exits.SOURCES) - 1     # SXC_EXIT: both CHAR 20
    assert "WHERE FUNCT = 'Z_FI_PROCESS_00001120'" in sent[0]
    out = fmt.registrations(hits, "z_fi_process_00001120")
    assert "## TBE34" in out and "Z_FI_PROCESS_00001120" in out
    assert "Could not read ENHOBJ" in out
    assert "MODSAP" in out.split("Not in:")[1]


def test_registrations_skips_columns_shorter_than_the_name():
    # SAP rejects the whole SELECT when a literal is longer than the column.
    s, sent = session(lambda sql: (200, table(["X"], [])))
    exits.registrations(s, "RFC_READ_TABLE")
    tbe = next(q for q in sent if "FROM TBE31" in q)
    assert "FUNCT = 'RFC_READ_TABLE'" in tbe and "EVENT" not in tbe
    modact = next(q for q in sent if "FROM MODACT" in q)
    assert modact.endswith("WHERE MEMBER = 'RFC_READ_TABLE'")
    # 8 letters plus a wildcard still fits a CHAR 8 column (measured on 758).
    sent.clear()
    exits.registrations(s, "00001120*")
    assert "EVENT LIKE '00001120%'" in next(q for q in sent if "FROM TBE31" in q)


def test_registrations_skips_a_table_when_no_column_fits():
    s, sent = session(lambda sql: (200, table(["X"], [])))
    hits = exits.registrations(s, "Z" * 31)
    assert not any("FROM TBE31" in q for q in sent)
    assert next(h for h in hits if h["table"] == "TBE31")["rows"] == []
    assert any("FROM ENHOBJ" in q for q in sent)


def test_registrations_wildcard_becomes_like():
    s, sent = session(lambda sql: (200, table(["X"], [])))
    out = fmt.registrations(exits.registrations(s, "Z_FI_*"), "Z_FI_*")
    assert "FUNCT LIKE 'Z_FI_%'" in sent[0]
    assert out.startswith("Z_FI_* not found")


def test_registrations_rejects_quotes():
    s, sent = session(lambda sql: (200, ""))
    try:
        exits.registrations(s, "X' OR '1'='1")
    except ValueError:
        assert not sent
    else:
        raise AssertionError("expected ValueError")
