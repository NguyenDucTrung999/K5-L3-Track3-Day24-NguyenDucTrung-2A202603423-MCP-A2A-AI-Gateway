# Bài tập nâng cao 1: MCP Apps, màn hình duyệt case có người kiểm tra

> Không bắt buộc. Làm sau khi `day24 run` đã chạy ổn với Evidence Gateway
> ([docs/mock-server.md](../mock-server.md)).

## Bối cảnh

Bài chính dùng MCP ở mức cơ bản: gọi tool và nhận JSON. **MCP Apps** (extension
`io.modelcontextprotocol/ui`) cho phép một tool trả kèm **giao diện**:

- tool khai báo `_meta.ui.resourceUri = "ui://..."`;
- resource đó là một file HTML với MIME `text/html;profile=mcp-app`;
- host (ứng dụng chat AI, IDE, ...) hiển thị HTML trong một iframe sandbox, và iframe nói chuyện với host bằng
  **JSON-RPC qua `postMessage`**.

Gói `mcp` 2.x mà repo đang dùng đã có sẵn extension này: `from mcp.server.apps import Apps`.

Đặc tả: <https://github.com/modelcontextprotocol/ext-apps>. Dùng bản *stable* (2026-01-26).

## Mục tiêu

Xây MCP server `case-review` (khác với Evidence Gateway) để người vận hành duyệt kết quả của agent
trước khi nộp:

1. Tool `review_case(case_id)`, gắn với UI `ui://case-review/review.html`. Tool trả
   `structuredContent` gồm:
   - `assessment`, refund và `refund_lines`, `responsible_parties`, `data_conflicts`;
   - **timeline trace** của case (actor, event_type, decision_code, thời gian);
   - danh sách `evidence_refs`, mỗi ref ghi rõ agent nào đã `tool_result_consumed` nó (hoặc
     "không liên kết").
2. Tool `flag_case(case_id, reason_code)`, chỉ cho UI gọi (`_meta.ui.visibility = ["app"]`).
   Kết quả ghi vào `review/flags.jsonl`, **không** sửa `outputs/`.
3. Tool `list_cases()` và `list_flagged()` cho model.

## Giao thức phía UI (HTML thuần, không bắt buộc dùng SDK)

| Bước | Hướng | Message |
| --- | --- | --- |
| 1 | View → Host | request `ui/initialize` (`appCapabilities`, `protocolVersion`) |
| 2 | View → Host | notification `ui/notifications/initialized` |
| 3 | Host → View | `ui/notifications/tool-input` (`{arguments}`), rồi `ui/notifications/tool-result` (một `CallToolResult`, dữ liệu nằm ở `structuredContent`) |
| 4 | View → Host | request `tools/call` (`{name, arguments}`) để gọi `flag_case` |
| 5 | View → Host | `ui/notifications/size-changed` (`{width, height}`) khi nội dung đổi kích thước |

Chỉ nhận message có `event.source === window.parent`. Render dữ liệu bằng `textContent`, không
dùng `innerHTML`.

## Ràng buộc

- Server chỉ **đọc** `outputs/` và `traces/`. Không gọi Evidence Gateway, không tạo hay sửa `ev_...`.
- Validate `case_id` bằng `CASE_ID_PATTERN` (`student_agent/cases.py`) trước khi đọc file, để chặn
  path traversal. `reason_code` phải theo dạng `^[A-Z][A-Z0-9_]{2,79}$`.
- HTML tự chứa (không tải script từ CDN). Không đưa `.env`, key, prompt hay chain-of-thought vào UI.
- Tool UI vẫn phải trả `content` dạng text có ý nghĩa, cho host không hỗ trợ Apps.

## Tiêu chí hoàn thành

- [ ] `list_tools` có `review_case` với `_meta.ui.resourceUri`, và `flag_case` với
      `visibility=["app"]`.
- [ ] `read_resource("ui://case-review/review.html")` trả HTML với MIME đúng.
- [ ] `review_case` phát hiện được evidence ref không có `tool_result_consumed` tương ứng.
- [ ] `case_id` như `../secrets` bị từ chối.
- [ ] `flag_case` idempotent: đánh dấu cùng `(case_id, reason_code)` hai lần chỉ tạo một dòng.
- [ ] Test bằng client in-process: `from mcp import Client` rồi `async with Client(server) as c: ...`.
- [ ] Demo: mở UI trong một host hỗ trợ MCP Apps (ví dụ `examples/basic-host` của repo ext-apps),
      duyệt 3 case và đánh dấu 1 case.

## Câu hỏi thảo luận

1. Vì sao tách server duyệt khỏi Evidence Gateway?
2. Khi nào nên để con người duyệt trước khi hoàn tiền? Gợi ý: dựa vào `confidence`, số tiền và
   `data_conflicts`.
3. Dữ liệu nào **không** được phép đi qua kênh `postMessage`?
