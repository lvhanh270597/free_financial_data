# Revision notice

This document describes revision 1.1. Read [revision 1.2 and its compatibility table](data-contract-1.2.md) for current price scopes, readiness policies, sampling, source evidence, retention and consumer migration.

# Hợp đồng dữ liệu 1.1 và cách chuyển consumer

Schema gốc giữ `schema_version: 1`; các trường mới thuộc `schema_revision: "1.1"`, theo cách bổ sung để consumer hiện tại vẫn đọc các trường cũ. `status`, `issues` dạng chuỗi, `quality_flags`, `assets`, `indicators` và các URL cũ được giữ. Không tự nới chính sách chất lượng ở consumer.

## Một snapshot cố định

Đọc `data/current.json` một lần, kiểm tra manifest rồi chỉ đọc URL dưới snapshot đó:

1. Kiểm tra `schema_version`, `build_id`, ngày snapshot và timezone của pointer.
2. Tải `manifest_path` mà pointer chỉ tới; kiểm tra `manifest_sha256` và `manifest_bytes` trên **bytes HTTP gốc**, trước khi JSON parse.
3. Chọn file cần đọc từ `files`. Tải `data/snapshots/<build_id>/<path>`; kiểm tra SHA-256/dung lượng, schema và build_id.
4. Nếu tải lại, giữ nguyên build_id. Nếu snapshot đã hết hạn lưu trữ, bắt đầu lại cả bộ từ pointer; không ghép file từ snapshot mới vào bộ cũ.

Ví dụ chạy thật: `py -3 examples/read_snapshot.py`. Script chỉ tải pointer, manifest và hai file đầu vào cho skill; không tải toàn bộ lịch sử.

Mỗi lượt build có ID mới, kể cả khi giá không đổi. `generated_at_utc` là thời điểm bắt đầu lượt build, `as_of_date` là ngày tham chiếu theo `as_of_timezone: "Asia/Saigon"`. `producer` giữ commit, trạng thái working tree, hash mã tính và hash config; `upstream`/`source` giữ commit dữ liệu đầu vào. Build mới không làm tuổi quan sát hoặc tuổi tải nguồn thành mới.

Manifest `output_manifest.json` liệt kê file, URL bất biến trong thời gian lưu trữ, URL tương thích, SHA-256 và số bytes. Nó không tự hash chính nó; pointer giữ hash/bytes của manifest. `source_manifest.json` có `manifest_kind: "input_sources"`: hash trong `inputs` thuộc file nguồn, khác hash JSON đầu ra trong output manifest.

Các artifact dùng UTF-8 và xuống dòng LF; `.gitattributes` giữ nguyên bytes trên cả Windows và Linux. Không parse rồi serialize JSON hoặc đổi newline trước khi kiểm tra hash.

Giữ **ba snapshot gần nhất** trên Pages. Nội dung một build không bị sửa trong thời gian giữ; đây không phải cam kết lưu URL vĩnh viễn. Phiên bản cũ hơn còn trong lịch sử Git. Các URL `data/<file>` vẫn dùng được cho một file, nhưng consumer đọc nhiều file phải dùng pointer và snapshot cố định để phát hiện cache hoặc build lệch nhau.

Build được dựng trong thư mục tạm; chỉ sau khi kiểm tra schema, ID, hash và dung lượng mới sao chép snapshot, cập nhật alias và thay pointer cuối cùng. GitHub Pages xuất bản nguyên artifact. Bước sau deploy kiểm tra cả alias lẫn URL snapshot, mọi file được manifest bao phủ, và ghi lỗi theo endpoint.

## Danh mục endpoint

Tất cả đường dẫn dưới `https://lvhanh270597.github.io/free_financial_data/`:

