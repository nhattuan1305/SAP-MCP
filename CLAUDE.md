# SAP-MCP: hướng dẫn cho agent làm việc trong repo này

MCP server (Python, FastMCP) cho SAP on-premise qua ADT, kèm web admin.

## Bố cục

- `src/sap_mcp/tools/*.py`: đăng ký tool bằng `@tool("Name", group=…,
  expert=…)`. Docstring của tool là mô tả model thấy.
- `src/sap_mcp/adt/`: gọi ADT. `src/sap_mcp/transport/`: HTTP, session.
  `src/sap_mcp/config/`: `systems.json`, cổng an toàn khi ghi.
- `src/sap_mcp/server.py`: lắp server, `INSTRUCTIONS` gửi cho agent.
- `.claude/skills/sap-mcp-<tool>/SKILL.md`: một skill cho mỗi tool (cả tool
  chỉ có ở mode expert). Mẫu: `.claude/skills/TEMPLATE.md`.
- `docs/`: tài liệu cho người đọc. `docs/tools.md` là mục lục tool.
- `.claude-plugin/`, `skills/admin/SKILL.md`, `src/sap_mcp/admin.py`: đóng gói
  repo thành plugin Claude Code (skill, MCP server stdio chạy qua `uv`, lệnh
  `/sap-mcp:admin` kiểm tra máy rồi mở web admin port 8767). Cấu hình plugin ở `~/.sap-mcp/systems.json`. Sửa xong
  chạy `claude plugin validate ./`. `.github/plugin/plugin.json` là bản cho
  Copilot CLI (dùng `${PLUGIN_ROOT}`): sửa manifest này thì sửa cả bản kia. `.mcp.json` để local, không commit:
  plugin sẽ nạp nó nếu nằm trong git.
- `tests/unit/`: pytest, không cần SAP. `tests/integration/`: cần SAP thật.

## Chạy và test

- Unit test: `python -m pytest`.
- Sửa phần gọi ADT thì chạy thêm integration test (xem `docs/testing.md`).
  Unit test dùng mock, xanh không có nghĩa là chạy được trên SAP.
- Sửa `src/` xong phải restart server thì tool mới chạy code mới.

## Bắt buộc khi thêm, sửa, xoá hoặc đổi tên một MCP tool

Làm hết trong cùng một thay đổi:

1. **Skill**: tạo hoặc sửa `.claude/skills/sap-mcp-<tool>/SKILL.md` theo
   `.claude/skills/TEMPLATE.md`. Tên thư mục = `sap-mcp-` + tên tool đổi từ
   PascalCase sang kebab-case (`GetSource` → `sap-mcp-get-source`,
   `RunATC` → `sap-mcp-run-atc`). Chữ ký, giá trị mặc định, mode
   (focused/expert), nhóm (`C`/`D`/`P`) và quyền cần có (`allow_write`,
   `allow_delete`, `allow_debug`) phải khớp code. Xoá tool thì xoá thư mục
   skill.
2. **Mục lục**: thêm/sửa dòng trong bảng ở `docs/tools.md`. Đổi số tool thì
   sửa số ở `docs/tools.md`, `docs/configuration.md`, `README.md`, `run.bat`.
3. **Hướng dẫn cho agent**: tool mới đổi luồng làm việc chung thì cập nhật
   `INSTRUCTIONS` trong `server.py`.
4. **Tài liệu khác**: đổi field `systems.json` hay biến môi trường thì sửa
   `docs/configuration.md`. Đổi luồng debug hay object trợ giúp trên SAP thì
   sửa `docs/debugging.md`.
5. **Kiểm tra**: chạy `python -m pytest tests/unit/test_skills.py`. Test báo
   tool thiếu skill, skill thừa, frontmatter sai, mục lục thiếu dòng, hoặc
   tài liệu lộ dữ liệu môi trường.

Sửa hành vi tool mà không sửa skill là chưa xong việc: agent dùng MCP đọc
skill, không đọc code.

## Quy tắc nội dung tài liệu và skill

Áp dụng cho `docs/`, `.claude/skills/`, `README.md`, file này, docstring của
tool, `INSTRUCTIONS` và commit message.

- Không ghi thông tin môi trường hay dữ liệu nhạy cảm:
  - tên hệ, client, host, URL, IP thật;
  - số transport request, package, tên object của dự án hay khách hàng;
  - user SAP, họ tên, email người thật;
  - mật khẩu, token;
  - dữ liệu nghiệp vụ thật lấy từ query, dump, log.
- Dùng placeholder trong `.claude/skills/TEMPLATE.md`: hệ `DEV` / `DEV:200`,
  package `ZDEMO`, TR `DEVK900123`, user `DEVUSER`, object `ZCL_DEMO`,
  `ZDEMO_REPORT`.
- Output thật dán vào ví dụ phải đổi hết tên sang placeholder trước.
- Số đo ghi "đo trên NetWeaver 7.58", không ghi tên hệ.
- Skill viết tiếng Anh, ngắn, nói khi nào dùng và vì sao. Chi tiết dài để
  trong `references/` cạnh `SKILL.md`. Tài liệu trong `docs/` viết tiếng Việt.
- Chi tiết của một tool chỉ nằm trong skill của nó. `docs/` chỉ trỏ tới,
  không chép lại.

## Commit

- Author là `nhatpd`. Không thêm `Co-Authored-By` hay dòng nào nhắc Claude,
  AI trong commit message và mô tả PR.

## Quy tắc ghi ở đâu

- File này là quy tắc chung của project, commit theo repo. Quy tắc làm việc
  cho project ghi vào đây, không ghi vào memory local của agent.
- Thông tin môi trường thật (hệ, user, mật khẩu) chỉ nằm trong `systems.json`
  (đã gitignore).
