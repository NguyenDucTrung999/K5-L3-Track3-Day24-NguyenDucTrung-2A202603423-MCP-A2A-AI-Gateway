# Architecture Record · Day 24 · Track 3

## 1. System overview

Hệ thống điều tra khiếu nại L3A sử dụng mô hình **Coordinator + Domain-Scoped Specialist Agents + Deterministic Verifier**, giao tiếp qua `ResilientGateway` tới MCP Evidence Gateway và ghi dấu vết quan sát được qua `TraceWriter`.

```text
inputs/<case_id>.json
   │
   ▼
Coordinator (workflow.py)
   ├── task_assigned ──► order-agent     ──► get_order, get_order_items, get_seller
   ├── task_assigned ──► payment-agent   ──► get_payments
   ├── task_assigned ──► shipment-agent  ──► get_shipment
   ├── task_assigned ──► refund-agent    ──► get_refunds
   └── task_assigned ──► policy-agent    ──► get_policy(topic)
          │
          ▼ (handoff + evidence_refs)
   Coordinator (tổng hợp draft output)
          │
          ▼
   Verifier (_verify_output) ──► verification_completed ──► outputs/<case_id>.json
```

Mọi dữ liệu nghiệp vụ đều được lấy qua MCP (`ResilientGateway`), không đọc trực tiếp file dữ liệu của server.

## 2. Agent ownership

| Actor | Input | Trách nhiệm | Output/handoff | Quyền gọi MCP tool |
| --- | --- | --- | --- | --- |
| `coordinator` | `case` (`case_id`, `customer_message`, `referenced_order_ids`) | Phân loại sơ bộ lời khiếu nại (`_classify_complaint_intent`), điều phối specialist theo nhánh nghiệp vụ, tổng hợp draft output | `task_assigned` tới specialist; `case_received` / `case_finalized` (CLI) | Không gọi MCP tool |
| `order-agent` | `order_id`, `seller_id` | Kiểm tra sự tồn tại và trạng thái đơn hàng, danh sách item, thông tin seller (khi đơn `unavailable`) | `ORDER_FOUND` / `ORDER_NOT_FOUND` / `ITEMS_FOUND` / `SELLER_FOUND` | `get_order`, `get_order_items`, `get_seller` |
| `payment-agent` | `order_id` | Lấy danh sách payment, tính tổng `captured`, phát hiện `duplicate_capture` hoặc `payment_mismatch` | `PAYMENTS_FOUND` / `PAYMENTS_NOT_FOUND` / `PAYMENTS_UNAVAILABLE` | `get_payments` |
| `shipment-agent` | `order_id` | Lấy thông tin vận chuyển, thời điểm bàn giao `handed_to_carrier_at`, ngày giao `delivered_at` | `SHIPMENT_FOUND` / `SHIPMENT_NOT_FOUND` / `SHIPMENT_UNAVAILABLE` | `get_shipment` |
| `refund-agent` | `order_id` | Kiểm tra các bản ghi hoàn tiền hiện có (`pending`, `failed`) | `REFUNDS_FOUND` / `REFUNDS_NOT_FOUND` / `REFUNDS_UNAVAILABLE` | `get_refunds` |
| `policy-agent` | `topic` (`refund`, `refund_sla`, `payments`, `late_delivery`, `data_sources`) | Truy vấn luật nghiệp vụ chính thức và phát sự kiện `policy_decided` | `POLICY_LOADED` / `POLICY_UNAVAILABLE` | `get_policy` |
| `verifier` | Draft output + `CaseTraceHelper.owned_refs` | Kiểm tra toàn bộ invariant trước khi chốt kết quả | `verification_completed` (`PASS` hoặc `ADJUSTED_*`) | Không gọi MCP tool |

## 3. Giao tiếp giữa các agent

- **Correlation theo `case_id`**: Mọi event trong `TraceWriter` và mọi lời gọi `ResilientGateway.try_call(..., case_id=cid)` đều gắn `case_id`. `ResilientGateway.forget_case(case_id)` xoá cache khi kết thúc case để không rò rỉ dữ liệu giữa các case.
- **Message envelope & handoff**:
  - `coordinator` phát `task_assigned(actor="coordinator", target=<agent>, decision_code=<CODE>)` trước khi gọi tool.
  - Specialist chỉ trả về dữ liệu có cấu trúc từ MCP cho `coordinator` và phát `handoff(actor=<agent>, target="coordinator", decision_code=<CODE>)`.
  - Điều kiện handoff: mọi nhánh đều có đường thoát xác định (`*_FOUND`, `*_NOT_FOUND`, hoặc `*_UNAVAILABLE` khi `ToolOutcome.ok == False`).
- **Tránh vòng lặp & timeout**: Luồng điều phối là DAG tuyến tính (không cho specialist tự gọi chéo nhau hoặc lặp lại vô hạn). Mỗi lời gọi MCP chịu giới hạn `RetryPolicy(max_attempts=3, call_timeout=60.0)`.
- **Bảo mật trace**: Chỉ ghi `event_type`, `actor`, `target`, `decision_code`, `tool_name`, `evidence_refs`; không ghi `customer_message`, prompt hay chain-of-thought.

## 4. Evidence lifecycle

