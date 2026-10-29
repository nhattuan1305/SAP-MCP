# src/sap_mcp/tools/format.py
"""Biến dữ liệu của lớp adt/ thành text gọn cho LLM đọc."""
from ..config.registry import System


def systems(rows: list[System]) -> str:
    if not rows:
        return "Chưa cấu hình hệ nào. Mở web admin (http://127.0.0.1:8766) để thêm."
    lines = ["Các hệ SAP đã cấu hình:"]
    for s in rows:
        write = "bật" if s.allow_write else "tắt"
        lines.append(f"- {s.name}: {s.url} (client {s.client}, "
                     f"ngôn ngữ {s.language}, ghi: {write})")
    lines.append("Đổi client/ngôn ngữ cho một lời gọi bằng hậu tố tên hệ: "
                 "'HỆ:410', 'HỆ:EN', 'HỆ:410:EN'. Dữ liệu nghiệp vụ (chứng từ, "
                 "BTE, customizing) đi theo client — sai client là ra dữ liệu khác.")
    return "\n".join(lines)


def connections(rows: list[dict]) -> str:
    if not rows:
        return "Chưa cấu hình hệ nào."
    lines = ["Trạng thái kết nối:"]
    for r in rows:
        mark = "✅ kết nối được" if r["connected"] else "❌ không kết nối được"
        user = r.get("user") or "(không rõ)"
        release = f", release {r['release']}" if r.get("release") else ""
        detail = f" — {r['detail']}" if r.get("detail") else ""
        lines.append(f"- {r['name']}: {mark} | user {user} | "
                     f"{r['url']} (client {r['client']}{release}){detail}")
        if r.get("missing"):
            lines.append(f"    feature không có: {', '.join(r['missing'])}")
    return "\n".join(lines)


def objects(rows: list[dict]) -> str:
    if not rows:
        return "(không có object nào)"
    lines = []
    for o in rows:
        desc = f" — {o['description']}" if o.get("description") else ""
        prog = f" → program {o['program']}" if o.get("program") else ""
        lines.append(f"{o.get('type', ''):<10} {o.get('name', '')}{desc}{prog}"
                     f"\t[{o.get('uri', '')}]")
    return "\n".join(lines)


def grep_result(r: dict) -> str:
    """Kết quả grep, kèm số object đã quét và mọi chỗ chưa phủ tới."""
    hits = r["hits"]
    lines = [f"{h['name']}:{h['line']}: {h['text']}" for h in hits] \
        or ["(không khớp dòng nào)"]
    lines.append(f"— {len(hits)} kết quả trong {r['scanned']} object đã quét")
    if r["failed"]:
        lines.append(f"⚠ {len(r['failed'])} object KHÔNG đọc được nên chưa "
                     f"được quét (kiểm tra lại URI):")
        lines.extend(f"  {f['uri']}: {f['error']}" for f in r["failed"])
    if r["capped"]:
        lines.append(f"⚠ package {', '.join(r['capped'])} còn object chưa quét "
                     f"vì chạm max_objects — tăng max_objects hoặc grep từng "
                     f"subpackage")
    return "\n".join(lines)


def check_messages(rows: list[dict]) -> str:
    errors = [m for m in rows if m["type"] in ("E", "A", "X")]
    warnings = [m for m in rows if m["type"] == "W"]
    if not errors and not warnings:
        return "OK: không có lỗi cú pháp"
    lines = [f"{len(errors)} lỗi, {len(warnings)} cảnh báo:"]
    for m in errors + warnings:
        kind = "LỖI " if m["type"] in ("E", "A", "X") else "CẢNH BÁO"
        where = f" (dòng {m['line']})" if m.get("line") else ""
        lines.append(f"  {kind}{where}: {m['text']}")
    return "\n".join(lines)


def transports(rows: list[dict]) -> str:
    if not rows:
        return "(không có transport request nào đang mở)"
    lines = ["Transport request đang mở:"]
    for r in rows:
        target = f" → {r['target']}" if r.get("target") else ""
        lines.append(f"- {r['number']} [{r['type']}/{r['status']}] "
                     f"{r['description']} (owner {r['owner']}){target}")
    return "\n".join(lines)


