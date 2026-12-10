# Báo cáo Day 24 · Track 3 · Đặng Đức Minh · 2A202603886

Fork: https://github.com/DMinh1102/K5-L3B-Track3-Day24-DangDucMinh-2A202603886-MCP-A2A-AI-Gateway

## 0. Dự đoán (viết và commit TRƯỚC khi chạy thí nghiệm)

Commit dự đoán: `5684390` (16:34:30 GMT+7, trước lần chạy `fault=0` đầu tiên lúc 16:35:09)

| Điều kiện | Dự đoán `retries` | Dự đoán `fallback_cases` | Vì sao |
|---|---|---|---|
| `fault=0` | 0 | 0 | Không tiêm lỗi và server chạy local, nên không có lời gọi nào cần thử lại |
| `fault=0.05` | khoảng 24 | 0 | Mỗi lần thử hỏng với xác suất 0,05, nên 452 × (0,05 + 0,05²) ≈ 24 retry. Một lời gọi chỉ thất bại khi hỏng cả 3 lần: 452 × 0,05³ ≈ 0,06 |
| `fault=0.2` | khoảng 108 | khoảng 4 | 452 × (0,2 + 0,2²) ≈ 108 retry. Số lời gọi hỏng cả 3 lần là 452 × 0,2³ ≈ 3,6, và mỗi lời gọi thiết yếu như vậy làm một case fallback |

Sau khi chạy: dự đoán nào sai, sai vì cơ chế gì?

- `retries`: dự đoán khoảng 24 ở `fault=0.05` và khoảng 108 ở `fault=0.2`, đo được 24 và 108.
- `fallback_cases`: đúng ở `fault=0` (0) và `fault=0.05` (0). Ở `fault=0.2` dự đoán khoảng 4, đo
  được 5. Xác suất một lời gọi hỏng cả 3 lần là 0,2³ = 0,008, nên với 443 lời gọi kỳ vọng khoảng
  3,5. Lỗi tiêm ngẫu nhiên không có seed, nên 5 nằm trong dao động của một lần đo.

## 1. Thí nghiệm độ bền

Số lấy từ `results/runs.csv` (cột `note`, `requests`, `server_calls`, `retries`, `failures`,
`fallback_cases`).

| `note` | `workflow_sha` | `requests` | `server_calls` | `retries` | `failures` | `fallback_cases` |
|---|---|---|---|---|---|---|
| `fault=0` | `5d52f8a015b4` | 452 | 452 | 0 | 0 | 0 |
| `fault=0.05` | `5d52f8a015b4` | 452 | 476 | 24 | 0 | 0 |
| `fault=0.2` | `5d52f8a015b4` | 443 | 551 | 108 | 5 | 5 |

**Chạy lại:** `runs.csv` có 2 dòng `fault=0` và 2 dòng `fault=0.05`. Dòng `fault=0.05` đầu tiên
(09:35:23Z) có `retries` bằng 0, tức server lúc đó chưa tiêm lỗi (nhiều khả năng chưa khởi động lại
với `--fault-rate 0.05`). Tôi chạy lại cả hai điều kiện; bảng trên dùng các dòng 09:36:32Z,
09:37:01Z và 09:39:22Z.

Giải thích bằng số:

- **Retry che được lỗi tới đâu:** ở `fault=0.05`, 24 `retries` che hết lỗi (`failures` 0,
  `fallback_cases` 0). Ở `fault=0.2`, 108 `retries` vẫn để lọt 5 `failures`, thành 5
  `fallback_cases` trên 100 case. Fallback bắt đầu xuất hiện ở mức nào đó giữa 0,05 và 0,2; ba điểm
  đo này không xác định được ngưỡng chính xác.
- **`server_calls` lớn hơn `requests`:** mỗi retry là thêm một lời gọi tới server. Chênh lệch là
  476 − 452 = 24 ở `fault=0.05` và 551 − 443 = 108 ở `fault=0.2`, bằng đúng `retries`. `requests`
  ở `fault=0.2` thấp hơn 9 so với `fault=0` vì case fallback dừng sớm, bỏ các lời gọi còn lại.
- **Case fallback ở `fault=0.2`:** `L3A_MOCK_005`, `024`, `032`, `056`, `095`. Mỗi case ra
  `insufficient_evidence`, `needs_investigation`, confidence 0,2, hoàn 0 BRL, thay vì kết luận của
  lần chạy không lỗi. Ở lần chạy `final` (không lỗi), 5 case này ra: `005`
  `unavailable_order_paid` (hoàn 245,66 BRL), `024` `payment_mismatch` (35,95 BRL), `032`
  `late_delivery_logistics` (12,57 BRL), `056` `refund_pending` (0 BRL), `095` `unsupported_claim`
  (0 BRL).

