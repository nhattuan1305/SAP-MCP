import re

from ..config.registry import System


def systems(rows: list[System]) -> str:
    if not rows:
        return ("No systems configured. Add one in the web admin (run /sap-mcp:admin when "
                "installed as a plugin), or fill in systems.json (path in SAP_MCP_SYSTEMS, "
                "see systems.example.json). Changes are picked up without a restart.")
    lines = ["Configured SAP systems:"]
    for s in rows:
        write = "on" if s.allow_write else "off"
        lines.append(f"- {s.name}: {s.url} (client {s.client}, "
                     f"language {s.language}, write: {write})")
    lines.append("Override client/language for a single call with a system-name suffix: "
                 "'SYS:410', 'SYS:EN', 'SYS:410:EN'. Business data (documents, "
                 "BTEs, customizing) is client-specific: the wrong client returns different data.")
    return "\n".join(lines)


def connections(rows: list[dict]) -> str:
    if not rows:
        return "No systems configured."
    lines = ["Connection status:"]
    for r in rows:
        mark = "✅ connected" if r["connected"] else "❌ cannot connect"
        user = r.get("user") or "(unknown)"
        release = f", release {r['release']}" if r.get("release") else ""
        detail = f" — {r['detail']}" if r.get("detail") else ""
        lines.append(f"- {r['name']}: {mark} | user {user} | "
                     f"{r['url']} (client {r['client']}{release}){detail}")
        if r.get("missing"):
            lines.append(f"    missing features: {', '.join(r['missing'])}")
    return "\n".join(lines)


def objects(rows: list[dict]) -> str:
    if not rows:
        return "(no objects)"
    lines = []
    for o in rows:
        desc = f" — {o['description']}" if o.get("description") else ""
        prog = f" → program {o['program']}" if o.get("program") else ""
        lines.append(f"{o.get('type', ''):<10} {o.get('name', '')}{desc}{prog}"
                     f"\t[{o.get('uri', '')}]")
    return "\n".join(lines)


def grep_result(r: dict) -> str:
    hits = r["hits"]
    lines = [f"{h['name']}:{h['line']}: {h['text']}" for h in hits] \
        or ["(no matching lines)"]
    lines.append(f"— {len(hits)} matches in {r['scanned']} objects scanned")
    if r["failed"]:
        lines.append(f"⚠ {len(r['failed'])} objects could NOT be read and were not "
                     f"scanned (check the URIs):")
        lines.extend(f"  {f['uri']}: {f['error']}" for f in r["failed"])
    if r["capped"]:
        lines.append(f"⚠ package {', '.join(r['capped'])} has unscanned objects "
                     f"because max_objects was reached: raise max_objects or grep "
                     f"each subpackage")
    return "\n".join(lines)


def check_messages(rows: list[dict]) -> str:
    errors = [m for m in rows if m["type"] in ("E", "A", "X")]
    warnings = [m for m in rows if m["type"] == "W"]
    if not errors and not warnings:
        return "OK: no syntax errors"
    lines = [f"{len(errors)} error(s), {len(warnings)} warning(s):"]
    for m in errors + warnings:
        kind = "ERROR  " if m["type"] in ("E", "A", "X") else "WARNING"
        where = f" (line {m['line']})" if m.get("line") else ""
        lines.append(f"  {kind}{where}: {m['text']}")
    return "\n".join(lines)


def transports(rows: list[dict]) -> str:
    if not rows:
        return "(no open transport requests)"
    lines = ["Open transport requests:"]
    for r in rows:
        target = f" → {r['target']}" if r.get("target") else ""
        lines.append(f"- {r['number']} [{r['type']}/{r['status']}] "
                     f"{r['description']} (owner {r['owner']}){target}")
    return "\n".join(lines)


def transport_detail(row: dict) -> str:
    lines = [f"{row['number']} [{row['type']}/{row['status']}] "
             f"{row['description']}",
             f"  owner: {row.get('owner') or '(unknown)'}"]
    if row.get("target"):
        lines.append(f"  target: {row['target']}")
    items = row.get("objects") or []
    lines.append(f"  objects ({len(items)}):" if items else "  (no objects yet)")
    for o in items:
        desc = f" — {o['description']}" if o.get("description") else ""
        lines.append(f"    {o.get('type', ''):<6} {o['name']}{desc}")
    return "\n".join(lines)


