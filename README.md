# SAP-MCP

MCP server cho **SAP on-premise** qua ADT: đọc, tìm, ghi, kích hoạt ABAP, truy
vấn dữ liệu, debug, đọc dump và trace. Một tiến trình phục vụ cả MCP endpoint
(`/mcp`) lẫn web admin (`/`) để cấu hình nhiều hệ SAP.

## Cài nhanh: plugin Claude Code

Cách này cho người chỉ cần dùng, không sửa code, không cần clone repo. Plugin
mang theo code, tự bật MCP server (stdio) và thêm toàn bộ skill `sap-mcp-*`.
Không cần cài gì trước. Các bước dưới đây gõ trong Claude Code.

**1. Thêm marketplace**

```text
/plugin marketplace add nhattuan1305/SAP-MCP
```

Nếu repo đang để private, phải ghi tài khoản GitHub vào URL. Không thì git báo
lỗi "Cannot prompt because user interactivity has been disabled":

```text
/plugin marketplace add https://<github-user>@github.com/nhattuan1305/SAP-MCP.git
```

**2. Cài plugin**

```text
/plugin install sap-mcp@sap-mcp
```

Claude Code hỏi phạm vi cài:

- *user*: cho bạn, mọi project trên máy này;
- *project*: ghi vào `.claude/settings.json`, ai clone project đó cũng được
  mời cài plugin;
- *local*: cho bạn, chỉ project này (`.claude/settings.local.json`, không
  commit). Tương đương `claude plugin install sap-mcp@sap-mcp --scope local`.

Cài xong thì khởi động lại Claude Code.

**3. Chuẩn bị máy và mở web admin**

```text
/sap-mcp:admin
```