## 2. Naive so với resilient (`day24 simulate`)

```text
scenario           naive   calls | resilient calls retry dedup llm
happy_path         OK          4 | OK            4     0     0 -
transient_timeout  CRASH       2 | OK            3     1     0 -
server_503_twice   CRASH       1 | OK            4     2     0 -
hung_call          OK          2 | OK            3     1     0 -
full_outage        CRASH       2 | FALLBACK      4     2     0 -
not_found          CRASH       1 | FALLBACK      1     0     0 -
bad_response       CRASH       2 | FALLBACK      2     0     0 -
duplicate_calls    OK          5 | OK            2     0     3 -
llm_primary_down   CRASH       1 | OK            1     0     0 secondary
llm_bad_json       CRASH       1 | OK            1     0     0 secondary
llm_all_down       CRASH       1 | FALLBACK      1     0     0 rule_fallback
```

- **Naive crash:** ở kịch bản `server_503_twice`, bản naive crash sau 1 lời gọi; bản resilient OK
  với 4 lời gọi và 2 retry. Cơ chế sửa: `_call_with_retry` dùng `classify` để nhận ra lỗi
  transient, rồi thử lại tối đa `max_attempts` lần theo `RetryPolicy.delay`.
- **Gọi trùng:** ở kịch bản `duplicate_calls`, bản naive gọi server 5 lần, bản resilient 2 lần
  (dedup 3). Cơ chế sửa: `idempotency_key` cùng cache kết quả và lời gọi đang chạy trong
  `ResilientGateway.call`.

## 3. Phân tích 3 case

Số liệu dưới đây lấy từ lần chạy có `fault_rate` bằng 0.

### 3.1 Case `insufficient_evidence`: L3A_MOCK_007

- **Lời khách:** đã trả tiền cho đơn `17730abf…` và không nhận được phản hồi.
- **Tool:** order-agent gọi `get_order` và nhận `found=false`. Không gọi thêm tool nào.
- **Evidence:** `ev_MOCK_HMLEG6zw-ThZgPwas7HosDobP6QkZ5LE`
- **Kết luận:** `insufficient_evidence`, `needs_investigation`, confidence 0,4, hoàn 0 BRL.
- **Vì sao:** không có bản ghi đơn hàng nên không có gì để xác nhận hay bác bỏ lời khách. Đây
  không phải `unsupported_claim`, vì loại đó cần evidence nói ngược lời khách.

### 3.2 Case có `data_conflicts`: L3A_MOCK_021

- **Lời khách:** đơn `be8e8221…` đến trễ 22 ngày, yêu cầu bồi thường.
- **Tool:** order-agent (`get_order`, `get_order_items`), payment-agent (`get_payments`),
  shipment-agent (`get_shipment`), policy-agent (`data_sources`, `late_delivery`).
- **Evidence:** `ev_MOCK_hosO3tt9kTnwOxwJicZo8NZhTC4XJE1D`, `ev_MOCK_vnGo6C4CiVSVBMQtlH59OACbIflLxpNP`, `ev_MOCK_Eqfod51Qf0OabZlCkTDUhUl3mGJ3KNqJ`, `ev_MOCK_QJJbem7gwVaWiFCEfC1GZKuXetaQWXn4`, `ev_MOCK_BNDVKHlNclSLQG5UhWn1bDDJx3cti6kr`
- **Xung đột:** `delivered_at` của order khác `shipment`. Theo policy `data_sources`, tin shipment.
- **Kết luận:** `late_delivery_logistics`, confidence 0,95, hoàn phí ship 14,10 BRL, bên chịu trách
  nhiệm là `carrier_loggi`.
- **Vì sao:** ngày giao sau ngày hẹn, và seller bàn giao không muộn hơn `shipping_limit_date`.
  Con số 22 ngày của khách không được dùng để quyết định.

### 3.3 Case chưa chắc: L3A_MOCK_008

- **Lời khách:** bị trừ nhiều hơn giá của đơn `01d5897e…`.
- **Tool:** `get_order`, `get_order_items`, `get_payments`, policy `payments`.
- **Evidence:** `ev_MOCK_cHIDzYVq84cve0fMLMyLUumsZYepT4VL`, `ev_MOCK_PT5snysT7aun_ITvKfocMRrSFUCqjoDv`, `ev_MOCK_N_mlOpgHyGeFJloKvwLHXw9Avi5HpTfb`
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
