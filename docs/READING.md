# Đọc thêm Day 24 · Track 3

Đánh dấu **[lab]** là tài liệu mà code của lab dùng trực tiếp. Còn lại để đọc nền.

## MCP và giao tiếp agent

- **[lab]** Model Context Protocol, đặc tả và khái niệm tool, resource, transport Streamable HTTP:
  <https://modelcontextprotocol.io/specification>.
- **[lab]** MCP Python SDK (`mcp`): <https://github.com/modelcontextprotocol/python-sdk>. Client mà
  `mcp_gateway.py` dùng, và server của `src/evidence_mock/`.
- **[lab, bonus]** MCP Apps: <https://github.com/modelcontextprotocol/ext-apps>. Tool trả kèm giao
  diện HTML, nói chuyện với host qua `postMessage`.
- **[lab, bonus]** AG-UI: <https://docs.ag-ui.com>. Stream sự kiện agent lên giao diện qua SSE.

## Hệ multi-agent

- Anthropic, *Building effective agents* (2024): <https://www.anthropic.com/engineering/building-effective-agents>.
  Phân biệt workflow với agent, mẫu orchestrator–workers và evaluator, gần với coordinator +
  specialists + verifier của lab.
- Wu et al., *AutoGen: Enabling Next-Gen LLM Applications via Multi-Agent Conversation*,
  arXiv 2308.08155. Một cách chia vai và bàn giao giữa các agent.

## Độ bền của hệ thống

- **[lab]** Stripe, *Designing robust and predictable APIs with idempotency*:
  <https://stripe.com/blog/idempotency>. Nền cho idempotency key trong `resilience.py`.
- **[lab]** AWS Builders' Library, *Timeouts, retries, and backoff with jitter*:
  <https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/>. Nền cho
  `RetryPolicy`: chỉ retry lỗi tạm thời, có giới hạn, có jitter.
- **[lab]** Martin Fowler, *CircuitBreaker*: <https://martinfowler.com/bliki/CircuitBreaker.html>.
  Nền cho `CircuitBreaker` trong `llm_gateway.py`.
- Michael Nygard, *Release It!* (2nd ed., 2018), chương về stability patterns: bulkhead, timeout,
  fail fast.

## Bằng chứng và kiểm chứng

- W3C PROV, *PROV-Overview*: <https://www.w3.org/TR/prov-overview/>. Khái niệm provenance: ai tạo
  ra dữ liệu nào, từ đâu; giống `evidence_ref` cộng audit log.
- Guo et al., *On Calibration of Modern Neural Networks*, arXiv 1706.04599. Vì sao confidence phải
  khớp tỉ lệ đúng; liên quan thành phần `calibration` của điểm.

## Câu hỏi gợi ý khi đọc

1. Idempotency key phía client (lab) khác idempotency key phía server (Stripe) ở đâu? Lab của bạn
   có cần cả hai không?
2. Retry có thể làm hệ thống tệ hơn khi nào? So với số `server_calls` trong thí nghiệm `fault=0.2`.
3. Một kết luận `insufficient_evidence` có giá trị gì với nhân viên chăm sóc khách hàng, so với
   một kết luận đoán sai nhưng tự tin?
4. Nếu mỗi agent là một tiến trình riêng, `trace` cần thêm gì để vẫn ghép lại được luồng của một case?
