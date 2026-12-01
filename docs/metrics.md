# Định nghĩa và quy ước tính toán

Các cửa sổ giá kết thúc ở `calculated_through`, tức ngày nguồn cuối cùng không sau `as_of_date`. `as_of_date` là ngày chạy hoặc ngày người dùng yêu cầu. Ngày giá mới nhất, ngày nguồn cuối cùng, ngày giá hợp lệ cuối cùng và thời điểm tạo report được lưu riêng.

## Cửa sổ và đơn vị

| Cửa sổ | Định nghĩa |
| --- | --- |
| `calendar_windows.N` | Từ ngày nguồn cuối trừ `N-1` ngày đến ngày nguồn cuối, gồm cả hai đầu mút; chỉ dùng quan sát thực tế |
| `observation_windows.N` | N dòng nguồn cuối, giữ số dòng bị loại; không âm thầm lấy thêm dòng cũ để đủ N giá hợp lệ |
| `all_history` | Toàn bộ lịch sử nguồn không sau ngày tính |
| `full_history_available` | Cửa sổ ngày: nguồn bắt đầu không muộn hơn đầu cửa sổ. Cửa sổ quan sát: có ít nhất N dòng nguồn |

Một năm rolling mặc định là **365 ngày lịch**; đồng thời có cửa sổ **252 quan sát** cho thị trường và **365 quan sát** cho crypto. SMA/EMA/RSI/ATR tính theo quan sát D1, không theo số ngày lịch. `status=partial_history` và `source_observations` giúp nhận biết chuỗi mới có ít lịch sử. Mỗi phép thống kê dùng các giá vượt qua bộ lọc trong đúng cửa sổ, không điền dữ liệu.

## Thống kê mức giá

- Mean = tổng giá / số quan sát hợp lệ.
- Sample variance = tổng `(giá − mean)² / (n−1)`; sample std = căn sample variance. Population std dùng mẫu số n. Với n<2, sample variance/std là null.
- Median = trung vị. Quantile dùng nội suy tuyến tính tại vị trí `(n−1)×p` trong mẫu đã sắp xếp, tức quy ước type 7.
- MAD = median của `abs(giá − median)`; IQR = P75−P25.
- Coefficient of variation = sample std / abs(mean) × 100 khi mean khác 0; đây là phép mô tả tỷ lệ, cần thận trọng với mức giá/spread gần 0.
- Z-score = `(giá cuối hợp lệ − mean) / sample std`. Giá cuối và giá trị mẫu thuộc cùng cửa sổ; quan sát hiện tại có tham gia mean/std. Đây khác z-score dùng chỉ lịch sử trước quan sát hiện tại trong pipeline premium vàng nguồn.
- `current_percentile_le` = tỷ lệ các giá trong mẫu <= giá cuối ×100; không phải vị trí trong dải min–max. Mẫu hằng số có z-score null, percentile <= bằng 100 nếu giá cuối bằng hằng số.
- Skewness và excess kurtosis dùng ước lượng mẫu có hiệu chỉnh; cần ít nhất 3/4 quan sát và sample std >0.

Đơn vị mean/min/max/std/MAD/IQR giống đơn vị giá; variance là bình phương đơn vị. Trường mang hậu tố `_pct` được biểu diễn bằng phần trăm hoặc điểm phần trăm như tên trường; tỷ lệ không có hậu tố đó giữ dạng số thực.

## Lợi suất và biến động lịch sử

Với hai dòng nguồn **kề nhau** có giá hợp lệ và dương:

```text
simple return = P[t]/P[t-1] − 1
log return    = ln(P[t]/P[t-1])
```

Một dòng bị loại làm mất cả cặp đi vào lẫn đi ra khỏi dòng đó; không nối sang giá hợp lệ trước xa hơn. Các cặp có đầu mút ngoài cửa sổ bị bỏ. Không có tự điền giá cuối tuần. `max_gap_calendar_days`, `valid_pairs` và `excluded_pairs` ghi giới hạn thực tế. Return của thứ Hai có thể dài ba ngày lịch nếu thị trường nghỉ cuối tuần.