def transport_detail(row: dict) -> str:
    lines = [f"{row['number']} [{row['type']}/{row['status']}] "
             f"{row['description']}",
             f"  owner: {row.get('owner') or '(không rõ)'}"]
    if row.get("target"):
        lines.append(f"  target: {row['target']}")
    items = row.get("objects") or []
    lines.append(f"  object ({len(items)}):" if items else "  (chưa có object)")
    for o in items:
        desc = f" — {o['description']}" if o.get("description") else ""
        lines.append(f"    {o.get('type', ''):<6} {o['name']}{desc}")
    return "\n".join(lines)


def members(rows: list[dict]) -> str:
    if not rows:
        return "(không có thành phần nào)"
    by_visibility: dict[str, list[str]] = {}
    for m in rows:
        by_visibility.setdefault(m.get("visibility") or "khác", []).append(
            f"{m['name']} ({m.get('type', '')})")
    lines = []
    for visibility in ("public", "protected", "private", "khác"):
        if visibility in by_visibility:
            lines.append(f"{visibility}:")
            lines.extend(f"  - {x}" for x in by_visibility[visibility])
    return "\n".join(lines)


def class_info(info: dict) -> str:
    flags = [name for name, on in
             (("final", info.get("final")), ("abstract", info.get("abstract")))
             if on]
    lines = [f"{info['name']} — {info.get('description') or '(không mô tả)'}",
             f"  package: {info.get('package') or '(không rõ)'}",
             f"  visibility: {info.get('visibility') or '(không rõ)'}"
             + (f", {', '.join(flags)}" if flags else "")]
    if info.get("superclass"):
        lines.append(f"  kế thừa: {info['superclass']}")
    if info.get("interfaces"):
        lines.append(f"  interface: {', '.join(info['interfaces'])}")
    if info.get("includes"):
        lines.append(f"  include: {', '.join(info['includes'])}")
    lines.append("  thành phần:")
    lines.extend(f"    {line}" for line in
                 members(info.get("members") or []).splitlines())
    return "\n".join(lines)


def activation_result(result: dict) -> str:
    activated = result.get("activated") or []
    errors = result.get("errors") or []
    if errors:
        detail = "\n".join(
            f"  - {e['text']}" + (f" (dòng {e['line']})" if e.get("line") else "")
            for e in errors)
        return f"Error: activate thất bại:\n{detail}"
    if not activated:
        return "OK: không có object nào cần activate"
    return f"OK: đã activate {len(activated)} object: {', '.join(activated)}"


_NEXT_STEP = {
    "idle": "gọi DebuggerListen rồi chạy code (RunClass) để bắt debuggee",
    "listening": "đang chờ — chạy code (RunClass) rồi gọi lại DebuggerPoll",
    "caught": "gọi DebuggerAttach để bắt đầu xem stack và biến",
    "attached": "dùng DebuggerGetStack, DebuggerGetVariables, DebuggerStep",
    "timeout": "hết giờ chờ, không ai dừng ở breakpoint — kiểm tra breakpoint "
               "có đúng dòng thực thi không, rồi DebuggerListen lại",
    "error": "phiên debug lỗi — DebuggerDetach để dọn rồi thử lại",
}


def debug_state(state: dict) -> str:
    name = state.get("state", "idle")
    lines = [f"Trạng thái debug: {name}"]
    if state.get("message"):
        lines.append(f"  {state['message']}")
    d = state.get("debuggee")
    if d:
        lines.append(f"  {d.get('type', '')} {d.get('name', '')} "
                     f"dừng ở dòng {d.get('line', 0)}")
        lines.append(f"  uri: {d.get('uri', '')}")
        lines.append(f"  debuggee: {d.get('id', '')}")
    if state.get("running"):
        lines.append("  (còn một lần chạy nền chưa xong)")
    lines.append(f"→ {_NEXT_STEP.get(name, '')}")
    if state.get("output"):
        lines.append(f"\nKết quả lần chạy:\n{state['output']}")
    return "\n".join(lines)