1. **Thu thập & kiểm chứng**: `mcp_gateway.py` kiểm tra response từ server theo schema `mcp-evidence-response-v1.schema.json`.
2. **Tiêu thụ & lưu vết**: Khi `gateway.try_call(...)` trả `ToolOutcome(ok=True, evidence=...)`, `CaseTraceHelper.consume()` lưu `evidence_ref` vào `owned_refs` (riêng cho từng `case_id`) và emit `tool_result_consumed(actor, tool_name, evidence_refs=[ref])`.
3. **Trích dẫn**: Ngay cả kết quả `found=false` (ví dụ `get_order` không tìm thấy đơn) cũng được lưu `evidence_ref` và trích dẫn vào `evidence_refs` của output `insufficient_evidence` làm bằng chứng của sự vắng mặt.
4. **Cách ly giữa các case**: `idempotency_key` băm cả `case_id`, và `forget_case(case_id)` xoá cache sau mỗi case nên `evidence_ref` không bao giờ bị tái sử dụng giữa các case.

## 5. Failure policy

| Failure | Retry? | Fallback | Trace event/code |
| --- | --- | --- | --- |
| MCP timeout / 5xx / 429 | Có: tối đa 3 lần, exponential backoff + jitter, `call_timeout` 60s (`resilience.py`) | `try_call` trả `ToolOutcome(ok=False, error_kind=TRANSIENT)`; agent hạ cấp về `insufficient_evidence` (`needs_investigation`, confidence `0.2`, refund `0.0`) giữ nguyên các ref đã nhận | `handoff` (`*_UNAVAILABLE`), `verification_completed` (`PASS`) |
| Not found | Không: cache âm theo idempotency key | `found=false` được trích dẫn làm bằng chứng cho `insufficient_evidence` (`ORDER_NOT_FOUND`) | `tool_result_consumed`, `handoff` (`*_NOT_FOUND`) |
| Response sai evidence contract | Không | `ToolOutcome(ok=False, error_kind=INVALID_RESPONSE)`, không dùng dữ liệu hỏng | `handoff` (`*_UNAVAILABLE`), `verification_completed` |
| LLM lỗi / timeout / JSON hỏng | Failover qua provider kế tiếp, circuit breaker (`llm_gateway.py`) | Hệ thống dùng rule-based `_classify_complaint_intent` làm fallback xác định | Không trace prompt |
| Source conflict | Không | Khi `order.order_delivered_customer_date` khác `shipment.delivered_at` (theo ngày lịch), `policy-agent` gọi `get_policy(topic="data_sources")`, chọn `shipment` làm nguồn chuẩn và ghi bản ghi vào `data_conflicts` (`resolution_code="PREFER_CARRIER_TRACKING"`) | `policy_decided` (`RESOLVE_DELIVERY_DATE_CONFLICT`) |
| Invalid specialist result | Không | `_verify_output` phát hiện và sửa/hạ cấp (cắt ref không thuộc case, cân bằng tổng refund, ép `no_action` về 0 BRL, giới hạn confidence) | `verification_completed` (`ADJUSTED_*`) |

Kiểm thử offline: `day24 simulate` và `pytest` (xem `docs/resilience.md`).

## 6. Verification invariants

Trước khi finalize, `_verify_output()` kiểm tra 7 bất biến:
1. **Schema**: Output tuân thủ `contracts/schemas/l3a-output-v2.schema.json` (được `cli.py` và `day24 validate` kiểm lại).
2. **Evidence ownership**: Mọi `evidence_ref` trong `output["evidence_refs"]` phải nằm trong `tracker.owned_refs` của đúng case đó; ref ngoài phạm vi bị loại bỏ.
3. **Money totals**: `recommended_refund_brl` bằng tổng `refund_lines[].amount_brl` (làm tròn 2 chữ số thập phân).
4. **Status / refund / action consistency**: `case_status == "no_action"` buộc `recommended_refund_brl == 0.0` và `refund_lines == []`; `case_status == "action_required"` phải có ít nhất 1 `resolution_actions`.
5. **Insufficient evidence guard**: `primary_issue == "insufficient_evidence"` buộc `case_status == "needs_investigation"`, `confidence <= 0.3`, refund `0.0`.
6. **Deduplication & bounds**: Loại trùng `resolution_actions` (tối đa 8) và các tập ID trong `affected_entities` (tối đa 20).
7. **Confidence bounds**: `confidence` được kẹp trong đoạn `[0.0, 1.0]`.

## 7. Reproducibility

- **Workflow mode**: Rule-based deterministic (`LLM_PROVIDER=` để trống trong `.env`), không phụ thuộc ngẫu nhiên trong `solve_case`.
- **Dependencies**: Khai báo và pin phiên bản trong `pyproject.toml` (`httpx2>=2,<3`, `jsonschema[format]>=4.25,<5`, `mcp>=2,<3`, `python-dotenv>=1.1,<2`), chạy trong `.venv` Python 3.14.
- **Gateway & Concurrency**: Chạy tuần tự từng case qua `day24 run` (concurrency = 1), `RetryPolicy(max_attempts=3, base_delay=0.5, max_delay=8.0, jitter=0.25, call_timeout=60.0)`.
- **Lệnh tái lập**:
  1. `day24 mock-server` (hoặc `--fault-rate 0.05` / `0.2` cho thí nghiệm)
  2. `day24 run --note "final"`
  3. `day24 validate && day24 package && day24 verify --mssv 2A202603423`