Volatility simple năm hóa = sample std(simple return %) × sqrt(A). Volatility log năm hóa = sample std(log return) × sqrt(A) ×100. A mặc định 365 cho crypto và snapshot SJC; 252 cho hàng hóa/FX. Đây là quy ước mô tả, có giả định khi quy đổi theo căn thời gian; annualization không tự là một mô hình dự báo. Cửa sổ có cặp bị loại mang `partial_returns`; volatility chỉ mô tả tập cặp còn hợp lệ.

`historical_arithmetic_mean_annualized_pct` = mean(simple return %)×A. Nó khác CAGR và khác expected return tương lai. `historical_sharpe_zero_risk_free` = mean/simple std ×sqrt(A), công khai risk-free=0. `historical_sortino_zero_target` dùng downside deviation căn của mean(min(return %,0)²), với target=0. Phí, FX của sản phẩm và risk-free thực tế chưa được trừ trong hai tỷ lệ mô tả này.

Historical VaR95 loss = max(0, −P05(return %)). ES95 loss = max(0, −mean của đúng 5% khối xác suất đuôi dưới). Mỗi quan sát có khối lượng 1/n; quan sát ở ranh giới được lấy một phần để đủ đúng 5%. Không lấy mọi giá trị bằng quantile vì ties có thể làm đuôi lớn hơn 5%. Cần ít nhất `min_tail_returns`, mặc định 20 cặp; `tail_effective_observations` công bố kích thước đuôi, thường rất nhỏ với cửa sổ ngắn.

Các VaR/ES trên là rủi ro **một khoảng giữa hai quan sát giá**, chưa tự nhân sqrt(365) thành rủi ro năm. Đuôi lịch sử và các khoảng bị loại không mô tả đầy đủ tail risk tương lai.

## Giá âm, spread, dữ liệu bị loại

Giữ giá WTI âm trong mean/min/max/std và thay đổi tuyệt đối. Các cặp return có giá đầu hoặc cuối <=0 bị loại; không thay bằng abs(price), không sửa giá thành số dương. Các kỳ nắm giữ có giá không dương hoặc dòng bị loại bên trong cũng bị loại. Vì vậy thống kê % của WTI toàn kỳ có giới hạn đặc biệt quanh năm 2020, thể hiện bằng số cặp/path loại.

Với `kind=signed_metric` như Brent−WTI hoặc premium SJC tính theo %, vẫn tính thống kê mức và mức giảm tuyệt đối, nhưng lợi suất %/log, CAGR và drawdown % trả null/N/A. Spread chuyển từ −1 sang +1 không bị mô tả thành lợi suất −200%.

`drawdown.max_drawdown_pct` là min(P[t]/đỉnh trước đó−1)×100 của đường giá quan sát dương. Có ngày đỉnh/đáy, ngày hồi lên đỉnh cũ và thời gian dưới đỉnh dài nhất. Nếu đường giá trong cửa sổ có giá <=0, drawdown % là null; vẫn tính `max_drawdown_absolute` = max(đỉnh trước − giá). Dòng bị loại không được tự sửa; nếu có các dòng đó, trạng thái đường drawdown ghi `observed_path_with_exclusions`.

Các cờ OHLC được kiểm tra riêng với close. ATR bỏ nến thiếu high/low, low>high, hoặc open/close nằm ngoài dải. Đoạn RMA ATR được khởi tạo lại sau nến đó. Việc bỏ ATR không tự loại một close nguồn có thể sử dụng khỏi mean/return.

## Chỉ báo kỹ thuật