def run_outcome(outcome: dict, label: str) -> str:
    """Tường thuật một lần chạy nền cho agent (xem DebugManager.run_and_wait)."""
    state = outcome.get("state")
    if state == "done":
        return outcome.get("text") or f"({label} chạy xong, không có output)"
    if state == "caught":
        d = outcome.get("debuggee") or {}
        return (f"Đã dừng ở breakpoint: {d.get('program') or d.get('name', '')} "
                f"dòng {d.get('line', 0)}.\n"
                f"{label} vẫn đang chạy nền và sẽ chỉ kết thúc sau khi bạn thả.\n"
                f"→ DebuggerAttach để xem stack/biến, rồi DebuggerDetach để "
                f"chạy tiếp và lấy kết quả")
    if state == "busy":
        return (f"Error: hệ này đang có một lần chạy khác chưa xong. Chờ nó "
                f"kết thúc (DebuggerPoll), hoặc DebuggerDetach nếu nó đang "
                f"dừng ở breakpoint.")
    if state == "blocked":
        return ("Error: hệ này đang dừng ở một debuggee — gọi DebuggerDetach "
                "để thả rồi chạy lại")
    return (f"{label} vẫn đang chạy nền sau khi hết trần chờ. "
            f"Gọi DebuggerPoll để lấy kết quả khi xong.")


def debug_stack(frames: list[dict]) -> str:
    if not frames:
        return "Call stack rỗng."
    return "\n".join(
        f"{i}. {f.get('program', ''):<32} :{f.get('line', 0):<5} "
        f"{f.get('event_type', '')} {f.get('event', '')}".rstrip()
        for i, f in enumerate(frames, 1))


def debug_variables(rows: list[dict]) -> str:
    if not rows:
        return "Không có biến nào trả về."
    return "\n".join(
        f"{r.get('name', ''):<30} {r.get('value', ''):<24} "
        f"{r.get('type', '')}".rstrip() for r in rows)


def breakpoints(rows: list[dict]) -> str:
    if not rows:
        return "Không có breakpoint nào."
    out = []
    for r in rows:
        line = f"{r.get('kind', 'line'):<10} {r.get('uri', '')}"
        if r.get("error"):
            line += f"  [LỖI: {r['error']}]"
        out.append(f"{line}\n  id: {r.get('id', '')}")
    return "\n".join(out)


def report_result(r: dict) -> str:
    """Kết quả RunReport. Ba trường hợp phải phân biệt rạch ròi: lỗi ABAP,
    chạy xong nhưng không có bảng ALV, và có dữ liệu.

    Khi bị cắt bớt thì phải nói ra ngay ở dòng đầu: agent tưởng 5 dòng nó
    thấy là toàn bộ dữ liệu sẽ kết luận sai trên một tập con.
    """
    if r.get("error"):
        return f"Error: chạy report {r.get('report', '')} thất bại — {r['error']}"
    if not r.get("total"):
        return (f"Report {r.get('report', '')} chạy xong, không có bảng ALV "
                f"nào để lấy dữ liệu.")
    rows = r.get("rows") or []
    head = f"Report {r['report']}: {r['total']} dòng"
    if r.get("truncated"):
        head += (f" — ĐÃ CẮT BỚT, chỉ hiển thị {len(rows)} dòng đầu "
                 f"(tăng max_rows nếu cần thêm)")
    lines = ["\t".join(r.get("columns") or [])]
    lines += ["\t".join(str(c) for c in row) for row in rows]
    return head + "\n" + "\n".join(lines)


def dumps(result: dict) -> str:
    rows = result.get("rows") or []
    if not rows:
        scanned = result.get("scanned", 0)
        return (f"Không có short dump nào khớp (đã xem {scanned} bản gần nhất)."
                if scanned else "Hệ không có short dump nào.")
    lines = [f"{'THỜI ĐIỂM':<21}{'USER':<12}{'LỖI':<34}CHƯƠNG TRÌNH"]
    for r in rows:
        when = (r.get("time") or "").replace("T", " ").rstrip("Z")
        lines.append(f"{when:<21}{r.get('user',''):<12}"
                     f"{r.get('error',''):<34}{r.get('program','')}")
        if r.get("title"):
            lines.append(f"    {r['title']}")
        lines.append(f"    id: {r.get('id','')}")
    lines.append(f"\n{result.get('matched', len(rows))} khớp trong "
                 f"{result.get('scanned', 0)} bản đã xem"
                 + (", còn nữa — thu hẹp bộ lọc lại"
                    if result.get("capped") else ""))
    return "\n".join(lines)


