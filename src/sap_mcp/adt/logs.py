# src/sap_mcp/adt/logs.py
"""Application logs (SLG1) and background job logs (SM37).

ADT has no endpoint for log content and neither BALDAT (compressed) nor the
job log (TemSe) is readable by SQL, so both go through the runner class
(actions APPLOG / JOBLOG).
"""
import html
import re

from ..transport.session import AdtSession
from . import runner
from .diagnostics import parse_date

MSG_CAP = 100    # messages shown per application log
LINE_CAP = 200   # job log lines shown (the last ones)
MAX_CAP = 50     # logs / jobs per call

JOB_STATUS = {"P": "scheduled", "S": "released", "Y": "ready", "R": "active",
              "F": "finished", "A": "canceled", "Z": "suspended"}


def _name(value: str, what: str, size: int) -> str:
    text = (value or "").strip().upper()
    if len(text) > size:
        raise ValueError(f"{what} is longer than {size} characters: {text!r}")
    return text


def _cap(value, top: int = MAX_CAP) -> int:
    return max(1, min(int(value), top))


def _lines(body: str) -> list[list[str]]:
    lines = body.splitlines()
    if not lines or lines[0].strip() != runner.OUT_OK:
        raise ValueError(f"unrecognized output: {body[:200]}")
    # Split first, unescape each cell after (same order as runner.parse_output).
    # Padded: a trailing empty cell is lost when the output is stripped.
    return [[html.unescape(c) for c in ln.split("\t")] + [""] * 16
            for ln in lines[1:] if ln]


def read_app_logs(session: AdtSession, object: str = "", subobject: str = "",
                  external_id: str = "", user: str = "", date_from: str = "",
                  date_to: str = "", lognumber: str = "", max_logs: int = 10,
                  problems_only: bool = False,
                  timeout: float | None = None) -> list[dict]:
    """Newest matching logs, each with its messages (at most MSG_CAP)."""
    values = {"MAX": str(_cap(max_logs)), "CAP": str(MSG_CAP)}
    for key, value, what, size in (("OBJECT", object, "object", 20),
                                   ("SUBOBJ", subobject, "subobject", 20),
                                   ("USER", user, "user", 12)):
        if _name(value, what, size):
            values[key] = _name(value, what, size)
    for key, value, what in (("FROM", date_from, "date_from"),
                             ("TO", date_to, "date_to")):
        if parse_date(value, what):
            values[key] = parse_date(value, what)
    number = (lognumber or "").strip()
    if number:
        if not re.fullmatch(r"\d{1,20}", number):
            raise ValueError(f"lognumber must be digits: {lognumber!r}")
        values["LOGNUM"] = number.zfill(20)
    if problems_only:
        values["PROBLEMS"] = "X"
    ext = (external_id or "").strip()
    if len(ext) > 100:
        raise ValueError("external_id is longer than 100 characters")
    body = runner.run_action(session, "APPLOG", values,
                             payload=ext.encode("utf-8"), timeout=timeout)
    logs = []
    for cells in _lines(body):
        kind = cells[0]
        if kind == "LOG":
            logs.append({
                "lognumber": cells[1], "object": cells[2], "subobject": cells[3],
                "external_id": cells[4], "date": cells[5], "time": cells[6],
                "user": cells[7], "tcode": cells[8], "program": cells[9],
                "total": int(cells[10] or 0), "errors": int(cells[11] or 0),
                "warnings": int(cells[12] or 0), "matched": int(cells[13] or 0),
                "messages": [], "error": ""})
        elif kind == "MSG" and logs:
            logs[-1]["messages"].append({
                "type": cells[1], "id": cells[2], "number": cells[3],
                "text": cells[4]})
        elif kind == "ERR" and logs:
            logs[-1]["error"] = cells[1]
    return logs


