# Độ bền của hệ thống: idempotency, retry, fallback, LLM gateway

Tài liệu này mô tả các cơ chế có sẵn trong `src/student_agent/` và cách kiểm thử chúng
**trước khi triển khai** (giả lập offline, không cần key hay input) và **sau khi triển khai**
(chạy với MCP Evidence Gateway: `day24 mock-server`).

## 1. Các cơ chế

| Cơ chế | File | Hành vi |
| --- | --- | --- |
| Idempotency key | `resilience.py` | `idempotency_key(case_id, tool, args)` là SHA-256 của request dạng chuẩn. Cùng key thì **chỉ gọi server 1 lần**: kết quả được cache, các lời gọi song song dùng chung 1 lời gọi đang chạy. `case_id` nằm trong key nên evidence không bao giờ dùng chéo case. `forget_case()` xoá cache khi xong case. |
| Retry | `resilience.py` | Chỉ retry lỗi **transient** (timeout, mạng, 5xx, 429, "unavailable"). Exponential backoff + jitter, tối đa `max_attempts` (mặc định 3), mỗi lần gọi có `call_timeout` (60s). Lỗi `not_found` / `invalid_request` **không retry** và được cache âm. Lỗi lập trình (`TypeError`, ...) không bị nuốt. |
| Fallback | `fallback.py`, `cli.py` | Một case gặp `GatewayError` không làm dừng 99 case còn lại: CLI ghi output `insufficient_evidence` / `needs_investigation`, confidence 0.2, hoàn 0 BRL, **không bịa evidence**, và emit `verification_completed` với `decision_code=FALLBACK_...`. Agent muốn tự xử lý thì dùng `gateway.try_call(...)` (trả `ToolOutcome`, không raise). |
| LLM gateway | `llm_gateway.py` | Danh sách provider theo thứ tự ưu tiên; timeout mỗi lời gọi; `validate` (ví dụ `json_object_validator`) coi câu trả lời hỏng là lỗi; failover sang provider kế tiếp; circuit breaker (lỗi liên tiếp ≥ ngưỡng thì bỏ qua provider trong `cooldown` giây, sau đó cho 1 request thử lại); cache theo key; cuối cùng là **rule fallback bắt buộc**. Câu trả lời fallback không được cache. |

### Vì sao idempotency nằm ở client?

MCP server không nhận idempotency key, và **mỗi lần gọi đều bị audit và sinh `evidence_ref` mới**.
Retry sau timeout có thể khiến server ghi một lần gọi mà client không nhận được kết quả. Điều đó
vô hại vì ref đó không bao giờ được trích dẫn, nhưng vẫn tính vào số lần gọi (L3B có chấm
efficiency). Vì vậy cache theo key và gộp các lời gọi song song là cách giảm số lần gọi thừa.

### Cấu hình LLM (không bắt buộc)

```bash
pip install -e ".[llm]"
ant auth login                      # hoặc đặt ANTHROPIC_API_KEY
```

```dotenv
LLM_PROVIDER=anthropic              # bỏ trống = chỉ dùng luật (rules-only)
LLM_MODEL=claude-opus-5-5           # provider chính
LLM_SECONDARY_MODEL=                # tuỳ chọn: model dự phòng cho failover
LLM_TIMEOUT_SECONDS=120
```

Dùng trong `solve_case`:

```python
from .llm_gateway import build_llm_gateway_from_env, json_object_validator

llm = build_llm_gateway_from_env()          # tạo 1 lần, dùng cho mọi case
result = await llm.complete(
    system="Classify the complaint. Reply with one JSON object.",
    prompt=case["customer_message"],         # chỉ đưa dữ liệu của case này
    validate=json_object_validator("claimed_issue"),
    fallback=lambda: {"claimed_issue": classify_by_keywords(case)},
)
# result.parsed, result.provider ("anthropic:..." hoặc "rule_fallback")
```