def dump_detail(d: dict) -> str:
    lines = [f"{d.get('error','')} — {d.get('title','')}",
             f"  chương trình: {d.get('program','')}",
             f"  user: {d.get('user','')}   lúc: {d.get('time','')}"
             f"   instance: {d.get('instance','')}"]
    if d.get("section") == "meta" and d.get("chapters"):
        lines.append("  mục lục:")
        lines.extend(f"    - {c}" for c in d["chapters"])
        return "\n".join(lines)
    if d.get("text"):
        lines.append(f"\n--- {d.get('section','')} ---\n{d['text']}")
    if d.get("truncated"):
        lines.append("\n(đã cắt bớt — dùng section='full' và tự lọc nếu cần thêm)")
    return "\n".join(lines)


def traces(rows: list[dict]) -> str:
    if not rows:
        return ("Chưa có bản đo nào. Gọi StartTrace rồi chạy code "
                "(RunClass/RunReport) để sinh ra một bản.")
    lines = [f"{'THỜI ĐIỂM':<21}{'TIÊU ĐỀ':<28}ID"]
    for r in rows:
        when = (r.get("time") or "").replace("T", " ").rstrip("Z")
        lines.append(f"{when:<21}{(r.get('title') or '-'):<28}"
                     f"{(r.get('id') or '').rsplit('/', 1)[-1]}")
    lines.append(f"\n{len(rows)} bản đo")
    return "\n".join(lines)


def db_accesses(result: dict) -> str:
    rows = result.get("rows") or []
    if not rows:
        return "Bản đo này không có truy cập CSDL nào."
    # SAP hay trả totalDbTime=0 cho trace của một request HTTP. Tự cộng còn
    # hơn in ra số 0 bên cạnh một bảng đầy thời gian khác 0.
    total = result.get("total_time") or sum(r["total_us"] for r in rows)
    lines = [f"Tổng thời gian CSDL: {total} µs",
             "",
             f"{'BẢNG':<32}{'LỆNH':<10}{'LẦN':>7}{'ĐỆM':>7}"
             f"{'TỔNG µs':>10}{'CSDL µs':>10}  %"]
    for r in rows:
        lines.append(
            f"{r['table'][:31]:<32}{r['statement'][:9]:<10}{r['count']:>7}"
            f"{r['buffered']:>7}{r['total_us']:>10}{r['db_us']:>10}"
            f"  {r['ratio']}")
    lines.append(f"\n{len(rows)} bảng, sắp theo thời gian giảm dần")
    return "\n".join(lines)


def sql_trace_state(state: dict) -> str:
    on = [name for name, active in (state.get("types") or {}).items() if active]
    lines = [f"SQL trace trên {state.get('instance') or '(không rõ)'}"
             f" ({state.get('host','')})",
             f"  đang bật: {', '.join(on) if on else 'không có loại nào'}"]
    if state.get("filter"):
        lines.append("  lọc theo: " + ", ".join(
            f"{k}={v}" for k, v in state["filter"].items()))
    if state.get("changed_by") or state.get("changed_at"):
        lines.append(f"  sửa lần cuối: {state.get('changed_by') or '(không rõ)'}"
                     f" lúc {state.get('changed_at','')}")
    if on:
        lines.append("  ⚠ trace đang chạy làm chậm cả hệ — tắt trong ST05 nếu "
                     "không còn dùng")
    if state.get("ui"):
        lines.append(f"\nBản ghi trace không phục vụ qua ADT REST trên "
                     f"NetWeaver 758 — xem tại:\n  {state['ui']}")
    return "\n".join(lines)


def hitlist(result: dict) -> str:
    rows = result.get("rows") or []
    if not rows:
        return "Bản đo này không có dòng nào."
    lines = [f"Tổng thời gian net: {result.get('total_net', 0)} µs "
             f"trên {result.get('entries', 0)} lời gọi "
             f"({len(rows)} dòng tốn nhiều nhất)",
             "",
             f"{'NET µs':>9}{'%':>7}{'GROSS µs':>10}{'LẦN':>6}  "
             f"{'GỌI TỪ':<32}VIỆC"]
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
        return "Truy vấn không trả về cột nào."
    width = [max(len(c), *(len(r[i]) for r in rows)) if rows else len(c)
             for i, c in enumerate(columns)]
    width = [min(w, 40) for w in width]
    head = "  ".join(c[:width[i]].ljust(width[i]) for i, c in enumerate(columns))
    lines = [head, "  ".join("-" * w for w in width)]
    for r in rows:
        lines.append("  ".join(
            (r[i] if i < len(r) else "")[:width[i]].ljust(width[i])
            for i in range(len(columns))))
    lines.append(f"\n{len(rows)}/{result.get('total', len(rows))} dòng"
                 f" — {result.get('seconds', 0):.3f}s")
    if result.get("truncated"):
        lines.append(f"(còn nữa{limit_note})")
    return "\n".join(lines)