def members(rows: list[dict]) -> str:
    if not rows:
        return "(no components)"
    by_visibility: dict[str, list[str]] = {}
    for m in rows:
        by_visibility.setdefault(m.get("visibility") or "other", []).append(
            f"{m['name']} ({m.get('type', '')})")
    lines = []
    for visibility in ("public", "protected", "private", "other"):
        if visibility in by_visibility:
            lines.append(f"{visibility}:")
            lines.extend(f"  - {x}" for x in by_visibility[visibility])
    return "\n".join(lines)


def class_info(info: dict) -> str:
    flags = [name for name, on in
             (("final", info.get("final")), ("abstract", info.get("abstract")))
             if on]
    lines = [f"{info['name']} — {info.get('description') or '(no description)'}",
             f"  package: {info.get('package') or '(unknown)'}",
             f"  visibility: {info.get('visibility') or '(unknown)'}"
             + (f", {', '.join(flags)}" if flags else "")]
    if info.get("superclass"):
        lines.append(f"  inherits from: {info['superclass']}")
    if info.get("interfaces"):
        lines.append(f"  interfaces: {', '.join(info['interfaces'])}")
    if info.get("includes"):
        lines.append(f"  includes: {', '.join(info['includes'])}")
    lines.append("  components:")
    lines.extend(f"    {line}" for line in
                 members(info.get("members") or []).splitlines())
    return "\n".join(lines)


def activation_result(result: dict) -> str:
    activated = result.get("activated") or []
    errors = result.get("errors") or []
    if errors:
        detail = "\n".join(
            f"  - {e['text']}" + (f" (line {e['line']})" if e.get("line") else "")
            for e in errors)
        return f"Error: activation failed:\n{detail}"
    if not activated:
        return "OK: no objects needed activation"
    return f"OK: activated {len(activated)} objects: {', '.join(activated)}"


_NEXT_STEP = {
    "idle": "call DebuggerListen, then run code (RunClass) to catch a debuggee",
    "listening": "waiting: run code (RunClass), then call DebuggerPoll again",
    "caught": "call DebuggerAttach to start inspecting the stack and variables",
    "attached": "use DebuggerGetStack, DebuggerGetVariables, DebuggerStep",
    "timeout": "wait timed out and nothing stopped at a breakpoint: check that the "
               "breakpoint is on an executable line, then DebuggerListen again",
    "error": "debug session failed: DebuggerDetach to clean up, then retry",
}


def debug_state(state: dict) -> str:
    name = state.get("state", "idle")
    lines = [f"Debug state: {name}"]
    if state.get("message"):
        lines.append(f"  {state['message']}")
    d = state.get("debuggee")
    if d:
        lines.append(f"  {d.get('type', '')} {d.get('name', '')} "
                     f"stopped at line {d.get('line', 0)}")
        lines.append(f"  uri: {d.get('uri', '')}")
        lines.append(f"  debuggee: {d.get('id', '')}")
    if state.get("running"):
        lines.append("  (a background run has not finished yet)")
    lines.append(f"→ {_NEXT_STEP.get(name, '')}")
    if state.get("output"):
        lines.append(f"\nRun output:\n{state['output']}")
    return "\n".join(lines)


def run_outcome(outcome: dict, label: str) -> str:
    state = outcome.get("state")
    if state == "done":
        return outcome.get("text") or f"({label} finished with no output)"
    if state == "caught":
        d = outcome.get("debuggee") or {}
        return (f"Stopped at breakpoint: {d.get('program') or d.get('name', '')} "
                f"line {d.get('line', 0)}.\n"
                f"{label} is still running in the background and will only finish after you release it.\n"
                f"→ DebuggerAttach to inspect the stack/variables, then DebuggerDetach to "
                f"continue and get the result")
    if state == "busy":
        return (f"Error: another run on this system has not finished yet. Wait for it "
                f"to finish (DebuggerPoll), or DebuggerDetach if it is "
                f"stopped at a breakpoint.")
    if state == "blocked":
        return ("Error: this system is stopped at a debuggee: call DebuggerDetach "
                "to release it, then run again")
    return (f"{label} is still running in the background after the wait limit. "
            f"Call DebuggerPoll to get the result when it finishes.")


