from ..adt import atc as atc_mod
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
        """Read the ABAP source of any object type.

        Fastest way: SearchObject returns a uri in [ ]; pass it directly as
        uri=... without needing to know the object_type or function group.

        object_type: PROG/CLAS/INTF/INCL/FUNC/DDLS/DDLX/BDEF/SRVD/TABL/STRU/ENHO.
        FUGR and VIEW have no source: use GetFunctionGroup / GetTableStructure.
        FUNC: parent is the function group name; leave it empty and the server
        looks it up in TFDIR. If you don't know the object type, call
        SearchObject first.
        ENHO only reads source-code (hook) enhancement implementations, not
        BAdI implementations.
        include is for CLAS only: definitions|implementations|macros|testclasses.

        Read a part instead of the whole object (saves context, and gives line
        numbers for setting breakpoints):
          around="SELECT"        - a window of ±context lines around the
                                   first occurrence of this string OUTSIDE comments
          from_line=100, to_line=160  - exactly that line range

        With none of these, the full source is returned. ONLY the full source
        may be passed to UpdateSource/WriteSource; overwriting an object with
        a window deletes the rest of it.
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
        """Outline tree of a class or interface: methods and attributes by visibility."""
        return call(ctx, system, lambda s: fmt.members(_class_or_interface(
            s, name, source_mod.object_structure,
            objectinfo.interface_structure)))

    @tool("GetClassInfo")
    def get_class_info(system: str, class_name: str) -> str:
        """Class or interface metadata: superclass, interfaces, includes, components."""
        return call(ctx, system, lambda s: fmt.class_info(_class_or_interface(
            s, class_name, source_mod.class_info, objectinfo.interface_info)))

    @tool("GetPackage")
    def get_package(system: str, package: str, recursive: bool = False,
                    max_objects: int = search_mod.DEFAULT_MAX_OBJECTS) -> str:
        """List the objects and subpackages in an ABAP package.

        recursive=True walks the whole subtree. A large package yields
        thousands of lines, so output is capped at max_objects and says so
        clearly when truncated.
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
        """List the function modules in a function group."""
        return call(ctx, system, lambda s: fmt.objects(
            search_mod.function_group(s, name)))

    @tool("SyntaxCheck")
    def syntax_check(system: str, object_type: str, name: str,
                     source: str | None = None,
                     parent: str | None = None) -> str:
        """ABAP syntax check. With source=None, checks the version currently on the system."""
        return call(ctx, system, lambda s: fmt.check_messages(
            devtools.syntax_check(s, object_type, name, source, parent)))

    @tool("GetObjectInfo")
    def get_object_info(system: str, object_type: str, name: str,
                        parent: str | None = None,
                        include: str | None = None) -> str:
        """Which transports the object is in (open/released, who owns them),
        its package, and its version history (who saved it, when). Read an old
        version with GetSource(uri=<uri in [ ]>) and compare it with the
        current one by eye or with CompareSource.
        FUNC: parent is the function group (leave empty to look it up).
        include is for CLAS only (versions of testclasses, ...)."""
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

    @tool("GetTypeHierarchy")
    def get_type_hierarchy(system: str, name: str, object_type: str = "CLAS",
                           direction: str = "sub", max_results: int = 50) -> str:
        """Inheritance tree of a class/interface.
        direction='sub': subclasses, or every class implementing the interface
        (use it to find implementations of a BAdI/interface); 'super':
        superclasses + interfaces. Shows up to max_results entries plus the total."""
        return call(ctx, system, lambda s: fmt.type_hierarchy(
            objectinfo.type_hierarchy(s, name, object_type, direction),
            max_results))

    @tool("RunATC")
    def run_atc(system: str, object_type: str = "", name: str = "",
                package: str = "", variant: str = "",
                max_findings: int = 100) -> str:
        """Quality check with the ABAP Test Cockpit (like Eclipse Run As > ATC).

        One object (object_type + name) or a whole package. Empty variant =
        the system's check variant. Also runs any ABAP Unit tests in the
        object. Takes about 20-40 seconds per object; a large package can take
        several minutes.
        Results: P1 = error, must fix; P2 = should fix; P3 = information.
        ABAP Cloud variants (e.g. ZABAP_CLOUD_DEVELOPMENT) report P1/P2 for
        every dynpro, FORM, sy-...: for classic programs rerun with
        variant='DEFAULT'."""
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
        """Read the source of an ABAP program (wrapper around GetSource)."""
        return call(ctx, system,
                    lambda s: source_mod.get_source(s, "PROG", name))

    @tool("GetClass", expert=True)
    def get_class(system: str, name: str) -> str:
        """Read the source of an ABAP class (wrapper around GetSource)."""
        return call(ctx, system,
                    lambda s: source_mod.get_source(s, "CLAS", name))

    @tool("GetInterface", expert=True)
    def get_interface(system: str, name: str) -> str:
        """Read the source of an ABAP interface (wrapper around GetSource)."""
        return call(ctx, system,
                    lambda s: source_mod.get_source(s, "INTF", name))

    @tool("GetInclude", expert=True)
    def get_include(system: str, name: str) -> str:
        """Read the source of an ABAP include (wrapper around GetSource)."""
        return call(ctx, system,
                    lambda s: source_mod.get_source(s, "INCL", name))

    @tool("GetFunction", expert=True)
    def get_function(system: str, name: str, function_group: str = "") -> str:
        """Read the source of a function module (leave the group empty to look it up)."""
        return call(ctx, system, lambda s: source_mod.get_source(
            s, "FUNC", name, function_group))

    @tool("GetClassInclude", expert=True)
    def get_class_include(system: str, class_name: str, include: str) -> str:
        """Read one include of a class: definitions|implementations|macros|testclasses."""
        return call(ctx, system, lambda s: source_mod.get_class_include(
            s, class_name, include))
