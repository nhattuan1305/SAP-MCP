from ..adt import (crud, deletion, devtools, edit, enhancements, quickfix,
                   servicebinding, source as source_mod, uri)
from ..config.safety import check_write, gate_name
from ..transport.errors import AdtError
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
        """Create an object or replace its ENTIRE source, then activate it.

        Use to create a program, class, interface, include, function module,
        CDS view, ... with its code, or to rewrite a whole object. Prefer
        EditSource to change a few lines of an existing object, CloneObject to
        copy one, ImportFromFile to upload from disk.

        source must be the complete source. package is required for a new
        object; description is used only then (default "<TYPE> <NAME>").
        transport is required when the package is not local ($...).
        include (CLAS only) writes one class include. On syntax errors
        NOTHING is written; a new object that fails to write or activate is
        deleted again.
        """
        return call(ctx, system, lambda s: edit.write_source(
            s, object_type, name, source, package, transport, activate,
            parent, include, description))

    @tool("WriteBadiImplementation")
    def write_badi_implementation(system: str, enhancement: str, badi: str,
                                  implementation: str = "", class_name: str = "",
                                  package: str | None = None,
                                  transport: str | None = None,
                                  description: str = "", active: bool = True,
                                  filters: dict | None = None) -> str:
        """Create or update one implementation of a new-style BAdI (enhancement framework, SE19): the enhancement implementation (ENHO), the BAdI implementation inside it and, if missing, the implementing class with empty methods of the BAdI interface; then activate.

        Use when the user wants to implement a BAdI, change which class
        implements it, set its filter values, or switch an implementation
        active/inactive. Read the BAdI first with GetBadi (interface, filters,
        existing implementations). Then fill the class methods with
        EditSource/WriteSource. Classic BAdIs (SE18/SE19 classic) are not
        supported.
        enhancement: ENHO name (created in package if missing).
        implementation: BAdI implementation name (default = enhancement).
        class_name: implementing class (default ZCL_<implementation>, created
        if missing). filters: {"FILTER_NAME": "value"} for BAdIs with filters.
        active=False saves the implementation without letting it run."""
        return call(ctx, system, lambda s: enhancements.write_implementation(
            s, enhancement, badi, implementation, class_name, package,
            transport, description, active, filters))

    @tool("EditSource")
    def edit_source(system: str, object_type: str, name: str, old: str,
                    new: str, transport: str | None = None,
                    activate: bool = True, parent: str | None = None,
                    include: str | None = None) -> str:
        """Replace one exact text snippet in an existing object's source, then activate it.

        Use to fix, add or remove a few lines without resending the whole
        source. `old` must occur exactly ONCE (add surrounding lines to make
        it unique). On syntax errors NOTHING is written. Prefer WriteSource to
        create an object or rewrite most of it.
        """
        return call(ctx, system, lambda s: edit.edit_source(
            s, object_type, name, old, new, transport, activate, parent,
            include))

    @tool("QuickFix")
    def quick_fix(system: str, object_type: str, name: str, line: int,
                  column: int | None = None, apply: int = 0,
                  source: str | None = None, transport: str | None = None,
                  activate: bool = True, parent: str | None = None,
                  include: str | None = None) -> str:
        """List SAP's quick fixes (Eclipse Ctrl+1) at a line of an object's source, or apply one: SAP computes the edits, they are written to every object they touch and activated.

        Use after a syntax error or warning, e.g. an undeclared variable, a
        method declared but not implemented, a missing RAP handler method:
        SAP's own fix is safer than guessing. apply=0 (default) only lists;
        apply=N runs the N-th listed fix and needs allow_write.
        column: on the faulty word; empty tries every word on the line.
        source: the code to evaluate instead of the saved source, e.g. the
        WriteSource attempt that failed the syntax check; on apply, the
        fixed version of it is written. include (CLAS): e.g. implementations.
        """
        def run(s):
            if apply:
                return quickfix.apply(s, object_type, name, line, apply,
                                      column, parent, include, source,
                                      transport, activate)
            label = f"{uri.kind(object_type).code} {name.upper()}" + (
                f" include {include}" if include else "")
            found = quickfix.proposals(s, object_type, name, line, column,
                                       parent, include, source)[2]
            return fmt.quick_fixes(found, label, line)
        return call(ctx, system, run)

    @tool("Activate")
    def activate(system: str, object_type: str, name: str,
                 parent: str | None = None) -> str:
        """Activate one inactive object; returns OK or the activation errors.

        Use after a write with activate=False, after UpdateSource or
        CreateObject, or for an entry from GetInactiveObjects. WriteSource and
        EditSource already activate. Prefer ActivatePackage for many objects
        in one package."""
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
        """Mass-activate all inactive objects of the logged-on user in one package.

        Use after writing several related objects inactive. preview=True only
        lists what would be activated; preview first in a shared package such
        as $TMP so unrelated work in progress is not activated. Prefer
        Activate for one object, GetInactiveObjects for pending objects across
        all packages.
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
        """Create a new ABAP package (development class) under `parent` (default $TMP), or a root package with parent="".

        Use when the user asks for a new package or sub-package. Names
        starting with '$' are local (no transport). `name` and `parent` must
        match the system's write_packages, otherwise nothing can be written to
        the new package. transport is required for a non-local package.
        Prefer GetPackage to inspect an existing package.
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
        """List all inactive objects of the logged-on user on the system, across packages.

        Use to find what is still waiting for activation after a failed or
        partial write. Activate them with Activate or ActivatePackage."""
        return call(ctx, system, lambda s: fmt.objects(
            devtools.inactive_objects(s)))

    @tool("LockObject")
    def lock_object(system: str, object_type: str, name: str,
                    parent: str | None = None) -> str:
        """Lock an object for editing and return the lock handle (manual flow LockObject -> UpdateSource -> UnlockObject).

        Rarely needed: WriteSource and EditSource lock and unlock by
        themselves. Same rules as writing: customer objects in write_packages
        only. The lock lives in this server's session; always call
        UnlockObject, otherwise SE80 users stay locked out.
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
        """Release a lock taken with LockObject, then verify from a separate session that the object is unlocked.

        Use after UpdateSource, or when a LockObject call was not followed by
        a write. SAP ignores the lock_handle value and releases this session's
        lock on the object. If it is still locked by someone else, the result
        points to SM12.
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
                      parent: str | None = None,
                      binding_version: str = "V2") -> str:
        """Create an empty object shell (no source) in a package.

        Use only when the object must exist before its source is written, or
        the type needs extra creation data (service binding SRVB with
        service_definition and binding_version V2 or V4). Prefer WriteSource,
        which creates the object and writes its source in one call.
        transport is required for a non-local package; parent = function
        group of a FUNC or FUGR/I (function group include; INCL L<group>F01
        is created there automatically)."""
        def run(session):
            gate = check_write(session.system, package, name, transport,
                               enforce_transport=True)
            if gate:
                return gate
            crud.create(session, object_type, name, package, description,
                        transport, service_definition, binding_version,
                        parent=parent)
            return (f"OK: created {uri.kind(object_type).code} "
                    f"{name.upper()} in {package.upper()}")

        return call(ctx, system, run)

    @tool("PublishServiceBinding")
    def publish_service_binding(system: str, name: str,
                                unpublish: bool = False) -> str:
        """Publish (or unpublish) the local OData V2/V4 service endpoint of a service binding and return its service URL.

        Use after creating and activating a RAP service binding, when the user
        asks to publish a service or the Fiori preview says the service is
        not published. The binding and its service definition must be
        active. unpublish=True removes the endpoint again. Needs allow_write
        and the binding's package in write_packages; no transport is
        written."""
        return call(ctx, system, lambda s: servicebinding.publish(
            s, name, unpublish))

    @tool("UpdateSource", expert=True)
    def update_source(system: str, object_type: str, name: str, source: str,
                      lock_handle: str, transport: str | None = None,
                      parent: str | None = None,
                      include: str | None = None) -> str:
        """Write raw source using a lock handle from LockObject; does NOT activate and does not syntax-check.

        Expert flow only: LockObject -> UpdateSource -> UnlockObject ->
        Activate. source must be the complete source. Prefer WriteSource or
        EditSource, which handle locking, syntax check and activation.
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
        """Permanently delete a customer object after SAP's own deletion check agrees, and verify it is gone. Cannot be undone.

        Use only when the user explicitly asks to delete a named object; run
        FindReferences first to see who still uses it. SAP refuses objects
        still used by DDIC objects, non-empty packages and modified standard
        objects; its reasons are returned and nothing is deleted.
        Types: PROG, INCL, CLAS, INTF, FUGR (with its modules), FUNC (parent =
        function group, optional), TABL, STRU, DTEL, DOMA, TTYP, ENQU (EZ*/EY*),
        MSAG, DDLS, DDLX, DCLS, BDEF, SRVD, SRVB (unpublish it first), ENHO
        (source-code enhancement or BAdI implementation), DEVC
        (gated on its own name). Only customer objects (Z*, Y*, own
        namespace) in write_packages; transport is required for a non-local
        package. Needs allow_write AND allow_delete.
        """
        def run(session):
            nonlocal object_type
            code = uri.kind(object_type).code
            if code == "ENHO":
                # SearchObject shows both kinds as ENHO; the source-code
                # collection dumps on a BAdI implementation, so ask the
                # BAdI one first (404 there = source-code enhancement).
                try:
                    if crud.exists(session, "ENHO/XHB", name):
                        object_type = code = "ENHO/XHB"
                except AdtError:
                    pass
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
            gate = (check_write(session.system, package,
                                gate_name(code, name), transport,
                                enforce_transport=True)
                    or require_delete(session.system))
            if gate:
                return gate
            return deletion.delete_object(session, object_type, name,
                                          transport, parent)

        return call(ctx, system, run)
