from ..adt import apirelease, atc as atc_mod, enhancements
from ..adt import devtools, objectinfo, search as search_mod, source as source_mod
from ..adt import uri as uri_mod
from ..transport.errors import AdtError
from . import format as fmt
from ._registry import ToolContext, call


def _class_or_interface(s, name, as_class, as_interface):
    try:
        return as_class(s, name)
    except AdtError as e:
        if e.status not in (400, 404):
            raise
        missing = e
    try:
        return as_interface(s, name)
    except AdtError:
        raise missing from None


def register(mcp, ctx: ToolContext, tool) -> None:
    @tool("GetSource")
    def get_source(system: str, object_type: str = "", name: str = "",
                   parent: str | None = None,
                   include: str | None = None,
                   around: str = "", from_line: int = 0, to_line: int = 0,
                   context: int = source_mod.DEFAULT_CONTEXT,
                   uri: str = "") -> str:
        """Read the ABAP or CDS source code of one object (program, class, interface, include, function module, CDS view, behavior definition, ...), whole or a line window.

        Use to read or review code. Fastest: pass the uri shown in [ ] by
        SearchObject/GetPackage as uri=..., no object_type needed.
        Prefer GetObjectStructure for a class's method list, FindDefinition
        for one symbol, GrepObjects to find text across objects,
        GetTableStructure for the columns of a table or view.

        object_type: PROG/CLAS/INTF/INCL/FUNC/FUGR/DDLS/DDLX/BDEF/SRVD/DCLS/TABL/STRU/ENHO
        (ENHO = source-code enhancements only, not BAdI implementations;
        FUGR = the group's main program SAPL<group>). Function group includes
        (L<group>TOP, L<group>F01) are read as INCL. VIEW has no source:
        use GetTableStructure.
        Unknown type: call SearchObject first.
        parent: function group of a FUNC (empty = looked up automatically).
        include (CLAS only): definitions|implementations|macros|testclasses.
        Partial read (saves context, gives line numbers for breakpoints):
          around="SELECT"            ±context lines around the first match outside comments
          from_line=100, to_line=160 exactly that range
        Only the FULL source may be passed to WriteSource/UpdateSource;
        writing back a window deletes the rest of the object.
        """
        def run(s):
            if uri:
                text = source_mod.get_by_uri(s, uri)
            elif object_type and name:
                text = source_mod.get_source(s, object_type, name, parent,
                                             include)
            else:
                raise ValueError("either uri, or both object_type and name, are required")
            return source_mod.window(text, from_line, to_line, around,
                                     context=context)
        return call(ctx, system, run)

    @tool("GetObjectStructure")
    def get_object_structure(system: str, name: str) -> str:
        """Member outline of a class or interface: methods, attributes, types, events grouped by visibility (public/protected/private).

        Use to see what a class offers or to find a method before reading
        code. Prefer GetClassInfo when you also need superclass, interfaces
        and includes; GetTypeHierarchy for subclasses; GetSource for code."""
        return call(ctx, system, lambda s: fmt.members(_class_or_interface(
            s, name, source_mod.object_structure,
            objectinfo.interface_structure)))

    @tool("GetClassInfo")
    def get_class_info(system: str, class_name: str) -> str:
        """Header data of a class or interface: description, package, visibility, final/abstract, superclass, implemented interfaces, includes, plus its member list.

        Use when the user asks what a class inherits from or implements.
        Prefer GetObjectStructure for the member list only, GetTypeHierarchy
        for the full inheritance tree or all implementing classes."""
        return call(ctx, system, lambda s: fmt.class_info(_class_or_interface(
            s, class_name, source_mod.class_info, objectinfo.interface_info)))

    @tool("GetPackage")
    def get_package(system: str, package: str, recursive: bool = False,
                    max_objects: int = search_mod.DEFAULT_MAX_OBJECTS) -> str:
        """List the objects (type, name, description, uri) and subpackages of an ABAP package (development class).

        Use to see what a package contains or to collect uris for GetSource /
        GrepObjects. Prefer SearchObject to find objects by name across
        packages, GrepPackages to search text in a package's source.

        recursive=True includes the whole subpackage tree. Output stops at
        max_objects and says so when truncated.
        """
        def run(s):
            rows = search_mod.list_package(s, package, recursive, max_objects)
            out = fmt.objects(rows)
            if len(rows) >= max(1, int(max_objects)):
                out += (f"\n(stopped at {len(rows)} objects; there may be more. "
                        f"Increase max_objects or query each subpackage)")
            return out
        return call(ctx, system, run)

    @tool("GetFunctionGroup")
    def get_function_group(system: str, name: str) -> str:
        """List the function modules of a function group (FUGR), with their uris.

        Use when the user names a function group, since a FUGR has no source
        of its own. Read one module with GetSource(object_type="FUNC")."""
        return call(ctx, system, lambda s: fmt.objects(
            search_mod.function_group(s, name)))

    @tool("SyntaxCheck")
    def syntax_check(system: str, object_type: str, name: str,
                     source: str | None = None,
                     parent: str | None = None) -> str:
        """Run the ABAP syntax check on one object; returns errors and warnings with line numbers.

        Use to check code before or after writing it. source=None checks the
        version saved on the system; with source, checks that text without
        saving it. Prefer RunATC for quality, performance and security
        findings, RunUnitTests to run tests.
        parent: function group of a FUNC."""
        return call(ctx, system, lambda s: fmt.check_messages(
            devtools.syntax_check(s, object_type, name, source, parent)))

    @tool("GetObjectInfo")
    def get_object_info(system: str, object_type: str, name: str,
                        parent: str | None = None,
                        include: str | None = None) -> str:
        """Change history of one object: its package, the transport requests it is in (open/released, owner) and its version history (author, date, version uri).

        Use when the user asks who changed an object, when, in which
        transport, or wants an older version. Read an old version with
        GetSource(uri=<version uri>) and compare it with the current source.
        Prefer GetTransport for the contents of one transport request.
        parent: function group of a FUNC (empty = looked up).
        include (CLAS only): versions of one include, e.g. testclasses."""
        def run(s):
            group = parent
            if uri_mod.kind(object_type).code == "FUNC" and not group:
                group = source_mod.function_group_of(s, name)
            package = source_mod.object_package(s, object_type, name, group)
            if not package and group:
                package = source_mod.object_package(s, "FUGR", group)
            return fmt.object_info(
                name, package,
                objectinfo.transports(s, object_type, name, group),
                objectinfo.versions(s, object_type, name, group, include))
        return call(ctx, system, run)

    @tool("GetApiReleaseState")
    def get_api_release_state(system: str, object_type: str = "", name: str = "",
                              parent: str | None = None, uri: str = "") -> str:
        """Release contracts of one object (C0 extend, C1 use in ABAP Cloud / key user apps, C2 remote API, C3, C4): state (RELEASED, DEPRECATED, NOT_RELEASED...), successor, ABAP language version, and a plain clean-core verdict.

        Use before writing ABAP Cloud / clean-core code (S/4HANA Private Cloud,
        tier 1) to check that a table, CDS view, class, interface or function
        module may be used, or to find the released successor of a deprecated
        or unreleased object. Prefer RunATC with an ABAP Cloud variant to check
        a whole object's usages at once.
        Pass object_type + name (TABL/DDLS/CLAS/INTF/FUNC/DTEL/...) or the uri
        from SearchObject. parent: function group of a FUNC (empty = looked up)."""
        def run(s):
            group = parent
            if (not uri and object_type
                    and uri_mod.kind(object_type).code == "FUNC" and not group):
                group = source_mod.function_group_of(s, name)
            return fmt.api_release(apirelease.release_state(
                s, object_type, name, group, uri))
        return call(ctx, system, run)

    @tool("GetBadi")
    def get_badi(system: str, name: str) -> str:
        """New-style BAdI (enhancement framework): reads a BAdI implementation (ENHO: BAdI definition, implementing class, active flag, filter values), a BAdI enhancement spot (ENHS: BAdI definitions with interface, single/multiple use, filters) or a BAdI definition by name, and lists the implementations of the spot or BAdI with their active state.

        Use when the user asks which BAdI implementations exist or are active,
        which class implements a BAdI, what a BAdI's interface is, or before
        creating an implementation. Prefer FindExitRegistrations for classic
        BAdIs (SE18/SE19), BTEs and customer exits, GetSource with
        object_type="ENHO" for source-code enhancements, and GetTypeHierarchy
        on the BAdI interface for every implementing class."""
        return call(ctx, system, lambda s: fmt.badi(enhancements.read(s, name)))

    @tool("GetTypeHierarchy")
    def get_type_hierarchy(system: str, name: str, object_type: str = "CLAS",
                           direction: str = "sub", max_results: int = 50) -> str:
        """Inheritance tree of a class or interface, with abstract/final flags.

        Use to find subclasses, or every class implementing an interface
        (e.g. implementations of a kernel BAdI interface). Prefer GetClassInfo
        for the direct superclass and interfaces of one class, FindReferences
        for all usages.
        object_type: CLAS or INTF. direction="sub" (default): subclasses /
        implementing classes; "super": superclasses and interfaces.
        Shows max_results entries plus the total."""
        return call(ctx, system, lambda s: fmt.type_hierarchy(
            objectinfo.type_hierarchy(s, name, object_type, direction),
            max_results))

    @tool("RunATC")
    def run_atc(system: str, object_type: str = "", name: str = "",
                package: str = "", variant: str = "",
                max_findings: int = 100) -> str:
        """Run ABAP Test Cockpit (ATC) checks on one object or a whole package; returns findings by priority (P1 error, must fix; P2 should fix; P3 info).

        Use for code quality, performance, security or ABAP Cloud readiness
        reviews (like Eclipse Run As > ATC). Also runs the object's ABAP Unit
        tests. Prefer SyntaxCheck for syntax errors only (much faster),
        RunUnitTests for test results only.

        Pass object_type + name, or package. Empty variant = the system's
        default check variant. ABAP Cloud variants flag every dynpro, FORM
        and sy- field: for classic code rerun with variant="DEFAULT".
        Takes 20-40 s per object, several minutes for a large package."""
        def run(s):
            if package.strip():
                uris = [uri_mod.root_path("DEVC", package)]
            elif object_type.strip() and name.strip():
                uris = [uri_mod.root_path(object_type, name)]
            else:
                raise ValueError("object_type + name, or package, is required")
            return fmt.atc(atc_mod.run(s, uris, variant, max_findings),
                           max_findings)
        return call(ctx, system, run)

    @tool("GetProgram", expert=True)
    def get_program(system: str, name: str) -> str:
        """Read the full source of an ABAP program (PROG) by name.

        Expert-mode shortcut for GetSource(object_type="PROG"). Prefer
        GetSource, which also reads line windows and any object type."""
        return call(ctx, system,
                    lambda s: source_mod.get_source(s, "PROG", name))

    @tool("GetClass", expert=True)
    def get_class(system: str, name: str) -> str:
        """Read the main source of a global ABAP class (CLAS) by name.

        Expert-mode shortcut for GetSource(object_type="CLAS"). Prefer
        GetSource, which also reads class includes and line windows."""
        return call(ctx, system,
                    lambda s: source_mod.get_source(s, "CLAS", name))

    @tool("GetInterface", expert=True)
    def get_interface(system: str, name: str) -> str:
        """Read the full source of a global ABAP interface (INTF) by name.

        Expert-mode shortcut for GetSource(object_type="INTF"). Prefer
        GetSource, which also reads line windows and any object type."""
        return call(ctx, system,
                    lambda s: source_mod.get_source(s, "INTF", name))

    @tool("GetInclude", expert=True)
    def get_include(system: str, name: str) -> str:
        """Read the full source of an ABAP include program (INCL) by name.

        Expert-mode shortcut for GetSource(object_type="INCL"). Prefer
        GetSource, which also reads line windows and any object type."""
        return call(ctx, system,
                    lambda s: source_mod.get_source(s, "INCL", name))

    @tool("GetFunction", expert=True)
    def get_function(system: str, name: str, function_group: str = "") -> str:
        """Read the full source of a function module (FUNC) by name.

        Expert-mode shortcut for GetSource(object_type="FUNC"); empty
        function_group = looked up automatically. Prefer GetSource, which also
        reads line windows. GetFunctionGroup lists the modules of a group."""
        return call(ctx, system, lambda s: source_mod.get_source(
            s, "FUNC", name, function_group))

    @tool("GetClassInclude", expert=True)
    def get_class_include(system: str, class_name: str, include: str) -> str:
        """Read one include of a global class: definitions (local types), implementations (local classes, RAP handlers), macros, or testclasses (ABAP Unit).

        Expert-mode shortcut for GetSource(object_type="CLAS", include=...).
        Prefer GetSource, which also reads line windows."""
        return call(ctx, system, lambda s: source_mod.get_class_include(
            s, class_name, include))
