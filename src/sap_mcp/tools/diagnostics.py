# src/sap_mcp/tools/diagnostics.py
"""Nhóm P — chẩn đoán runtime: short dump (ST22) và ABAP trace (SAT/ST05).

Tắt bằng SAP_MCP_DISABLED_GROUPS=P.

Chỉ đọc, trừ ba tool trace: StartTrace đặt một yêu cầu đo trên hệ, DeleteTrace
và DeleteTraceRequest dọn nó đi. Cả ba đều bị chặn bởi allow_debug — chúng
thay đổi hành vi của hệ, và một yêu cầu trace bị bỏ quên sẽ đo cả những lần
chạy mà bạn không định đo.
"""
from ..adt import diagnostics as diag
from . import format as fmt
from ._registry import ToolContext, call, require_debug, resolve_system, guard

GROUP = "P"


def register(mcp, ctx: ToolContext, tool) -> None:
    def with_debug(system_name: str, fn):
        """Như call() nhưng đòi thêm allow_debug — dùng cho tool ĐỔI trạng thái."""
        system = resolve_system(ctx, system_name)
        if isinstance(system, str):
            return system
        blocked = require_debug(system)
        if blocked:
            return blocked

        def run():
            with ctx.pool.use(system) as session:
                return fn(session)
        return guard(system_name, run)

    # --- short dump (ST22) ---

    @tool("ListDumps", group=GROUP)
    def list_dumps(system: str, user: str = "", error: str = "",
                   program: str = "", since: str = "", max_rows: int = 20) -> str:
        """Short dump gần nhất của hệ (tương đương ST22).

        user/error/program là khớp CHỨA, không phân biệt hoa thường; since là
        ngày dạng YYYY-MM-DD. Bộ lọc chạy ở phía server MCP vì SAP bỏ qua
        tham số $filter của endpoint này — nó luôn trả về nguyên danh sách.
        """
        return call(ctx, system, lambda s: fmt.dumps(diag.list_dumps(
            s, user=user, error=error, program=program, since=since,
            limit=max_rows)))

    @tool("GetDump", group=GROUP)
    def get_dump(system: str, dump_id: str, section: str = "summary") -> str:
        """Nội dung một short dump. dump_id lấy từ ListDumps.

        section: summary (mặc định — chuyện gì xảy ra, phân tích lỗi, chỗ dừng,
        call stack) | source (mã nguồn quanh chỗ chết) | full (toàn văn, bị
        cắt) | meta (chỉ thuộc tính và mục lục các chương).
        """
        return call(ctx, system, lambda s: fmt.dump_detail(
            diag.get_dump(s, dump_id, section)))

    # --- ABAP trace (SAT/ATRA) ---

    @tool("StartTrace", group=GROUP)
    def start_trace(system: str, object_name: str,
                    object_type: str = "any", process_type: str = "") -> str:
        """Đặt một yêu cầu đo, giới hạn vào một object cụ thể.

        object_name BẮT BUỘC: một yêu cầu trace không giới hạn sẽ tóm ngay
        chính lời gọi tạo ra nó, và trả về bảng số liệu của bộ máy ADT chứ
        không phải của code bạn — trông vẫn như thật. Đã đo trên NW 758.

        object_type: any (mặc định) | report | transaction | functionmodule |
        url | sharedobjectsarea | sqlservice.

        Trình tự: StartTrace('ZPG_X', 'report') → RunReport → ListTraces →
        GetTrace. Yêu cầu chưa dùng tới vẫn nằm trên hệ và sẽ đo một lần chạy
        về sau — dọn bằng DeleteTraceRequest nếu đổi ý.
        """
        def run(session):
            result = diag.start_trace(session, object_name,
                                      object_type=object_type,
                                      process_type=process_type)
            if not result["created"]:
                return ("Error: SAP nhận lệnh nhưng không tạo yêu cầu trace nào "
                        "(endpoint này trả 200 kể cả khi thất bại)")
            ids = ", ".join(r["id"].rsplit("/", 1)[-1] for r in result["created"])
            return (f"OK: đã đặt yêu cầu trace ({ids}).\n"
                    f"→ chạy RunClass hoặc RunReport, rồi gọi ListTraces\n"
                    f"   ({len(result['pending'])} yêu cầu đang chờ trên hệ)")
        return with_debug(system, run)

    @tool("ListTraces", group=GROUP)
    def list_traces(system: str, max_rows: int = 20) -> str:
        """Các bản đo hiệu năng đã ghi được."""
        return call(ctx, system,
                    lambda s: fmt.traces(diag.list_traces(s, limit=max_rows)))

    @tool("GetTrace", group=GROUP)
    def get_trace(system: str, trace_id: str, view: str = "hitlist") -> str:
        """Nội dung một bản đo. trace_id lấy từ ListTraces.

        view='hitlist' (mặc định) trả hồ sơ thời gian theo lời gọi, sắp giảm
        dần theo thời gian net — đây là chỗ nhìn ra cái gì chậm.

        view='db' trả truy cập CSDL theo bảng: số lần, số lần lấy từ buffer,
        thời gian. Lưu ý ĐÃ ĐO ĐƯỢC: với tham số trace mặc định, Open SQL của
        chính chương trình bị gộp vào dòng `<DB Access from Kernel>`, nên bảng
        này dùng để so tổng thời gian chứ chưa chỉ đích danh được câu SELECT
        nào trong code của bạn.
        """
        def run(session):
            if (view or "").strip().lower() == "db":
                return fmt.db_accesses(diag.db_accesses(session, trace_id))
            return fmt.hitlist(diag.hitlist(session, trace_id))
        return call(ctx, system, run)

    @tool("DeleteTrace", group=GROUP)
    def delete_trace(system: str, trace_id: str) -> str:
        """Xoá một bản đo. Trace tích lại chiếm chỗ trên hệ."""
        def run(session):
            diag.delete_trace(session, trace_id)
            return f"OK: đã xoá bản đo {trace_id.rsplit('/', 1)[-1]}"
        return with_debug(system, run)

    @tool("DeleteTraceRequest", group=GROUP, expert=True)
    def delete_trace_request(system: str, request_id: str) -> str:
        """Huỷ một yêu cầu trace chưa dùng tới (xem StartTrace)."""
        def run(session):
            diag.delete_trace_request(session, request_id)
            return f"OK: đã huỷ yêu cầu trace {request_id.rsplit('/', 1)[-1]}"
        return with_debug(system, run)

    # --- ST05 ---

    @tool("GetSQLTraceState", group=GROUP)
    def sql_trace_state(system: str) -> str:
        """Trạng thái trace của ST05: loại nào đang bật, lọc theo ai, ai bật.

        Dùng để phát hiện một trace bị bỏ quên ở trạng thái bật — nó làm chậm
        cả hệ mà nhìn từ bên ngoài không thấy gì. Bản ghi trace KHÔNG phục vụ
        qua ADT REST trên NetWeaver 758; muốn xem câu SQL cụ thể thì dùng
        StartTrace + GetTrace, hoặc mở link Fiori mà tool này trả về.
        """
        return call(ctx, system,
                    lambda s: fmt.sql_trace_state(diag.sql_trace_state(s)))
