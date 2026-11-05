from concurrent.futures import ThreadPoolExecutor

from ..adt.xmlutil import localname, parse
from ..config.capabilities import parse_discovery
from ..config.registry import System
from ..transport.errors import AdtError
from ..transport.session import DISCOVERY, AdtSession
from . import format as fmt
from ._registry import ToolContext, call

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
                       action="reading system information")
    return parse_public_info(resp.content)


def system_info(ctx: ToolContext, system: str) -> str:
    def run(session: AdtSession) -> str:
        info = read_public_info(session)
        if not info:
            return (f"Error: {PUBLIC_INFO} returned no readable data "
                    f"on system {system!r}")
        order = [("sid", "SID"), ("release", "ABAP release"),
                 ("kernel", "Kernel"), ("database", "Database"),
                 ("db_host", "DB host"), ("host", "Application host"),
                 ("os", "Operating system")]
        lines = [f"System {system}:"]
        lines += [f"  {label}: {info[key]}" for key, label in order
                  if info.get(key)]
        return "\n".join(lines)

    return call(ctx, system, run)


def probe(ctx: ToolContext, system: System) -> dict:
    row = {"name": system.name, "url": system.url, "client": system.client,
           "connected": False, "user": system.username, "release": "",
           "missing": [], "detail": ""}
    try:
        with ctx.pool.use(system) as session:
            ctx.caps.invalidate(system.name)
            resp = session.get(DISCOVERY, accept="application/atomsvc+xml",
                               action="connecting")
            if not parse_discovery(resp.content):
                row["detail"] = "ADT discovery is empty. Is ADT enabled?"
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
        """List the SAP systems configured in this server: name, URL, client, logon language, write on/off.

        Use first to learn the valid values of the `system` parameter of every
        other tool. Makes no network call. Prefer GetConnectionInfo to test
        whether the systems are reachable."""
        try:
            return fmt.systems(ctx.registry.list())
        except Exception as e:  # noqa: BLE001
            return f"Error: internal error: {type(e).__name__}: {e}"

    @tool("GetConnectionInfo")
    def get_connection_info() -> str:
        """Test the connection to every configured SAP system; returns per system: connected or the error, logged-on user, ABAP release, missing ADT features.

        Use when tools fail with connection, logon or certificate errors, or
        the user asks whether SAP is reachable. Prefer ListSystems for the
        configuration only, GetSystemInfo for the details of one system."""
        try:
            return connection_info(ctx)
        except Exception as e:  # noqa: BLE001
            return f"Error: internal error: {type(e).__name__}: {e}"

    @tool("GetSystemInfo")
    def get_system_info(system: str) -> str:
        """Technical details of one SAP system: SID, ABAP release, kernel, database, DB host, application host, OS.

        Use when the user asks which release, version or database a system
        runs. Prefer GetConnectionInfo to check connectivity."""
        return system_info(ctx, system)