def debug_stack(frames: list[dict]) -> str:
    if not frames:
        return "Call stack is empty."
    return "\n".join(
        f"{i}. {f.get('program', ''):<32} :{f.get('line', 0):<5} "
        f"{f.get('event_type', '')} {f.get('event', '')}".rstrip()
        for i, f in enumerate(frames, 1))


def debug_variables(rows: list[dict]) -> str:
    if not rows:
        return "No variables returned."
    return "\n".join(
        f"{r.get('name', ''):<30} {r.get('value', ''):<24} "
        f"{r.get('type', '')}".rstrip() for r in rows)


def breakpoints(rows: list[dict]) -> str:
    if not rows:
        return "No breakpoints."
    out = []
    for r in rows:
        line = f"{r.get('kind', 'line'):<10} {r.get('uri', '')}"
        if r.get("error"):
            line += f"  [ERROR: {r['error']}]"
        out.append(f"{line}\n  id: {r.get('id', '')}")
    return "\n".join(out)


def report_result(r: dict) -> str:
    if r.get("error"):
        return f"Error: report {r.get('report', '')} failed: {r['error']}"
    if not r.get("total") and not r.get("columns"):
        return _report_without_alv(r)
    rows = r.get("rows") or []
    head = f"Report {r['report']}: {r['total']} rows"
    if r.get("truncated"):
        head += (f" — TRUNCATED, showing only the first {len(rows)} rows "
                 f"(raise max_rows for more)")
    columns = r.get("columns") or []
    headings = r.get("headings") or [""] * len(columns)
    lines = ["\t".join(f"{c} ({h})" if h and h != c else c
                       for c, h in zip(columns, headings))]
    lines += ["\t".join(str(c) for c in row) for row in rows]
    return head + "\n" + "\n".join(lines)


def _report_without_alv(r: dict) -> str:
    name = r.get("report", "")
    listed = r.get("list") or []
    total = r.get("list_total") or len(listed)
    if not listed:
        return (f"Report {name} finished with no ALV table and no list output. "
                f"If it showed a status message (type S/I/W, e.g. 'no data found'), "
                f"SAP discards it in this HTTP session, so it cannot be shown here; "
                f"check the selection values (e.g. with RunQuery). Error messages "
                f"(type E/A) are reported as errors.")
    head = f"Report {name}: no ALV table; classic list output, {total} lines"
    if len(listed) < total:
        head += (f" — TRUNCATED, showing only the first {len(listed)} lines "
                 f"(raise max_rows for more)")
    return "\n".join([head, ""] + listed)


def dumps(result: dict) -> str:
    rows = result.get("rows") or []
    if not rows:
        scanned = result.get("scanned", 0)
        return (f"No matching short dumps (checked the {scanned} most recent)."
                if scanned else "The system has no short dumps.")
    lines = [f"{'TIME':<21}{'USER':<12}{'ERROR':<34}PROGRAM"]
    for r in rows:
        when = (r.get("time") or "").replace("T", " ").rstrip("Z")
        lines.append(f"{when:<21}{r.get('user',''):<12}"
                     f"{r.get('error',''):<34}{r.get('program','')}")
        if r.get("title"):
            lines.append(f"    {r['title']}")
        lines.append(f"    id: {r.get('id','')}")
    lines.append(f"\n{result.get('matched', len(rows))} matched out of "
                 f"{result.get('scanned', 0)} checked"
                 + (", more exist: narrow the filter"
                    if result.get("capped") else ""))
    return "\n".join(lines)


def dump_detail(d: dict) -> str:
    lines = [f"{d.get('error','')} — {d.get('title','')}",
             f"  program: {d.get('program','')}",
             f"  user: {d.get('user','')}   at: {d.get('time','')}"
             f"   instance: {d.get('instance','')}"]
    if d.get("section") == "meta" and d.get("chapters"):
        lines.append("  contents:")
        lines.extend(f"    - {c}" for c in d["chapters"])
        return "\n".join(lines)
    if d.get("text"):
        lines.append(f"\n--- {d.get('section','')} ---\n{d['text']}")
    if d.get("truncated"):
        lines.append("\n(truncated: use section='full' and filter yourself if you need more)")
    return "\n".join(lines)