def read_job_logs(session: AdtSession, job_name: str, job_count: str = "",
                  user: str = "", max_jobs: int = 5,
                  timeout: float | None = None) -> dict:
    """Matching jobs newest first, plus the log of the first one."""
    name = _name(job_name, "job_name", 32)
    if not name:
        raise ValueError("job_name is required (wildcards allowed, e.g. 'Z*')")
    values = {"MAX": str(_cap(max_jobs)), "CAP": str(LINE_CAP)}
    count = (job_count or "").strip()
    if count:
        if not re.fullmatch(r"\d{1,8}", count):
            raise ValueError(f"job_count must be up to 8 digits: {job_count!r}")
        values["JOBCOUNT"] = count.zfill(8)
    if _name(user, "user", 12):
        values["USER"] = _name(user, "user", 12)
    body = runner.run_action(session, "JOBLOG", values,
                             payload=name.encode("utf-8"), timeout=timeout)
    out = {"jobs": [], "log_of": None, "log_total": 0, "lines": [],
           "log_error": ""}
    for cells in _lines(body):
        kind = cells[0]
        if kind == "JOB":
            out["jobs"].append({
                "name": cells[1], "count": cells[2], "status": cells[3],
                "start_date": cells[4], "start_time": cells[5],
                "end_date": cells[6], "end_time": cells[7], "user": cells[8],
                "planned_date": cells[9], "planned_time": cells[10]})
        elif kind == "LOG":
            out["log_of"] = (cells[1], cells[2])
            out["log_total"] = int(cells[3] or 0)
        elif kind == "LOGERR":
            out["log_of"] = (cells[1], cells[2])
            out["log_error"] = cells[3]
        elif kind == "LINE":
            out["lines"].append({
                "date": cells[1], "time": cells[2], "type": cells[3],
                "id": cells[4], "number": cells[5], "text": cells[6]})
    return out


def _ts(date: str, time: str) -> str:
    if not date.strip("0 "):
        return "-"
    stamp = f"{date[:4]}-{date[4:6]}-{date[6:8]}"
    return f"{stamp} {time[:2]}:{time[2:4]}:{time[4:6]}" if time else stamp


def render_app_logs(logs: list[dict], problems_only: bool = False) -> str:
    if not logs:
        return "OK: no application logs match."
    out = [f"OK: {len(logs)} application log(s), newest first"]
    for log in logs:
        head = f"{log['object']}/{log['subobject']}".rstrip("/")
        out.append("")
        out.append(f"Log {log['lognumber'].lstrip('0')}  {head}"
                   + (f"  ext {log['external_id']}" if log["external_id"] else ""))
        out.append(f"  {_ts(log['date'], log['time'])}  user {log['user'] or '-'}"
                   + (f"  tcode {log['tcode']}" if log["tcode"] else "")
                   + (f"  program {log['program']}" if log["program"] else ""))
        out.append(f"  {log['total']} message(s): {log['errors']} error(s), "
                   f"{log['warnings']} warning(s)")
        if log["error"]:
            out.append(f"  Error: {log['error']}")
        for msg in log["messages"]:
            ident = f"{msg['id']} {msg['number']}".strip()
            out.append(f"  {msg['type'] or '-'} {ident:<24} {msg['text']}")
        hidden = log["matched"] - len(log["messages"])
        if hidden > 0:
            out.append(f"  ... {hidden} more "
                       f"{'error/warning ' if problems_only else ''}message(s) not shown")
    return "\n".join(out)


def render_job_logs(data: dict) -> str:
    jobs = data["jobs"]
    if not jobs:
        return "OK: no jobs match."
    out = [f"OK: {len(jobs)} job(s), newest first"]
    for job in jobs:
        status = JOB_STATUS.get(job["status"], job["status"])
        start = _ts(job["start_date"], job["start_time"])
        if start == "-":
            start = "planned " + _ts(job["planned_date"], job["planned_time"])
        out.append(f"  {job['name']}  {job['count']}  {status:<9}  start {start}  "
                   f"end {_ts(job['end_date'], job['end_time'])}  user {job['user']}")
    if not data["log_of"]:
        return "\n".join(out)
    name, count = data["log_of"]
    out.append("")
    if data["log_error"]:
        out.append(f"Job log of {name} {count}: not available ({data['log_error']})")
        return "\n".join(out)
    lines = data["lines"]
    shown = (f", last {len(lines)} of {data['log_total']} lines"
             if len(lines) < data["log_total"] else "")
    out.append(f"Job log of {name} {count}{shown}:")
    for line in lines:
        ident = f"{line['id'].strip()} {line['number']}".strip()
        out.append(f"  {_ts(line['date'], line['time'])}  {line['type'] or '-'} "
                   f"{ident:<14} {line['text']}")
    return "\n".join(out)
