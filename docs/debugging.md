# Debug và chạy code (nhóm D)

Cách gọi từng tool nằm trong skill của tool đó
(`.claude/skills/sap-mcp-<tool>/SKILL.md`). File này chỉ giữ luồng đầu-cuối và
lý do thiết kế.

Mọi tool nhóm D cần `allow_debug: true`. Tool nào ghi object trợ giúp lên SAP
thì cần thêm `allow_write: true` (xem mục "Object trợ giúp" bên dưới).

## Luồng debug

1. `SetBreakpoint`: đặt breakpoint. Breakpoint đặt trước vẫn giữ. Có bốn kiểu:
   dòng lệnh, loại câu lệnh, exception, message.
2. `DebuggerListen`: trả về ngay, listener chạy nền.
3. `RunClass` / `RunReport` / `RunUnitTests` / `RunHttp`: chạy code. `RunHttp`
   gọi service OData hay ICF, dùng để debug RAP behavior (determination,
   validation, action).
4. Breakpoint nổ thì bước 3 trả về ngay `Đã dừng ở breakpoint …`, chưa có
   dữ liệu. `DebuggerPoll` cho biết trạng thái bất cứ lúc nào.
5. `DebuggerAttach`, rồi `DebuggerGetStack`, `DebuggerGetVariables`,
   `DebuggerSetValue`, `DebuggerSetWatchpoint`, `DebuggerStep`.
6. `DebuggerDetach`: thả debuggee. Code chạy nốt và **kết quả của bước 3 trả
   về ở đây** (hoặc ở `DebuggerPoll` nếu nó chạy lâu).

Không breakpoint nào nổ thì bước 3 trả thẳng kết quả như một tool thường.

Dọn sau khi xong: `DeleteBreakpoint("*")`, `DebuggerStopListener`.

## Vì sao tool chạy code chạy ở nền

Khi code dừng ở breakpoint, SAP giữ luôn request HTTP đang chạy nó. Request chỉ
trả về khi debuggee được thả. Gọi đồng bộ thì chính tool đó treo, agent không
gọi được `DebuggerAttach` để thả nó, tức tự khoá mình. Vì vậy ba tool chạy code
chạy trên session riêng ở luồng nền và trả lời ngay khi listener bắt được
debuggee.

Mỗi hệ dùng ba session HTTP riêng khi debug:

- một cho listener và phiên debug (giữ trạng thái, bị chặn hàng chục giây);
- một để chạy code (có thể bị chặn tới lúc thả debuggee);
- một để đặt và xoá breakpoint.

Dùng chung session thì chúng chặn nhau. Ví dụ chạy code trên session của
listener chỉ chen được vào khe giữa hai vòng chờ, đúng lúc SAP không có
listener nào, nên breakpoint không bao giờ nổ.

## Debug report có selection-screen

External breakpoint **không bắt được phiên dialog**. Bấm F8 trong SE38 thì
debugger không thấy gì. Dùng `RunReport` ở bước 3: nó chạy report trong một
phiên external nên breakpoint nổ được.

## Object trợ giúp trên SAP

ADT REST không có kênh nào để truyền tham số cho một lần chạy, và không có
endpoint cho dynpro, GUI status, Smart Form, application log, job log. Server
tự cài hai object vào `$TMP` để làm cầu nối, người dùng không phải làm gì:

- `ZCL_MCP_RUNNER`: class trung gian, tổng quát, **không bao giờ bị sửa** sau
  khi cài.
- `ZMCP_RUNNER_ARGS`: chương trình chỉ gồm dòng chú thích, bị ghi lại trước
  mỗi lần chạy. Class đọc nó lúc chạy bằng `READ REPORT`.

```abap
*@MCP TOKEN 24b8bff8dfb8477b
*@MCP REPORT ZDEMO_REPORT
*@MCP MAX 100
*@MCP SEL S_BUKRS S I BT
*@MCP LOW 1000
*@MCP HIGH 2000
```

Tool dùng hai object này nên cần cả `allow_write` lẫn `allow_debug`:
`RunReport`, `GetScreen`, `CreateScreen`, `GetGuiStatus`, `CreateGuiStatus`,
`GetSmartForm`, `WriteSmartForm`, `GetAppLog`, `GetJobLog`.

Việc ghi hai object này đi qua cùng cổng kiểm tra như mọi tool ghi. Vì vậy
`$TMP` phải nằm trong `write_packages`. Nếu đặt `write_objects` thì danh sách
đó cũng phải cho phép `ZCL_MCP_RUNNER` và `ZMCP_RUNNER_ARGS`, không thì cả chín
tool trên đều bị chặn.

Điểm an toàn chính: không có gì agent đưa vào trở thành mã ABAP. Giá trị nằm
trên dòng chú thích và tới SAP qua bảng `RSPARAMS`, nên không có cú pháp nào để
phá. Hai giới hạn:

- Ký tự xuống dòng bị cấm, vì nó tạo ra dòng tham số giả.
- Giá trị dài hơn 45 ký tự bị từ chối, vì `RSPARAMS-LOW` là `CHAR45`. SAP sẽ
  cắt cụt mà không báo, tức lọc sai mà không ai biết.

Mỗi lần chạy mang một token. Class trả lại token và server đối chiếu. Nếu ghi
tham số hỏng mà report vẫn chạy bằng tham số cũ, token không khớp và tool báo
lỗi thay vì trả dữ liệu sai.

## Chưa hỗ trợ

- Debug theo user khác (RFC/OData của user kỹ thuật).
- Debug background job.
- Debug AMDP.
