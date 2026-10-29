# src/sap_mcp/tools/admin.py
"""Tool quản trị: liệt kê hệ, kiểm tra kết nối, thông tin hệ thống."""
from concurrent.futures import ThreadPoolExecutor

from ..adt.xmlutil import localname, parse
from ..config.capabilities import parse_discovery
from ..config.registry import System
from ..transport.errors import AdtError
from ..transport.session import DISCOVERY, AdtSession
from . import format as fmt
from ._registry import ToolContext, call

# /sap/public/info là dịch vụ ICF chuẩn, có trên mọi release Web AS.
PUBLIC_INFO = "/sap/public/info"

_FIELDS = {
    "RFCSYSID": "sid", "RFCHOST": "host", "RFCDBSYS": "database",
    "RFCDBHOST": "db_host", "RFCSAPRL": "release", "RFCKERNRL": "kernel",
    "RFCOPSYS": "os",
}


def parse_public_info(data: bytes) -> dict:
    root = parse(data)
    if root is None:
        return {}
    out = {}
    for el in root.iter():
        key = _FIELDS.get(localname(el.tag))
        if key:
            out[key] = (el.text or "").strip()
    return out


def read_public_info(session: AdtSession) -> dict:
    resp = session.get(PUBLIC_INFO, accept="text/xml",
                       action="đọc thông tin hệ thống")
    return parse_public_info(resp.content)


def system_info(ctx: ToolContext, system: str) -> str:
    def run(session: AdtSession) -> str:
        info = read_public_info(session)
        if not info:
            return (f"Error: {PUBLIC_INFO} không trả dữ liệu đọc được "
                    f"trên hệ {system!r}")
        order = [("sid", "SID"), ("release", "Release ABAP"),
                 ("kernel", "Kernel"), ("database", "Database"),
                 ("db_host", "DB host"), ("host", "Application host"),
                 ("os", "Hệ điều hành")]
        lines = [f"Hệ {system}:"]
        lines += [f"  {label}: {info[key]}" for key, label in order
                  if info.get(key)]
        return "\n".join(lines)

    return call(ctx, system, run)


def probe(ctx: ToolContext, system: System) -> dict:
    """Thử kết nối một hệ; luôn trả dict, không bao giờ ném."""
    row = {"name": system.name, "url": system.url, "client": system.client,
           "connected": False, "user": system.username, "release": "",
           "missing": [], "detail": ""}
    try:
        with ctx.pool.use(system) as session:
            ctx.caps.invalidate(system.name)
            # Tự gọi discovery thay vì đi qua Capabilities.collections(): hàm đó
            # cố ý nuốt AdtError (một lần lỗi mạng không được đóng băng "hệ này
            # thiếu mọi feature"), nên nó không thể cho biết TẠI SAO probe hỏng.
            # Ở đây ta cần phân biệt sai mật khẩu với ADT chưa bật.
            resp = session.get(DISCOVERY, accept="application/atomsvc+xml",
                               action="kết nối")
            if not parse_discovery(resp.content):
                row["detail"] = "ADT discovery rỗng — ADT có được bật không?"
                return row
            row["connected"] = True
            row["missing"] = ctx.caps.missing(session)
            try:
                row["release"] = read_public_info(session).get("release", "")
            except AdtError:
                pass
    except AdtError as e:
        row["detail"] = str(e)
    except Exception as e:  # noqa: BLE001
        # probe() phải LUÔN trả dict: một hệ cấu hình hỏng (ca_bundle sai
        # đường dẫn làm httpx.Client ném ngay lúc khởi tạo) không được phép
        # xoá sổ báo cáo của mọi hệ khác.
        row["detail"] = f"{type(e).__name__}: {e}"
    return row


def connection_info(ctx: ToolContext) -> str:
    systems = ctx.registry.list()
    if not systems:
        return fmt.connections([])
    with ThreadPoolExecutor(max_workers=8) as pool:
        rows = list(pool.map(lambda s: probe(ctx, s), systems))
    return fmt.connections(rows)


def register(mcp, ctx: ToolContext, tool) -> None:
    @tool("ListSystems")
    def list_systems() -> str:
        """Liệt kê các hệ SAP đã cấu hình (tên, URL, client, trạng thái ghi)."""
        # Không có tham số system nên không đi qua call() — tự bọc lấy để
        # không lỗi lập trình nào ném thẳng ra khỏi giao thức MCP.
        try:
            return fmt.systems(ctx.registry.list())
        except Exception as e:  # noqa: BLE001
            return f"Error: lỗi nội bộ: {type(e).__name__}: {e}"

    @tool("GetConnectionInfo")
    def get_connection_info() -> str:
        """Kiểm tra kết nối tới mọi hệ: user, release, feature ADT còn thiếu."""
        # Cũng không đi qua call() (không có tham số system) — bọc riêng vì
        # đây là nơi từng để lọt FileNotFoundError từ probe() ra ngoài MCP.
        try:
            return connection_info(ctx)
        except Exception as e:  # noqa: BLE001
            return f"Error: lỗi nội bộ: {type(e).__name__}: {e}"

    @tool("GetSystemInfo")
    def get_system_info(system: str) -> str:
        """Thông tin hệ SAP: SID, release ABAP, kernel, database, host, OS."""
        return system_info(ctx, system)
