# Báo cáo Day 26 · Track 3 · NguyenDucTrung · 2A202603423

Fork: https://github.com/NguyenDucTrung999/K5-L3-Track3-Day24-NguyenDucTrung-2A202603423-MCP-A2A-AI-Gateway
Commit cuối: xem `git log -1` trên nhánh `main`

## 0. Dự đoán (viết và commit TRƯỚC khi chạy thí nghiệm)

Commit dự đoán: `750867e` (commit trước các lần chạy `fault=0`, `fault=0.05`, `fault=0.2` trong `results/runs.csv`).

| Điều kiện | Dự đoán `retries` | Dự đoán `fallback_cases` | Vì sao |
|---|---|---|---|
| `fault=0` | `0` | `0` | Không có lỗi 503 được tiêm vào gateway nên mọi trong số ~377 lời gọi MCP đều thành công ngay ở lần thử đầu tiên (`attempt=1`), không cần retry và không có case nào bị fallback. |
| `fault=0.05` | `~18–22` | `0` | Với 377 requests và xác suất lỗi mỗi lần gọi $p = 0.05$, số lần lỗi lần đầu kỳ vọng là $377 \times 0.05 \approx 18.85$, cộng thêm $0.05^2$ cho lần retry thứ hai $\approx 19.8$ retries. Vì `RetryPolicy(max_attempts=3)`, xác suất một request thất bại cả 3 lần là $0.05^3 = 0.000125$, kỳ vọng $377 \times 0.000125 \approx 0.047$ case (< 1), nên `fallback_cases` dự đoán là 0. |
| `fault=0.2` | `~85–95` | `2–4` | Với $p = 0.2$ trên ~377 requests, số lần retry kỳ vọng là $377 \times (0.2 + 0.2^2) \approx 90.5$. Xác suất thất bại cả 3 lần là $0.2^3 = 0.008$, kỳ vọng $377 \times 0.008 \approx 3.0$ lần gọi hết retry (tức khoảng 2–4 `fallback_cases` hoặc degraded `insufficient_evidence` nếu xảy ra ở `get_order` / tool bắt buộc). |

Sau khi chạy: dự đoán nào sai, sai vì cơ chế gì?

- Ở `fault=0`: thực tế `retries = 0`, `fallback_cases = 0`, khớp hoàn toàn với dự đoán.
- Ở `fault=0.05`: thực tế `retries = 22`, `fallback_cases = 0`, nằm đúng trong khoảng dự đoán `18–22` và `0`.
- Ở `fault=0.2`: thực tế `retries = 85`, `failures = 4`, nhưng `fallback_cases = 0` (khác với dự đoán `2–4` `fallback_cases` ở cột CLI). Nguyên nhân là cơ chế xử lý lỗi trong `workflow.py`: thay vì dùng `gateway.call()` (ném `GatewayError` để CLI đếm vào `fallback_cases`), các agent dùng `gateway.try_call(...)` nên 4 lần hết retry (`failures = 4`) được agent tự hạ cấp mượt thành `insufficient_evidence` (`ORDER_NOT_FOUND` / `PAYMENTS_UNAVAILABLE` / `PAYMENT_OR_ITEM_MISSING`) mà không kích hoạt CLI fallback. Ngoài ra `requests` giảm từ 377 xuống 372 vì một số case dừng sớm khi tool trước thất bại.

## 1. Thí nghiệm độ bền

Số lấy từ `results/runs.csv` (cột `note`, `requests`, `server_calls`, `retries`, `failures`,
`fallback_cases`).

| `note` | `workflow_sha` | `requests` | `server_calls` | `retries` | `failures` | `fallback_cases` |
|---|---|---|---|---|---|---|
| `fault=0` | `d7b15ff6171e` | 377 | 377 | 0 | 0 | 0 |
| `fault=0.05` | `d7b15ff6171e` | 377 | 399 | 22 | 0 | 0 |
| `fault=0.2` | `d7b15ff6171e` | 372 | 457 | 85 | 4 | 0 |

Giải thích bằng số (nêu metric và điều kiện cho mọi so sánh):

