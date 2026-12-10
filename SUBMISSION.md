# Nộp bài Day 24 · K5 L3 · Track 3

Bài nộp cá nhân. Hạn **23:59 ngày 10/12/2026 (UTC+7)**, trừ khi Key Coach thông báo mốc khác (gia hạn tối đa 48 giờ).
Mỗi cá nhân tự nộp link repo của mình trên LMS. Múi giờ GMT+7 (giờ Việt Nam).

## Quy tắc đặt tên repo

`K5-<L3A|L3B>-Track3-Day24-HoVaTen-MSSV-MCP-A2A-AI-Gateway`: họ tên không dấu, viết liền, MSSV của bạn. Ví dụ
`K5-L3A-Track3-Day24-NguyenVanAn-2A20260001-MCP-A2A-AI-Gateway`. Fork phải ở chế độ **Public**.

## Cấu trúc nộp bài: tệp nộp

| Tệp | Nội dung |
|---|---|
| `src/student_agent/workflow.py` | Code `solve_case` và các module bạn thêm |
| `ARCHITECTURE.md` | Mô tả thiết kế, không còn `TODO` |
| `results/runs.csv` | Do `day24 run` sinh ra: số đo mọi lần chạy, ít nhất 3 điều kiện |
| `submission/submission.zip` | Do `day24 package` sinh ra: `manifest.json`, `trace.jsonl`, `audit.jsonl`, `outputs/` |
| `report/individual/<MSSV>_<HoTen>.md` | Báo cáo theo [mẫu](report/individual/TEMPLATE.md) |
| Bonus (nếu làm) | Code bài nâng cao trong `advanced/`, có README ngắn cách chạy |

**Không commit**: `.env`, `.venv/`, `inputs/`, `outputs/`, `traces/`, `mock-data/`, `case-set.json`.
`.gitignore` đã chặn các mục này.

## Kiểm tra trước khi nộp

```sh
pytest -q
day24 mock-server                 # terminal riêng, KHÔNG --fault-rate
day24 run --note "final"          # bài được chấm theo output của lần chạy cuối
day24 package
day24 verify --mssv <MSSV>
```

`day24 verify` in `[PASS]` hoặc `[FAIL]` cho 9 mục: key, dữ liệu, output và trace, provenance của
evidence, không đọc file của server, số lần chạy thí nghiệm, ZIP nộp bài, báo cáo, ARCHITECTURE.md.
Sửa hết mục FAIL trước khi nộp.

Checklist trước khi nộp:

- [ ] `pytest -q` PASS.
- [ ] `day24 run --note "final"` đã chạy sau khi khởi động lại `day24 mock-server` (không `--fault-rate`).
- [ ] `day24 package` và `day24 verify --mssv <MSSV>` báo mọi mục `[PASS]`.
- [ ] `ARCHITECTURE.md` không còn `TODO`; báo cáo `report/individual/<MSSV>_<HoTen>.md` không còn `<điền ...>`.
- [ ] `git diff --cached --name-only` không có `.env`.
- [ ] Fork ở chế độ Public, mở được trong cửa sổ ẩn danh.
- [ ] Đã tự nộp link fork trên LMS trước 23:59 ngày 10/12/2026 (UTC+7).

## Đẩy repo

Thay `2A20260001_NguyenVanAn.md` bằng tên báo cáo của bạn:

```sh
git add -- src/student_agent/ ARCHITECTURE.md results/runs.csv submission/submission.zip
git add -- report/individual/2A20260001_NguyenVanAn.md
git diff --cached --name-only      # kiểm lại: không có .env
git commit -m "Nộp bài Day 24 Track 3"
git push
```

## Nộp link trên LMS

1. Mở trang chính của fork trong **cửa sổ ẩn danh** để chắc ai cũng xem được.
2. Mỗi học viên tự nộp URL trang đó (`https://github.com/TAI_KHOAN/K5-<L3A|L3B>-Track3-Day24-HoVaTen-MSSV-MCP-A2A-AI-Gateway`) vào bài nộp
   Day 24 trên LMS.

Commit sau hạn nộp không được tính. Coach chấm theo commit cuối cùng trước hạn.
