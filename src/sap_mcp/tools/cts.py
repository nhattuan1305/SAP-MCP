from ..adt import cts as cts_mod
from ..config.safety import DEFAULT_WRITE_PACKAGES, is_local_package
from . import format as fmt
from ._registry import ToolContext, call, require_delete, require_write

GROUP = "C"


def register(mcp, ctx: ToolContext, tool) -> None:
    @tool("ListTransports", group=GROUP)
    def list_transports(system: str) -> str:
        """List the user's open transport requests. Use it to get a TR number for write tools."""
        return call(ctx, system,
                    lambda s: fmt.transports(cts_mod.list_transports(s)),
                    feature="cts")

    @tool("GetTransport", group=GROUP, expert=True)
    def get_transport(system: str, number: str) -> str:
        """Details of one transport request, including the objects it contains."""
        return call(ctx, system,
                    lambda s: fmt.transport_detail(
                        cts_mod.get_transport(s, number)),
                    feature="cts")

    @tool("CreateTransport", group=GROUP)
    def create_transport(system: str, description: str) -> str:
        """Create a new workbench transport request owned by the logged-on user and return its TR number.

        Call ListTransports first and reuse an open request when one fits.
        Refused on systems whose write_packages only allow local ($...) packages.
        """
        def run(session):
            blocked = require_write(session.system)
            if blocked:
                return blocked
            if not description.strip():
                return ("Error: description is required (it becomes the "
                        "transport's short text)")
            patterns =session.system.write_packages or DEFAULT_WRITE_PACKAGES
            if all(is_local_package(p) for p in patterns):
                return (f"Error: system {session.system.name!r} only allows "
                        f"local packages {patterns}; transport requests are not "
                        f"used there")
            number = cts_mod.create_transport(session, description)
            return f"OK: created transport {number}"

        return call(ctx, system, run, feature="cts")

    @tool("ReleaseTransport", group=GROUP, expert=True)
    def release_transport(system: str, number: str) -> str:
        """Release a transport request. This cannot be undone."""
        def run(session):
            blocked = require_write(session.system)
            if blocked:
                return blocked
            cts_mod.release_transport(session, number)
            return f"OK: released transport {number.upper()}"

        return call(ctx, system, run, feature="cts")

    @tool("DeleteTransport", group=GROUP, expert=True)
    def delete_transport(system: str, number: str) -> str:
        """Delete a transport request that is still modifiable.

        Needs allow_write AND allow_delete on the system."""
        def run(session):
            blocked = require_delete(session.system)
            if blocked:
                return blocked
            cts_mod.delete_transport(session, number)
            return f"OK: deleted transport {number.upper()}"

        return call(ctx, system, run, feature="cts")