- Retry che được lỗi tới mức `fault` nào? Tại điều kiện `fault=0.05`, `ResilientGateway` thực hiện `retries = 22` lần thử lại trên tổng số `requests = 377` và giữ được `failures = 0`, `fallback_cases = 0` (che được 100% lỗi tiêm). Tới `fault=0.2`, với `max_attempts = 3`, có `failures = 4` yêu cầu vượt quá 3 lần thử nên không che hết hoàn toàn.
- Vì sao `server_calls` lớn hơn `requests` khi có lỗi, và lớn hơn bao nhiêu? Mỗi lần `ResilientGateway` retry một lỗi transient, nó gửi thêm 1 request tới MCP server nhưng không tăng `requests` (vì `requests` đếm lời gọi logic của agent). Do đó `server_calls = requests + retries`: ở `fault=0.05` là `399 - 377 = 22` calls thêm (`+5.8%`, đúng bằng `retries = 22`); ở `fault=0.2` là `457 - 372 = 85` calls thêm (`+22.8%`, đúng bằng `retries = 85`).
- Case nào bị ảnh hưởng ở `fault=0.2`, và điều đó ảnh hưởng gì tới kết luận của case? Trong `failures = 4` ở `fault=0.2`, có 3 case bị hạ cấp xuống `insufficient_evidence` (`confidence = 0.2`, `recommended_refund_brl = 0.0`, `case_status = needs_investigation`): `L3A_MOCK_037` (`PAYMENTS_UNAVAILABLE`), `L3A_MOCK_043` (`PAYMENTS_UNAVAILABLE`), và `L3A_MOCK_069` (`PAYMENT_OR_ITEM_MISSING`). Nhờ `try_call`, các case này vẫn giữ lại được `evidence_refs` của `get_order`/`get_order_items` đã lấy thành công và ghi đủ trace `task_assigned` / `handoff`, nhưng mất khả năng kết luận nghiệp vụ thanh toán ở lần chạy đó.

## 2. Naive so với resilient (`day26 simulate`)

| `scenario` | `naive` | `naive calls` | `resilient` | `resilient calls` | `retry` | `dedup` | `llm` | `detail` |
|---|---|---|---|---|---|---|---|---|
| `happy_path` | OK | 4 | OK | 4 | 0 | 0 | - | |
| `transient_timeout` | CRASH | 2 | OK | 3 | 1 | 0 | - | `naive: TimeoutError: MCP tool get_payments timed out` |
| `server_503_twice` | CRASH | 1 | OK | 4 | 2 | 0 | - | `naive: RuntimeError: MCP tool get_order failed: 503 service unavailable` |
| `hung_call` | OK | 2 | OK | 3 | 1 | 0 | - | |
| `full_outage` | CRASH | 2 | FALLBACK | 4 | 2 | 0 | - | `transient -> insufficient_evidence` |
| `not_found` | CRASH | 1 | FALLBACK | 1 | 0 | 0 | - | `not_found -> insufficient_evidence` |
| `bad_response` | CRASH | 2 | FALLBACK | 2 | 0 | 0 | - | `invalid_response -> insufficient_evidence` |
| `duplicate_calls` | OK | 5 | OK | 2 | 0 | 3 | - | |
| `llm_primary_down` | CRASH | 1 | OK | 1 | 0 | 0 | `secondary` | `naive: LLMError: overloaded` |
| `llm_bad_json` | CRASH | 1 | OK | 1 | 0 | 0 | `secondary` | `naive: ValueError: no JSON object in response` |
| `llm_all_down` | CRASH | 1 | FALLBACK | 1 | 0 | 0 | `rule_fallback` | `LLM down -> rule` |

