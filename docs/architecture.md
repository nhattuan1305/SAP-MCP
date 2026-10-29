# Kiến trúc

## Các lớp

```
transport/   HTTP, auth, CSRF, pool session theo hệ
   ↓
adt/         gọi ADT theo loại object, trả dữ liệu Python
   ↓
tools/       format kết quả + đăng ký MCP tool
   ↓
server.py    lắp FastMCP, hướng dẫn cho agent, REST cho web admin
```

- `adt/uri.py` là nơi duy nhất dựng URI ADT.
- `config/registry.py` đọc `systems.json`. `config/safety.py` là cổng kiểm tra
  mọi thao tác ghi.
- `tools/_registry.py` quyết định tool nào được bật theo mode (`focused` /
  `expert`) và nhóm (`C`, `D`, `P`), đồng thời xử lý hậu tố `HỆ:CLIENT:LANG`.

## Tool chạy ở worker thread

FastMCP gọi thẳng hàm đồng bộ trên event loop. Để nguyên thì một lời gọi SAP
chặn cả server: agent không gọi được `DebuggerPoll` lúc `RunReport` đang chờ,
hai hệ khác nhau chặn lẫn nhau, web admin đứng hình. `tools/_registry.py` bọc
mọi tool bằng `anyio.to_thread.run_sync` trước khi đăng ký.

Mỗi hệ vẫn chạy tuần tự, và đó là chủ ý. Việc này nằm ở `SessionPool`, vì lock
handle của SAP chỉ hợp lệ trên một connection.

## Session cho debug

Nhóm D dùng thêm ba `AdtSession` cho mỗi hệ (`transport/debug_pool.py`): một
cho listener, một để chạy code, một cho breakpoint. Không session nào mượn
được từ `SessionPool` chung. Lý do ở [debugging.md](debugging.md).

## Hướng dẫn gửi cho agent

`INSTRUCTIONS` trong `server.py` được gửi cho client lúc kết nối: gọi tool nào
trước, gặp lỗi nào thì chuyển sang tool nào. Một unit test chặn trường hợp
hướng dẫn nhắc tới tool không còn tồn tại.

Skill trong `.claude/skills/` bổ sung cho phần này: mỗi tool một skill, nói khi
nào dùng, gọi thế nào và bẫy hay gặp.

## Hành vi SAP đã đo, khác với giả định thường gặp

Đo trên NetWeaver 7.58. Mỗi điểm đều làm tool hỏng im lặng nếu làm theo giả
định:

| Giả định | Thực tế |
|---|---|
| Feed dump nhận `Accept: application/atom+xml` | Trả **406**, phải là `…;type=feed` |
| Feed dump lọc theo `$filter` | SAP **bỏ qua** bộ lọc, nên `ListDumps` lọc phía server |
| ST05 `trace/directory` trả danh sách trace | Trả **một URL Fiori**, nên SQL lấy từ ABAP trace |
| `navigation/target` giải được ký hiệu | Trả lại chính uri đầu vào khi không giải được, nên `FindDefinition` dùng `codecompletion/elementinfo` |
| Trace không giới hạn đo được lần chạy sau | Nó đo chính lời gọi ADT vừa tạo ra nó, nên `StartTrace` bắt buộc có tên object |

## Trạng thái

Đã xong: P1, nhóm D (gồm `RunReport`, screen, GUI status, Smart Form, log) và
nhóm P (dump, trace). Chưa làm: phần còn lại của P2–P5 (i18n, abapGit, ABAP
helper).