def traces(rows: list[dict]) -> str:
    if not rows:
        return ("No traces yet. Call StartTrace, then run code "
                "(RunClass/RunReport) to produce one.")
    lines = [f"{'TIME':<21}{'TITLE':<28}ID"]
    for r in rows:
        when = (r.get("time") or "").replace("T", " ").rstrip("Z")
        lines.append(f"{when:<21}{(r.get('title') or '-'):<28}"
                     f"{(r.get('id') or '').rsplit('/', 1)[-1]}")
    lines.append(f"\n{len(rows)} traces")
    return "\n".join(lines)


def db_accesses(result: dict) -> str:
    rows = result.get("rows") or []
    if not rows:
        return "This trace has no database accesses."
    total = result.get("total_time") or sum(r["total_us"] for r in rows)
    lines = [f"Total database time: {total} µs",
             "",
             f"{'TABLE':<32}{'STMT':<10}{'COUNT':>7}{'BUFFER':>7}"
             f"{'TOTAL µs':>10}{'DB µs':>10}  %"]
    for r in rows:
        lines.append(
            f"{r['table'][:31]:<32}{r['statement'][:9]:<10}{r['count']:>7}"
            f"{r['buffered']:>7}{r['total_us']:>10}{r['db_us']:>10}"
            f"  {r['ratio']}")
    lines.append(f"\n{len(rows)} tables, sorted by time descending")
    return "\n".join(lines)


def sql_trace_state(state: dict, switched: bool = False) -> str:
    """switched: the state right after SetSQLTrace, which switches every
    application server, so the other servers are not someone else's trace."""
    on = [name for name, active in (state.get("types") or {}).items() if active]
    lines = [f"SQL trace on {state.get('instance') or '(unknown)'}"
             f" ({state.get('host','')})",
             f"  active: {', '.join(on) if on else 'none'}"]
    if state.get("filter"):
        lines.append("  filtered by: " + ", ".join(
            f"{k}={v}" for k, v in state["filter"].items()))
    if state.get("changed_by") or state.get("changed_at"):
        lines.append(f"  last changed by: {state.get('changed_by') or '(unknown)'}"
                     f" at {state.get('changed_at','')}")
    for other in state.get("others_on") or []:
        lines.append(f"  also switched on, application server {other}" if switched
                     else f"  also on, other application server {other}")
    if on or state.get("others_on"):
        lines.append("  ⚠ a running trace slows down the whole system: switch it "
                     "off with SetSQLTrace(on=False) when no longer needed")
    if state.get("ui"):
        lines.append(f"\nTrace records are not served over ADT REST on "
                     f"NetWeaver 758. View them at:\n  {state['ui']}")
    return "\n".join(lines)


def hitlist(result: dict) -> str:
    rows = result.get("rows") or []
    if not rows:
        return "This trace has no entries."
    lines = [f"Total net time: {result.get('total_net', 0)} µs "
             f"across {result.get('entries', 0)} calls "
             f"({len(rows)} most expensive rows)",
             "",
             f"{'NET µs':>9}{'%':>7}{'GROSS µs':>10}{'HITS':>6}  "
             f"{'CALLED FROM':<32}OPERATION"]
    for r in rows:
        percent = r.get("percent", "")
        try:
            percent = f"{float(percent):.1f}"
        except (TypeError, ValueError):
            percent = "-"
        lines.append(f"{r['net_us']:>9}{percent:>7}{r['gross_us']:>10}"
                     f"{r['hits']:>6}  {r['calling'][:31]:<32}{r['what']}")
    return "\n".join(lines)


