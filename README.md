<h3 align="center">Multi-Agent MCP + AI Gateway<br><em>điều tra khiếu nại thương mại điện tử bằng nhiều agent, chỉ kết luận khi có bằng chứng</em></h3>

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/python-3.11%2B-2e548a?style=flat-square">
  <img alt="Buổi" src="https://img.shields.io/badge/bu%E1%BB%95i-3%20gi%E1%BB%9D-1a3355?style=flat-square">
  <img alt="Phần cứng" src="https://img.shields.io/badge/CPU-kh%C3%B4ng%20c%E1%BA%A7n%20GPU-2f8f5b?style=flat-square">
  <img alt="Track" src="https://img.shields.io/badge/AI20K-Track%203%20%C2%B7%20Day%2024-667085?style=flat-square">
</p>

---

**Day 24 · K5 L3 · Track 3 · Bài cá nhân · 3 giờ**

> **Hình thức: bài cá nhân.** Mỗi học viên làm trên fork public của mình và **tự nộp link repo lên LMS**.
> Buổi học **ngày 10/12/2026 (ca sáng và ca chiều)**. **Hạn chót 23:59 ngày 10/12/2026, giờ Việt Nam (GMT+7)**;
> coach có thể gia hạn tối đa 48 giờ.
> Hướng dẫn từng bước: [docs/GUIDE.md](docs/GUIDE.md) · Checkpoint: [CHECKPOINTS.md](CHECKPOINTS.md) ·
> Cách nộp và đặt tên repo: [SUBMISSION.md](SUBMISSION.md) · Chấm: [RUBRIC.md](RUBRIC.md) ·
> Quy định: [RULES.md](RULES.md).
> Đọc thêm: [ARCHITECTURE.md](ARCHITECTURE.md) (bạn điền) · [docs/mock-server.md](docs/mock-server.md) ·
> [docs/resilience.md](docs/resilience.md) · [docs/READING.md](docs/READING.md) ·
> [report/individual/](report/individual/README.md).

Bạn xây một hệ **multi-agent** điều tra 100 khiếu nại của khách hàng một sàn thương mại điện tử
(trừ tiền trùng, giao trễ, hoàn tiền lỗi, khiếu nại không có cơ sở...). Mỗi agent lấy dữ liệu qua
**MCP Evidence Gateway**, rồi hệ thống đưa ra:

- kết luận vấn đề chính và mức độ tin cậy;
- số tiền hoàn (BRL) theo từng dòng;
- bên chịu trách nhiệm;
- các `evidence_ref` chứng minh kết luận.

Mỗi bước giao việc và bàn giao giữa các agent được ghi vào trace. Lời khách nói **không phải sự
thật**: không được đoán dữ liệu hay bịa `evidence_ref`.

Repo đã có sẵn hạ tầng: MCP client có idempotency, retry và fallback; LLM gateway; ghi trace; kiểm
schema; đóng gói. Bạn viết **một hàm** `solve_case()` và đo hệ thống của mình chịu lỗi tốt tới đâu.

## Kiến trúc hệ thống

### Tổng quan

