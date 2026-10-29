# src/sap_mcp/tools/read.py
"""Tool đọc source và metadata object."""
from ..adt import devtools, search as search_mod, source as source_mod
from . import format as fmt
from ._registry import ToolContext, call


def register(mcp, ctx: ToolContext, tool) -> None:
    @tool("GetSource")
    def get_source(system: str, object_type: str = "", name: str = "",
                   parent: str | None = None,
                   include: str | None = None,
                   around: str = "", from_line: int = 0, to_line: int = 0,
                   context: int = source_mod.DEFAULT_CONTEXT,
                   uri: str = "") -> str:
        """Đọc source ABAP của bất kỳ object type nào.

        Cách nhanh nhất: SearchObject trả về uri trong [ ], đưa thẳng vào
        uri=... — không cần biết object_type hay function group.

        object_type: PROG/CLAS/INTF/INCL/FUGR/FUNC/DDLS/DDLX/BDEF/SRVD/TABL/VIEW/STRU/ENHO.
        FUNC: parent là tên function group; bỏ trống thì server tự tra TFDIR.
        Không biết loại object thì SearchObject trước.
        ENHO chỉ đọc được enhancement implementation dạng source code (hook),
        không đọc được BAdI implementation.
        include chỉ dùng cho CLAS: definitions|implementations|macros|testclasses.

        Đọc từng phần thay vì cả object (đỡ tốn context, và cho biết số dòng
        để đặt breakpoint):
          around="SELECT"        — cửa sổ ±context dòng quanh lần xuất hiện
                                   đầu tiên NGOÀI chú thích của chuỗi này
          from_line=100, to_line=160  — đúng khoảng dòng đó

        Không truyền gì thì trả về toàn bộ source. CHỈ bản đầy đủ mới được
        đem đi UpdateSource/WriteSource — ghi đè object bằng một cửa sổ sẽ
        xoá mất phần còn lại.
        """
        def run(s):
            if uri:
                text = source_mod.get_by_uri(s, uri)
            elif object_type and name:
                text = source_mod.get_source(s, object_type, name, parent,
                                             include)
            else:
                raise ValueError("cần uri, hoặc cả object_type lẫn name")
            return source_mod.window(text, from_line, to_line, around,
                                     context=context)
        return call(ctx, system, run)

    @tool("GetObjectStructure")
    def get_object_structure(system: str, name: str) -> str:
        """Cây outline của một class: method và attribute theo visibility."""
        return call(ctx, system, lambda s: fmt.members(
            source_mod.object_structure(s, name)))

    @tool("GetClassInfo")
    def get_class_info(system: str, class_name: str) -> str:
        """Metadata một class: superclass, interface, include, thành phần."""
        return call(ctx, system, lambda s: fmt.class_info(
            source_mod.class_info(s, class_name)))

    @tool("GetPackage")
    def get_package(system: str, package: str, recursive: bool = False,
                    max_objects: int = search_mod.DEFAULT_MAX_OBJECTS) -> str:
        """Liệt kê object và subpackage trong một package ABAP.

        recursive=True đi xuống hết cây con — một package lớn ra hàng nghìn
        dòng, nên có trần max_objects và nói rõ khi đã cắt.
        """
        def run(s):
            rows = search_mod.list_package(s, package, recursive, max_objects)
            out = fmt.objects(rows)
            if len(rows) >= max(1, int(max_objects)):
                out += (f"\n(dừng ở {len(rows)} object — có thể còn nữa; "
                        f"tăng max_objects hoặc hỏi từng subpackage)")
            return out
        return call(ctx, system, run)

    @tool("GetFunctionGroup")
    def get_function_group(system: str, name: str) -> str:
        """Liệt kê function module trong một function group."""
        return call(ctx, system, lambda s: fmt.objects(
            search_mod.function_group(s, name)))

    @tool("SyntaxCheck")
    def syntax_check(system: str, object_type: str, name: str,
                     source: str | None = None,
                     parent: str | None = None) -> str:
        """Kiểm tra cú pháp ABAP. source=None thì kiểm tra bản đang có trên hệ."""
        return call(ctx, system, lambda s: fmt.check_messages(
            devtools.syntax_check(s, object_type, name, source, parent)))

    # --- wrapper hẹp, giữ tương thích tên tool của vibing-steampunk ---

    @tool("GetProgram", expert=True)
    def get_program(system: str, name: str) -> str:
        """Đọc source một chương trình ABAP (wrapper của GetSource)."""
        return call(ctx, system,
                    lambda s: source_mod.get_source(s, "PROG", name))

    @tool("GetClass", expert=True)
    def get_class(system: str, name: str) -> str:
        """Đọc source một class ABAP (wrapper của GetSource)."""
        return call(ctx, system,
                    lambda s: source_mod.get_source(s, "CLAS", name))

    @tool("GetInterface", expert=True)
    def get_interface(system: str, name: str) -> str:
        """Đọc source một interface ABAP (wrapper của GetSource)."""
        return call(ctx, system,
                    lambda s: source_mod.get_source(s, "INTF", name))

    @tool("GetInclude", expert=True)
    def get_include(system: str, name: str) -> str:
        """Đọc source một include ABAP (wrapper của GetSource)."""
        return call(ctx, system,
                    lambda s: source_mod.get_source(s, "INCL", name))

    @tool("GetFunction", expert=True)
    def get_function(system: str, name: str, function_group: str = "") -> str:
        """Đọc source một function module (bỏ trống group thì tự tra)."""
        return call(ctx, system, lambda s: source_mod.get_source(
            s, "FUNC", name, function_group))

    @tool("GetClassInclude", expert=True)
    def get_class_include(system: str, class_name: str, include: str) -> str:
        """Đọc một include của class: definitions|implementations|macros|testclasses."""
        return call(ctx, system, lambda s: source_mod.get_class_include(
            s, class_name, include))