LLM chỉ nên dùng để **đọc lời khiếu nại**. Kết luận nghiệp vụ (số tiền, trách nhiệm) phải dựa
trên MCP evidence và luật xác định. Không ghi prompt hay output của LLM vào trace.

## 2. Trước khi triển khai: giả lập offline

Không cần `.env`, input hay mạng:

```bash
day24 simulate      # bảng so sánh naive vs resilient
pytest -q           # gồm cả ma trận before/after và mock server
```

`simulation.py` có `SimulatedEvidenceGateway` (cùng interface và cùng kiểu lỗi với Evidence Gateway)
và `FakeLLMProvider`. Mỗi kịch bản (scenario) chạy 2 lần: **naive** là cách starter kit đang làm
(gọi gateway trực tiếp), **resilient** là cách có đủ các cơ chế ở trên.

| Kịch bản | Naive (trước) | Resilient (sau) |
| --- | --- | --- |
| `happy_path` | OK, 4 lần gọi | OK, 4 lần gọi |
| `transient_timeout` | **CRASH** | OK (1 lần retry) |
| `server_503_twice` | **CRASH** | OK (2 lần retry) |
| `hung_call` | OK nhưng chờ hết thời gian treo | Cắt bởi `call_timeout` rồi retry |
| `full_outage` | **CRASH** cả lần chạy | FALLBACK `insufficient_evidence` |
| `not_found` | **CRASH** | FALLBACK, chỉ gọi 1 lần, không retry |
| `bad_response` | **CRASH** | FALLBACK `invalid_response` |
| `duplicate_calls` | 5 lần gọi server | 2 lần gọi server (dedup 3) |
| `llm_primary_down` | **CRASH** | OK qua provider phụ |
| `llm_bad_json` | **CRASH** | OK qua provider phụ |
| `llm_all_down` | **CRASH** | FALLBACK về luật |

Tool trong bộ giả lập (`get_order`, `get_payments`, ...) chỉ dùng để test. Tên tool của server phải
lấy bằng `day24 mcp-tools`. Evidence giả lập có tiền tố `ev_SIM_`, và `day24 package` sẽ từ chối
nếu ref này lọt vào output hoặc trace.

## 3. Sau khi triển khai: chạy với Evidence Gateway

1. Chạy `day24 mock-server --fault-rate 0.05` ở một terminal, rồi `day24 mcp-tools` để lấy tên tool.
2. Chạy thử 1 lần, rồi đọc thông báo lỗi trong stderr (dòng `FALLBACK <case>: ...`). Cập
   nhật `TRANSIENT_MARKERS` / `NOT_FOUND_MARKERS` trong `resilience.py` cho khớp, và ghi chuỗi
   lỗi đó vào mục 5 (Failure policy) của `ARCHITECTURE.md`. Không sửa `tests/`.
3. `day24 run`: cuối lần chạy, CLI in ra:
   ```text
   MCP stats: {"requests": ..., "server_calls": ..., "cache_hits": ..., "inflight_joins": ..., "retries": ..., "failures": {...}}
   Fallback cases: N [...]
   ```
   Cách đọc:
   - `server_calls` < `requests` nghĩa là idempotency đang có tác dụng.
   - `retries` cao nghĩa là server không ổn định: tăng `base_delay` hoặc giảm số case chạy song song.
   - `Fallback cases` > 0: xem lại từng case. Fallback giữ cho lần chạy không chết, nhưng case
     thiếu evidence bắt buộc vẫn có thể bị 0 điểm.
4. `day24 validate`, rồi `day24 package`.

## 4. Giới hạn đã biết

- Cache nằm trong bộ nhớ: chạy lại `day24 run` sẽ gọi lại server (CLI xoá output và trace cũ).
- Phân loại lỗi dựa trên chuỗi thông báo, chưa dựa trên mã lỗi có cấu trúc.
- Fallback do CLI tạo không có các event `task_assigned` / `handoff`, nên điểm workflow của case
  đó sẽ thấp. Tốt hơn là để agent dùng `try_call` và tự hạ cấp kết luận.