```mermaid
flowchart TB
    IN[/"inputs/*.json · lời khiếu nại"/] --> RUN["day24 run (CLI)"]
    RUN --> COORD

    subgraph SOLVE["solve_case() · bạn viết trong workflow.py"]
        direction TB
        COORD["Coordinator<br/>đọc khiếu nại, giao việc, ghép kết quả"]
        subgraph SPEC["Specialist agents"]
            direction LR
            ORD["Order/Item"] ~~~ PAY["Payment"] ~~~ SHIP["Shipment"] ~~~ REF["Refund"] ~~~ POL["Policy"]
        end
        VER["Verifier<br/>kiểm chéo trước khi chốt"]
        COORD -- "task_assigned" --> SPEC
        SPEC -- "handoff + evidence_ref" --> VER
    end

    subgraph INFRA["Hạ tầng có sẵn · src/student_agent"]
        direction LR
        LLM["LLM gateway (tuỳ chọn)<br/>failover · rule fallback"]
        RG["ResilientGateway<br/>idempotency · retry · timeout"]
        FB["fallback.py<br/>insufficient_evidence"]
        RG -- "hết retry" --> FB
    end
    SPEC -- "gateway.call()" --> RG
    COORD -.-> LLM

    subgraph SERVER["MCP Evidence Gateway · day24 mock-server (không sửa)"]
        direction LR
        SRV["9 tool get_*"] --> WORLD[("world.json")]
        SRV --> AUDIT[("audit.jsonl")]
    end
    RG -- "MCP / HTTP + Bearer MCP_API_KEY" --> SRV

    VER --> OUT[/"outputs/ · traces/ · results/runs.csv"/]
    OUT --> PKG["day24 package → submission.zip<br/>day24 verify --mssv"]
    AUDIT -. "audit của ref đã trích" .-> PKG
    PKG --> LMS(["push fork · nộp link LMS"])

    classDef you fill:#fff4d6,stroke:#c99a06,color:#000
    classDef given fill:#e8f0fe,stroke:#2e548a,color:#000
    classDef locked fill:#eceff1,stroke:#667085,color:#000
    class COORD,ORD,PAY,SHIP,REF,POL,VER you
    class RUN,RG,LLM,FB,PKG given
    class SRV,WORLD,AUDIT locked
```

Màu vàng: phần bạn viết. Màu xanh: hạ tầng có sẵn, dùng lại. Màu xám: server mô phỏng, không sửa
và không đọc trực tiếp file của nó.

Bốn ý chính của kiến trúc:

1. **Agent không chạm vào dữ liệu**. Mọi dữ liệu đi qua MCP; server cấp cho mỗi kết quả một
   `evidence_ref` và ghi vào audit. Kết luận nào cũng phải trỏ về các ref này.
2. **Mỗi agent một phạm vi**. Coordinator chỉ điều phối; agent chuyên trách chỉ gọi tool của miền
   mình; verifier không gọi tool, chỉ kiểm.
3. **Lỗi được chặn ở gateway**. Agent không tự viết retry: `ResilientGateway` lo idempotency, retry,
   timeout; hết cách thì case rơi về `insufficient_evidence` chứ không đoán.
4. **Mọi bước đều để lại dấu vết**. Trace ghi ai giao việc cho ai, ai dùng evidence nào, verifier
   kết luận gì. Người chấm đọc trace để chấm phần phối hợp multi-agent.

### Luồng một case

Ví dụ khách báo bị trừ tiền hai lần:

```mermaid
sequenceDiagram
    autonumber
    participant C as Coordinator
    participant O as Order agent
    participant P as Payment agent
    participant L as Policy agent
    participant V as Verifier
    participant G as ResilientGateway
    participant S as MCP server

    Note over C: CLI đã ghi case_received
    C->>O: task_assigned (LOOKUP_ORDER)
    O->>G: get_order, get_order_items
    G->>S: tools/call (retry nếu 503)
    S-->>G: data + evidence_ref
    G-->>O: evidence (cache theo case_id, tool, args)
    O-->>C: tool_result_consumed, handoff (ORDER_FOUND)
    C->>P: task_assigned (CHECK_PAYMENTS)
    P->>G: get_payments
    G-->>P: 2 lần capture cùng authorization, cùng số tiền
    P-->>C: tool_result_consumed, handoff
    C->>L: task_assigned
    L->>G: get_policy(topic="payments")
    G-->>L: luật duplicate_capture
    L-->>C: tool_result_consumed, handoff
    C->>V: output nháp + các evidence_ref đã dùng
    V-->>C: verification_completed (PASS)
    Note over C: CLI ghi output, case_finalized
```

### Agent và tool

| Agent | Tool được gọi | Trả về cho coordinator |
|---|---|---|
| Coordinator | không gọi tool (tuỳ chọn: LLM để đọc lời khách) | giao việc, ghép kết quả thành output |
| Order/Item | `get_order`, `get_order_items`, `get_product`, `get_seller`, `get_customer` | đơn có tồn tại không, trạng thái, item, seller, tổng tiền hàng + phí ship |
| Payment | `get_payments` | các lần capture, tổng đã trả, dấu hiệu trùng hoặc thu thừa |
| Shipment | `get_shipment` | ngày giao theo hãng vận chuyển, ngày bàn giao, chậm bao nhiêu ngày |
| Refund | `get_refunds` | trạng thái hoàn tiền, hạn xử lý, lý do lỗi |
| Policy | `get_policy(topic)` | luật nghiệp vụ áp dụng cho loại vấn đề |
| Verifier | không gọi tool | PASS hoặc lý do hạ cấp kết luận |

