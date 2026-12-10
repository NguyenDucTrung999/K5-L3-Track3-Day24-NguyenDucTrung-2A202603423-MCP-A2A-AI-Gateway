# Quy tắc Day 24 · K5 L3 · Track 3

## Bài cá nhân

- Mỗi học viên một fork, một báo cáo, một `MCP_API_KEY` bắt đầu bằng MSSV của mình.
- Chỉ nộp số đo do code của chính bạn sinh ra. Không chép `outputs/`, `results/runs.csv`,
  `submission.zip` hay báo cáo của người khác.

## Dùng AI

- Dùng AI theo thông báo của Key Coach. Ghi lại phần hỗ trợ đã dùng ở mục "Ghi nhận hỗ trợ" của
  báo cáo.
- Bạn phải giải thích được mọi dòng trong `workflow.py`.

## Hợp tác và sao chép

- Trao đổi ý tưởng với bạn học theo thông báo của Key Coach, nhưng code, số đo và báo cáo là của riêng bạn.
- Không chép `outputs/`, `results/runs.csv`, `submission.zip` hay báo cáo của người khác.

## Được sửa / không được sửa

| Được sửa | Không được sửa |
|---|---|
| `src/student_agent/workflow.py` và module mới bạn thêm vào `src/student_agent/` | `tests/`, `contracts/`, `src/evidence_mock/` |
| `src/student_agent/resilience.py`: chỉ `TRANSIENT_MARKERS`, `NOT_FOUND_MARKERS`, `RetryPolicy` | `src/student_agent/verify.py`, `submission.py`, `results.py`, `cli.py` |
| `ARCHITECTURE.md`, báo cáo trong `report/individual/` | `scripts/`, `.github/` |
| `.env` (không commit) | `mock-data/` và `results/runs.csv` (chỉ do lệnh sinh ra) |

## Chỉ lấy dữ liệu qua MCP

- `solve_case` chỉ được dùng `case` (input), `gateway` và `trace`.
- Không đọc `mock-data/world.json`, `mock-data/audit.jsonl` hay bất kỳ file nào của server trong
  code. `day24 verify` kiểm điều này.
- Không sửa, tự tạo hay chép `evidence_ref`. Mỗi ref phải nằm trong audit và do server cấp cho key
  của bạn.
- Không sửa tay `outputs/`, `traces/`, `results/runs.csv`, `mock-data/audit.jsonl` hay
  `submission.zip`.

## Thí nghiệm

- Ghi dự đoán vào mục 0 của báo cáo và **commit trước khi chạy**. Coach đối chiếu thời gian commit
  với cột `at` trong `results/runs.csv`. Dự đoán sai mà giải thích đúng vẫn đủ điểm.
- Mỗi lần `day24 run` ghi `--note` mô tả điều kiện, ví dụ `--note "fault=0.05"`.
- Chạy lại sau khi đã xem kết quả thì ghi lý do trong báo cáo. `results/runs.csv` giữ mọi lần chạy.

## Mô phỏng

Dữ liệu, lời khiếu nại và lỗi đều là mô phỏng: xem bảng "Phần nào là mô phỏng" trong
[README](README.md#phần-nào-là-mô-phỏng-ghi-vào-báo-cáo). Khi viết báo cáo, không suy kết quả ra hệ
thống chăm sóc khách hàng thật.

## Bảo mật

Không commit `.env`, token, mật khẩu hay khoá API (kể cả `ANTHROPIC_API_KEY`). `MCP_API_KEY` chỉ
dùng cho server chạy trên máy bạn, nhưng cũng không commit.

## Nộp bài

Theo [SUBMISSION.md](SUBMISSION.md). Hạn **23:59 ngày 10/12/2026 (UTC+7)**, trừ khi Key Coach thông
báo mốc khác.

## Nộp muộn

- Hạn mặc định là 23:59 ngày lab (UTC+7). Commit sau hạn không được tính.
- Key Coach có thể gia hạn tối đa 48 giờ và sẽ thông báo cho lớp. Học viên không tự gia hạn.
- Mức xử lý khi nộp muộn theo thông báo của Key Coach.
