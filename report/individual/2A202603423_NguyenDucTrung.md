# Báo cáo Day 26 · Track 3 · NguyenDucTrung · 2A202603423

Fork: https://github.com/NguyenDucTrung999/K5-L3-Track3-Day24-NguyenDucTrung-2A202603423-MCP-A2A-AI-Gateway
Commit cuối: <điền mã commit sau khi hoàn tất>

## 0. Dự đoán (viết và commit TRƯỚC khi chạy thí nghiệm)

Commit dự đoán: sẽ đối chiếu qua `git log` (commit trước mốc thời gian chạy `fault=0` trong `results/runs.csv`).

| Điều kiện | Dự đoán `retries` | Dự đoán `fallback_cases` | Vì sao |
|---|---|---|---|
| `fault=0` | `0` | `0` | Không có lỗi 503 được tiêm vào gateway nên mọi trong số ~377 lời gọi MCP đều thành công ngay ở lần thử đầu tiên (`attempt=1`), không cần retry và không có case nào bị fallback. |
| `fault=0.05` | `~18–22` | `0` | Với 377 requests và xác suất lỗi mỗi lần gọi $p = 0.05$, số lần lỗi lần đầu kỳ vọng là $377 \times 0.05 \approx 18.85$, cộng thêm $0.05^2$ cho lần retry thứ hai $\approx 19.8$ retries. Vì `RetryPolicy(max_attempts=3)`, xác suất một request thất bại cả 3 lần là $0.05^3 = 0.000125$, kỳ vọng $377 \times 0.000125 \approx 0.047$ case (< 1), nên `fallback_cases` dự đoán là 0. |
| `fault=0.2` | `~85–95` | `2–4` | Với $p = 0.2$ trên ~377 requests, số lần retry kỳ vọng là $377 \times (0.2 + 0.2^2) \approx 90.5$. Xác suất thất bại cả 3 lần là $0.2^3 = 0.008$, kỳ vọng $377 \times 0.008 \approx 3.0$ lần gọi hết retry (tức khoảng 2–4 `fallback_cases` hoặc degraded `insufficient_evidence` nếu xảy ra ở `get_order` / tool bắt buộc). |

Sau khi chạy: dự đoán nào sai, sai vì cơ chế gì?

<điền đối chiếu sau khi chạy 3 điều kiện>

## 1. Thí nghiệm độ bền

Số lấy từ `results/runs.csv` (cột `note`, `requests`, `server_calls`, `retries`, `failures`,
`fallback_cases`).

| `note` | `workflow_sha` | `requests` | `server_calls` | `retries` | `failures` | `fallback_cases` |
|---|---|---|---|---|---|---|
| `fault=0` | <điền> | <điền> | <điền> | <điền> | <điền> | <điền> |
| `fault=0.05` | <điền> | <điền> | <điền> | <điền> | <điền> | <điền> |
| `fault=0.2` | <điền> | <điền> | <điền> | <điền> | <điền> | <điền> |

Giải thích bằng số (nêu metric và điều kiện cho mọi so sánh):

- Retry che được lỗi tới mức `fault` nào? <điền>
- Vì sao `server_calls` lớn hơn `requests` khi có lỗi, và lớn hơn bao nhiêu? <điền>
- Case nào bị fallback ở `fault=0.2`, và điều đó ảnh hưởng gì tới kết luận của case? <điền>

## 2. Naive so với resilient (`day26 simulate`)

<điền bảng kết quả `day26 simulate`>

Một kịch bản naive crash hoặc gọi trùng, và cơ chế nào trong `resilience.py` sửa nó: <điền>

## 3. Phân tích 3 case

Mỗi case: lời khách nói gì, agent nào gọi tool nào, `evidence_ref` nào, kết luận và confidence.

### 3.1 Một case `insufficient_evidence`

<điền case_id và phân tích>

### 3.2 Một case có `data_conflicts`

<điền case_id và phân tích>

### 3.3 Một case bạn làm sai hoặc không chắc

<điền case_id, vì sao sai hoặc không chắc, sẽ sửa thế nào>

## 4. Giới hạn

Bài là **mô phỏng**. Với mỗi phần, nêu một hệ quả cụ thể cho kết luận của bạn:

| Phần mô phỏng | Hệ quả cho kết luận |
|---|---|
| Dữ liệu theo cấu trúc Olist, có tình huống được tiêm thêm | <điền> |
| Lời khiếu nại sinh từ mẫu câu | <điền> |
| Gateway chạy local, lỗi tiêm ngẫu nhiên theo `--fault-rate` | <điền> |
| Chấm bằng scorer so với đáp án có sẵn | <điền> |

## 5. Ghi nhận hỗ trợ

AI đã dùng (công cụ, cho phần nào), tài liệu đã đọc, người đã trao đổi:

<điền>

## 6. Bonus (nếu làm)

<điền: bài nào, thư mục `advanced/...`, cách chạy, ảnh chụp hoặc GIF, test>
