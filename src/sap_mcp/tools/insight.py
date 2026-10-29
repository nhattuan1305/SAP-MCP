# src/sap_mcp/tools/insight.py
"""Tool lõi: đọc dữ liệu bảng, và điều hướng mã nguồn.

Không thuộc nhóm nào nên luôn được bật — chúng chỉ ĐỌC, và là hai việc phải
làm nhiều nhất khi lần theo một vấn đề: "dữ liệu thật đang ra sao" và "chỗ này
định nghĩa ở đâu / còn ai dùng".
"""
from ..adt import navigate, query
from . import format as fmt
from ._registry import ToolContext, call


def register(mcp, ctx: ToolContext, tool) -> None:

    @tool("RunQuery")
    def run_query(system: str, sql: str,
                  max_rows: int = query.DEFAULT_ROWS) -> str:
        """Chạy một câu Open SQL SELECT và trả về bảng kết quả.

        Chỉ SELECT (hoặc WITH). SAP tự từ chối mọi lệnh ghi ở endpoint này,
        nên không có đường nào từ đây sửa được dữ liệu.

        Dùng cú pháp Open SQL của SAP, không phải SQL gốc của CSDL. Ví dụ:
        SELECT bukrs, butxt FROM t001 WHERE land1 = 'DE'
        """
        return call(ctx, system, lambda s: fmt.table_data(
            query.run_query(s, sql, max_rows),
            f", tăng max_rows (trần {query.MAX_ROWS})"))

    @tool("GetTableContents")
    def get_table_contents(system: str, table: str,
                           max_rows: int = query.DEFAULT_ROWS,
                           where: str = "", columns: str = "") -> str:
        """Nội dung một bảng, không phải tự viết SQL.

        where nhận mệnh đề Open SQL không có từ khoá WHERE, ví dụ
        "land1 = 'DE'". columns là danh sách cách nhau dấu phẩy, mặc định là *.
        """
        return call(ctx, system, lambda s: fmt.table_data(
            query.table_contents(s, table, max_rows, where, columns),
            f", tăng max_rows (trần {query.MAX_ROWS})"))

    @tool("FindDefinition")
    def find_definition(system: str, object_type: str, name: str,
                        symbol: str = "", line: int = 0, column: int = 0,
                        occurrence: int = 1) -> str:
        """Ký hiệu tại một vị trí trong source là gì, và định nghĩa ở đâu.

        Cách gọn nhất là đưa `symbol`: server tự tìm lần xuất hiện thứ
        `occurrence` của nó trong source (bỏ qua dòng chú thích) rồi giải tại
        đó. Hoặc đưa thẳng line/column nếu đã biết.

        Trả về loại, tên, mô tả ngắn và danh sách thành phần — dùng GetSource
        để đọc tiếp phần thân.
        """
        return call(ctx, system, lambda s: fmt.definition(
            navigate.find_definition(s, object_type, name, symbol, line,
                                     column, occurrence)))

    @tool("FindReferences")
    def find_references(system: str, object_type: str, name: str) -> str:
        """Nơi nào đang dùng object này (where-used).

        SAP trả về cả nút gom nhóm (package, function group) để dựng cây; chỉ
        những mục có thông tin sử dụng mới được tính là chỗ dùng thật.
        """
        return call(ctx, system, lambda s: fmt.references(
            navigate.find_references(s, object_type, name)))