| Endpoint | Schema/nội dung |
|---|---|
| `data/current.json` | Pointer tới build hiện hành và hash output manifest |
| `data/output_manifest.json` | Manifest đầu ra tương thích; bản cố định ở `manifest_path` |
| `data/source_manifest.json` | Nguồn đầu vào, hash, commit, conventions |
| `data/chart_series.json` | Lịch sử close hợp lệ cho biểu đồ, khoảng trống là null |
| `data/skill_inputs.json` | Giá/thống kê, benchmark, quality, time theo tài sản |
| `data/statistics.json`, `data/assets/<id>.json` | Thống kê tài sản đầy đủ |
| `data/history/index.json` | Chỉ mục lịch sử từng tài sản |
| `data/history/<id>.json` | OHLCV/bid/ask nếu nguồn có, giá gốc kể cả dòng bị loại, flags và lý do |
| `data/macro_skill_inputs.json`, `data/macro.json` | Đầu vào macro và lịch sử macro |
| `data/latest.csv`, `data/rolling.csv`, `data/correlations.csv` | Đầu ra tài sản dạng CSV, mỗi dòng mang build_id |
| `data/macro_latest.csv`, `data/macro_rolling.csv` | Đầu ra macro dạng CSV, mỗi dòng mang build_id |

Mọi endpoint có nội dung dữ liệu trong bảng đều được giữ nguyên đường dẫn tương đối dưới `data/snapshots/<build_id>/`. `current.json` không nằm trong snapshot vì nó là con trỏ thay đổi.

## Chất lượng theo từng chiều

`quality.contract_version: "1.1"` chứa:

| Trường | Cách đọc |
|---|---|
| `source_fetch` | Trạng thái tải, lần tải thành công có bằng chứng, scope/báo cáo nguồn; chỉ báo tự tính dẫn tới các thành phần |
| `observation` | Chất lượng giá trị gốc; `issues` là object có code ổn định, severity, affected_fields, reason |
| `derivation` | Khả năng tính kỳ mới nhất, target_period, missing_dependencies |
| `freshness` | Tuổi kỳ quan sát và tuổi tải nguồn tách riêng, ngưỡng tuổi, schedule và mức xác minh lịch |
| `usability` | Khả năng dùng theo mục đích, cần kết hợp benchmark, freshness và chính sách nguồn của skill |

Đối với giá, `daily_context`, `daily_price`, `ohlc`, `atr`, `intraday_quote` là các mục đích khác nhau. `daily_context` có thể chấp nhận một báo giá được carry để mô tả bối cảnh; `daily_price` không gọi đó là báo giá mới. Cờ chưa được phân loại khiến mục đích dùng giá bị từ chối, thay vì mặc nhiên coi là tốt.

`community_daily_no_quote_time` tác động `quote_at`; `sjc_time_unknown_start_of_day_cutoff` tác động giờ báo giá và cutoff so sánh. Chúng không tự chứng minh giá ngày sai, nhưng không đáp ứng giá trong phiên. Nhánh SJC không rõ được cảnh báo ở `venue`, không gán một chi nhánh giả. Consumer tự quyết có chấp nhận nguồn cộng đồng/nguồn thiếu nhánh cho ngữ cảnh ngày hay không.

`low_above_high`, `open_outside_daily_range`, `close_outside_daily_range` tác động OHLC/ATR. Close được kiểm tra riêng; không sửa high/low, không gọi close đó là settlement. Giá âm WTI được giữ cho thống kê mức; return phần trăm/log qua giá không dương vẫn bị loại.

Giữ nguyên các cờ cũ cho consumer chặt đang dùng. Để chuyển sang 1.1, reader phía skill cần đọc `quality`, kiểm tra trường/mục đích thực sự cần, rồi vẫn áp dụng ngưỡng tuổi và benchmark của skill. Không bỏ toàn bộ checks hoặc bỏ qua mọi warning. Chưa sửa bộ đọc trong project Frameworks trong đợt này.

## Dependency và CPI bị thiếu

Ví dụ thực tế với `us_cpi_yoy_pct`, target tháng 10/2026:

```json
{
  "target_period": "2026-10-01",
  "missing_dependencies": [
    {"series": "CPIAUCSL", "series_id": "us_cpi", "period": "2025-10-01", "role": "year_ago_denominator", "reason": "missing_observation"}
  ]
}
```

