# tests/integration/test_live_logs.py
"""GetAppLog / GetJobLog on a real system: the newest log with an error and
the newest finished/canceled job, picked by SQL, must come back with content."""
import pytest

from sap_mcp.adt import logs, query

pytestmark = pytest.mark.integration


def test_app_log_with_error_comes_back_with_its_messages(session, debug_system):
    rows = query.run_query(
        session, "SELECT lognumber, object, msg_cnt_e, msg_cnt_al FROM balhdr "
                 "WHERE msg_cnt_e > '000000' AND msg_cnt_al < '000100' "
                 "ORDER BY aldate DESCENDING, altime DESCENDING", 1)["rows"]
    if not rows:
        pytest.skip("no application log with an error on this system")
    number, obj, errors, total = rows[0]
    got = logs.read_app_logs(session, lognumber=number)
    assert len(got) == 1 and got[0]["lognumber"] == number
    log = got[0]
    assert log["object"] == obj and log["errors"] == int(errors)
    assert len(log["messages"]) == int(total), log
    assert any(m["type"] == "E" and m["text"] for m in log["messages"]), log
    text = logs.render_app_logs(got)
    assert text.startswith("OK: 1 application log(s)")


def test_app_logs_come_newest_first_and_respect_problems_only(session, debug_system):
    got = logs.read_app_logs(session, max_logs=5, problems_only=True)
    assert got, "no logs with problems at all"
    stamps = [g["date"] + g["time"] for g in got]
    assert stamps == sorted(stamps, reverse=True)
    for log in got:
        assert log["errors"] + log["warnings"] > 0 or log["matched"] > 0
        assert all(m["type"] in "EAXW" for m in log["messages"])


def test_job_log_of_the_newest_run(session, debug_system):
    rows = query.run_query(
        session, "SELECT jobname, jobcount FROM tbtco WHERE status IN ('F','A') "
                 "AND strtdate <> '00000000' "
                 "ORDER BY strtdate DESCENDING, strttime DESCENDING", 1)["rows"]
    if not rows:
        pytest.skip("no finished or canceled job on this system")
    name, count = rows[0]
    data = logs.read_job_logs(session, name, job_count=count)
    assert [(j["name"], j["count"]) for j in data["jobs"]] == [(name, count)]
    assert data["log_of"] == (name, count) and not data["log_error"], data
    assert data["lines"] and data["log_total"] >= len(data["lines"])
    # Every job log starts with message 00 516 "Job ... started".
    first = data["lines"][0] if data["log_total"] <= logs.LINE_CAP else None
    if first:
        assert (first["id"].strip(), first["number"]) == ("00", "516"), first
    assert "Job log of" in logs.render_job_logs(data)


def test_job_name_wildcard_lists_several_runs(session, debug_system):
    data = logs.read_job_logs(session, "SAP_*", max_jobs=3)
    assert len(data["jobs"]) == 3
    assert all(j["name"].startswith("SAP_") for j in data["jobs"])
    assert data["log_of"] == (data["jobs"][0]["name"], data["jobs"][0]["count"])
