# Tool

Server có **98 tool**: 85 tool ở mode `focused` (mặc định), thêm 13 tool ở
mode `expert`. Cách dùng từng tool (khi nào dùng, tham số, bẫy) nằm trong skill
của nó: `.claude/skills/sap-mcp-<tool>/SKILL.md`, tên tool đổi sang
kebab-case (`GetSource` →
[sap-mcp-get-source](../.claude/skills/sap-mcp-get-source/SKILL.md)). Trang
này chỉ là mục lục và quy ước chung.

## Quy ước chung

- Tham số `system` là tên hệ trong `systems.json`, nhận thêm hậu tố client và
  ngôn ngữ: `DEV:200`, `DEV:EN`, `DEV:200:EN`
  (xem [configuration.md](configuration.md#đổi-client-hoặc-ngôn-ngữ-cho-một-lời-gọi)).
- Tool trả text. Lỗi bắt đầu bằng `Error:`.
- Server gửi kèm hướng dẫn quy trình cho agent lúc kết nối (`INSTRUCTIONS`
  trong `server.py`): gọi tool nào trước, gặp lỗi nào thì chuyển tool nào.

Cột **Mode**: `expert` = chỉ có khi `SAP_MCP_MODE=expert`. Cột **Nhóm**: mã
dùng cho `SAP_MCP_DISABLED_GROUPS`. Cột **Quyền**: công tắc trong
`systems.json` mà tool cần:

- `write`: cần `allow_write: true`, package nằm trong `write_packages`.
- `delete`: cần thêm `allow_delete: true`.
- `debug`: cần `allow_debug: true`.
- Để trống: chỉ đọc, không cần công tắc nào.

## Mục lục

| Vùng | Tool | Mode | Nhóm | Quyền |
|---|---|---|---|---|
| Hệ thống | `ListSystems` | | | |
| | `GetConnectionInfo` | | | |
| | `GetSystemInfo` | | | |
| | `FindUser` | | | |
| Đọc source | `GetSource` | | | |
| | `GetObjectStructure` | | | |
| | `GetClassInfo` | | | |
| | `GetPackage` | | | |
| | `GetFunctionGroup` | | | |
| | `GetObjectInfo` | | | |
| | `GetTypeHierarchy` | | | |
| | `GetApiReleaseState` | | | |
| | `GetCdsDependencies` | | | |
| | `GetAnnotationChain` | | | |
| | `GetProgram` | expert | | |
| | `GetClass` | expert | | |
| | `GetInterface` | expert | | |
| | `GetInclude` | expert | | |
| | `GetFunction` | expert | | |
| | `GetClassInclude` | expert | | |
| Kiểm tra | `SyntaxCheck` | | | |
| | `RunATC` | | | |
| | `PrettyPrint` | | | |
| | `CompareSource` | | | |
| | `QuickFix` | | | write (khi apply) |
| Tìm và điều hướng | `SearchObject` | | | |
| | `GrepObjects` | | | |
| | `GrepPackages` | | | |
| | `GrepObject` | expert | | |
| | `GrepPackage` | expert | | |
| | `FindDefinition` | | | |
| | `FindReferences` | | | |
| | `FindExitRegistrations` | | | |
| | `GetBadi` | | | |
| Dữ liệu | `RunQuery` | | | |
| | `GetTableContents` | | | |
| | `GetTableStructure` | | | |
| Ghi source | `WriteSource` | | | write |
| | `EditSource` | | | write |
| | `Activate` | | | write |
| | `ActivatePackage` | | | write |
| | `GetInactiveObjects` | | | |
| | `CreatePackage` | | | write |
| | `CloneObject` | | | write |
| | `ImportFromFile` | | | write |
| | `WriteBadiImplementation` | | | write |
| | `ExportToFile` | | | |
| | `DeleteObject` | | | write, delete |
| | `LockObject` | | | write |
| | `UnlockObject` | | | |
| | `CreateObject` | expert | | write |
| | `UpdateSource` | expert | | write |
| | `PublishServiceBinding` | | | write |
| DDIC và text | `WriteTextElements` | | | write |
| | `WriteMessageClass` | | | write |
| | `WriteDomain` | | | write |
| | `WriteDataElement` | | | write |
| | `WriteTableType` | | | write |
| | `WriteLockObject` | | | write |
| Transport request | `ListTransports` | | C | |
| | `CreateTransport` | | C | write |
| | `GetTransport` | expert | C | |
| | `ReleaseTransport` | expert | C | write |
| | `DeleteTransport` | expert | C | write, delete |
| Dump và trace | `ListDumps` | | P | |
| | `GetDump` | | P | |
| | `StartTrace` | | P | debug |
| | `ListTraces` | | P | |
| | `GetTrace` | | P | |
| | `DeleteTrace` | | P | debug |
| | `DeleteTraceRequest` | | P | debug |
| | `GetSQLTraceState` | | P | |
| | `SetSQLTrace` | | P | debug |
| | `ReadFeed` | | P | |
| Debugger | `SetBreakpoint` | | D | debug |
| | `DeleteBreakpoint` | | D | debug |
| | `DebuggerListen` | | D | debug |
| | `DebuggerPoll` | | D | debug |
| | `DebuggerStopListener` | | D | debug |
| | `DebuggerAttach` | | D | debug |
| | `DebuggerDetach` | | D | debug |
| | `DebuggerGetStack` | | D | debug |
| | `DebuggerGetVariables` | | D | debug |
| | `DebuggerSetValue` | | D | debug |
| | `DebuggerSetWatchpoint` | | D | debug |
| | `DebuggerStep` | | D | debug |
| Chạy code | `RunClass` | | D | debug |
| | `RunHttp` | | D | debug |
| | `RunReport` | | D | write, debug |
| | `RunUnitTests` | | D | debug |
| Screen, GUI status, Smart Form, log | `GetScreen` | | D | write, debug |
| | `CreateScreen` | | D | write, debug |
| | `GetGuiStatus` | | D | write, debug |
| | `CreateGuiStatus` | | D | write, debug |
| | `GetSmartForm` | | D | write, debug |
| | `WriteSmartForm` | | D | write, debug |
| | `GetAppLog` | | D | write, debug |
| | `GetJobLog` | | D | write, debug |

`WriteTextElements` và `WriteMessageClass` gọi không kèm nội dung mới thì chỉ
đọc, không cần `allow_write`. Các tool nhóm D có `write` vì chúng đi qua object
trợ giúp trong `$TMP`, kể cả khi chỉ đọc (xem [debugging.md](debugging.md)).

## Luồng hay dùng

- Không biết loại object: `SearchObject("ZDEMO*")` → lấy uri →
  `GetSource(uri=...)`.
- Trước khi viết SQL: `GetTableStructure` → `RunQuery`.
- Ai gọi object này: `FindReferences`. Không ai gọi mà code vẫn chạy thì có
  thể là gọi động: `FindExitRegistrations`.
- Sửa code: `GetSource` → `EditSource` (sửa một đoạn) hoặc `WriteSource`
  (thay toàn bộ) → tự syntax check và activate.
- Clean core (Private Cloud, ABAP Cloud): `GetApiReleaseState` cho biết object
  có được release (C1) không và object thay thế; mở rộng chuẩn bằng BAdI:
  `GetBadi` → `WriteBadiImplementation` → `EditSource` trên class.
- Lỗi chương trình: `ListDumps` → `GetDump`.
- Chậm: `StartTrace` → chạy code → `ListTraces` → `GetTrace`.
- Debug: xem [debugging.md](debugging.md).