Mức CPI tháng 10/2026 vẫn độc lập, hợp lệ; YoY tháng đó giữ thiếu. `latest` của chỉ báo dẫn xuất là kỳ cuối tính được, không thay cho `target_period`. Consumer có thể dùng lịch sử đến kỳ cuối tính được nhưng không gắn nó thành kết quả của kỳ mới nhất. Không dùng 12 quan sát thay 12 tháng lịch.

Đã đối chiếu với [BLS về CPI trong shutdown 2025](https://www.bls.gov/cpi/additional-resources/2025-federal-government-shutdown-impact-cpi-faq.htm): phần lớn chỉ số không có tháng 10/2025; giữ thiếu thay vì tự dựng mẫu số.

## Thời gian, benchmark và lịch sử

Macro `latest.time` phân biệt `observation_period`, frequency, quy ước đầu kỳ, `released_at`, `first_seen_at`, `vintage_at`, `revision_status`, `last_successful_fetch_at`. Ba mốc công bố/first-seen/vintage hiện chưa được theo dõi có chứng cứ nên để null. Không lấy thời điểm tải hoặc build làm ngày công bố hay first-seen quá khứ. Lịch sử hiện tại là latest vintage có thể điều chỉnh, không dùng để chứng minh thông tin có sẵn tại một ngày quá khứ.

Giá có `session_date`, `source_timezone`, `bar_start_utc`, `bar_end_utc`, `quote_at`, `is_closed` và `closure_basis`. Chỉ giữ giờ báo giá thật nếu nguồn đã có; giờ bắt đầu/kết thúc và xác nhận đóng cửa chính thức chưa được giữ nên để null. Bộ lấy giá gốc loại ngày hiện tại theo timezone nguồn; điều này không cung cấp lịch phiên chính thức hay timestamp đóng cửa.

`benchmark` có price_type, symbol, instrument_type, currency, unit và venue. Venue không được giữ từ nguồn thì null. Futures `=F` là alias chuỗi cuốn chiếu của nhà cung cấp, không phải hợp đồng tháng được xác minh: contract_symbol, delivery_month, expiry_at giữ null; roll/adjustment method ghi rõ chưa xác minh. Spot/CFD, futures, chỉ số tự tính và quote bid/ask không được tự hoán đổi cho nhau.

Lịch sử dùng `observations` dạng object, giữ raw close ngay cả khi `eligible_for_statistics: false`; biểu đồ riêng giữ null ở giá bị loại. OHLCV thiếu giữ null, không tạo nến cho ngày không có dòng. `issue_catalog` diễn giải flags áp dụng theo dòng. `time_defaults` áp dụng cho mọi dòng trừ khi có override; `source_fetch` ở cấp dataset không phải ngày công bố của từng quan sát. Premium SJC giữ ngày/flags/giá từng thành phần và comparison_cutoff. Derived ratio/spread giữ component_values; cùng nhãn ngày không tự đảm bảo cùng giờ báo giá.

`quality.freshness.schedule` công khai observation frequency, provider publication frequency nếu đã có bằng chứng, các mốc/lịch còn chưa xác minh, `overdue: null` khi chưa có lịch đủ chính xác. Tuổi quá ngưỡng vẫn có thể báo stale; chưa phân loại một ngày thiếu thành nghỉ lễ hợp lệ nếu chưa có calendar được xác minh.

## Phạm vi bàn giao

Đợt này hoàn tất nền P0, endpoint lịch sử OHLCV của P1 và schema lịch cập nhật với các phần chưa xác minh giữ null. Chưa có lịch phiên/ngày nghỉ, timestamp công bố/vintage/first-seen được lưu đầy đủ. Sau nền này, P2 theo thứ tự COT; ETF flows; tồn kho; AISC/breakeven; cổ phiếu Việt Nam. Mỗi nhóm cần adapter, kiểm chứng nguồn và schema riêng trước khi công bố.
