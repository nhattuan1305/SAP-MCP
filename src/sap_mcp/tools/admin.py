from concurrent.futures import ThreadPoolExecutor

from ..adt.xmlutil import localname, parse
from ..config.capabilities import parse_discovery
from ..config.registry import System
from ..transport.errors import AdtError
from ..transport.session import DISCOVERY, AdtSession
from . import format as fmt
from ._registry import ToolContext, call

PUBLIC_INFO = "/sap/public/info"
# ADT's own system feeds. /sap/public/info is an SICF service many systems
# switch off (404 "No application class found"); these two live under
# /sap/bc/adt and answer wherever ADT does (measured on NetWeaver 7.58).
ADT_INFO = "/sap/bc/adt/system/information"
ADT_COMPONENTS = "/sap/bc/adt/system/components"
ATOM_FEED = "application/atom+xml;type=feed"

_FIELDS = {
    "RFCSYSID": "sid", "RFCHOST": "host", "RFCDBSYS": "database",
    "RFCDBHOST": "db_host", "RFCSAPRL": "release", "RFCKERNRL": "kernel",
    "RFCOPSYS": "os",
}
# Software components worth showing, in this order; the rest are add-ons.
KEY_COMPONENTS = ("SAP_BASIS", "SAP_ABA", "S4CORE", "S4FND", "SAP_GWFND",
                  "SAP_UI")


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


def parse_atom_entries(data: bytes) -> dict[str, str]:
    """Atom feed of SAP name/value pairs: entry id -> entry title."""
    root = parse(data)
    if root is None:
        return {}
    out = {}
    for entry in root.iter():
        if localname(entry.tag) != "entry":
            continue
        values = {localname(c.tag): (c.text or "").strip() for c in entry}
        if values.get("id"):
            out[values["id"]] = values.get("title", "")
    return out


def parse_components(data: bytes) -> dict[str, dict]:
    """'758;SAPK-75801INSAPBASIS;0001;SAP Basis Component' per component."""
    out = {}
    for name, title in parse_atom_entries(data).items():
        parts = title.split(";")
        if len(parts) < 4:
            continue
        sp = parts[2].lstrip("0") or "0"
        out[name] = {"release": parts[0], "sp": sp,
                     "description": ";".join(parts[3:])}
    return out


def parse_adt_info(data: bytes) -> dict:
    info = parse_atom_entries(data)
    out = {}
    # ApplicationServerName is <host>_<SID>_<instance number>.
    server = info.get("ApplicationServerName", "").split("_")
    if len(server) >= 3 and len(server[-2]) == 3:
        out["sid"] = server[-2]
    out["host"] = info.get("NodeName", "")
    kernel = info.get("KernelRelease", "")
    if kernel and info.get("KernelPatchLevel"):
        kernel += f" patch {info['KernelPatchLevel']}"
    out["kernel"] = kernel
    out["database"] = " ".join(x for x in (info.get("DBSystem", ""),
                                           info.get("DBRelease", "")) if x)
    out["db_host"] = info.get("DBServer", "")
    out["os"] = " ".join(x for x in (info.get("OSName", ""),
                                     info.get("OSVersion", "")) if x)
    return {k: v for k, v in out.items() if v}


def read_components(session: AdtSession) -> dict[str, dict]:
    resp = session.get(ADT_COMPONENTS, accept=ATOM_FEED,
                       action="reading installed software components")
    return parse_components(resp.content)


def read_release(session: AdtSession) -> str:
    """SAP_BASIS release, e.g. '758'. Empty when no source answers."""
    try:
        basis = read_components(session).get("SAP_BASIS")
        if basis:
            return basis["release"]
    except AdtError as e:
        if e.status == 401:
            raise
    return read_public_info(session).get("release", "")


def read_system_info(session: AdtSession) -> dict:
    """Merged view: ADT feeds first, /sap/public/info only as a fallback."""
    info, components, errors = {}, {}, []
    try:
        info = parse_adt_info(session.get(
            ADT_INFO, accept=ATOM_FEED,
            action="reading system information").content)
    except AdtError as e:
        if e.status == 401:
            raise
        errors.append(e)
    try:
        components = read_components(session)
    except AdtError as e:
        if e.status == 401:
            raise
        errors.append(e)
    if components.get("SAP_BASIS"):
        info["release"] = components["SAP_BASIS"]["release"]
    if not info.get("sid") or not info.get("release"):
        try:
            public = read_public_info(session)
            info = {**public, **info}
        except AdtError as e:
            errors.append(e)
    if not info and errors:
        raise errors[0]
    info["components"] = components
    return info


def system_info(ctx: ToolContext, system: str) -> str:
    def run(session: AdtSession) -> str:
        info = read_system_info(session)
        components = info.pop("components", {})
        if not info and not components:
            return f"Error: no system information readable on system {system!r}"
        order = [("sid", "SID"), ("release", "ABAP release"),
                 ("kernel", "Kernel"), ("database", "Database"),
                 ("db_host", "DB host"), ("host", "Application host"),
                 ("os", "Operating system")]
        lines = [f"System {system}:"]
        lines += [f"  {label}: {info[key]}" for key, label in order
                  if info.get(key)]
        shown = [c for c in KEY_COMPONENTS if c in components]
        if shown:
            lines.append("  Software components:")
            for name in shown:
                c = components[name]
                lines.append(f"    {name:<10} {c['release']} SP{c['sp']:>2}  "
                             f"{c['description']}")
            others = len(components) - len(shown)
            if others:
                lines.append(f"    (+{others} more components)")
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
                row["release"] = read_release(session)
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
        """Technical details of one SAP system: SID, ABAP release, kernel, database, DB host, application host, OS, and the release/SP of the main software components (SAP_BASIS, S4CORE, ...).

        Use when the user asks which release, version, support package or
        database a system runs, or whether it is S/4HANA (S4CORE present).
        Prefer GetConnectionInfo to check connectivity."""
        return system_info(ctx, system)