Bảng trên là gợi ý: bạn có thể gộp hay tách agent khác đi, miễn ghi lại trong `ARCHITECTURE.md`.
Hướng dẫn chi tiết từng bước, 11 loại vấn đề và khung output: [docs/GUIDE.md](docs/GUIDE.md).

## Chuẩn bị

- Python 3.11 trở lên và `git`. Chạy trên CPU, không cần GPU.
- Tài khoản Kaggle và API token để tải dữ liệu Olist (xem [Bước 0](#bước-0--cài-đặt-và-tải-dữ-liệu-15-phút)).
- Một thư mục `.venv` riêng cho fork. Mọi lệnh chạy từ thư mục gốc fork.
- Tên asset dữ liệu `day26-cases-v2.zip` và hai chuỗi phiên bản dữ liệu `day26-world-supplement-v1`,
  `day26-mock-world-v1` vẫn mang chữ `day26`: đó là định danh của gói dữ liệu đã phát hành, không đổi.

## Thời lượng

3 giờ trong buổi học ngày 10/12/2026, chia thành 6 mốc ([CHECKPOINTS.md](CHECKPOINTS.md)). Hạn nộp
23:59 ngày 10/12/2026 (UTC+7). Bài nâng cao (bonus) làm sau buổi, trong cùng hạn nộp.

## Bắt đầu

1. Fork repo này ở chế độ **Public**, đặt tên `K5-<L3A|L3B>-Track3-Day24-HoVaTen-MSSV-MCP-A2A-AI-Gateway` (họ tên không dấu,
   viết liền; ví dụ `K5-L3A-Track3-Day24-NguyenVanAn-2A20260001-MCP-A2A-AI-Gateway`).
2. Clone fork (thay `TAI_KHOAN` và `TEN_FORK`):

   ```sh
   git clone https://github.com/TAI_KHOAN/TEN_FORK.git
   cd TEN_FORK
   ```

3. Làm tiếp [Bước 0](#bước-0--cài-đặt-và-tải-dữ-liệu-15-phút).

## Tài liệu

| Tài liệu | Nội dung |
|---|---|
| [docs/GUIDE.md](docs/GUIDE.md) | **Hướng dẫn làm bài**: 11 loại vấn đề, khung output, trace, verifier, mẹo |
| [CHECKPOINTS.md](CHECKPOINTS.md) | Các mốc trong 3 giờ |
| [RUBRIC.md](RUBRIC.md) | Thang điểm, bằng chứng, trần điểm |
| [RULES.md](RULES.md) | Được sửa gì, cấm gì, dùng AI thế nào |
| [SUBMISSION.md](SUBMISSION.md) | Tên fork, tệp nộp, cách nộp trên LMS |
| [report/individual/](report/individual/README.md) | Mẫu báo cáo cá nhân |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Mô tả thiết kế (bạn điền) |
| [docs/mock-server.md](docs/mock-server.md) | MCP Evidence Gateway: tool, lỗi, audit |
| [docs/resilience.md](docs/resilience.md) | Idempotency, retry, fallback, LLM gateway |
| [docs/READING.md](docs/READING.md) | Đọc thêm: MCP, agent, độ bền hệ thống |
| [NOTICE.md](NOTICE.md) | Nguồn dữ liệu, thư viện, giấy phép |

## Luật chơi

Bản đầy đủ: [RULES.md](RULES.md).

> [!IMPORTANT]
> - **Chỉ lấy dữ liệu qua MCP.** Không đọc `mock-data/world.json` hay `audit.jsonl` trong code.
> - **Mỗi `evidence_ref` phải do server cấp cho key của bạn.** `day24 package` và `day24 verify`
>   từ chối ref bịa, ref của lần chạy khác hoặc của người khác.
> - **Ghi dự đoán trước khi chạy thí nghiệm** (commit dự đoán trước), rồi đối chiếu với số đo.
> - **Mọi so sánh phải nêu metric và điều kiện**, ví dụ "fault-rate 0,2: 3 case fallback, 41
>   retry", không viết "hệ thống ổn định hơn".
> - Không sửa `tests/`, `contracts/`, `src/evidence_mock/`, `src/student_agent/verify.py`.
>   Không commit `.env`, token hay khoá API.

## Phần nào là mô phỏng (ghi vào báo cáo)

| Thành phần | Trong bài | Chưa phải |
|---|---|---|
| Dữ liệu | Đơn hàng, thanh toán, giao hàng thật của Olist (Kaggle, 2016–2018), có bổ sung các tình huống Olist không có: refund, trừ tiền trùng, thu thừa, xung đột nguồn | Dữ liệu vận hành hiện tại của một sàn; refund và lỗi thanh toán là dữ liệu sinh |
| Khiếu nại | Lời khách sinh tự động từ mẫu câu, tiếng Anh | Tin nhắn thật, nhiều ngôn ngữ, mơ hồ |
| Evidence Gateway | MCP server chạy trên máy bạn (`day24 mock-server`), lỗi tiêm theo `--fault-rate` | Hệ thống nhiều dịch vụ, lỗi mạng và lỗi dữ liệu thật |
| Chấm điểm | Scorer so với đáp án của bộ case | Đánh giá của nhân viên chăm sóc khách hàng |

## Bước 0 · Cài đặt và tải dữ liệu (15 phút)

Cần Python 3.11 trở lên. Mọi lệnh chạy từ thư mục gốc fork.

macOS / Linux:

```sh
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"      # thêm llm nếu dùng LLM: ".[dev,llm]"
cp .env.example .env
sh scripts/download_data.sh            # tải bộ case + Olist từ Kaggle, ghép dữ liệu (xem dưới)
```

Windows PowerShell:

```powershell
py -3 -m venv .venv                    # cần Python 3.11+; không có lệnh `py` thì dùng `python`
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"      # thêm llm nếu dùng LLM: ".[dev,llm]"
Copy-Item .env.example .env
powershell -ExecutionPolicy Bypass -File scripts\download_data.ps1
```

Mỗi terminal mới (kể cả terminal chạy `day24 mock-server`) phải chạy lại hai dòng
`Set-ExecutionPolicy` và `Activate.ps1`. Nếu vẫn bị chặn, gọi thẳng `.\.venv\Scripts\day24.exe`
và `.\.venv\Scripts\pytest.exe`.

### Dữ liệu: Olist từ Kaggle + phần bổ sung của khoá học

Dữ liệu gồm hai phần, script tải và ghép cả hai:

| Phần | Lấy từ | Nội dung |
|---|---|---|
| Olist gốc | Kaggle [`olistbr/brazilian-ecommerce`](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) (~43 MB, CC BY-NC-SA 4.0) | đơn hàng, item, thanh toán, khách, seller, sản phẩm thật của sàn Olist (Brazil, 2016–2018) |
| Phần bổ sung | [Releases `data-v2`](https://github.com/VinUni-AI20k/K5-L3-Track3-Day24-MCP-A2A-AI-Gateway/releases/tag/data-v2) của repo này (`day26-cases-v2.zip`) | 100 case, lời khiếu nại, và các tình huống Olist không có: refund, trừ tiền trùng, thu thừa, xung đột nguồn, chính sách. Không có đáp án |

```mermaid
flowchart LR
    K["Kaggle<br/>olistbr/brazilian-ecommerce"] -->|"kaggle datasets download"| O[/"data/olist/*.csv"/]
    G["GitHub Releases<br/>day26-cases-v2.zip"] -->|"curl + SHA-256"| S[/"case-set.json, inputs/<br/>mock-data/supplement.json"/]
    O & S -->|"day24 build-world"| W[("mock-data/world.json")]
    W --> M["day24 mock-server"]
```

**Lấy Kaggle API token** (làm một lần, 2 phút):

1. Đăng nhập hoặc tạo tài khoản miễn phí tại <https://www.kaggle.com>.
2. Mở <https://www.kaggle.com/settings/api> (ảnh đại diện → **Settings** → mục **API**).
3. Bấm **Generate New Token**, đặt tên tuỳ ý (ví dụ `day24`), rồi **Copy** chuỗi token. Kaggle chỉ
   hiện token một lần; mất thì tạo token mới.
4. Chạy `sh scripts/download_data.sh`. Khi script hỏi `Token:`, dán token rồi Enter (token không
   hiện khi dán). Script hỏi có lưu vào `~/.kaggle/access_token` không: chọn `y` để lần sau khỏi nhập.

Ghi chú:

- Bộ Olist là dữ liệu công khai; hiện Kaggle cho tải bộ này cả khi không có token. Script vẫn hỏi
  token; bấm Enter để bỏ qua, nếu Kaggle từ chối thì script hỏi lại.
- Đã có token dạng cũ (`kaggle.json` gồm `username` và `key`)? Đặt file vào `~/.kaggle/kaggle.json`
  (Windows: `C:\Users\<tên>\.kaggle\kaggle.json`), script tự dùng; hoặc dán `key` khi được hỏi,
  script sẽ hỏi thêm username.
- **Token là bí mật như mật khẩu**: không dán vào code, `.env`, báo cáo hay chat. `.gitignore` đã
  chặn `kaggle.json` và `access_token`.
- Tải tay (không dùng CLI): trên trang dataset bấm **Download**, giải nén các file CSV vào
  `data/olist/`, rồi chạy lại script (script bỏ qua bước tải khi đã có đủ CSV).
- `day24 build-world` kiểm mã băm của kết quả: nếu file CSV bị sửa hoặc là phiên bản khác, lệnh báo
  lỗi thay vì tạo dữ liệu sai.

Sau khi chạy xong:

```text
data/olist/*.csv             # Olist gốc từ Kaggle (không commit)
case-set.json
inputs/L3A_MOCK_001.json ... L3A_MOCK_100.json
mock-data/supplement.json    # phần bổ sung của khoá học
mock-data/world.json         # dữ liệu cho Evidence Gateway, không có đáp án
```

Sửa `.env`. Key nhận diện bạn trong audit log; phần sau `sk-team-` dài ít nhất 16 ký tự và
**bắt đầu bằng MSSV**:

```dotenv
MCP_API_KEY=sk-team-<MSSV>_<chuỗi tuỳ ý>
MCP_ENDPOINT=http://127.0.0.1:8001/mcp
```

Kiểm tra:

```sh
pytest -q
day24 validate-inputs            # OK: l3a / olist-v2 / 100 cases
day24 mock-server                # terminal riêng, để chạy suốt buổi
day24 mcp-tools                  # liệt kê 9 tool
```

## Bước 1 · Dùng MCP Evidence Gateway

Gateway cung cấp evidence về order, item, payment, shipment, refund, seller, customer, product và
policy. Danh sách tool, tham số và hành vi lỗi: [docs/mock-server.md](docs/mock-server.md).

```python
evidence = await gateway.call("get_order", case_id=case["case_id"], order_id=order_id)
evidence_ref = evidence["evidence_ref"]
order_data = evidence["data"]
```

Khi dùng evidence để kết luận, ghi vào trace:

```python
trace.emit(
    case_id=case["case_id"],
    event_type="tool_result_consumed",
    actor="order-agent",
    tool_name="get_order",
    evidence_refs=[evidence_ref],
)
```

Quy tắc:

- luôn truyền đúng `case_id`; không dùng evidence chéo case;
- lấy tên tool bằng `day24 mcp-tools`, không đoán;
- không sửa hay tự tạo `evidence_ref`; chỉ trích dẫn evidence thật sự hỗ trợ kết luận;
- entity không tồn tại vẫn trả evidence với `data.found=false`: đó là **bằng chứng của sự vắng
  mặt**, dùng khi kết luận `insufficient_evidence`.

`gateway` truyền vào `solve_case` là `ResilientGateway`:

- gọi lại cùng `(case_id, tool, args)` nhận lại cùng evidence, server không bị gọi thêm (idempotency);
- lỗi tạm thời (timeout, 5xx, 429) được retry tối đa 3 lần;
- vẫn lỗi thì `gateway.call(...)` raise `GatewayError`, CLI ghi fallback `insufficient_evidence` cho
  case đó;
- muốn agent tự hạ cấp kết luận thay vì raise, dùng `gateway.try_call(...)`:

```python
outcome = await gateway.try_call("get_order", case_id=case["case_id"], order_id=order_id)
if not outcome.ok:
    ...  # hạ cấp (needs_investigation), không đoán dữ liệu
```

Dùng LLM (tuỳ chọn, ví dụ để đọc lời khiếu nại): luôn đi qua `llm_gateway.py`, luôn có `fallback`
bằng luật. Xem [docs/resilience.md](docs/resilience.md).

## Bước 2 · Viết `solve_case` (việc chính)

Sửa `src/student_agent/workflow.py`:

```python
async def solve_case(case, gateway, trace) -> dict:
    ...
```

Mỗi case, hàm cần:

1. **Đọc lời khiếu nại**: lấy `order_id`, đoán sơ bộ loại vấn đề.
2. **Giao việc cho agent chuyên trách**, ghi `task_assigned`:
   - order/item agent;
   - payment agent: tiền đã trả so với tiền hàng, trừ trùng, trả nhiều phần;
   - shipment agent: ngày giao so với ngày hẹn; trễ do seller hay do vận chuyển;
   - refund agent: trạng thái hoàn tiền, hạn xử lý;
   - policy agent: chính sách hoàn tiền, SLA.
3. **Suy luận theo luật nghiệp vụ**: `primary_issue` (11 loại), số tiền hoàn và `refund_lines`, bên
   chịu trách nhiệm, `data_conflicts` khi hai nguồn lệch nhau.
4. **Không chắc chắn thì hạ cấp**: `insufficient_evidence` hoặc `needs_investigation`, confidence thấp.
5. **Kiểm tra chéo (verifier)**: tổng `refund_lines` bằng tiền hoàn, ref đã dùng được trích dẫn,
   confidence khớp mức chắc chắn. Ghi `verification_completed`.
6. **Ghi trace** theo luồng `task_assigned` → `tool_result_consumed` → `handoff` →
   `verification_completed`.

Hướng dẫn chi tiết từng bước, bảng 11 loại vấn đề và khung output: [docs/GUIDE.md](docs/GUIDE.md).
Schema output: `contracts/schemas/l3a-output-v2.schema.json`. Bài không chấm tên framework hay số
lượng class; điểm dựa trên kết quả, evidence và sự phối hợp thể hiện trong trace.

Chạy và kiểm tra:

```sh
day24 run --note "dev"           # ghi số đo vào results/runs.csv
day24 validate
```

Khi đang viết code, luôn dùng `--note "dev"`. Chỉ dùng `--note "fault=..."` cho thí nghiệm ở Bước 3,
sau khi đã commit dự đoán.

`day24 run` in ra:

```text
MCP stats: {"requests": ..., "server_calls": ..., "cache_hits": ..., "retries": ..., "failures": {...}}
Fallback cases: N [...]
```

- `server_calls` < `requests`: idempotency đang giảm lời gọi thừa.
- `Fallback cases` > 0: xem dòng `FALLBACK <case_id>: ...` trong stderr. Case fallback thiếu evidence
  bắt buộc vẫn có thể bị 0 điểm.

## Bước 3 · Thí nghiệm độ bền

Chép [mẫu báo cáo](report/individual/TEMPLATE.md) thành `report/individual/<MSSV>_<HoTen>.md`, ghi
dự đoán vào mục 0 và **commit trước lần chạy `fault=...` đầu tiên**:

```sh
git add report/individual/<MSSV>_<HoTen>.md
git commit -m "Du doan thi nghiem"
```

Sau đó, với mỗi `F` ∈ {0; 0,05; 0,2}:

```sh
day24 mock-server --fault-rate F         # khởi động lại server với F mới
day24 run --note "fault=F"
```

So sánh `retries`, `failures`, `fallback_cases` giữa 3 điều kiện trong `results/runs.csv`. Chạy thêm
`day24 simulate` để so hệ naive với hệ resilient trên các kịch bản lỗi giả lập.

> [!IMPORTANT]
> Bài nộp được chấm theo `outputs/` của **lần chạy cuối**. Sau thí nghiệm, khởi động lại server
> **không lỗi** và chạy lần cuối bằng code hiện tại, nếu không các case fallback ở `fault=0.2` sẽ
> bị 0 điểm:
>
> ```sh
> day24 mock-server                 # fault-rate 0
> day24 run --note "final"
> ```

## Bước 4 · Báo cáo, đóng gói, nộp

1. Điền `ARCHITECTURE.md` (không còn chữ `TODO`).
2. Điền số đo vào báo cáo `report/individual/<MSSV>_<HoTen>.md` (đã tạo ở Bước 3).
3. Chạy lần cuối với server không lỗi (`day24 mock-server`, rồi `day24 run --note "final"`).
4. Đóng gói và tự kiểm tra:

   ```sh
   day24 package                    # tạo submission/submission.zip, kèm audit của các ref đã trích dẫn
   day24 verify --mssv <MSSV>       # mọi mục phải PASS
   ```

5. Push lên fork và nộp link trên LMS theo [SUBMISSION.md](SUBMISSION.md).

## Lịch buổi học (3 giờ)

```mermaid
flowchart LR
    S["0:00 Cài đặt<br/>tải dữ liệu, mock-server"] --> M["0:15 Gọi thử MCP<br/>đọc schema"]
    M --> P["0:30 Order + Payment agent<br/>5 loại vấn đề thanh toán"]
    P --> D["1:15 Shipment, refund, policy<br/>verifier, trace"]
    D --> E["2:00 Thí nghiệm độ bền<br/>fault 0 / 0,05 / 0,2"]
    E --> R["2:30 Báo cáo<br/>package, verify, nộp"]
```

Mốc chi tiết: [CHECKPOINTS.md](CHECKPOINTS.md). Bài nâng cao làm sau buổi.

## Bài tập nâng cao (bonus)

Làm sau khi `solve_case` đã chạy ổn. Cài thêm: `python -m pip install -e ".[dev,advanced]"`.
Điểm bonus: [RUBRIC.md](RUBRIC.md#bonus-tối-đa-10).

### Bài 1 · MCP Apps: màn hình duyệt case có người kiểm tra

Đề: [docs/advanced/01-mcp-apps.md](docs/advanced/01-mcp-apps.md).

Với **MCP Apps**, một tool trả kèm **giao diện HTML** mà host (ứng dụng chat AI, IDE...) hiển thị
ngay trong hội thoại. Bạn xây:

- MCP server `case-review`, chỉ **đọc** `outputs/` và `traces/`;
- tool `review_case(case_id)` gắn UI `ui://case-review/review.html`, hiển thị kết luận, refund,
  timeline trace và agent nào đã dùng `evidence_ref` nào;
- tool `flag_case` chỉ cho UI gọi, idempotent, để người vận hành đánh dấu case cần xem lại.

### Bài 2 · AG-UI: timeline điều tra và chat theo thời gian thực

Đề: [docs/advanced/02-ag-ui.md](docs/advanced/02-ag-ui.md).

**AG-UI** stream sự kiện từ agent lên giao diện qua SSE. MCP nối agent với dữ liệu; AG-UI nối agent
với con người. Bạn xây web app hai khung:

- **timeline**: chạy chính `solve_case` của bạn, mỗi lời gọi MCP thành `TOOL_CALL_*`, mỗi lần giao
  việc thành `STEP_*`, trạng thái cập nhật bằng `STATE_DELTA`;
- **chat**: hỏi tiếp về kết quả, agent chỉ trả lời từ output đã có.

## Lệnh tóm tắt

| Lệnh | Việc |
|---|---|
| `sh scripts/download_data.sh` | Tải bộ case + Olist (Kaggle), ghép thành `world.json` |
| `day24 build-world` | Ghép lại `mock-data/world.json` từ `data/olist/` + phần bổ sung |
| `day24 validate-inputs` | Kiểm bộ case |
| `day24 mock-server [--fault-rate F] [--port P]` | Chạy MCP Evidence Gateway |
| `day24 mcp-tools` | Liệt kê tool |
| `day24 run --note "..."` | Chạy `solve_case` cho 100 case, ghi `results/runs.csv` |
| `day24 validate` | Kiểm output và trace theo schema |
| `day24 simulate` | Giả lập lỗi MCP/LLM, so naive với resilient (không cần mạng) |
| `day24 package` | Tạo `submission/submission.zip` |
| `day24 verify --mssv <MSSV>` | Kiểm toàn bộ trước khi nộp |

## Bản đồ repo

```text
README.md, CHECKPOINTS.md, RUBRIC.md, RULES.md, SUBMISSION.md, NOTICE.md
ARCHITECTURE.md                 mô tả thiết kế (bạn điền)
src/student_agent/workflow.py   NƠI BẠN VIẾT CODE: solve_case()
src/student_agent/              CLI, MCP client bền (resilience.py), LLM gateway, trace, đóng gói, verify
src/evidence_mock/              MCP Evidence Gateway chạy local (không sửa)
contracts/                      JSON Schema của output, trace, evidence (không sửa)
scripts/                        download_data.sh / .ps1
report/individual/              mẫu báo cáo; báo cáo của bạn
results/runs.csv                số đo của mỗi lần `day24 run` (commit cùng bài)
submission/submission.zip       bài nộp (commit cùng bài)
docs/                           GUIDE (hướng dẫn làm bài), gateway, độ bền, bài nâng cao, đọc thêm
```

<details>
<summary><b>Lỗi thường gặp</b></summary>

| Triệu chứng | Nguyên nhân | Cách gỡ |
|---|---|---|
| `MCP_API_KEY must look like sk-team-...` | chưa sửa `.env`, hoặc key ngắn | `MCP_API_KEY=sk-team-<MSSV>_<chuỗi>`, phần sau `sk-team-` ≥ 16 ký tự |
| `case-set.json` / `world.json not found` | chưa tải dữ liệu | `sh scripts/download_data.sh` |
| `world.json does not match the course data` | file CSV Olist bị sửa hoặc khác phiên bản | xoá `data/olist/`, chạy lại script |
| Script báo `Kaggle từ chối tải` | token sai, hết hạn, hoặc chưa xác minh tài khoản | tạo token mới ở kaggle.com/settings/api, hoặc tải tay vào `data/olist/` |
| `address already in use` khi chạy `mock-server` | cổng 8001 đang bị chương trình khác dùng | `day24 mock-server --port 8011` và sửa `MCP_ENDPOINT` cho khớp |
| `ConnectError: All connection attempts failed`, `MCPError: Not Found` hoặc `Connection refused` | server chưa chạy, hoặc `MCP_ENDPOINT` trỏ sai cổng | bật `day24 mock-server`, kiểm `MCP_ENDPOINT` |
| `Server returned an error response` | sai key | key trong `.env` phải khớp lúc khởi động server; sửa `.env` thì khởi động lại server |
| `NotImplementedError: Implement the L3A ...` | chưa viết `solve_case` | bình thường trên bản đề |
| `cited evidence refs are not in mock-data/audit.jsonl` | xoá audit, đổi key, hoặc ref tự tạo | chạy lại `day24 run` rồi `day24 package` |
| `verify` báo `workflow.py changed after the last run` | sửa code sau lần chạy cuối | `day24 run --note "..."` rồi `day24 package` lại |
| PowerShell chặn `Activate.ps1` | chính sách chạy script | dùng thẳng `.\.venv\Scripts\day24.exe` |

</details>

## Ghi công

- Dữ liệu: *Brazilian E-Commerce Public Dataset by Olist* (Kaggle, CC BY-NC-SA 4.0), tải trực tiếp
  từ Kaggle; phần bổ sung do khoá học viết.
- MCP Python SDK (`mcp`), AG-UI (`ag-ui-protocol`). Chi tiết: [NOTICE.md](NOTICE.md).

VinUniversity · AI20K · Track 3.

## Góp ý bài lab (30 giây)

Mở [Form góp ý K5](https://docs.google.com/forms/d/e/1FAIpQLSd8Mh7YkGEn-hnaePgbli4KqJ8-rkzCrFOIjr3YyCcrDs1UHA/viewform),
chọn **Track 3** và **L3 · Day24**.
