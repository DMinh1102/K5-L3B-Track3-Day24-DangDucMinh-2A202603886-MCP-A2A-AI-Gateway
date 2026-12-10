# Architecture Record · Day 24 · Track 3

## 1. System overview

```text
inputs/<case_id>.json
  → Coordinator (workflow.py)
      → order-agent → payment-agent → refund-agent (đơn canceled/unavailable)
                                    → shipment-agent (đơn khác, nếu thanh toán không có lỗi)
      → rules.py (chọn Finding) → policy-agent
  → verifier (verifier.py) → output + trace
Mọi dữ liệu: agent → ResilientGateway → MCP Evidence Gateway
```

Hệ thống chỉ dùng luật, không dùng LLM. Lời khách chỉ được dùng ở một chỗ: khi evidence không có
lỗi nào, một biểu thức chính quy phân biệt khiếu nại giao hàng với khiếu nại thanh toán
(`valid_split_payment` hay `unsupported_claim`).

## 2. Agent ownership

| Actor | Input | Trách nhiệm | Tool được gọi | Output/handoff |
| --- | --- | --- | --- | --- |
| Coordinator | case | giao việc, chọn nhánh, ghép output | không | output |
| order-agent | `order_id` | đơn có tồn tại, trạng thái, item | `get_order`, `get_order_items` | `ORDER_FOUND` / `ORDER_NOT_FOUND` |
| payment-agent | `order_id` | các lần capture | `get_payments` | `PAYMENTS_CHECKED` |
| refund-agent | `order_id` | refund pending/failed | `get_refunds` | `REFUNDS_CHECKED` |
| shipment-agent | `order_id` | ngày giao, ngày bàn giao | `get_shipment` | `DELIVERY_CHECKED` |
| policy-agent | topic | lấy luật làm căn cứ | `get_policy` | `POLICY_READY` |
| verifier | output nháp, ref đã nhận | kiểm chéo | không | `PASS` hoặc mã lỗi |

Quyền gọi tool được khai báo trong `AGENT_TOOLS` (`agents.py`); `CaseDesk.fetch` từ chối tool
ngoài danh sách của agent.

## 3. Giao tiếp giữa các agent

Các agent chạy trong cùng một tiến trình. Mỗi case có một `CaseDesk` riêng giữ `case_id` và bảng
`tool → evidence_ref`. Coordinator giao việc bằng `task_assigned` (`target`, `decision_code`), agent
trả về dữ liệu và ghi `handoff`. Luồng là một chiều, mỗi agent chạy tối đa một lần mỗi loại việc
nên không có vòng lặp. Timeout mỗi lời gọi là 60s (`RetryPolicy.call_timeout`). Trace chỉ ghi sự
kiện và mã quyết định.

## 4. Evidence lifecycle

`mcp_gateway.py` kiểm envelope theo `mcp-evidence-response-v1`. Khi agent dùng kết quả, `CaseDesk`
lưu `evidence_ref` và ghi `tool_result_consumed`. Mỗi `Finding` liệt kê đúng những nguồn chứng
minh kết luận; output chỉ trích các ref đó, cộng policy tương ứng. Ref dùng để loại trừ vẫn nằm
trong trace nhưng không được trích. `CaseDesk` bị bỏ khi hết case và CLI gọi `forget_case`, nên
evidence không dùng chéo case.

Thứ tự ưu tiên khi chọn kết luận:

1. Không có đơn → `insufficient_evidence`.
2. Đơn canceled/unavailable: refund failed → refund pending → `*_order_paid`.
3. Còn lại: capture trùng → thu thừa → giao trễ → split hợp lệ → `unsupported_claim`.

## 5. Failure policy

| Failure | Retry? | Fallback | Trace event/code |
| --- | --- | --- | --- |
| MCP timeout / 5xx / 429 (`503 service unavailable, try again`) | Tối đa 3 lần, backoff + jitter | `GatewayError(transient)`, case ra `insufficient_evidence` | `verification_completed`, `FALLBACK_TOOL_TRANSIENT` |
| Entity không tồn tại (`data.found=false`) | Không | `insufficient_evidence`, trích chính ref đó | `ORDER_NOT_FOUND` |
| Ngoài phạm vi case (`outside the scope of case`) | Không | Fallback của CLI | `FALLBACK_TOOL_INVALID_REQUEST` |
| Response sai evidence contract | Không | Fallback, không dùng dữ liệu đó | `FALLBACK_TOOL_INVALID_RESPONSE` |
| Source conflict (`delivered_at` của order và shipment) | Không | Tin shipment theo policy `data_sources`, ghi `data_conflicts` | `tool_result_consumed` của policy-agent |
| Draft không qua verifier | Không | Hạ cấp thành `insufficient_evidence` | mã lỗi của verifier |

Bằng chứng thiết yếu dùng `gateway.call`, nên lỗi không cứu được làm cả case fallback và được đếm
trong `fallback_cases`. Chỉ policy `data_sources` dùng `try_call`: thiếu nó thì kết luận vẫn giữ,
chỉ không trích ref đó.

## 6. Verification invariants

`verifier.problems` kiểm:

- tổng `refund_lines` bằng `recommended_refund_brl`;
- chỉ `action_required` mới có tiền hoàn, và phải có hành động;
- có ít nhất một ref, mọi ref đều nhận được trong case này;
- `insufficient_evidence` không hoàn tiền và confidence không quá 0,5;
- confidence trong [0, 1].

Schema output và trace được CLI kiểm thêm. Entity trong output lấy trực tiếp từ evidence.

Giả định của chúng tôi (policy không quy định): `platform` chịu trách nhiệm cho đơn
canceled/unavailable; `payment_provider` cho capture trùng và thu thừa; `entity_id` của refund line
là `payment_reference` cho capture trùng, `refund_id` cho refund lỗi, còn lại là `order_id`; kết
luận `no_action` không gán bên chịu trách nhiệm.

## 7. Reproducibility

- Không dùng model, không có seed cho quyết định nghiệp vụ; chỉ jitter của retry là ngẫu nhiên.
- Python 3.13, dependency theo khoảng phiên bản trong `pyproject.toml`.
- Chạy tuần tự từng case, không song song.
- Lệnh: `day24 mock-server`, rồi `day24 run --note "..."`, `day24 validate`, `day24 package`,
  `day24 verify --mssv 2A202603886`.
