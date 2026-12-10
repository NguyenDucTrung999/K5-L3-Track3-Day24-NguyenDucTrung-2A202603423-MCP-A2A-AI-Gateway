# Rubric Day 24 · K5 L3 · Track 3

Thang 100 điểm, bonus tối đa +10, tổng điểm tối đa 100.

| Phần | Điểm | Tiêu chí | Bằng chứng |
|---|---|---|---|
| **Kết quả chấm tự động** | 50 | Điểm scorer (0–100) của `submission/submission.zip` × 0,5 | `submission.zip` |
| | | Thành phần của scorer: đúng nghiệp vụ 45 %, chất lượng evidence 15 %, provenance theo audit 15 %, nhất quán giữa các field 10 %, đúng schema 5 %, confidence hợp lý 5 %, quy trình multi-agent trong trace 5 % | |
| **Thí nghiệm độ bền** | 20 | | `results/runs.csv`, báo cáo mục 0–2 |
| | 4 | Dự đoán được commit **trước** lần chạy đầu tiên của thí nghiệm, có cơ chế (vì sao); báo cáo đối chiếu và giải thích chỗ sai | lịch sử git, mục 0 |
| | 8 | Bảng 3 điều kiện `fault` ∈ {0; 0,05; 0,2}: `requests`, `server_calls`, `retries`, `failures`, `fallback_cases`, lấy đúng từ `runs.csv` | mục 1 |
| | 4 | Giải thích bằng số: retry che được lỗi tới đâu, lúc nào bắt đầu có fallback, vì sao `server_calls` > `requests` khi có lỗi | mục 1 |
| | 4 | Bảng `day24 simulate` (naive so với resilient), chỉ ra một kịch bản naive crash hoặc gọi trùng và cơ chế nào trong `resilience.py` sửa nó | mục 2 |
| **Thiết kế** | 10 | `ARCHITECTURE.md` đủ 7 mục, không còn `TODO`: quyền gọi tool của từng agent, điều kiện handoff, invariant của verifier, cách xử lý xung đột nguồn | `ARCHITECTURE.md` |
| **Báo cáo** | 20 | | `report/individual/<MSSV>_<HoTen>.md` |
| | 8 | Phân tích 3 case khó (một case `insufficient_evidence`, một case có `data_conflicts`, một case bạn làm sai hoặc không chắc): evidence nào, kết luận gì, vì sao | mục 3 |
| | 4 | Mọi so sánh nêu **metric** và **điều kiện**. Mỗi câu thiếu trừ 1, tối đa trừ 4 | toàn bài |
| | 6 | Mục giới hạn: nêu đủ 4 phần mô phỏng (dữ liệu, lời khiếu nại, gateway và lỗi tiêm, cách chấm), mỗi phần một hệ quả cụ thể cho kết luận | mục 4 |
| | 2 | Mục "Ghi nhận hỗ trợ": AI, tài liệu, người đã trao đổi | mục 5 |
| **Tổng phần bắt buộc** | **100** | | |

`day24 verify --mssv <MSSV>` phải không còn mục FAIL. Mục FAIL khiến phần tương ứng không được tính
cho tới khi sửa.

Coach có thể hỏi 2–3 câu, ví dụ:

- "Chỉ vào dòng quyết định `primary_issue` trong `solve_case`."
- "Case này vì sao là `insufficient_evidence` mà không phải `unsupported_claim`?"
- "Lỗi 503 đi qua những lớp nào trước khi thành fallback?"

Không giải thích được code của chính mình thì điểm phần tương ứng bị xét lại.

## Bonus (tối đa +10)

| Bonus | Điểm | Điều kiện |
|---|---|---|
| MCP Apps | +5 | Đạt các tiêu chí hoàn thành trong [đề](docs/advanced/01-mcp-apps.md); có test client in-process; ảnh chụp hoặc GIF UI trong báo cáo |
| AG-UI | +5 | Đạt các tiêu chí hoàn thành trong [đề](docs/advanced/02-ag-ui.md); có test thứ tự sự kiện; ảnh chụp hoặc GIF timeline và chat trong báo cáo |

Code bonus để trong thư mục `advanced/` của fork, có README ngắn cách chạy.

Bonus là điểm của bài lab, chấm theo sản phẩm nộp (code, test, báo cáo). Đây không phải điểm pitching hay phát biểu trên lớp.

## Trần điểm

Bài bị giới hạn ở **60 điểm** nếu một trong các điều sau xảy ra:

1. Số đo trong báo cáo không khớp `results/runs.csv` hoặc `submission.zip`.
2. Code đọc `mock-data/world.json`, `audit.jsonl` hay file khác của server thay vì gọi MCP.
3. `evidence_ref` bịa, chép từ người khác, hoặc sửa tay `outputs/`, `traces/`, `audit.jsonl`,
   `runs.csv`, `submission.zip`.
4. Sửa hoặc xoá `tests/`, `contracts/`, `src/evidence_mock/`, `verify.py`, `submission.py`,
   `results.py`, `cli.py` hay `scripts/`.
5. Dự đoán của thí nghiệm được commit sau lần chạy đầu tiên của thí nghiệm đó. Lần chạy thí
   nghiệm là lần `day24 run` có `--note "fault=..."`; các lần chạy khi viết code (ví dụ
   `--note "dev"`) không tính.