def table_structure(t: dict, system: str) -> str:
    desc = f" — {t['description']}" if t.get("description") else ""
    if t.get("client_dependent"):
        scope = (f"Theo client: CÓ. Dữ liệu khác nhau giữa các client; hệ "
                 f"{system!r} đọc client đã cấu hình; đổi client bằng tên hệ "
                 f"dạng '{system.split(':')[0]}:CLIENT'.")
    else:
        scope = "Theo client: không (dùng chung mọi client)."
    body = table_data({"columns": t["columns"], "rows": t["rows"],
                       "total": len(t["rows"])})
    body = body.split("\n\n")[0]    # drop the "N/N dòng — 0.000s" query footer
    return f"Bảng {t['name']}{desc}\n{scope}\n\n{body}"


def registrations(hits: list[dict], name: str) -> str:
    found = [h for h in hits if h.get("rows")]
    empty = [h["table"] for h in hits if "error" not in h and not h.get("rows")]
    failed = [h for h in hits if "error" in h]
    lines = [f"Đăng ký của {name.upper()}:" if found
             else f"Không thấy {name.upper()} ở bảng đăng ký nào."]
    for h in found:
        lines.append(f"\n## {h['table']} — {h['label']}")
        lines.append(table_data(h, ", tăng max_rows"))
    if empty:
        lines.append(f"\nKhông có trong: {', '.join(empty)}")
    for h in failed:
        lines.append(f"Không đọc được {h['table']}: {h['error']}")
    lines.append("\nBTE (TBE*/TPS*) và customizing đi theo client. "
                 "Muốn xem client khác thì gọi lại với 'HỆ:CLIENT'.")
    lines.append("BTE đăng ký rồi mà không chạy: kiểm tra application còn bật "
                 "trong TBE11, rồi đặt breakpoint ở OPEN_FI_PERFORM_<số>_E "
                 "(P/S) hoặc OPEN_FI_PERFORM_<số>_P (process).")
    return "\n".join(lines)


def definition(d: dict) -> str:
    if not d.get("found"):
        row, col = d.get("at", (0, 0))
        return (f"Không giải được ký hiệu tại dòng {row}, cột {col}. "
                f"Kiểm tra lại vị trí — SAP phân tích cú pháp tại đúng chỗ đó.")
    row, col = d.get("at", (0, 0))
    lines = [f"{d.get('type', '')}  {d.get('name', '')}"]
    if d.get("doc"):
        lines.append(f"  {d['doc']}")
    lines.append(f"  (giải từ dòng {row}, cột {col})")
    members = d.get("members") or []
    if members:
        lines.append(f"  thành phần ({len(members)}):")
        lines.extend(f"    {m['type']:<10} {m['name']}" for m in members[:40])
        if len(members) > 40:
            lines.append(f"    … còn {len(members) - 40}")
    return "\n".join(lines)


def references(result: dict) -> str:
    usages = result.get("usages") or []
    if not usages:
        own = result.get("own_components", 0)
        note = (f" (SAP trả {own} thành phần của chính nó, không phải chỗ dùng)"
                if own else "")
        return f"Không có nơi nào dùng object này{note}."
    lines = [result.get("title") or "Where-used"]
    for r in usages:
        where = r.get("container") or "(không rõ)"
        kind = r.get("container_type") or ""
        owner = f" [{r['container_owner']}]" if r.get("container_owner") else ""
        lines.append(f"  {kind:<10} {where}{owner}")
        lines.append(f"      → {r['name']}")
    lines.append(f"\n{len(usages)} chỗ dùng thật, SAP báo "
                 f"{result.get('total', 0)} kết quả trên "
                 f"{result.get('nodes', 0)} nút")
    return "\n".join(lines)