Một kịch bản naive crash hoặc gọi trùng, và cơ chế nào trong `resilience.py` sửa nó:
- Kịch bản `server_503_twice`: bản `naive` bị **CRASH** ngay ở lần gọi đầu tiên (`1 call`) vì gặp `RuntimeError: 503 service unavailable`. Trong `resilience.py`, hàm `classify()` nhận diện chuỗi `"503"` / `"unavailable"` trong `TRANSIENT_MARKERS` là `ErrorKind.TRANSIENT`, sau đó `_call_with_retry()` thực hiện retry với exponential backoff + jitter (`RetryPolicy(max_attempts=3)`), giúp case hoàn thành **OK** sau 2 lần retry (`4 calls`).
- Kịch bản `duplicate_calls`: bản `naive` gọi server 5 lần cho các request trùng lặp, còn `ResilientGateway` dùng `idempotency_key(case_id, tool_name, arguments)` và gộp `_inflight` + cache `_results` nên chỉ gọi server 2 lần (dedup 3 lần).

## 3. Phân tích 3 case

### 3.1 Một case `insufficient_evidence`: `L3A_MOCK_007`

- **Lời khách**: `"I paid for order 17730abfa8d9d28e57620c6e99043790 and never heard back. What happened?"` (`customer_id: null`).
- **Agent & tool**: `coordinator` giao `order-agent` (`LOOKUP_ORDER`) gọi `get_order(order_id="17730abfa8d9d28e57620c6e99043790")`. Server trả về `data.found = false`.
- **Evidence & kết luận**: Trích dẫn `evidence_ref` của chính bản ghi `found=false` (`ev_MOCK_E6TUOj0xiEq1keC_axn4PXgskcxPt2jy`). Kết luận `primary_issue = "insufficient_evidence"`, `case_status = "needs_investigation"`, `confidence = 0.2`, `recommended_refund_brl = 0.0`, `resolution_actions = ["ESCALATE_TO_MANUAL_REVIEW"]`.
- **Vì sao**: Đơn hàng không tồn tại trong hệ thống nên không thể xác minh thanh toán hay giao hàng; theo nguyên tắc không đoán dữ liệu, bản ghi `found=false` chính là bằng chứng cho sự vắng mặt.

### 3.2 Một case có `data_conflicts`: `L3A_MOCK_021`

- **Lời khách**: `"Order be8e82214fcaada34c6b645f54e20737 arrived 22 days late. I want compensation."`
- **Agent & tool**: `order-agent` gọi `get_order` và `get_order_items`; `shipment-agent` gọi `get_shipment`; `policy-agent` gọi `get_policy(topic="late_delivery")` và `get_policy(topic="data_sources")`.
- **Xung đột & kết luận**: Ngày giao trên `order.order_delivered_customer_date` khác với `shipment.delivered_at`. Theo `get_policy(topic="data_sources")`, dữ liệu hãng vận chuyển (`shipment`) là nguồn chuẩn nên hệ thống ghi `data_conflicts` (`field: "delivered_at"`, `sources: ["order", "shipment"]`, `selected_source: "shipment"`, `resolution_code: "PREFER_CARRIER_TRACKING"`). Kết luận `primary_issue = "late_delivery_logistics"`, `case_status = "action_required"`, `confidence = 0.88`, `responsible_parties = [{"party_type": "logistics_provider", "party_id": "carrier_loggi"}]`, hoàn `14.1` BRL (phí ship), trích dẫn 5 `evidence_ref` (`ev_MOCK_51ELejUYPOg3IdJiVhX4bb-StPJNFhq8`, `ev_MOCK_wfL6RkAZv7NtN2PScwdKWkDwaEhanjEj`, `ev_MOCK_IkBjmwtSkt1tvfaEt9mJtd0pwQpt2HPg`, `ev_MOCK_iTxoMMDRr_XoWcp7o-PnY46or2_bruzm`, `ev_MOCK__yzqLiWTXTlM5KhGE7yTSC5XKRO44JL5`).

### 3.3 Một case bạn làm sai hoặc không chắc: `L3A_MOCK_045` (và lỗi phân loại ban đầu ở `dev-v1`)

