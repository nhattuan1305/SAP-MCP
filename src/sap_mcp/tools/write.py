from ..adt import crud, deletion, devtools, edit, source as source_mod, uri
from ..config.safety import check_write
from . import format as fmt
from ._registry import ToolContext, call, require_delete, require_write


def register(mcp, ctx: ToolContext, tool) -> None:
    @tool("WriteSource")
    def write_source(system: str, object_type: str, name: str, source: str,
                     package: str | None = None,
                     transport: str | None = None, activate: bool = True,
                     parent: str | None = None,
                     include: str | None = None,
                     description: str | None = None) -> str:
        """Write source, creating the object if it does not exist, then activate it.

        package is required when the object does not exist yet; description
        is used only then (default "<TYPE> <NAME>"). transport is required
        when the package is not local ($TMP). If there are syntax errors,
        NOTHING is written; a new object that fails to write or activate is
        deleted again.
        """
        return call(ctx, system, lambda s: edit.write_source(
            s, object_type, name, source, package, transport, activate,
            parent, include, description))

    @tool("EditSource")
    def edit_source(system: str, object_type: str, name: str, old: str,
                    new: str, transport: str | None = None,
                    activate: bool = True, parent: str | None = None,
                    include: str | None = None) -> str:
        """Replace the exact text `old` with `new` in the source, then activate.

        `old` must occur exactly ONCE; otherwise add surrounding context.
        If there are syntax errors, NOTHING is written.
        """
        return call(ctx, system, lambda s: edit.edit_source(
            s, object_type, name, old, new, transport, activate, parent,
            include))

    @tool("Activate")
    def activate(system: str, object_type: str, name: str,
                 parent: str | None = None) -> str:
        """Activate an inactive object."""
        def run(session):
            blocked = require_write(session.system)
            if blocked:
                return blocked
            errors = devtools.activate(session, [(object_type, name, parent)])
            code = uri.kind(object_type).code
            if errors:
                lines = "\n".join(f"  - {e['text']}" for e in errors)
                return f"Error: activation of {code} {name.upper()} failed:\n{lines}"
            return f"OK: activated {code} {name.upper()}"

        return call(ctx, system, run)

    @tool("ActivatePackage")
    def activate_package(system: str, package: str,
                         preview: bool = False) -> str:
        """Mass-activate all inactive objects in a package.

        Only picks up inactive objects of the logged-on user. preview=True only
        lists the objects that would be activated, without activating
        anything. For shared packages such as $TMP, preview first to avoid
        activating objects that are still work in progress.
        """
        def run(session):
            if preview:
                pending = devtools.package_pending(session, package)
                if not pending:
                    return "No inactive objects in this package."
                return (f"Would activate {len(pending)} object(s): "
                        f"{', '.join(name for _uri, name in pending)}")
            blocked = require_write(session.system)
            if blocked:
                return blocked
            return fmt.activation_result(
                devtools.activate_package(session, package))

        return call(ctx, system, run)

    @tool("CreatePackage")
    def create_package(system: str, name: str, description: str,
                       parent: str = "$TMP",
                       transport: str | None = None) -> str:
        """Create a new package under `parent`. Local packages start with '$'.

        parent="" creates a root package with no parent package (like
        ZPK_TEST). `name` and `parent` (if given) must be in write_packages;
        otherwise, once created, nothing can be written to that package.
        """
        def run(session):
            gate = check_write(session.system, name, name, transport,
                               enforce_transport=True)
            if not gate and parent.strip():
                gate = check_write(session.system, parent, name, transport,
                                   enforce_transport=True)
            if gate:
                return gate
            crud.create_package(session, name, description, parent, transport)
            where = f"under {parent.upper()}" if parent.strip() else "(root)"
            return f"OK: created package {name.upper()} {where}"

        return call(ctx, system, run)

    @tool("GetInactiveObjects")
    def get_inactive_objects(system: str) -> str:
        """List the current user's inactive objects."""
        return call(ctx, system, lambda s: fmt.objects(
            devtools.inactive_objects(s)))

    @tool("LockObject")
    def lock_object(system: str, object_type: str, name: str,
                    parent: str | None = None) -> str:
        """Acquire a modification lock and return the lock handle.

        Same rules as writing: only customer objects in write_packages.
        The lock only lives in this system's session; remember to call
        UnlockObject when done, otherwise the object stays locked even for
        real users in SE80.
        """
        def run(session):
            package = source_mod.object_package(session, object_type, name,
                                                parent) or ""
            gate = check_write(session.system, package, name,
                               enforce_transport=False)
            if gate:
                return gate
            return (f"OK: lock handle = "
                    f"{crud.lock(session, object_type, name, parent)}")

        return call(ctx, system, run)

    @tool("UnlockObject")
    def unlock_object(system: str, object_type: str, name: str,
                      lock_handle: str, parent: str | None = None) -> str:
        """Release a lock acquired with LockObject.

        SAP does not check lock_handle: it releases this session's lock on the
        object whatever handle is given. The result is verified by trying to
        lock the object from a separate session.
        """
        def run(session):
            label = f"{uri.kind(object_type).code} {name.upper()}"
            if not crud.unlock(session, object_type, name, lock_handle, parent):
                return "Error: SAP did not confirm the lock release"
            if not crud.is_unlocked(session, object_type, name, parent):
                return (f"Error: {label} is still locked (by another session "
                        f"or user). Check SM12")
            return f"OK: {label} is unlocked (verified from a separate session)"

        return call(ctx, system, run)

    @tool("CreateObject", expert=True)
    def create_object(system: str, object_type: str, name: str, package: str,
                      description: str = "", transport: str | None = None,
                      service_definition: str | None = None,
                      parent: str | None = None) -> str:
        """Create a new object shell (no source yet). Use WriteSource to create it with source."""
        def run(session):
            gate = check_write(session.system, package, name, transport,
                               enforce_transport=True)
            if gate:
                return gate
            crud.create(session, object_type, name, package, description,
                        transport, service_definition, parent=parent)
            return (f"OK: created {uri.kind(object_type).code} "
                    f"{name.upper()} in {package.upper()}")

        return call(ctx, system, run)

    @tool("UpdateSource", expert=True)
    def update_source(system: str, object_type: str, name: str, source: str,
                      lock_handle: str, transport: str | None = None,
                      parent: str | None = None,
                      include: str | None = None) -> str:
        """PUT raw source using a self-managed lock handle (from LockObject). Does not activate.

        Use WriteSource for the normal flow; this tool is only for manually
        controlling the lock -> write -> unlock sequence.
        """
        def run(session):
            package = source_mod.object_package(session, object_type, name,
                                                parent) or ""
            gate = check_write(session.system, package, name, transport,
                               enforce_transport=True)
            if gate:
                return gate
            source_mod.put_source(session, object_type, name, source,
                                  lock_handle, transport, parent, include)
            return (f"OK: wrote {uri.kind(object_type).code} "
                    f"{name.upper()} (not activated)")

        return call(ctx, system, run)

    @tool("DeleteObject")
    def delete_object(system: str, object_type: str, name: str,
                      transport: str | None = None,
                      parent: str | None = None) -> str:
        """Delete an object after SAP's own deletion check agrees. This cannot be undone.

        Needs allow_write AND allow_delete on the system. Only customer
        objects (Z*, Y*, own namespace) in write_packages can be deleted;
        transport is required when the package is not local ($TMP). SAP
        refuses objects still used by DDIC objects, packages that are not
        empty and modified standard objects; its reasons are returned and
        nothing is deleted. Supported types: PROG, INCL, CLAS, INTF, FUGR
        (with its modules), FUNC (parent = function group, optional), TABL,
        STRU, DTEL, DOMA, MSAG, DDLS, DDLX, SRVD, DEVC (gated on its own name).
        """
        def run(session):
            code = uri.kind(object_type).code
            package = (name if code == "DEVC" else
                       source_mod.object_package(session, object_type, name,
                                                 parent)) or ""
            if not package:
                try:
                    found = crud.exists(session, object_type, name, parent)
                except ValueError:
                    found = False
                if not found:
                    return (f"Error: {code} {name.upper()} not found. "
                            f"Nothing was deleted")
            gate = (check_write(session.system, package, name, transport,
                                enforce_transport=True)
                    or require_delete(session.system))
            if gate:
                return gate
            return deletion.delete_object(session, object_type, name,
                                          transport, parent)

        return call(ctx, system, run)
