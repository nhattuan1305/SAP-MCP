# tests/unit/test_logs.py
import pytest

from sap_mcp.adt import logs, runner

T = "\t"


def fake_run(monkeypatch, body):
    calls = []

    def run(session, action, values, payload=b"", timeout=None):
        calls.append((action, values, payload))
        return body
    monkeypatch.setattr(runner, "run_action", run)
    return calls


APP = "\n".join([
    runner.OUT_OK,
    T.join(["LOG", "00000000000057820816", "LCM_JOBS", "LCA", "20261028",
            "20261028", "094751", "SAP_SYSTEM", "", "CL_X=CP",
            "000003", "000001", "000001", "3"]),
    T.join(["MSG", "E", "LCM_INTEGRATION", "002", "Maintain RFC &amp; details"]),
    T.join(["MSG", "W", "00", "001", ""]),
    T.join(["LOG", "00000000000057820800", "Z_OBJ", "", "", "20261027",
            "120000", "U1", "SE38", "", "000000", "000000", "000000", "0"]),
    T.join(["ERR", "BAL_DB_LOAD failed, subrc 1"]),
])


def test_app_log_args_are_normalized(monkeypatch):
    calls = fake_run(monkeypatch, runner.OUT_OK)
    logs.read_app_logs(None, object="lcm_jobs", user="sap_system",
                       date_from="2026-10-28", lognumber="57820816",
                       external_id="Order 4711", max_logs=999,
                       problems_only=True)
    action, values, payload = calls[0]
    assert action == "APPLOG"
    assert values == {"MAX": "50", "CAP": str(logs.MSG_CAP),
                      "OBJECT": "LCM_JOBS", "USER": "SAP_SYSTEM",
                      "FROM": "20261028", "LOGNUM": "00000000000057820816",
                      "PROBLEMS": "X"}
    # External ids may contain spaces: they travel in the payload.
    assert payload == b"Order 4711"


def test_app_log_args_build_a_valid_args_program(monkeypatch):
    calls = fake_run(monkeypatch, runner.OUT_OK)
    logs.read_app_logs(None, object="Z*", date_to="20261231")
    _, values, payload = calls[0]
    src = runner.build_action_args("abcd1234", "APPLOG", values, payload)
    assert f"{runner.MARK} OBJECT Z*" in src and f"{runner.MARK} TO 20261231" in src


@pytest.mark.parametrize("kw", [{"date_from": "2026-13-45"},
                                {"date_to": "31/02/2026"},
                                {"lognumber": "12a"},
                                {"object": "X" * 21},
                                {"external_id": "x" * 101}])
def test_app_log_bad_filters_are_refused(monkeypatch, kw):
    calls = fake_run(monkeypatch, runner.OUT_OK)
    with pytest.raises(ValueError):
        logs.read_app_logs(None, **kw)
    assert calls == []


def test_app_log_output_is_parsed(monkeypatch):
    fake_run(monkeypatch, APP)
    got = logs.read_app_logs(None)
    assert [g["lognumber"][-4:] for g in got] == ["0816", "0800"]
    first = got[0]
    assert first["errors"] == 1 and first["total"] == 3 and first["matched"] == 3
    assert first["messages"][0] == {"type": "E", "id": "LCM_INTEGRATION",
                                    "number": "002",
                                    "text": "Maintain RFC & details"}
    assert first["messages"][1]["text"] == ""
    assert got[1]["error"] == "BAL_DB_LOAD failed, subrc 1"


def test_app_log_render_says_how_many_are_hidden(monkeypatch):
    fake_run(monkeypatch, APP)
    text = logs.render_app_logs(logs.read_app_logs(None))
    assert text.startswith("OK: 2 application log(s)")
    assert "Log 57820816  LCM_JOBS/LCA  ext 20261028" in text
    assert "E LCM_INTEGRATION 002" in text
    assert "1 more message(s) not shown" in text
    assert "Error: BAL_DB_LOAD failed" in text


def test_no_logs():
    assert logs.render_app_logs([]) == "OK: no application logs match."


def test_unexpected_output_is_an_error(monkeypatch):
    fake_run(monkeypatch, "something else")
    with pytest.raises(ValueError, match="unrecognized"):
        logs.read_app_logs(None)


JOB = "\n".join([
    runner.OUT_OK,
    T.join(["JOB", "SAP_FICA", "10360700", "A", "20261026", "170543",
            "20261026", "170549", "SAP_SYSTEM", "20261025", "170000"]),
    T.join(["JOB", "SAP_FICA", "00000600", "S", "00000000", "000000",
            "00000000", "000000", "SAP_SYSTEM", "20261101", "080000"]),
    T.join(["LOG", "SAP_FICA", "10360700", "250"]),
    T.join(["LINE", "20261026", "170549", "E", "FKK_CC", "010", "Not active"]),
    T.join(["LINE", "20261026", "170549", "A", "00", "564", "Job canceled"]),
])


def test_job_log_args(monkeypatch):
    calls = fake_run(monkeypatch, runner.OUT_OK)
    logs.read_job_logs(None, "sap fica*", job_count="600", user="u1", max_jobs=3)
    action, values, payload = calls[0]
    assert action == "JOBLOG"
    assert values == {"MAX": "3", "CAP": str(logs.LINE_CAP),
                      "JOBCOUNT": "00000600", "USER": "U1"}
    assert payload == b"SAP FICA*"


def test_job_name_is_required(monkeypatch):
    calls = fake_run(monkeypatch, runner.OUT_OK)
    with pytest.raises(ValueError, match="job_name"):
        logs.read_job_logs(None, " ")
    with pytest.raises(ValueError, match="job_count"):
        logs.read_job_logs(None, "X", job_count="12x")
    assert calls == []


def test_job_log_parsed_and_rendered(monkeypatch):
    fake_run(monkeypatch, JOB)
    data = logs.read_job_logs(None, "SAP_FICA")
    assert data["log_of"] == ("SAP_FICA", "10360700")
    text = logs.render_job_logs(data)
    assert "SAP_FICA  10360700  canceled" in text
    assert "released   start planned 2026-11-01 08:00:00" in text
    assert "last 2 of 250 lines" in text
    assert "2026-10-26 17:05:49  A 00 564" in text and "Job canceled" in text


def test_job_log_not_available(monkeypatch):
    fake_run(monkeypatch, "\n".join([
        runner.OUT_OK, JOB.splitlines()[2],
        T.join(["LOGERR", "SAP_FICA", "00000600", "JOBLOG_DOES_NOT_EXIST"])]))
    text = logs.render_job_logs(logs.read_job_logs(None, "SAP_FICA"))
    assert "not available (JOBLOG_DOES_NOT_EXIST)" in text


def test_no_jobs(monkeypatch):
    fake_run(monkeypatch, runner.OUT_OK)
    assert logs.render_job_logs(logs.read_job_logs(None, "X")) == "OK: no jobs match."