Lệnh này kiểm tra máy. Thiếu [uv](https://docs.astral.sh/uv/) thì nó hỏi rồi
mới cài. uv dùng để tải Python và thư viện. Sau đó lệnh kiểm tra đủ thư viện
(`OK: ready`) và mở web admin ở http://127.0.0.1:8767. Lần đầu mất một hai phút
để tải. Nếu lệnh vừa cài uv thì khởi động lại Claude Code một lần.

**4. Thêm hệ SAP** trên web admin

- Bấm "Thêm system", nhập Name, URL, Client, Username, Password, rồi "Lưu
  system".
- Bấm "Test kết nối" để thử đăng nhập.
- Muốn agent sửa code hoặc debug thì mở hệ đó, bật "Cho phép agent ghi code",
  "Cho phép agent debug", và khai package được phép ghi.

**5. Kết nối**: gõ `/mcp`. Nếu `plugin:sap-mcp:sap-abap` báo failed (nó bật
trước khi tải xong lần đầu), bấm reconnect. Hệ thêm sau được nhận ngay, không
cần khởi động lại.

**6. Kiểm tra**: nhờ Claude chạy `GetConnectionInfo`. Mỗi hệ phải trả về user
SAP đăng nhập được.

Thêm hệ xong có thể tắt web admin, tool vẫn chạy. Chạy lại `/sap-mcp:admin` khi
cần thêm hệ hoặc đổi mật khẩu.

Lưu ý:

- Cấu hình nằm ở `~/.sap-mcp/systems.json`, dùng chung cả máy, cài phạm vi nào
  cũng vậy. Update plugin không mất. Chép `systems.json` từ máy khác vào đó
  cũng được.
- Skill hiện dạng `sap-mcp:sap-mcp-<tool>`, server hiện là
  `plugin:sap-mcp:sap-abap`. Đừng để thêm một server SAP-MCP trong `.mcp.json`
  của project, vì tool sẽ hiện hai lần.
- Plugin chạy chế độ focused (78 tool).
- Mỗi cửa sổ Claude Code chạy một server riêng, nên debug session tính theo
  cửa sổ.
- Web admin của plugin dùng port 8767. Port 8766 để cho `run.bat` và web admin
  của ADT-MCP.
- Cập nhật lên commit mới nhất: `/plugin marketplace update sap-mcp`. Repo
  private không tự cập nhật ngầm.
- Muốn sửa code server thì clone repo và làm theo phần "Cài đặt để phát triển"
  bên dưới.

#### Gỡ cài đặt

1. Tắt web admin nếu đang chạy (dừng background task của nó, hoặc đóng
   session đã bật nó).
2. Gỡ plugin, đúng phạm vi đã cài:

   ```text
   /plugin uninstall sap-mcp@sap-mcp
   ```

   hoặc `claude plugin uninstall sap-mcp@sap-mcp --scope local` (`user`,
   `project`). Khởi động lại Claude Code.
3. Gỡ marketplace, nếu không còn plugin nào khác lấy từ nó:

   ```text
   /plugin marketplace remove sap-mcp
   ```

4. Tuỳ chọn: xoá `~/.sap-mcp` để xoá các hệ và mật khẩu đã lưu. Các bước trên
   không xoá thư mục này. Giữ lại nếu có thể cài lại.

   ```powershell
   Remove-Item -Recurse -Force "$env:USERPROFILE\.sap-mcp"
   ```

## Cài nhanh: plugin GitHub Copilot

Cùng repo, cùng skill và MCP server, dùng được trong Copilot CLI và Copilot
Chat của VS Code. Copilot CLI đọc `.github/plugin/plugin.json`, VS Code đọc
`.claude-plugin/plugin.json`. Cấu hình dùng chung `~/.sap-mcp/systems.json`
với plugin Claude Code.

**Copilot CLI**

```text
copilot plugin marketplace add nhattuan1305/SAP-MCP
copilot plugin install sap-mcp@sap-mcp
```

Repo private thì dùng `https://<github-user>@github.com/nhattuan1305/SAP-MCP.git`
ở lệnh đầu. Trong một session Copilot cũng gõ được `/plugin marketplace add ...`
và `/plugin install sap-mcp@sap-mcp`. Cài xong mở lại `copilot`.

**VS Code (Copilot Chat, chế độ Agent)**

- Bật setting `chat.plugins.enabled`.
- Command Palette → "Chat: Install Plugin from Source", nhập
  `https://github.com/nhattuan1305/SAP-MCP`. Hoặc thêm
  `"chat.plugins.marketplaces": ["nhattuan1305/SAP-MCP"]` vào settings rồi cài
  `sap-mcp` từ "Chat: Open Customizations" → Browse.
- Plugin đã cài bằng Copilot CLI thì VS Code tự thấy, không cần cài lại.

**Sau khi cài**: admin là skill `admin` của plugin. Gõ `/admin` hoặc nhắn
"mở sap-mcp admin" để kiểm tra máy và mở web admin, rồi thêm hệ SAP như bước 3
đến 6 của phần Claude Code. Trong VS Code dùng chế độ Agent.
Server hiện tên `sap-abap`. Nếu nó báo lỗi vì bật trước khi tải xong lần đầu:
Copilot CLI gõ `/mcp`, VS Code dùng "MCP: List Servers" để khởi động lại.

Cập nhật: `copilot plugin update sap-mcp`. Gỡ: `copilot plugin uninstall sap-mcp`
rồi `copilot plugin marketplace remove sap-mcp`. Trong VS Code gỡ ở trang
Plugins của "Chat: Open Customizations".

## Cài đặt để phát triển

```bash
pip install -e ".[dev]"
cp systems.example.json systems.json   # sửa URL, user, password
```

`systems.json` chứa mật khẩu, đã nằm trong `.gitignore`. Có thể thêm hệ trên
web admin thay vì sửa file.

## Chạy server

Windows: nhấp đúp `run.bat`, hoặc:

```bat
run.bat              :: cổng 8766, chế độ focused (78 tool)
run.bat 8767         :: đổi cổng
run.bat 8767 expert  :: đổi cổng + bật đủ 91 tool
```

`run.bat` tự đặt console về UTF-8, tự tạo `systems.json` từ file mẫu nếu chưa
có, và báo rõ tiến trình nào đang chiếm cổng.

Nền tảng khác:

```bash
python -m sap_mcp
```

Mở http://127.0.0.1:8766 để thêm, sửa, test kết nối hệ. Sửa code trong `src/`
xong phải restart server.

## Nối vào MCP client

Chép `mcp.example.json` thành `.mcp.json` ở thư mục dự án (Claude Code), hoặc
gộp phần `mcpServers` vào cấu hình của client. File mẫu có cả hai kiểu:
`sap-mcp` (HTTP) và `sap-mcp-stdio`. Chỉ giữ một, để cả hai thì mỗi tool hiện
hai lần.

Kiểu HTTP:

```json
{
  "mcpServers": {
    "sap-mcp": { "type": "http", "url": "http://127.0.0.1:8766/mcp" }
  }
}
```

Server phải chạy trước khi client kết nối. Đây là transport `streamable-http`,
client không tự khởi động server như kiểu `stdio`.

### Không cần bật server: chế độ stdio

Client tự bật server khi mở session và tắt khi đóng. Cần cài package một lần
(`python -m pip install -e .`) để `python -m sap_mcp` chạy được từ thư mục bất
kỳ. `systems.json` vẫn lấy trong thư mục repo này.

```json
{
  "mcpServers": {
    "sap-gui": {
      "type": "stdio",
      "command": "python",
      "args": ["-m", "sap_mcp"],
      "env": { "SAP_MCP_TRANSPORT": "stdio", "PYTHONUTF8": "1" }
    }
  }
}
```

Khác với chế độ HTTP:

- Không có web admin. Sửa `systems.json` bằng tay, hoặc bật `run.bat` lúc cần.
- Mỗi cửa sổ client chạy một server riêng, đăng nhập SAP riêng, debug session
  riêng.
- Sửa code trong `src/` thì mở lại session của client để nạp code mới.

## Skill: mỗi tool một skill

[.claude/skills/](.claude/skills/) có một Agent Skill cho mỗi MCP tool
(`sap-mcp-<tool>/SKILL.md`): khi nào dùng, gọi thế nào, bẫy hay gặp. Claude
Code tự nạp chúng khi làm việc trong repo này. Muốn dùng ở project khác thì
chép các thư mục vào `.claude/skills/` của project đó (hoặc `~/.claude/skills/`
để dùng cho mọi project):

```bat
xcopy /E /I .claude\skills\sap-mcp-* <project>\.claude\skills\
```

## Tài liệu

| Nội dung | File |
|---|---|
| Danh mục tool, mode, quyền cần có | [docs/tools.md](docs/tools.md) |
| `systems.json`, biến môi trường, an toàn khi ghi, dùng chung LAN, rủi ro bảo mật | [docs/configuration.md](docs/configuration.md) |
| Luồng debug, object trợ giúp trên SAP | [docs/debugging.md](docs/debugging.md) |
| Unit test, integration test, script kiểm tra | [docs/testing.md](docs/testing.md) |
| Các lớp code, threading, hành vi SAP đã đo | [docs/architecture.md](docs/architecture.md) |
| Cách viết skill cho tool mới | [.claude/skills/TEMPLATE.md](.claude/skills/TEMPLATE.md) |
| Quy tắc cho người và agent sửa repo này | [CLAUDE.md](CLAUDE.md) |
