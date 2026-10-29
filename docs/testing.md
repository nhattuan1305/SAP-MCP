# Test

## Unit test

Không cần SAP.

```bash
python -m pytest
```

`tests/unit/test_skills.py` kiểm tra tài liệu khớp code:

- tool nào cũng có skill `.claude/skills/sap-mcp-<tool>/SKILL.md`, không có
  skill thừa;
- frontmatter đúng: `name` trùng tên thư mục, `description` nhắc đúng tên
  tool, không quá 1024 ký tự;
- tool nào cũng có dòng trong [tools.md](tools.md), số tool ở đó khớp code;
- tài liệu không chứa số TR, IP, email hay tên hệ thật.

Test không bắt được tên object của dự án, nên vẫn phải tự rà khi viết ví dụ.

## Integration test

Chạy trên hệ SAP thật, đánh dấu `integration`:

```bash
SAP_MCP_SYSTEMS=./systems.json SAP_MCP_TEST_SYSTEM=DEV \
    python -m pytest tests/integration -m integration
```

Test ghi vào `$TMP` bằng tên `ZZ_MCP_TEST_*` rồi tự dọn.

**Đừng tin unit test một mình.** Mock nhận mọi request nên nó cho qua cả
header sai. Từng có lần toàn bộ unit test xanh trong khi một nửa test thật
hỏng. Sửa phần gọi ADT thì phải chạy integration test trước khi coi là xong.

Integration test cũng phải đi đúng đường mà tool đi. Một test tự mở thread và
tự giữ session sẽ né mất chính đoạn code hỏng, và xanh trong khi tool thật
không chạy.

## Script kiểm tra trên hệ thật

Chuỗi debug đầu-cuối trên một report, đi qua đúng lớp tool mà agent gọi:

```bash
SAP_MCP_SYSTEMS=./systems.json python scripts/live_debug_report.py DEV <REPORT> <LINE>
```

Server thật và client MCP thật, kiểm tra tool có khoá event loop không (đoạn
mà cả unit test lẫn integration test đều không đi qua):

```bash
SAP_MCP_SYSTEMS=./systems.json python scripts/live_concurrency_check.py DEV
```
