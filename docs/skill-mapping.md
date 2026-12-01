# Đối chiếu thống kê với các skill đầu tư

Các yêu cầu được đối chiếu với thư mục skill do người dùng cung cấp: `gold-valuation`, `silver-valuation`, `copper-valuation`, `crude-oil-valuation`, `bitcoin-valuation`, `altcoin-valuation`, `company-analysis`, `forex`, `money-game`. Các file skill giữ nguyên. Repo này cung cấp lớp thống kê lịch sử của các chuỗi giá đang có.

Điểm đọc thuận tiện là [`data/skill_inputs.json`](../data/skill_inputs.json). Mỗi asset có price/ngày/currency/unit/instrument_type, EMA20/50/200, SMA200, RSI14, ATR14, momentum 3/6/12 tháng, các cửa sổ 30/60/365 ngày và normalized_latest. Dữ liệu đầy đủ, phương pháp, số quan sát và cờ nằm trong `data/assets/<id>.json`.

| Skill | Các đầu vào giá hiện có | Cách đối chiếu |
| --- | --- | --- |
| `gold-valuation` | `gold_world`, `sjc_buy/sell/mid`, `usdvnd`, `sjc_premium_mid_pct`; EMA, risk, drawdown, spread | Vàng quốc tế hiện là COMEX `GC=F`; SJC là báo giá VND/lượng, premium theo phép ghép `available` của pipeline nguồn |
| `silver-valuation` | `silver`, `gold_silver_ratio`, SMA200 của tỷ lệ, range close 52 tuần, momentum | GSR ở đây được tính từ **futures** cùng nhãn ngày, khác published GSR spot SMA200 của collector trong skill; giữ tên proxy và ngày |
| `copper-valuation` | `copper`, `normalized_latest.price_per_metric_tonne`, mean/range/risk/horizons | `HG=F` được nguồn báo USD/pound; giá quy đổi sang USD/tấn mét giữ benchmark COMEX, không tự thành LME cash/3M |
| `crude-oil-valuation` | `wti`, `brent`, `brent_wti_spread`, EMA20/50, ATR, historical horizons | WTI/Brent là futures nguồn; Brent cụ thể NYMEX Last Day Financial `BZ=F`. Giữ giá WTI âm và kiểm số path/return bị loại |
| `bitcoin-valuation` | `bitcoin`, EMA20/50, RSI, realized volatility, drawdown, historical 3/6/12-month distribution | Giá D1 BTC-USD của Yahoo; đối chiếu với benchmark nguồn của skill, ngày UTC và yêu cầu freshness tại thời điểm nghiên cứu |
| `altcoin-valuation` | Hiện có `ethereum`, `eth_btc_ratio`; coin mới theo config nguồn | Id config/symbol là khóa chuỗi giá, chưa thay xác minh exact chain/contract/native-wrapped/token economics trong skill |
| `company-analysis` | Mã cổ phiếu mới có thể thêm vào config nguồn để có cùng bộ thống kê giá | EPS, ROE, đòn bẩy, dòng tiền và định giá ngành cần dữ liệu báo cáo tài chính riêng; các XLSX nguồn chưa được tự chuyển thành price series |
| `forex` | `usdvnd`, năng lượng, kim loại và crypto trong bộ giá hiện hành | USD/VND ở đây là FX tham chiếu Yahoo; cần báo đúng chiều VND/USD và ngày quan sát |
| `money-game` | Lịch sử D1 của vàng futures, WTI, BTC; EMA/ATR/range | Dùng làm bối cảnh D1 với benchmark có nhãn; kế hoạch intraday cần giá và dữ liệu H4/H1/M15 hiện hành của đúng sản phẩm |

## Các điểm skill cần kiểm tra khi dùng

1. Đọc `status`, `observation_date`, `latest_age_calendar_days`, `eligible_for_statistics`, symbol, loại sản phẩm và đơn vị trước khi lấy giá vào công thức.
2. Giá nguồn chưa chắc cùng thời điểm với nguồn chỉ báo/vĩ mô khác; chọn ngày/benchmark phù hợp với phép tính thực tế. Các chuỗi derived công bố cách ghép ngày.
3. Nến D1 và lịch chạy ngày cung cấp tham chiếu lịch sử. Các skill có yêu cầu tải lại giá trong 5 phút/1 giờ vẫn cần nguồn hiện hành khi chạy nghiên cứu.
4. Realized volatility và VaR/ES lịch sử phục vụ mô tả/stress/đối chiếu. `scenario σ`, expected return và xác suất giảm/cơ sở/tăng cần bộ kịch bản có giả định kinh tế của skill. Không điền mean return lịch sử vào trường expected return mà không có mô hình/lý do.
5. EMA/RSI/ATR tự tính có định nghĩa, seed và input benchmark ở [`metrics.md`](metrics.md). Nếu skill yêu cầu chỉ báo đã công bố từ vendor, giữ hai nguồn song song và đối chiếu trước khi dùng.

Lớp thống kê này giúp các skill có sẵn giá, cấu trúc lịch sử và bối cảnh rủi ro để tiếp tục nghiên cứu chi phí, cung cầu, macro/COT, ETF, on-chain, báo cáo tài chính và bằng chứng định tính theo từng skill.