def table_data(result: dict, limit_note: str = "") -> str:
    columns = result.get("columns") or []
    rows = result.get("rows") or []
    if not columns:
        return "The query returned no columns."
    width = [max(len(c), *(len(r[i]) for r in rows)) if rows else len(c)
             for i, c in enumerate(columns)]
    width = [min(w, 40) for w in width]

    def cell(text: str, w: int) -> str:
        return (text if len(text) <= w else text[:w - 1] + "…").ljust(w)

    head = "  ".join(cell(c, width[i]) for i, c in enumerate(columns))
    lines = [head, "  ".join("-" * w for w in width)]
    for r in rows:
        lines.append("  ".join(cell(r[i] if i < len(r) else "", width[i])
                               for i in range(len(columns))))
    lines.append(f"\n{len(rows)}/{result.get('total', len(rows))} rows"
                 f" — SAP {result.get('ms', 0):.1f} ms")
    if result.get("truncated"):
        lines.append(f"(more rows available{limit_note})")
    lines.extend(result.get("notes") or [])
    return "\n".join(lines)


def table_structure(t: dict, system: str) -> str:
    desc = f" — {t['description']}" if t.get("description") else ""
    if t.get("client_dependent"):
        scope = (f"Client-dependent: YES. Data differs between clients; system "
                 f"{system!r} reads the configured client; switch client with a system "
                 f"name like '{system.split(':')[0]}:CLIENT'.")
    else:
        scope = "Client-dependent: no (shared across all clients)."
    body = table_data({"columns": t["columns"], "rows": t["rows"],
                       "total": len(t["rows"])})
    body = body.split("\n\n")[0]
    if t.get("cds"):
        return (f"CDS view/entity {t['name']}{desc}\n{scope}\n"
                f"Source: CDS element list (DD03ND). Descriptions come from data "
                f"elements only, so fields without one have none; @EndUserText "
                f"labels, associations and parameters are not shown. Full definition: "
                f"GetSource('DDLS', '{t['name']}').\n\n{body}")
    return f"Table {t['name']}{desc}\n{scope}\n\n{body}"


def registrations(hits: list[dict], name: str) -> str:
    found = [h for h in hits if h.get("rows")]
    empty = [h["table"] for h in hits if "error" not in h and not h.get("rows")]
    failed = [h for h in hits if "error" in h]
    lines = [f"Registrations of {name.upper()}:" if found
             else f"{name.upper()} not found in any registration table."]
    for h in found:
        lines.append(f"\n## {h['table']} — {h['label']}")
        lines.append(table_data(h, ", raise max_rows"))
    if empty:
        lines.append(f"\nNot in: {', '.join(empty)}")
    for h in failed:
        lines.append(f"Could not read {h['table']}: {h['error']}")
    lines.append("\nBTEs (TBE*/TPS*) and customizing are client-specific. "
                 "To check another client, call again with 'SYS:CLIENT'.")
    lines.append("BTE registered but not running: check that the application is active "
                 "in TBE11, then set a breakpoint in OPEN_FI_PERFORM_<number>_E "
                 "(P/S) or OPEN_FI_PERFORM_<number>_P (process).")
    return "\n".join(lines)


def definition(d: dict) -> str:
    if not d.get("found"):
        row, col = d.get("at", (0, 0))
        return (f"Could not resolve a symbol at line {row}, column {col}. "
                f"Check the position: SAP parses at exactly that spot.")
    row, col = d.get("at", (0, 0))
    lines = [f"{d.get('type', '')}  {d.get('name', '')}"]
    if d.get("abap_type"):
        lines.append(f"  declared as: {d['abap_type']}")
    if d.get("doc"):
        lines.append(f"  {d['doc']}")
    lines.append(f"  (resolved from line {row}, column {col})")
    members = d.get("members") or []
    if members:
        lines.append(f"  components ({len(members)}):")
        lines.extend(f"    {m['type']:<10} {m['name']}" for m in members[:40])
        if len(members) > 40:
            lines.append(f"    … {len(members) - 40} more")
    return "\n".join(lines)


