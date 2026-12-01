# Dữ liệu vĩ mô dùng cho các skill

Hợp đồng xuất bản mới: [snapshot, quality và metadata thời gian 1.1](data-contract.md). Consumer đọc nhiều file nên pin `data/current.json`; `target_period` và `missing_dependencies` chỉ rõ kỳ chưa tính được. Các trường schema 1 hiện tại tiếp tục được giữ.

Pipeline đọc `macro_data/series.json` và `macro_data/data/` từ repo nguồn, kiểm chứng hash và tự thêm thống kê cho mọi chuỗi trong cấu hình. Bật/tắt toàn bộ bằng `macro_data.enabled` trong `statistics_config.json`.

## Các đầu ra

| File | Nội dung |
|---|---|
| `data/macro.json` | 32 chuỗi công bố + 29 chỉ báo tự tính, lịch sử gốc, trạng thái, nguồn và thống kê |
| `data/macro_skill_inputs.json` | Đầu vào cho skill; chuỗi công bố tra theo mã FRED, chuỗi tự tính tra theo id |
| `data/macro_latest.csv` | Giá trị/kỳ gần nhất, đơn vị, tần suất, thay đổi tuyệt đối và basis points khi phù hợp |
| `data/macro_rolling.csv` | Mean, median, min, max, std mẫu, z-score, percentile và N theo cửa sổ lịch |
| `site/macro.html` | Dashboard có biểu đồ, tìm kiếm, bộ lọc, cửa sổ thống kê và tải JSON/CSV |

Ví dụ đọc: `inputs['indicators']['DFII10']['latest']['value']`; CPI YoY tự tính: `inputs['indicators']['us_cpi_yoy_pct']`. Luôn đọc `status`, `issues`, `latest.date`, `indicator.unit`, `provenance` cùng giá trị. `latest` là quan sát cuối cùng **tính được**, có thể cũ hơn kỳ cuối của nguồn; `coverage.latest_source_period_value` giữ `null` khi kỳ đó không tính được.

## Đối chiếu skill đang dùng

| Nhóm skill | Dữ liệu được cung cấp |
|---|---|
| gold, silver, copper, crude-oil | DFII10, DGS10, USD rộng/EMA, USD sáu đồng tiền tự tính; CPI/PCE và tăng trưởng; VIX/GVZ/OVX, NFCI/STLFSI4 |
| bitcoin, altcoin | Lãi suất thực/danh nghĩa, USD, M2 YoY, tài sản Fed/TGA/RRP và proxy thanh khoản; HY OAS, VIX và điều kiện tài chính |
| forex, money-game | Fed funds, ECB deposit, đường cong 10Y–2Y/3M, CPI/PCE, thất nghiệp, payrolls và thay đổi tháng, lương giờ, GDP, sản xuất công nghiệp, sáu tỷ giá Fed |

Đây là dữ liệu hỗ trợ, không thay phần nghiên cứu định giá hoặc đánh giá guardrail/gate của skill. Chưa sửa script trong các skill để tự gọi kho này. Chưa bao phủ quyết định BoE/BoJ/PBoC, CPI ngoài Mỹ, PMI, MOVE, COT, ETF flows, tồn kho vật chất và lịch sự kiện.

## Phép tính

- MoM/YoY: `(x[t]/x[t−1 hoặc 12 tháng lịch] − 1) × 100`. Ba tháng năm hóa: `((x[t]/x[t−3 tháng])^4 − 1) × 100`. Chỉ áp dụng vào các chuỗi mức dương đã chọn, không áp dụng tùy tiện lên lãi suất.
- Payroll change: `PAYEMS[t] − PAYEMS[t−1 tháng]`, nghìn người. GDP thực: QoQ năm hóa và YoY từ GDPC1, có nhãn SAAR gốc.
- Đường cong: DGS10−DGS2 / DGS10−DGS3MO, điểm phần trăm. Bù đắp lạm phát: DGS10−DFII10; bao gồm premium rủi ro/thanh khoản, không phải kỳ vọng lạm phát thuần túy.
- Proxy thanh khoản: `WALCL/1000 − WDTGAL/1000 − RRPONTSYD`, tỷ USD, ghép đúng thứ Tư. Không ghép số dư Fed thứ Tư với RRP thứ Sáu hay bình quân tuần.
- USD sáu đồng tiền: `50.14348112 × EURUSD^-0.576 × USDJPY^0.136 × GBPUSD^-0.119 × USDCAD^0.091 × USDSEK^0.042 × USDCHF^0.036`. Tỷ giá Fed H.10 khác thời điểm ICE; đầu ra tên `synthetic_dxy`, không gắn là DXY close chính thức. USD rộng DTWEXBGS dùng rổ tiền khác.

Calendar rolling 30/60/90/180/365/1095/1825 ngày kết thúc ở quan sát hợp lệ mới nhất; đồng thời thống kê cửa sổ theo số quan sát phù hợp từng tần suất. Mean/min/max/std không năm hóa. Std mẫu ddof=1. EMA/SMA 20/50/200 dùng số quan sát hợp lệ gốc, bỏ qua ô trống; không được hiểu EMA20 tháng là EMA20 ngày. Percentile là tỷ lệ mẫu ≤ giá trị cuối, z-score dùng mean/std của mẫu trong cửa sổ. Không tính Sharpe/CAGR/price return cho mức vĩ mô hoặc ghép chúng vào ma trận correlation giá tài sản.

## Chất lượng và kỳ công bố

Không forward-fill, không thay null bằng 0, không lấy 12 quan sát thay cho 12 tháng lịch khi thiếu một tháng. Vì vậy CPI tháng 10/2025 thiếu khiến CPI YoY tháng 10/2026 không tính được; giữ kỳ trước tính được và cảnh báo. Thiếu kỳ tính của một chỉ báo dẫn xuất là warning, không làm workflow đỏ khi dữ liệu gốc được tải và kiểm chứng thành công. Sai hash, tải lỗi, nguồn quá cũ, lỗi công thức/schema vẫn làm job thất bại.

Ngưỡng tuổi gốc: ngày 14 ngày, tuần 21, tháng 90, quý 180; tính theo ngày kỳ quan sát. Tải thành công cũ quá 3 ngày cũng bị cảnh báo/lỗi độc lập với tuổi kỳ. Dữ liệu ngày có thể được nhà cung cấp công bố theo lô hàng tuần. Lịch sử có điều chỉnh và chỉ có ngày kỳ quan sát: chưa có ngày công bố/vintage để chứng minh thông tin sẵn có tại một thời điểm quá khứ. `--as-of` trước ngày lấy nguồn bị từ chối cho các chuỗi macro đó.

Nguồn phương pháp: [FRED CPI](https://fred.stlouisfed.org/series/CPIAUCSL), [Fed USD rộng](https://fred.stlouisfed.org/series/DTWEXBGS), [Fed TGA thứ Tư](https://fred.stlouisfed.org/series/WDTGAL), [RRP](https://fred.stlouisfed.org/series/RRPONTSYD), [ICE USDX rulebook](https://www.ice.com/publicdocs/rulebooks/futures_us/15_ICE_USDX_Futures_and_Options.pdf). Metadata mỗi chuỗi liên kết trực tiếp trang nguồn tương ứng.
