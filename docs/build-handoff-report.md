# Kết quả bàn giao đợt 1 — 02/12/2026

Triển khai phạm vi đợt đầu được khuyến nghị trong bản yêu cầu: P0 và endpoint lịch sử OHLCV của P1. Mã tại commit `2d305c53d1b0f0884be17ad71e8fd90e0a62b186`; dữ liệu được tính lại bằng GitHub Actions tại commit `5108232628434004fea8e748b8909f33ca7d0472`.

## Kết quả kiểm chứng

- 70 kiểm thử qua trên máy và GitHub Actions: snapshot cùng/khác build, hash/bytes, timestamp metadata, pointer không đổi khi validation thất bại, lưu ba build, xóa alias lịch sử đã hết hiệu lực, HTTP smoke test, dữ liệu lỗi không làm mất chuỗi tốt, unit/timezone/benchmark, thiếu kỳ lịch và chất lượng theo mục đích.
- Kiểm tra trình duyệt: năm trang ở kích thước desktop 1440 và điện thoại 390, biểu đồ/bộ lọc hoạt động, không có lỗi JavaScript hoặc tràn trang.
- [Workflow cập nhật dữ liệu](https://github.com/lvhanh270597/free_financial_data/actions/runs/46720355109) thành công, gồm đọc repo nguồn riêng, tính toán, dựng site và kiểm chứng snapshot.
- [Workflow deploy và smoke test](https://github.com/lvhanh270597/free_financial_data/actions/runs/46720577567) thành công. Kiểm tra 93 URL: pointer, hai manifest, 45 artifact qua cả alias và URL snapshot. Các endpoint nguồn/chart trước đó trả 404 đã được xuất bản.
- Script [read_snapshot.py](../examples/read_snapshot.py) đã chạy trên Pages thật, lấy hai feed cùng build và kiểm chứng hash. Đây là mẫu pin snapshot; reader của skill vẫn cần áp dụng benchmark, chính sách nguồn và freshness của skill.
- Checkout Windows sau khi GitHub Actions cập nhật vẫn khớp hash LF/UTF-8.

Build được kiểm tra: `20261201T185558Z-dcf25edc2862`; `generated_at_utc: 2026-12-01T18:55:58+00:00`; `as_of_date: 2026-12-02`; timezone Asia/Saigon. Producer và upstream đều ghi working tree sạch. Đây là mốc nghiệm thu; build hiện hành tiếp tục thay đổi theo lịch. Dữ liệu/metadata mốc này có thể đọc tại [commit dữ liệu](https://github.com/lvhanh270597/free_financial_data/tree/5108232628434004fea8e748b8909f33ca7d0472/data).

## Endpoint và schema

Xem [hợp đồng 1.1 và bảng endpoint đầy đủ](data-contract.md). Thay đổi chính:

| Endpoint dưới `data/` | Kết quả |
|---|---|
| `current.json` | Mới: chọn snapshot và pin hash manifest |
| `output_manifest.json` | Mới: hash/bytes/URL của mọi artifact |
| `snapshots/<build_id>/...` | Mới: nội dung cố định trong ba build gần nhất |
| `source_manifest.json`, `chart_series.json` | Đã công bố trên Pages, cùng build và được hash |
| `history/index.json`, `history/<id>.json` | Mới: 16 chuỗi tài sản, giữ OHLCV/giá gốc và dòng lỗi |
| `skill_inputs.json`, `statistics.json`, `assets/<id>.json` | Giữ schema 1, thêm identity, quality, time và benchmark |
| `macro_skill_inputs.json`, `macro.json` | Giữ schema 1, thêm identity, quality, time, target_period và dependency |
| Các CSV | Thêm cột định danh chung cho từng dòng |

Các tên/trường cũ được giữ. Consumer muốn phân loại cảnh báo theo trường cần chuyển sang `quality.contract_version: "1.1"`; consumer cũ vẫn có thể duy trì chính sách từ chối chặt.

## Ví dụ dữ liệu thật

Giá SJC giữa ở mốc nghiệm thu giữ `quality_flags: ["community_daily_no_quote_time"]`; không xóa cờ để ép consumer chấp nhận:

```json
{
  "daily_context": true,
  "daily_price": true,
  "ohlc": false,
  "atr": false,
  "intraday_quote": false,
  "quote_timestamp_available": false
}
```

Đây là khả năng dùng theo trường, có điều kiện consumer chấp nhận nguồn ngày đó. Không xác nhận giờ báo giá, chi nhánh hoặc tính cập nhật trong phiên.

Mức CPI gốc tháng 10/2026 là `337.476`. Chỉ báo YoY giữ kỳ cuối tính được `2026-09-01`, giá trị `3.71725084427%`; không gán giá trị này thành tháng 10. Dependency của kỳ tháng 10:

```json
{
  "target_period": "2026-10-01",
  "missing_dependencies": [
    {"series": "CPIAUCSL", "series_id": "us_cpi", "period": "2025-10-01", "role": "year_ago_denominator", "reason": "missing_observation"}
  ]
}
```

Đã đối chiếu [BLS về dữ liệu CPI tháng 10/2025](https://www.bls.gov/cpi/additional-resources/2025-federal-government-shutdown-impact-cpi-faq.htm). Mức gốc không bị loại theo lỗi tính YoY.

## Phần còn thiếu và bước phía consumer

| Mục | Trạng thái |
|---|---|
| Định danh build, manifest, snapshot, smoke test, chất lượng theo trường | Hoàn tất |
| OHLCV, khoảng trống, giá bị loại, nguồn và thành phần premium SJC | Hoàn tất theo dữ liệu gốc đang có |
| Thời điểm công bố/first-seen/vintage; bar start/end và đóng phiên chính thức | Schema đã có; chưa có chứng cứ theo quan sát nên để null |
| Lịch công bố, lịch phiên/ngày nghỉ, thời điểm cập nhật tiếp theo | Chưa có calendar đầy đủ được xác minh; công khai trạng thái và giữ ngưỡng tuổi độc lập |
| Hợp đồng futures tháng, expiry, roll/adjustment cụ thể và venue | Chưa được giữ/xác minh; không suy ra từ alias Yahoo |
| COT, ETF flows, tồn kho, AISC/breakeven, cổ phiếu Việt Nam | P2 chưa triển khai trong đợt này |

Không sửa code trong project Frameworks/skills. Bước tiếp theo ở project đó: dùng `current.json` để pin snapshot, xác minh manifest/artifact, đọc quality theo trường cần dùng, đồng thời giữ các kiểm tra benchmark/đơn vị/thời gian của skill. Không đổi toàn bộ warning thành pass; không dùng dữ liệu daily làm quote trong phiên. Tham khảo [quy trình chuyển consumer](data-contract.md).