def references(result: dict, max_results: int = 100,
               snippets: dict | None = None) -> str:
    usages = result.get("usages") or []
    if not usages:
        own = result.get("own_components", 0)
        note = (f" (SAP returned {own} of its own components, not usages)"
                if own else "")
        return f"This object is not used anywhere{note}."
    lines = [result.get("title") or "Where-used"]
    shown = usages[:max(1, int(max_results))]
    for r in shown:
        where = r.get("container") or "(unknown)"
        kind = r.get("container_type") or ""
        owner = f" [{r['container_owner']}]" if r.get("container_owner") else ""
        lines.append(f"  {kind:<10} {where}{owner}")
        lines.append(f"      → {r['name']}")
        for row, code in (snippets or {}).get(r.get("ident", ""), [])[:3]:
            lines.append(f"          {row}: {code[:150]}")
    if len(shown) < len(usages):
        top = {}
        for r in usages:
            key = r.get("container") or "(unknown)"
            top[key] = top.get(key, 0) + 1
        busiest = sorted(top.items(), key=lambda kv: -kv[1])[:10]
        lines.append(f"\n… {len(usages) - len(shown)} more usages not shown "
                     f"(raise max_results to see them). Most frequent users: "
                     + ", ".join(f"{k} ({n})" for k, n in busiest))
    lines.append(f"\n{len(usages)} actual usages; SAP reported "
                 f"{result.get('total', 0)} results across "
                 f"{result.get('nodes', 0)} nodes")
    return "\n".join(lines)


def object_info(name: str, package: str | None, transports: list[dict],
                versions: list[dict] | None, max_versions: int = 10) -> str:
    lines = [f"{name.upper()} — package {package or '(unknown)'}"]
    if transports:
        lines.append("\nTransports (D = open, R = released):")
        lines.extend(f"  {t['number']}  {t['status']}  {t['owner']:<12} "
                     f"{t['changed'][:10]}  {t['description']}" for t in transports)
    else:
        lines.append("\nNot in any transport ($TMP or not recorded).")
    if versions:
        lines.append(f"\nVersions ({len(versions)}, newest first); read the "
                     f"content with GetSource(uri=...):")
        for v in versions[:max_versions]:
            title = f"  {v['title']}" if v["title"] else ""
            lines.append(f"  {v['id']}  {v['date'][:19]}  {v['author']:<12}"
                         f"{title}\n      [{v['content']}]")
        if len(versions) > max_versions:
            lines.append(f"  … {len(versions) - max_versions} older versions")
    elif versions is None:
        lines.append("\nVersion history is not available for this object type.")
    else:
        lines.append("\nNo versions saved.")
    return "\n".join(lines)


def type_hierarchy(h: dict, max_rows: int = 50) -> str:
    entries = h.get("entries") or []
    max_rows = max(1, int(max_rows))
    if not entries:
        return f"Could not read the type hierarchy of {h.get('name', '')}."
    by_uri = {e["uri"]: e for e in entries}

    def depth(e: dict) -> int:
        d, seen = 0, set()
        while e.get("parent") in by_uri and e["parent"] not in seen:
            seen.add(e["parent"])
            e, d = by_uri[e["parent"]], d + 1
        return d

    label = ("subclasses / implementing classes" if h.get("direction") == "sub"
             else "superclasses / interfaces")
    lines = [f"Type hierarchy of {h['name']} ({label}), {len(entries)} entries:"]
    for e in entries[:max_rows]:
        flags = "".join(f" [{f}]" for f, on in (("abstract", e["abstract"]),
                                                ("final", e["final"])) if on)
        desc = f" — {e['description']}" if e["description"] else ""
        lines.append(f"{'  ' * depth(e)}{e['type']:<8} {e['name']}{flags}{desc}")
    if len(entries) > max_rows:
        lines.append(f"… {len(entries) - max_rows} more not shown (showing "
                     f"{max_rows} of {len(entries)}; raise max_results)")
    return "\n".join(lines)


def atc(result: dict, max_findings: int = 100) -> str:
    found = result.get("findings") or []
    head = f"ATC (variant {result.get('variant', '')}): {len(found)} findings"
    lines = [head + (" — clean" if not found else "")]
    for f in found[:max_findings]:
        lines.append(f"  P{f['priority']} {f['where']}  {f['check']}: {f['message']}")
    if len(found) > max_findings:
        lines.append(f"  … {len(found) - max_findings} more (raise max_findings)")
    for info in result.get("infos") or []:
        lines.append(f"  (SAP: {info})")
    if found and "CLOUD" in result.get("variant", ""):
        lines.append("  (ABAP Cloud variant: classic code such as dynpros and FORMs is flagged "
                     "even when not wrong. For classic programs, rerun with variant='DEFAULT'.)")
    return "\n".join(lines)