| Chỉ báo | Quy ước |
| --- | --- |
| SMA N | Mean N giá hợp lệ liên tiếp cuối; không đủ N sau một dòng bị loại thì null |
| EMA N | Seed bằng SMA N; sau đó `EMA += 2/(N+1)×(price−EMA)`; dòng giá loại làm reset seed |
| RSI14 | Wilder RMA của gain/loss 14 thay đổi, seed bằng mean 14; chuỗi tăng hoàn toàn=100, giảm=0, phẳng hoàn toàn quy ước=50 |
| ATR14 | TR = max(high−low, abs(high−previous close), abs(low−previous close)); dòng đầu hợp lệ khi chưa có previous close dùng high−low. Wilder RMA seed mean 14 TR, alpha=1/14 |
| MACD | EMA12−EMA26; signal EMA9 của MACD; histogram MACD−signal |
| Bollinger20 | SMA20 ± 2×population std20; bandwidth=(upper−lower)/middle×100; percent_b=(price−lower)/(upper−lower)×100 |
| 52-week range | Min/max **close hoặc giá được chọn** trong 365 ngày lịch, không phải intraday high/low; có thể khác chỉ tiêu range của nhà cung cấp |
| Volume | Giá trị gần nhất, mean các volume có sẵn trong 20 dòng cuối, số quan sát có volume và latest/mean; giữ đơn vị volume nguồn |

Chỉ báo tự tính có seed/nguồn giá khác chỉ báo công bố từ TradingView. Không mặc định chúng khớp chính xác chỉ báo vendor. Tham chiếu công thức: [Python statistics](https://docs.python.org/3.10/library/statistics.html), [ATR của TradingView](https://www.tradingview.com/support/solutions/43000501823-average-true-range-atr/), [RSI của TradingView](https://www.tradingview.com/support/solutions/43000502338-relative-strength-index-rsi/).

## Kỳ nắm giữ, theo lịch và liên tài sản

Momentum 1/3/6 tháng và 1/3/5 năm dùng ngày lịch, có xử lý cuối tháng/năm nhuận. Chọn baseline mới nhất không sau ngày đích và không quá 7 ngày cũ so với đích; giữ `target_date` và `baseline_date` thật. YTD dùng giá cuối không sau 31/12 năm trước. Cần đường giá từ baseline tới hiện tại hợp lệ và dương để báo return %; nếu không thì ghi lý do.

`historical_holding_periods.3/6/12` lặp lại quy tắc trên cho các ngày kết thúc lịch sử: mean/std, phân vị, tần suất lỗ và historical VaR/ES của return kỳ nắm giữ đã xảy ra. Các mẫu chồng lấn, không độc lập; số mẫu không phải số thí nghiệm độc lập. Không gọi tần suất lỗ đó là xác suất tương lai của một kịch bản định giá.

CAGR dùng `(P cuối/P đầu)^(1/số năm)−1`, với số năm bằng ngày thực tế/365,25; chỉ có khi toàn đường giá gốc hợp lệ, dương và dài hơn 0 ngày.

Lợi suất tháng/năm nối từ giá cuối kỳ trước tới giá cuối kỳ đang xét. Period hiện tại có thể có return nhưng được đánh dấu chưa hoàn tất. Seasonality chỉ gộp những tháng `complete_calendar_period=true` và return hợp lệ, không gộp tháng khởi đầu thiếu baseline hoặc tháng đang chạy. Số năm của từng tháng được công bố.

Tương quan dùng **return**, không dùng price level. Chỉ ghép khi cả `previous_date` và `date` trùng nhau. Điều này tránh ghép Friday→Monday của futures với Sunday→Monday của crypto. Vẫn cần lưu ý giờ đóng cửa và benchmark chưa đồng bộ. Pearson dùng covariance chuẩn hóa; beta trái trên phải = covariance(left,right)/variance(right), không phải beta với chỉ số thị trường mặc định. Cần tối thiểu `min_correlation_pairs`, mặc định 30; variance 0 hoặc thiếu mẫu trả null.

Quy đổi đồng dùng 1 pound quốc tế=0,45359237 kg; USD/tấn mét = USD/pound×1000/0,45359237. Troy ounce=31,1034768 gram; lượng=37,5 gram. Tỷ lệ vàng/bạc futures dùng cùng USD/troy ounce và cùng nhãn ngày; không gọi là spot GSR hoặc fixing đồng thời.
