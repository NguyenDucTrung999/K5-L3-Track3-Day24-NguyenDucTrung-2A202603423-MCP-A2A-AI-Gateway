# Hướng dẫn làm bài · Day 24 · Track 3

Tài liệu này đi từ đề bài tới một `solve_case` chạy được. Đọc phần
[Kiến trúc hệ thống](../README.md#kiến-trúc-hệ-thống) trong README trước để có bức tranh chung.

## 1. Bạn nhận gì, trả gì

**Đầu vào** của mỗi case (`inputs/L3A_MOCK_001.json`):

```json
{
  "case_id": "L3A_MOCK_001",
  "channel": "chat",
  "received_at": "2018-04-29T08:00:00Z",
  "customer_id": "cc667e97...",
  "referenced_order_ids": ["959f3a51..."],
  "customer_message": "My order 959f3a51... was canceled but I was still charged R$ 67.11. Please refund me."
}
```

Lời khách chỉ là **lời khai**: số ngày trễ, số tiền, "bị trừ hai lần" có thể sai hoặc phóng đại.
Mọi kết luận phải dựa trên evidence lấy qua MCP.

**Đầu ra** là một dict theo `contracts/schemas/l3a-output-v2.schema.json`. Khung:

```json
{
  "schema_version": "day24-l3a-output-v2",
  "case_id": "L3A_MOCK_030",
  "assessment": {"primary_issue": "<1 trong 11 loại>", "case_status": "action_required | no_action | needs_investigation", "confidence": 0.0},
  "affected_entities": {"order_ids": [], "item_ids": [], "seller_ids": [], "payment_references": [], "shipment_ids": []},
  "root_cause_analysis": {
    "ranked_causes": [{"cause_code": "<MÃ_IN_HOA>", "rank": 1}],
    "responsible_parties": [{"party_type": "seller | platform | logistics_provider | payment_provider | customer | unknown", "party_id": null}]
  },
  "evidence_refs": ["ev_MOCK_..."],
  "data_conflicts": [],
  "financial_resolution": {
    "currency": "BRL",
    "recommended_refund_brl": 0.0,
    "refund_lines": [{"reason_code": "<MÃ>", "amount_brl": 0.0, "entity_id": "<order_id | payment_reference | refund_id>"}]
  },
  "resolution_actions": ["<MÃ_HÀNH_ĐỘNG>"]
}
```

`day24 validate` báo ngay field nào sai schema.

## 2. Mười một loại vấn đề

| `primary_issue` | Nghĩa | Evidence cần xem | `get_policy(topic)` |
|---|---|---|---|
| `canceled_order_paid` | Đơn đã huỷ nhưng tiền đã bị trừ | order (trạng thái), payment | `refund` |
| `unavailable_order_paid` | Hàng hết, đơn không giao được, tiền đã bị trừ | order, item, payment (seller nếu có item) | `refund` |
| `late_delivery_seller` | Giao trễ vì seller bàn giao cho hãng vận chuyển muộn | order, item (`shipping_limit_date`), shipment | `late_delivery` |
| `late_delivery_logistics` | Giao trễ dù seller bàn giao đúng hạn | order, item, shipment | `late_delivery` |
| `valid_split_payment` | Nhiều lần trừ tiền nhưng hợp lệ (trả nhiều phần) | payment, item | `payments` |
| `payment_mismatch` | Tổng tiền trừ lớn hơn tiền hàng + phí ship | payment, item | `payments` |
| `duplicate_charge` | Hai lần capture trùng (cùng authorization, cùng số tiền) | payment | `payments` |
| `refund_pending` | Đang hoàn tiền, còn trong hạn xử lý | refund | `refund_sla` |
| `refund_failed` | Hoàn tiền bị lỗi phía cổng thanh toán | refund | `refund_sla` |
| `unsupported_claim` | Dữ liệu mâu thuẫn với lời khách (ví dụ khách nói trễ nhưng giao đúng hạn) | order, shipment | `late_delivery` |
| `insufficient_evidence` | Không đủ evidence để kết luận (ví dụ đơn không tồn tại) | evidence `found=false` | |

Số tiền hoàn, bên chịu trách nhiệm và hành động lấy theo **nội dung `get_policy`**, không đoán. Các
cặp dễ nhầm:

- `valid_split_payment` / `duplicate_charge` / `payment_mismatch`: cả ba đều "nhiều lần trừ tiền".
  So tổng các lần capture với tiền hàng + phí ship, và xem `authorization_id`.
- `late_delivery_seller` / `late_delivery_logistics` (chỉ xét khi đơn đã trễ): so **thời điểm**
  `handed_to_carrier_at` với `shipping_limit_date` muộn nhất của các item, tính cả ngày **và giờ**.
  Bàn giao sau thời điểm đó, kể cả cùng ngày nhưng muộn giờ, là lỗi seller; ngược lại là lỗi hãng
  vận chuyển.
- `unsupported_claim` / `insufficient_evidence`: cái trước là **có** evidence và evidence nói ngược
  lời khách; cái sau là **không có** evidence để kết luận.
- Đơn có giao trễ tới khách hay không thì tính theo **ngày lịch**: so ngày của `delivered_at` với
  ngày của `estimated_delivery_date`, không so giờ. Quy tắc ngày lịch này không áp cho mốc bàn
  giao ở trên.
- `unavailable_order_paid`: đơn loại này thường trả `items: []`, nên không có `seller_id`. Khi đó
  để `seller_ids` rỗng, không gọi `get_seller` với id đoán; kết quả `items: []` vẫn là evidence
  trích dẫn được.

## 3. Xung đột nguồn dữ liệu

Hai nguồn có thể lệch nhau, ví dụ `order.delivered_at` khác `shipment.delivered_at`. Khi đó:

1. hỏi `get_policy(topic="data_sources")` xem nguồn nào được tin;
2. dùng nguồn đó để kết luận;
3. ghi vào `data_conflicts`: `field`, `sources`, `selected_source`, `resolution_code`.

## 4. Khung `solve_case`

Đây là khung tổ chức, không phải lời giải. Bạn tự quyết cách chia agent, miễn trace thể hiện được.

```python
async def solve_case(case, gateway, trace):
    cid = case["case_id"]
    order_id = case["referenced_order_ids"][0] if case["referenced_order_ids"] else None

    def assign(agent, code):
        trace.emit(case_id=cid, event_type="task_assigned", actor="coordinator",
                   target=agent, decision_code=code)

    def consumed(agent, tool, evidence):
        trace.emit(case_id=cid, event_type="tool_result_consumed", actor=agent,
                   tool_name=tool, evidence_refs=[evidence["evidence_ref"]])

    def handoff(agent, code):
        trace.emit(case_id=cid, event_type="handoff", actor=agent,
                   target="coordinator", decision_code=code)

    # 1. Order agent
    assign("order-agent", "LOOKUP_ORDER")
    order = await gateway.call("get_order", case_id=cid, order_id=order_id)
    consumed("order-agent", "get_order", order)
    if not order["data"].get("found", True):
        ...  # bằng chứng vắng mặt → insufficient_evidence, trích dẫn chính ref này
    handoff("order-agent", "ORDER_FOUND")

    # 2. Đoán loại vấn đề từ lời khách, giao cho agent chuyên trách (payment, shipment, refund)
    # 3. Policy agent: get_policy(topic) cho loại vấn đề
    # 4. Ghép output, rồi verifier kiểm (mục 6), emit verification_completed
    ...
```

Hai cách gọi gateway:

- `await gateway.call(...)`: lỗi không cứu được thì raise `GatewayError`, CLI ghi fallback cho cả
  case;
- `await gateway.try_call(...)`: trả `ToolOutcome(ok, evidence, kind, ...)`, agent tự hạ cấp kết
  luận (`needs_investigation`, confidence thấp) thay vì bỏ cả case.

Dùng LLM để đọc lời khách là tuỳ chọn. Bộ luật (regex, từ khoá) đủ để làm bài; nếu dùng LLM thì
phải qua `llm_gateway.py` và luôn có rule fallback ([resilience.md](resilience.md)).

## 5. Trace

CLI tự ghi `case_received` (đầu) và `case_finalized` (cuối). Bạn ghi phần giữa:

| `event_type` | Ai ghi | Khi nào | Field nên có |
|---|---|---|---|
| `task_assigned` | coordinator | giao việc cho agent | `target`, `decision_code` |
| `tool_result_consumed` | agent | **dùng** một evidence để suy luận | `tool_name`, `evidence_refs` |
| `handoff` | agent | trả kết quả về coordinator | `target`, `decision_code` |
| `policy_decided` | policy agent (tuỳ chọn) | áp một luật | `decision_code`, `evidence_refs` |
| `verification_completed` | verifier | kiểm xong | `decision_code` (`PASS`/lý do), `evidence_refs` |

Không ghi prompt, nội dung suy luận hay dữ liệu cá nhân vào trace. Mỗi ref trong
`evidence_refs` của output nên xuất hiện ở một `tool_result_consumed`.

## 6. Verifier: kiểm gì trước khi chốt

- tổng `refund_lines[].amount_brl` bằng `recommended_refund_brl` (làm tròn 2 chữ số);
- `case_status = no_action` thì không có tiền hoàn; `action_required` thì có hành động;
- mọi `evidence_ref` trong output là ref thật nhận từ gateway **trong case này**;
- entity trong `affected_entities` khớp evidence (đúng order, đúng payment reference);
- `primary_issue = insufficient_evidence` đi với confidence thấp, không có tiền hoàn;
- `confidence` trong [0, 1] và phản ánh mức chắc chắn thật.

Kiểm không qua thì **hạ cấp** kết luận, không cố "sửa" cho đẹp.

## 7. Cách làm từng vòng

1. Viết order agent + nhánh `insufficient_evidence`, chạy `day24 run --note "dev"`,
   `day24 validate`.
2. Thêm payment agent (3 loại thanh toán), chạy lại.
3. Thêm refund, shipment, policy; thêm `data_conflicts`.
4. Thêm verifier. Mở vài file trong `outputs/` và `traces/` so với lời khách.
5. Chỉ khi đã ổn mới làm thí nghiệm độ bền (README Bước 3).

Cả 100 case chạy trong khoảng 5–20 giây với server local không lỗi, nên cứ chạy lại toàn bộ sau
mỗi thay đổi. Với `--fault-rate 0.2`, một lần chạy mất khoảng 1,5 phút vì retry có backoff: đó là
bình thường, không phải bị treo.
Mỗi lần chạy được ghi vào `results/runs.csv`; ghi `--note` để sau này biết lần đó thử gì. Khi
đang viết code, dùng `--note "dev"`; chỉ dùng `--note "fault=..."` cho thí nghiệm độ bền, sau khi
đã commit dự đoán.

## 8. Lỗi hay gặp khi viết `solve_case`

| Hiện tượng | Nguyên nhân thường gặp |
|---|---|
| Nhiều case `FALLBACK ...` với `outside the scope of case` | gọi tool với `case_id` hay entity của case khác, hoặc id lấy sai từ lời khách; dùng `referenced_order_ids` |
| Output trích ref nhưng trace không có `tool_result_consumed` cho ref đó | quên emit khi agent dùng evidence; điểm quy trình (workflow) bị thấp |
| Kết luận theo đúng lời khách nhưng sai | tin số liệu khách nói thay vì evidence |
| Trùng/thu thừa bị nhầm với trả nhiều phần | không so tổng capture với tiền hàng + phí ship |
