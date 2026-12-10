# Báo cáo Day 24 · Track 3 · Đặng Đức Minh · 2A202603886

Fork: https://github.com/DMinh1102/K5-L3B-Track3-Day24-DangDucMinh-2A202603886-MCP-A2A-AI-Gateway

## 0. Dự đoán (viết và commit TRƯỚC khi chạy thí nghiệm)

Commit dự đoán: <điền mã commit>

| Điều kiện | Dự đoán `retries` | Dự đoán `fallback_cases` | Vì sao |
|---|---|---|---|
| `fault=0` | 0 | 0 | Không tiêm lỗi và server chạy local, nên không có lời gọi nào cần thử lại |
| `fault=0.05` | khoảng 24 | 0 | Mỗi lần thử hỏng với xác suất 0,05, nên 452 × (0,05 + 0,05²) ≈ 24 retry. Một lời gọi chỉ thất bại khi hỏng cả 3 lần: 452 × 0,05³ ≈ 0,06 |
| `fault=0.2` | khoảng 108 | khoảng 4 | 452 × (0,2 + 0,2²) ≈ 108 retry. Số lời gọi hỏng cả 3 lần là 452 × 0,2³ ≈ 3,6, và mỗi lời gọi thiết yếu như vậy làm một case fallback |

Sau khi chạy: dự đoán nào sai, sai vì cơ chế gì?

<điền đối chiếu>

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

## 2. Naive so với resilient (`day24 simulate`)

<điền bảng kết quả `day24 simulate`>

Một kịch bản naive crash hoặc gọi trùng, và cơ chế nào trong `resilience.py` sửa nó: <điền>

## 3. Phân tích 3 case

Số liệu dưới đây lấy từ lần chạy có `fault_rate` bằng 0.

### 3.1 Case `insufficient_evidence`: L3A_MOCK_007

- **Lời khách:** đã trả tiền cho đơn `17730abf…` và không nhận được phản hồi.
- **Tool:** order-agent gọi `get_order` và nhận `found=false`. Không gọi thêm tool nào.
- **Evidence:** <điền ref từ lần chạy cuối>
- **Kết luận:** `insufficient_evidence`, `needs_investigation`, confidence 0,4, hoàn 0 BRL.
- **Vì sao:** không có bản ghi đơn hàng nên không có gì để xác nhận hay bác bỏ lời khách. Đây
  không phải `unsupported_claim`, vì loại đó cần evidence nói ngược lời khách.

### 3.2 Case có `data_conflicts`: L3A_MOCK_021

- **Lời khách:** đơn `be8e8221…` đến trễ 22 ngày, yêu cầu bồi thường.
- **Tool:** order-agent (`get_order`, `get_order_items`), payment-agent (`get_payments`),
  shipment-agent (`get_shipment`), policy-agent (`data_sources`, `late_delivery`).
- **Evidence:** <điền ref từ lần chạy cuối>
- **Xung đột:** `delivered_at` của order khác `shipment`. Theo policy `data_sources`, tin shipment.
- **Kết luận:** `late_delivery_logistics`, confidence 0,95, hoàn phí ship 14,10 BRL, bên chịu trách
  nhiệm là `carrier_loggi`.
- **Vì sao:** ngày giao sau ngày hẹn, và seller bàn giao không muộn hơn `shipping_limit_date`.
  Con số 22 ngày của khách không được dùng để quyết định.

### 3.3 Case chưa chắc: L3A_MOCK_008

- **Lời khách:** bị trừ nhiều hơn giá của đơn `01d5897e…`.
- **Tool:** `get_order`, `get_order_items`, `get_payments`, policy `payments`.
- **Evidence:** <điền ref từ lần chạy cuối>
- **Kết luận:** `payment_mismatch`, confidence 0,9, hoàn 19,06 BRL (tổng đã trừ trừ đi tiền hàng và
  phí ship).
- **Chỗ chưa chắc:** policy `payments` nói số tiền hoàn nhưng không nói ai chịu trách nhiệm và
  `entity_id` của dòng hoàn là gì. Tôi giả định `payment_provider` và `order_id`. Nếu đáp án dùng
  `platform` hoặc `payment_reference` thì case này mất điểm dù loại vấn đề đúng. Chưa có đáp án để
  kiểm tra.

## 4. Giới hạn

Bài là **mô phỏng**. Mỗi phần có một hệ quả cho kết luận:

| Phần mô phỏng | Hệ quả cho kết luận |
|---|---|
| Dữ liệu theo cấu trúc Olist, có tình huống được tiêm thêm | Lỗi thanh toán và refund là dữ liệu sinh, nên luật so trùng `authorization_id` và số tiền chưa được kiểm trên giao dịch lỗi thật |
| Lời khiếu nại sinh từ mẫu câu | Biểu thức chính quy phân biệt khiếu nại giao hàng và thanh toán chỉ được thử trên câu tiếng Anh theo mẫu; câu mơ hồ hoặc tiếng khác có thể bị xếp sai |
| Gateway chạy local, lỗi tiêm ngẫu nhiên theo `--fault-rate` | Lỗi tiêm độc lập từng lời gọi; sự cố thật thường kéo dài liên tục, khi đó 3 lần thử có thể che được ít lỗi hơn số đo ở mục 1 |
| Chấm bằng scorer so với đáp án có sẵn | `day24 validate` và verifier chỉ kiểm tính nhất quán, nên 100 output PASS không chứng minh 100 kết luận đúng |

## 5. Ghi nhận hỗ trợ

- **AI:** Claude Code (Claude Sonnet 5.5) đọc đề, lập kế hoạch, viết `workflow.py`, `agents.py`,
  `rules.py`, `verifier.py`, `ARCHITECTURE.md`, dự đoán ở mục 0 và bản nháp báo cáo này. Tôi tự chạy các lệnh cài
  đặt và `day24`.
- **Tài liệu:** README, GUIDE, RUBRIC, RULES, `docs/resilience.md`, `docs/mock-server.md`.
- **Người đã trao đổi:** không
