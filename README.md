# SAP-MCP

MCP server cho **SAP on-premise** qua ADT: đọc, tìm, ghi, kích hoạt ABAP, truy
vấn dữ liệu, debug, đọc dump và trace. Một tiến trình phục vụ cả MCP endpoint
(`/mcp`) lẫn web admin (`/`) để cấu hình nhiều hệ SAP.

## Cài đặt

```bash
pip install -e ".[dev]"
cp systems.example.json systems.json   # sửa URL, user, password
```

`systems.json` chứa mật khẩu, đã nằm trong `.gitignore`. Có thể thêm hệ trên
web admin thay vì sửa file.

## Chạy server

Windows: nhấp đúp `run.bat`, hoặc:

```bat
run.bat              :: cổng 8766, chế độ focused (75 tool)
run.bat 8767         :: đổi cổng
run.bat 8767 expert  :: đổi cổng + bật đủ 88 tool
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