def api_release(r: dict) -> str:
    from ..adt.apirelease import CONTRACTS, type_code, verdict

    obj = r.get("object") or {}
    label = f"{type_code(obj.get('type') or '')} {obj.get('name') or r['uri']}"
    lines = [f"API release state of {label.strip()}"]
    if r.get("language_version"):
        lines[0] += f" (ABAP language version: {r['language_version']})"
    if not r["contracts"]:
        lines.append("SAP returned no release contracts for this object type.")
        return "\n".join(lines)
    lines.append("")
    for c in r["contracts"]:
        state = c["state"] or "?"
        lines.append(f"  {c['contract']}  {state:<26} "
                     f"{CONTRACTS.get(c['contract'], '')}")
        if state in ("RELEASED", "DEPRECATED"):
            vis = [w for w, ok in (("ABAP Cloud", c["cloud_development"]),
                                   ("key user apps", c["key_user_apps"])) if ok]
            if vis:
                lines.append(f"      visible in: {', '.join(vis)}")
        for s in c["successors"]:
            lines.append(f"      successor: {type_code(s['type'])} {s['name']}"
                         f"  [{s['uri']}]")
        if c["successor_concept"]:
            lines.append(f"      successor concept: {c['successor_concept']}")
    lines.append("")
    lines.extend(verdict(r))
    return "\n".join(lines)


def badi(r: dict) -> str:
    kind = r["kind"]
    head = f"{r.get('name', '')} — {r.get('description', '')}".rstrip(" —")
    pkg = f" (package {r['package']})" if r.get("package") else ""
    if kind in ("implementation", "other_enhancement"):
        lines = [f"Enhancement implementation {head}{pkg}"]
        if kind == "other_enhancement":
            lines.append(f"Tool type {r.get('tool') or '?'}: not a BAdI "
                         "implementation. Read source-code enhancements with "
                         "GetSource(object_type='ENHO').")
        for i in r["implementations"]:
            flags = ", ".join(f for f, on in (("ACTIVE", i["active"]),
                                              ("inactive", not i["active"]),
                                              ("default", i["default"]),
                                              ("example", i["example"])) if on)
            lines.append(f"\n  BAdI implementation {i['name']} [{flags}]  {i['text']}")
            lines.append(f"    BAdI definition: {i['badi']}  (spot {i['spot']})")
            lines.append(f"    implementing class: {i['class'] or '-'}")
            if i["filters"]:
                lines.append(f"    filter: {' AND '.join(i['filters'])}")
        return "\n".join(lines)

    label = "BAdI enhancement spot" if kind == "spot" else "BAdI definition in spot"
    lines = [f"{label} {head}{pkg}"]
    for b in r["badis"]:
        flags = ", ".join(f for f, on in (("single use", b["single_use"]),
                                          ("multiple use", not b["single_use"]),
                                          ("fallback class", b["fallback_class"]),
                                          ("SAP internal", b["internal"])) if on)
        lines.append(f"\n  BAdI {b['name']} [{flags}]  {b['text']}")
        lines.append(f"    interface: {b['interface'] or '-'}")
        if b["filters"]:
            lines.append(f"    filters: {', '.join(b['filters'])}")
    impls = r.get("implementations") or {"rows": [], "total": 0}
    lines.append(f"\nImplementations ({impls['total']}):")
    if not impls["rows"]:
        lines.append("  none")
    for row in impls["rows"]:
        state = "active  " if row["active"] else "inactive"
        lines.append(f"  {state}  {row['badi']:<30} {row['implementation']:<30} "
                     f"(enhancement {row['enhancement']})")
    if impls["total"] > len(impls["rows"]):
        lines.append(f"  … {impls['total'] - len(impls['rows'])} more")
    lines.append("\nDetails of one implementation: GetBadi(<enhancement name>). "
                 "Code: GetSource(object_type='CLAS', name=<implementing class>).")
    return "\n".join(lines)