- **Vấn đề gặp phải ở bản `dev-v1`**: Trong lần chạy thử đầu tiên (`dev-v1`), 7 case khiếu nại thanh toán có cụm từ `"More than one charge ... Refund the extra"` hoặc `"Double charge ..."` (như `L3A_MOCK_017`, `L3A_MOCK_064`) bị `_classify_complaint_intent` nhận nhầm sang nhánh `refund` rồi rơi xuống nhánh `delivery`, dẫn đến kết luận sai `unsupported_claim` với lý do `DELIVERED_ON_OR_BEFORE_ESTIMATE` thay vì kiểm tra `get_payments`. Sau khi đảo thứ tự ưu tiên từ khoá payment lên trước và bổ sung `"double charge"`, `"more than one charge"`, nhóm này đã chuyển đúng thành `valid_split_payment` / `duplicate_charge`.
- **Trường hợp vẫn còn độ không chắc ở `L3A_MOCK_045`**: Khách nói `"I never received order 710f37eedfb2fb87e94a613ba119a086. Refund me now."`. Hệ thống gọi `get_order`, `get_order_items`, `get_shipment`, `get_policy("late_delivery")` và thấy đơn đã được đánh dấu `delivered` đúng hạn nên kết luận `unsupported_claim` (`no_action`, `confidence = 0.92`, trích dẫn 4 ref `ev_MOCK_M66FgJzMal4118w9Y2aV2TboC8Mx1NJf`, `ev_MOCK_vXn-b4heBM_aVAVXpypRiEAnXpkjGuth`, `ev_MOCK_wGrDief1ZzPQuC9ER3k7xDn9_5PA564m`, `ev_MOCK_6WalGjNCI_CvqnCPFJY5LvXrY-8SVDUu`). Tuy nhiên trong thực tế, "never received" dù trạng thái `delivered` có thể là giao nhầm địa chỉ/thất lạc sau bàn giao, cần thêm bằng chứng ký nhận (POD) chứ không chỉ dựa vào `delivered_at <= estimated_delivery_date`.

## 4. Giới hạn

Bài là **mô phỏng**. Với mỗi phần, nêu một hệ quả cụ thể cho kết luận của bạn:

| Phần mô phỏng | Hệ quả cho kết luận |
|---|---|
| Dữ liệu theo cấu trúc Olist, có tình huống được tiêm thêm | Các trường hợp `refund`, `duplicate_charge`, `overcharge` và `data_conflicts` là dữ liệu tổng hợp theo quy tắc cố định, nên không phản ánh đầy đủ các ngoại lệ phức tạp ngoài thực tế (hoàn tiền một phần nhiều lần, chargeback ngân hàng). |
| Lời khiếu nại sinh từ mẫu câu | Bộ phân loại rule-based đạt độ chính xác cao trên các mẫu câu tiếng Anh cố định của bộ đề, nhưng sẽ giảm độ tin cậy khi gặp tin nhắn tự do, đa ngôn ngữ, viết tắt hoặc chứa nhiều ý trái ngược. |
| Gateway chạy local, lỗi tiêm ngẫu nhiên theo `--fault-rate` | Lỗi tiêm độc lập theo xác suất Bernoulli ở từng call chưa mô phỏng được sự cố dây chuyền (correlated outage, rate limit theo cửa sổ thời gian hoặc độ trễ đuôi kéo dài của nhiều microservice thật). |
| Chấm bằng scorer so với đáp án có sẵn | Scorer đánh giá theo khung nhãn và dung sai định sẵn của bộ case, chưa đo được chất lượng giao tiếp với khách hàng hay chi phí vận hành thực tế của nhân viên CSKH khi xử lý các case `needs_investigation`. |

## 5. Ghi nhận hỗ trợ

- **Tài liệu đã đọc**: `README.md`, `docs/GUIDE.md`, `docs/mock-server.md`, `docs/resilience.md`, `RUBRIC.md`, `RULES.md`, `contracts/schemas/l3a-output-v2.schema.json`, `contracts/scoring/scoring-policy-v2.json`.
- **Công cụ AI đã dùng**: Trợ lý lập trình AI (Antigravity) hỗ trợ thiết kế cấu trúc multi-agent trong `src/student_agent/workflow.py`, rà soát schema/invariants, tổng hợp bảng số liệu thí nghiệm từ `results/runs.csv` và biên tập `ARCHITECTURE.md` cùng báo cáo cá nhân.
- **Trao đổi**: Không trao đổi bài hay chép dữ liệu/code từ học viên khác.

## 6. Bonus (nếu làm)

Không thực hiện phần bonus.
