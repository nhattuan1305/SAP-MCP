# Cấu hình

## `systems.json`

Mỗi hệ SAP là một mục trong `systems.json`. File này chứa mật khẩu nên đã nằm
trong `.gitignore`. Tạo từ file mẫu `systems.example.json`, hoặc thêm hệ trên
web admin (http://127.0.0.1:8766).

```json
{
  "DEV": {
    "url": "https://sap.example.com:44300",
    "client": "100",
    "username": "DEVUSER",
    "password": "change-me",
    "verify_ssl": false,
    "allow_write": true,
    "write_packages": ["Z*", "$TMP"]
  }
}
```

| Trường | Mặc định | Ý nghĩa |
|---|---|---|
| `url` | (bắt buộc) | `https://host:port` của hệ SAP. Ghi mỗi IP/host thì tự thành `https://<host>:44300`; ghi `host:port` thì giữ port đó. Web admin có ô "Application Server" và "Instance Number" (mặc định `00`): instance `NN` cho port `443NN` |
| `client` | `100` | `sap-client` |
| `language` | `EN` | `sap-language`, cũng là ngôn ngữ của thông báo lỗi |
| `username` / `password` | (trống) | Basic auth |
| `verify_ssl` | `true` | Đặt `false` khi hệ dùng cert tự ký |
| `ca_bundle` | (trống) | Đường dẫn CA riêng, dùng thay cho `verify_ssl` |
| `saprouter` | (trống) | Route string như trong SAP Logon, vd `/H/saprouter.example.com/S/3299`. Xem [Đi qua SAProuter](#đi-qua-saprouter) |
| `rfc_sysnr` | (trống) | Instance number (2 chữ số). Có giá trị thì gọi ADT qua RFC thay cho HTTP. Xem [Kết nối qua RFC](#kết-nối-qua-rfc) |
| `rfc_library` | (trống) | Đường dẫn `sapnwrfc.dll`, bắt buộc khi có `rfc_sysnr` |
| `timeout` | `30` | Trần HTTP thường, giây |
| `allow_write` | `false` | Bật thì tool ghi mới chạy |
| `write_packages` | `["Z*","Y*","$TMP"]` | Package được phép ghi |
| `write_objects` | (trống) | Giới hạn thêm theo tên object |
| `require_transport` | `true` | Package transportable bắt buộc có TR |
| `allow_delete` | `false` | Bật thêm (cùng `allow_write`) thì `DeleteObject` mới chạy |
| `allow_debug` | `false` | Bật thì nhóm D (debugger, chạy code) mới chạy |
| `debug_timeout` | `1800` | Được dừng ở breakpoint tối đa bao lâu, giây |
| `debug_listen_seconds` | `300` | Thời gian chờ mặc định của `DebuggerListen`, giây |

Sửa cấu hình trên web admin thì chỉ các trường có trên form bị đổi. Bỏ trống
mật khẩu khi sửa nghĩa là giữ mật khẩu cũ.

## Đi qua SAProuter

Hệ chỉ vào được qua SAProuter (SAP Logon có ô "SAProuter String") thì:

- `saprouter`: chép nguyên route string từ SAP Logon, vd
  `/H/saprouter.example.com/S/3299`. Nhiều router nối nhau và mật khẩu `/W/` đều được.
- `url`: vẫn là IP nội bộ của application server, nhưng port là port
  HTTPS của ICM (`443NN`, NN là instance number), không phải port GUI
  `32NN`. Xem port trong SMICM → Goto → Services.

SAP-MCP mở TCP tới router đầu tiên, xin route tới `host:port` trong `url`,
rồi chạy TLS + HTTP trên kết nối đó. Có `saprouter` thì proxy HTTP của máy
(biến `HTTPS_PROXY`, proxy hệ điều hành) không được dùng.

Điều kiện phía SAP: `saprouttab` phải có dòng `P` (không phải `S`, vì `S`
chỉ cho giao thức SAP) cho phép tới IP và port HTTPS đó. Thiếu thì Test kết
nối báo `SAProuter refused the route ...: route permission denied`, và người
quản trị router phải thêm dòng, vd `P * sapdev.corp 44300`.

## Kết nối qua RFC

Khi không tới được port HTTP(S) của ICM nhưng tới được gateway (`33NN`), ví
dụ SAProuter chỉ mở port cho SAP GUI và RFC, bật công tắc "Kết nối qua RFC"
trên web admin. SAP-MCP gọi ADT giống Eclipse ADT: mỗi request gói vào một
lần gọi function module `SADT_REST_RFC_ENDPOINT`.

- `url`: host lấy từ đây (port bỏ qua). `rfc_sysnr`: instance number, trên
  web admin là ô Instance Number.
- `saprouter`: dùng chung, RFC cũng đi qua router đó.
- `rfc_library`: đường dẫn `sapnwrfc.dll` 64-bit. Bộ cài SAP GUI 8.00 có sẵn
  ở `...\PRES1\GUI\Windows\Win64\System64\sapnwrfc.dll`, hoặc lấy từ SAP NW
  RFC SDK.
- Chỉ chạy trên Windows. Không cần `pyrfc`.
- User cần quyền RFC tới function group của `SADT_REST_RFC_ENDPOINT`, giống
  user dùng Eclipse ADT.
- Một lời gọi RFC không có timeout phía SAP-MCP: treo thì chờ tới khi SAP cắt.
- File log của NW RFC SDK (`dev_rfc.log`, trace) ghi vào `~/.sap-mcp`, không
  ghi vào thư mục project. Đặt biến môi trường `RFC_TRACE_DIR` để đổi chỗ.

Kiểm tra trước: SAProuter phải cho route tới `<host>:33NN`.

Hành vi khác HTTP mà transport RFC tự bù, để tool chạy giống nhau trên cả hai
đường (đo trên NetWeaver 7.58):

| HTTP | RFC | SAP-MCP làm gì |
|---|---|---|
| Mỗi request stateless có user context riêng | Một kết nối = một user context, sống qua mọi request | Reset server context sau mỗi request stateless. Không reset thì lần `RunQuery` thứ 37 dump `GENERATE_SUBPOOL_DIR_FULL` |
| Ghi phải có CSRF token | Không kiểm, không trả token | Không hỏi token. Request hỏi token là stateless, sẽ reset mất lock giữa lock và ghi |
| Dump hay message E/A/X: trang 500 của ICF | Lỗi RFC, SAP đóng kết nối | Dựng lại trang 500 tương ứng, mở kết nối mới ở lần gọi sau |
| Body gửi đi không nén | NW RFC SDK nén bảng dữ liệu; với vài body cỡ trăm KB, SAP giải nén hỏng và dump `XML_FORMAT_ERROR` (đo với SDK 7.50 PL11) | Tắt nén (`NO_COMPRESSION=1`). Body ADT là XML hay source, tốn băng thông hơn một chút nhưng không hỏng |

Reset server context tốn thêm một vòng gọi RFC sau mỗi request stateless.
Request stateful (giữ lock, debugger) không reset.

## Đổi client hoặc ngôn ngữ cho một lời gọi

Tham số `system` của mọi tool nhận thêm hậu tố. Không cần thêm hệ mới vào
`systems.json`.

```
DEV          client và ngôn ngữ như cấu hình
DEV:200      client 200
DEV:EN       thông báo lỗi bằng tiếng Anh
DEV:200:EN   cả hai
```

- Hệ có hậu tố dùng session riêng. Lock handle lấy ở `DEV:200` phải dùng tiếp
  với `DEV:200`.
- User và mật khẩu giữ nguyên, nên user đó phải tồn tại ở client kia.
- Chứng từ, BTE, customizing đều theo client. Query nhầm client vẫn ra dữ
  liệu, chỉ là dữ liệu của client khác.

## An toàn khi ghi

Mọi tool ghi đi qua cùng một cổng kiểm tra:

1. `allow_write` phải bật.
2. Package phải khớp `write_packages`. Có `write_objects` thì tên object cũng
   phải khớp.
3. Object trong namespace SAP chuẩn **luôn** bị từ chối. Không cấu hình tắt
   được. Include và main program của function group khách hàng (`LZDEMOTOP`,
   `LZDEMOF01`, `SAPLZDEMO`) được coi là object khách hàng.
4. Package transportable mà `require_transport` bật thì phải truyền TR.
   Package local (`$TMP`, `$...`) không cần TR.

Xoá object (`DeleteObject`) và xoá transport request (`DeleteTransport`) cần
thêm `allow_delete`. `DeleteTrace` chỉ xoá bản đo hiệu năng nên chỉ cần
`allow_debug`. Nhóm D cần `allow_debug`. Một số tool nhóm
D ghi object trợ giúp vào `$TMP`, nên cần cả `allow_write` lẫn `allow_debug`
(xem [debugging.md](debugging.md)).

`RunQuery` và `GetTableContents` không cần `allow_write`. Chính SAP từ chối mọi
lệnh không phải SELECT ở endpoint đó. Hàng rào cho việc **đọc** là quyền của
user SAP trong `systems.json`: bảng nào user đó đọc được thì agent cũng đọc
được. Đừng dùng một user có quyền vạn năng.

### `debug_timeout`

Code dừng ở breakpoint giữ luôn request HTTP đã chạy nó. Với `timeout` thường
(30 giây), request bị cắt giữa lúc đang xem biến và kết quả lần chạy mất trắng.
Trần `debug_timeout` chỉ áp dụng **khi đang debug**. Nới cho mọi lần chạy thì
một report treo sẽ giữ một work process của SAP rất lâu mà không ai biết.

## Biến môi trường

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `SAP_MCP_SYSTEMS` | `./systems.json` | Đường dẫn file cấu hình, nhận `~`. Server tự nạp lại khi file đổi. Plugin dùng `~/.sap-mcp/systems.json` |
| `SAP_MCP_TRANSPORT` | `http` | `stdio` để MCP client tự bật server, không có web admin (xem README) |
| `SAP_MCP_PORT` | `8766` | Cổng HTTP |
| `SAP_MCP_MODE` | `focused` | `focused` (85 tool) hoặc `expert` (98 tool) |
| `SAP_MCP_DISABLED_GROUPS` | (trống) | Tắt nhóm tool, ví dụ `C` hoặc `C,D,P` |
| `SAP_MCP_HOST` | `127.0.0.1` | `0.0.0.0` để máy khác trong LAN dùng được, bắt buộc kèm `SAP_MCP_TOKEN` |
| `SAP_MCP_TOKEN` | (trống) | Máy khác phải gửi `Authorization: Bearer <token>` |

### Mode và nhóm tool

- `focused`: bộ tool gọn, đủ cho công việc hằng ngày.
- `expert`: thêm các tool cấp thấp (`GetProgram`, `CreateObject`,
  `UpdateSource`, `ReleaseTransport`…). Danh sách ở [tools.md](tools.md).

Mã nhóm dùng cho `SAP_MCP_DISABLED_GROUPS`:

| Mã | Nhóm | focused / expert khi tắt |
|---|---|---|
| `C` | Transport request | 70 / 80 |
| `D` | Debugger, chạy code, screen, Smart Form | 49 / 62 |
| `P` | Chẩn đoán runtime (dump, trace) | 64 / 77 |
| `C,D,P` | Cả ba | 39 / 49 |

Tool không thuộc nhóm nào luôn được bật. Các mã `T` `N` `G` `GC` `R` `I` `H`
`5` `U` `X` đã được dành chỗ trong code nhưng chưa có tool.

## Dùng chung trong LAN

Mọi máy kết nối đều chạy bằng user SAP trong `systems.json` của máy chủ. Trên
SAP, mọi thao tác hiện là của user đó. Nên tắt `allow_write` trên server dùng
chung.

```bat
set SAP_MCP_HOST=0.0.0.0
set SAP_MCP_TOKEN=<chuỗi ngẫu nhiên dài>
run.bat
```

Mở cổng trên firewall (CMD quyền admin), một lần:

```bat
netsh advfirewall firewall add rule name="SAP-MCP" dir=in action=allow protocol=TCP localport=8766
```

Máy khác:

```bash
claude mcp add --transport http sap-mcp http://<IP-máy-chủ>:8766/mcp --header "Authorization: Bearer <token>"
```

Web admin chỉ mở không cần token từ chính máy chủ, qua
`http://127.0.0.1:8766/`.

## Rủi ro bảo mật đã biết

1. **`ImportFromFile` / `ExportToFile` không giới hạn đường dẫn.** Tool nhận
   bất kỳ path nào model đưa vào. Agent có thể đọc mọi file mà tiến trình
   server đọc được rồi đưa lên SAP, hoặc ghi source ra mọi chỗ ghi được. Cách
   giảm rủi ro: chạy server trên máy bạn kiểm soát, dưới account chỉ có quyền
   với những thư mục bạn muốn.
2. **Route REST của web admin không có xác thực.** `/` và `/api/systems*` chỉ
   được bảo vệ bằng việc bind vào `127.0.0.1`. Đừng mở cổng này ra ngoài máy
   khi không đặt `SAP_MCP_TOKEN`.
3. **Debugger đọc được mọi biến trong bộ nhớ**, kể cả mật khẩu và dữ liệu cá
   nhân. `RunClass` chạy ABAP tuỳ ý. Vì vậy `allow_debug` mặc định tắt và chỉ
   nên bật trên hệ phát triển.
4. **`RunReport` dùng chung một file tham số** trên SAP. Hai server cùng chạy
   report trên một hệ có thể đè tham số của nhau. Token trong output phát hiện
   chuyện này và báo lỗi, không trả dữ liệu sai.
