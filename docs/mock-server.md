# MCP Evidence Gateway (chạy local)

`day24 mock-server` là MCP server cung cấp evidence cho bài tập. Server chạy ngay trên máy bạn và
tuân thủ đầy đủ evidence contract:

- xác thực bằng Bearer key (`MCP_API_KEY`);
- evidence envelope `day24-mcp-evidence-v1`;
- mỗi lời gọi bị giới hạn trong phạm vi một case;
- mọi lời gọi được ghi vào audit log.

Dữ liệu là đơn hàng thật của bộ **Olist** (Kaggle), cộng phần bổ sung của khoá học cho các tình
huống Olist không có: refund, trừ tiền trùng, thu thừa, xung đột nguồn dữ liệu, chính sách.

## 1. Lấy dữ liệu

```bash
sh scripts/download_data.sh                                     # macOS / Linux
powershell -ExecutionPolicy Bypass -File scripts\download_data.ps1   # Windows
```

Script làm 3 bước:

1. tải `day26-cases-v2.zip` từ Releases (`data-v2`), kiểm SHA-256, giải nén `case-set.json`,
   `inputs/` và `mock-data/supplement.json` (**không có đáp án**);
2. tải Olist từ Kaggle vào `data/olist/` (hỏi Kaggle API token, xem README Bước 0);
3. chạy `day24 build-world`: dựng bản ghi của các đơn trong bộ case từ CSV Olist, áp phần bổ sung,
   kiểm mã băm rồi ghi `mock-data/world.json`.

`supplement.json` gồm danh sách `order_ids` Olist được dùng và các thao tác `add`/`replace`/`remove`
lên bản ghi của chúng. File này không chứa dòng dữ liệu Olist nào.

## 2. Chạy server

```dotenv
# .env
MCP_API_KEY=sk-team-<mã học viên>_<chuỗi tuỳ ý>   # phần sau sk-team- dài ít nhất 16 ký tự
MCP_ENDPOINT=http://127.0.0.1:8001/mcp
```

```bash
day24 mock-server                       # terminal 1: 127.0.0.1:8001/mcp
day24 mcp-tools                         # terminal 2
day24 run && day24 validate
```

Các tuỳ chọn để kiểm tra retry và fallback:

```bash
day24 mock-server --fault-rate 0.05     # 5% lời gọi trả lỗi "503 service unavailable"
day24 mock-server --latency-ms 300      # thêm độ trễ cho mỗi lời gọi
```

## 3. Các tool

| Tool | Tham số (ngoài `case_id`) | `domain` |
| --- | --- | --- |
| `get_order` | `order_id` | order |
| `get_order_items` | `order_id` | item |
| `get_payments` | `order_id` | payment |
| `get_shipment` | `order_id` | shipment |
| `get_refunds` | `order_id` | refund |
| `get_seller` | `seller_id` | seller |
| `get_customer` | `customer_id` | customer |
| `get_product` | `product_id` | product |
| `get_policy` | `topic`: `refund`, `late_delivery`, `refund_sla`, `payments`, `data_sources` | policy |

Luôn lấy danh sách tool bằng `day24 mcp-tools` thay vì hard-code.

## 4. Hành vi cần biết

| Tình huống | Server trả về | Cách xử lý phía học viên |
| --- | --- | --- |
| Entity không tồn tại (nhưng thuộc case) | Evidence bình thường, `data.found=false`, có `warnings` | Đây là **bằng chứng của sự vắng mặt**: trích dẫn nó khi kết luận `insufficient_evidence` |
| Entity thuộc case khác | Tool error `... outside the scope of case ...` | `GatewayError(invalid_request)`, không retry |
| `--fault-rate` | Tool error `503 service unavailable, try again` | `ResilientGateway` tự retry |
| Sai hoặc thiếu key | HTTP 401; MCP client báo `Server returned an error response` | Kiểm tra `MCP_API_KEY` |

## 5. Audit log

Mỗi lời gọi là một dòng trong `mock-data/audit.jsonl`, gồm `team`, `case_id`, `tool`, `args`,
`domain`, `evidence_ref` và `outcome`.

`day24 package` lấy bản ghi audit của mọi `evidence_ref` bạn trích dẫn và đưa vào `audit.jsonl`
trong ZIP. Người chấm dùng file này để kiểm tra provenance: ref có do server cấp không, có đúng case
không, có đúng người không. Vì vậy:

- không xoá hoặc sửa `mock-data/audit.jsonl`;
- nếu đã xoá audit hoặc đổi `MCP_API_KEY`, hãy chạy lại `day24 run` để output trích dẫn ref mới.

Cache idempotency nằm trong bộ nhớ của server. Mỗi lần khởi động lại, server sinh một `run_id` mới,
nhưng các ref cũ vẫn còn trong audit.