def cds_dependencies(tree: dict, max_lines: int = 300) -> str:
    """Cây thụt lề; node đã gặp được liệt kê lại nhưng không mở lại."""
    lines: list[str] = []
    seen: set[str] = set()

    def walk(n: dict, depth: int) -> None:
        key = n["name"].upper()
        again = key in seen and n["children"]
        rel = f"{n['relation']} " if n["relation"] else ""
        lines.append(f"{'  ' * depth}{rel}{n['name']} ({n['type'] or '?'})"
                     + (" [DCL]" if n.get("dcl") else "")
                     + ("  [see above]" if again else ""))
        if again:
            return
        seen.add(key)
        for c in n["children"]:
            walk(c, depth + 1)

    walk(tree, 0)
    if len(lines) > max_lines:
        lines = lines[:max_lines] + [f"... {len(lines) - max_lines} more line(s) not shown"]
    return "\n".join(lines)


def annotation_chain(items: list[dict], label: str, element: str) -> str:
    if not items:
        return (f"No annotations found for {label}. Check the entity and "
                f"element names (element as written in the CDS).")

    def line(i):
        return f"  {i['name']} = {i['value']}   [{i['source']}]"

    active = list(dict.fromkeys(line(i) for i in items if i["active"]))
    # SAP lists a propagated value a second time as inactive (e.g. a data
    # element label); only a value that differs is really overridden.
    over = [x for x in dict.fromkeys(line(i) for i in items if not i["active"])
            if x not in active]
    out = [f"Annotations in effect on {label} ([source object]):", *active]
    if over:
        out += ["Overridden (not in effect):", *over]
    if not element:
        out.append("Entity-level only; pass element=<field> for a field's annotations.")
    return "\n".join(out)


def quick_fixes(found: list[dict], label: str, line: int) -> str:
    if not found:
        return (f"No quick fix at {label} line {line}. Pass column= on the "
                f"faulty word, or source= with the code that has the error.")
    return "\n".join(
        [f"Quick fixes at {label} line {line} (apply=N runs one):"]
        + [f"{i}. {p['name']} [{p['type']}]"
           + (f"\n   {p['description']}" if p["description"] else "")
           for i, p in enumerate(found, 1)])


def users(hits: list[tuple], total: int, query: str, max_results: int) -> str:
    if not hits:
        return f"No user matches {query!r} ({total} users on the system)"
    lines = [f"{u:<14} {n}" for u, n in hits[:max_results]]
    if len(hits) > max_results:
        lines.append(f"... {len(hits) - max_results} more; narrow the query")
    return "\n".join(lines)


def feed_catalog(feeds: list[dict], alias_of) -> str:
    if not feeds:
        return "No feeds offered by this system."
    lines = [f"ABAP feeds ({len(feeds)}); read one with ReadFeed(feed=<alias or title>):"]
    for f in feeds:
        alias = alias_of(f["title"])
        lines.append(f"  {f['title']}" + (f"  (alias: {alias})" if alias else ""))
    return "\n".join(lines)


def feed_entries(title: str, rows: list[dict], max_rows: int, entry: int,
                 to_text) -> str:
    if not rows:
        return f"No entries in feed {title!r} for those filters."
    if entry:
        if not 1 <= entry <= len(rows):
            return f"Error: entry {entry} out of range (1-{len(rows)} for those filters)"
        e = rows[entry - 1]
        return (f"{e['date']}  {e['author'] or '?'}  {e['title']}\n\n"
                + (to_text(e["summary"]) or "(no text)"))
    lines = [f"{title} ({len(rows)} entries, newest first; entry=N reads one in full):"]
    for i, e in enumerate(rows[:max_rows], 1):
        # A structured page (dump, gateway log) opens with its menu and
        # section headings, which say nothing the title does not.
        snippet = "" if re.search(r"(?i)<h[1-6]\b", e["summary"]) else \
            " ".join(to_text(e["summary"]).split())[:160]
        lines.append(f"  {i:>2}. {e['date'][:19]}  {e['author'] or '?':<12}  {e['title']}"
                     + (f"\n      {snippet}" if snippet else ""))
    return "\n".join(lines)
