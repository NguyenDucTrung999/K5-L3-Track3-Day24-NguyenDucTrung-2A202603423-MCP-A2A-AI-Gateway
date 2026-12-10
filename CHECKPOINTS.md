# Checkpoint Day 24 · K5 L3 · Track 3 (3 giờ, ngày 10/12/2026)

Mọi lệnh chạy từ thư mục gốc fork, trong `.venv`. Lệnh chi tiết ở [README](README.md).

## 0:00–0:15 · Cài đặt và dữ liệu

- Tạo `.venv`, cài `pip install -e ".[dev]"`, chép `.env.example` thành `.env`, sửa `MCP_API_KEY`.
- `sh scripts/download_data.sh` (Windows: `scripts\download_data.ps1`) báo
  `OK: l3a / olist-v2 / 100 cases`.
- `pytest -q` PASS. `day24 mock-server` chạy ở terminal riêng; `day24 mcp-tools` liệt kê 9 tool.
- `day24 run` báo `NotImplementedError`: đúng trạng thái của bản đề.

**Sản phẩm:** `.venv`, `.env`, dữ liệu trong `inputs/` và `mock-data/`; `pytest -q` PASS.

**Cần hiểu:** mock-server là một tiến trình riêng, `MCP_API_KEY` bắt đầu bằng MSSV; `day24 run` báo `NotImplementedError` là đúng ở bản đề.

**Tự kiểm tra:** `download_data` in `OK: l3a / olist-v2 / 100 cases`; `day24 mcp-tools` liệt kê 9 tool.

## 0:15–0:30 · Hiểu dữ liệu

- Gọi thử `get_order`, `get_payments`, `get_shipment` cho `L3A_MOCK_001` (viết vài dòng trong
  `workflow.py` rồi in ra).
- Đọc `contracts/schemas/l3a-output-v2.schema.json`: biết các field bắt buộc và 11 giá trị
  `primary_issue`.
- Nói được vì sao entity `found=false` vẫn là evidence.

**Sản phẩm:** vài dòng gọi thử `get_order`, `get_payments`, `get_shipment` trong `workflow.py`.

**Cần hiểu:** các field bắt buộc và 11 giá trị `primary_issue`; vì sao `found=false` vẫn là evidence.

**Tự kiểm tra:** giải thích được output schema `l3a-output-v2` và ví dụ `found=false` bằng lời của bạn.

## 0:30–1:15 · Order và payment agent

- `solve_case` trả output đúng schema cho mọi case (có thể còn sai nghiệp vụ). `day24 validate` PASS.
- Xử lý được nhóm thanh toán: `duplicate_charge`, `payment_mismatch`, `valid_split_payment`,
  `canceled_order_paid`, `unavailable_order_paid`.
- Trace có `task_assigned`, `tool_result_consumed`, `handoff` cho order-agent và payment-agent.

**Sản phẩm:** `solve_case` có order-agent và payment-agent, output đúng schema.

**Cần hiểu:** 5 loại vấn đề thanh toán và cách order-agent bàn giao cho payment-agent.

**Tự kiểm tra:** `day24 validate` PASS; trace có `task_assigned`, `tool_result_consumed`, `handoff`.

## 1:15–2:00 · Shipment, refund, policy, verifier

- Xử lý `late_delivery_seller`, `late_delivery_logistics`, `refund_pending`, `refund_failed`,
  `unsupported_claim`, `insufficient_evidence`.
- Verifier kiểm tổng refund, ref được trích dẫn, confidence; ghi `verification_completed`.
- `day24 run --note "dev"` không còn fallback. Chưa dùng `--note "fault=..."`: đó là lần chạy thí
  nghiệm, chỉ chạy sau khi đã commit dự đoán (mốc 2:00).

**Sản phẩm:** shipment-agent, refund-agent, policy-agent và verifier trong `workflow.py`, có `verification_completed` trong trace.

**Cần hiểu:** vì sao verifier có thể hạ cấp kết luận (tổng refund, ref được trích dẫn, confidence).

**Tự kiểm tra:** `day24 run --note "dev"` chạy xong, không còn fallback.

## 2:00–2:30 · Thí nghiệm độ bền

- Chép mẫu báo cáo, điền mục 0 (dự đoán) rồi commit **trước** lần chạy `fault=...` đầu tiên:
  `git add report/individual/<MSSV>_<HoTen>.md` rồi `git commit -m "Du doan thi nghiem"`.
- 3 lần chạy `fault=0`, `fault=0.05`, `fault=0.2` có trong `results/runs.csv`.
- Đã chạy `day24 simulate` và chép bảng vào báo cáo.

**Sản phẩm:** 3 dòng trong `results/runs.csv` (`fault=0`, `0.05`, `0.2`) và bảng `day24 simulate`.

**Cần hiểu:** retry, idempotency và fallback giúp hệ thống chịu lỗi tới mức nào, và khi nào chúng thất bại.

**Tự kiểm tra:** dự đoán đã commit trước lần chạy đầu; bảng simulate đã chép vào báo cáo.

## 2:30–3:00 · Báo cáo và nộp

- `ARCHITECTURE.md` không còn `TODO`. Báo cáo `report/individual/<MSSV>_<HoTen>.md` không còn
  `<điền ...>`.
- Khởi động lại `day24 mock-server` không lỗi, chạy `day24 run --note "final"`: bài được chấm
  theo output của lần chạy cuối.
- `day24 package` rồi `day24 verify --mssv <MSSV>`: mọi mục PASS.
- Push, kiểm fork bằng cửa sổ ẩn danh, nộp link trên LMS trước **23:59 ngày 10/12/2026 (UTC+7)**.

**Sản phẩm:** `ARCHITECTURE.md`, báo cáo cá nhân, `submission/submission.zip`, link fork trên LMS.

**Cần hiểu:** từng quyết định thiết kế và từng dòng trong `workflow.py` (bạn phải giải thích được).

**Tự kiểm tra:** `day24 verify --mssv <MSSV>` mọi mục PASS; fork mở được trong cửa sổ ẩn danh.

Bài nâng cao (MCP Apps, AG-UI) làm sau buổi, trong cùng hạn nộp.
