# Free financial data — thống kê tài sản hằng ngày

Tính thống kê từ CSV của repo [`lvhanh270597/financial_data`](https://github.com/lvhanh270597/financial_data), lưu kết quả JSON/CSV phục vụ nghiên cứu và các skill đầu tư. Repo nguồn phụ trách lấy giá; repo này phụ trách tính toán. Python 3.10+, runtime chỉ dùng thư viện chuẩn.

## Dashboard HTML và GitHub Pages

Các snapshot dùng [gzip không mất dữ liệu](docs/snapshot-storage.md). Sau bước giảm gói cũ từ khoảng **788 MB xuống 252 MB**, phần mở rộng toàn bộ cổ phiếu Việt Nam đưa gói hiện tại lên khoảng **462 MB**. Lịch sử từng mã được tải riêng. Reader tự giải nén snapshot rồi kiểm tra hash gốc; URL của các đầu vào cũ được giữ nguyên.

Bản hợp đồng **1.3** bổ sung [danh mục dữ liệu](https://lvhanh270597.github.io/free_financial_data/coverage.html), catalog máy đọc, dữ liệu chuyên biệt và chính sách theo từng trường. Xem [báo cáo bàn giao tổng thể](docs/complete-build-report.md), [đợt mở rộng 151 dataset ngày 03/12/2026](docs/coverage-expansion-2026-12-03.md) và [reader mẫu](examples/read_research.py) để ghim snapshot, kiểm tra độ mới, nguồn và phát lại offline. Trường còn thiếu, có xung đột hoặc chưa được xác minh được ghi rõ trong `data/blocked_sources.json`.

Mở dashboard tại **[lvhanh270597.github.io/free_financial_data](https://lvhanh270597.github.io/free_financial_data/)** sau khi triển khai Pages, hoặc mở trực tiếp [`site/index.html`](site/index.html) trên máy. Trang dùng HTML/CSS/JavaScript và dữ liệu đóng gói cùng repo; không cần server, CDN hay API khi xem local.

| Trang | Nội dung |
| --- | --- |
| [`Tổng quan`](site/index.html) | Ba thị trường chính, bối cảnh vĩ mô và danh sách theo dõi gọn |
| [`Crypto`](site/crypto.html) | BTC, ETH, tỷ lệ ETH/BTC; dữ liệu mạng, ETF và phái sinh theo nguồn |
| [`Chứng khoán VN`](site/vietnam.html) | Toàn bộ 1.517 cổ phiếu HOSE/HNX/UPCoM; VN-Index, VN30, HNX-Index, UPCoM-Index; tìm kiếm, lọc sàn và thống kê từng mã |
| [`Hàng hóa & năng lượng`](site/commodities.html) | Bạc, đồng, WTI, Brent, khí tự nhiên và chênh lệch dầu |
| [`Tài sản`](site/asset.html?asset=bitcoin) | Giá & thống kê 30/60/365 ngày, chuyên sâu, rủi ro, nguồn & chất lượng |
| [`Vàng`](site/gold.html) | SJC mua/giữa/bán so với quốc tế quy đổi, premium, GSR futures/SMA200 và heatmap hiệu suất tháng |
| [`Thống kê`](site/statistics.html) | Bộ lọc ngày lịch/số quan sát, mean/min/max/std, volatility, drawdown, kỹ thuật, phân vị, VaR/ES và tải JSON từng tài sản |
| [`Tương quan`](site/correlations.html) | Ma trận 90/365 ngày, chọn tài sản, bấm từng cặp để xem số quan sát, beta và scatter plot lợi suất |
| [`Vĩ mô`](site/macro.html) | Chuỗi vĩ mô, thống kê và công cụ chính sách gốc của các ngân hàng trung ương |
| [`Nguồn & độ phủ`](site/coverage.html) | Phạm vi và điều kiện sử dụng theo từng trường |
| [`Trạng thái cập nhật`](site/updates.html) | Biên nhận hoàn tất và nguồn cần kiểm tra |
| [`Tải dữ liệu / API`](site/downloads.html) | Các đầu vào JSON/CSV và snapshot |

Xem [cấu trúc dashboard theo thị trường](docs/dashboard-markets.md) và [dữ liệu toàn thị trường Việt Nam](docs/vietnam-whole-market.md). Mỗi trang chỉ tải phần dữ liệu cần thiết; mở một cổ phiếu chỉ tải lịch sử của mã đó. Giá và thống kê có cho toàn bộ danh sách mã; báo cáo doanh nghiệp đã đối chiếu giữ phạm vi HPG riêng.

Biểu đồ giữ khoảng trống của dữ liệu bị loại và giữ cả giá âm WTI. Ma trận không biến giá trị thiếu thành 0; đường chéo chỉ có 1 khi đủ mẫu và variance khác 0. Trạng thái cập nhật và tuổi giá được kiểm tra lại theo ngày hiện tại khi mở trang.

Tạo lại trang sau khi tính thống kê:

```powershell
py -3 -m asset_stats
py -3 -m asset_stats.site
# Mở site/index.html bằng trình duyệt; có thể dùng server local nếu muốn
py -3 -m http.server 8000 --directory site
```

Mã giao diện nằm trong [`web/`](web/), bộ xuất trang ở [`asset_stats/site.py`](asset_stats/site.py); thư mục `site/` là kết quả được tạo lại và commit. Các đường dẫn đều tương đối, phù hợp cả project Pages dưới `/free_financial_data/` lẫn mở file trên máy. [`data/chart_series.json`](data/chart_series.json) chứa lịch sử để vẽ, được xuất từ cùng các quan sát đã kiểm tra dùng tính thống kê.

Workflow [`Deploy dashboard to GitHub Pages`](.github/workflows/deploy-pages.yml) kiểm thử, build và triển khai từ nhánh mặc định. Nó chạy khi push thay đổi giao diện/dữ liệu, chạy tay, hoặc sau lịch cập nhật thống kê hằng ngày. Hook `workflow_call` đảm bảo các commit dữ liệu do `GITHUB_TOKEN` tạo cũng được xuất bản. Pull request chỉ kiểm thử/build, không deploy. Nếu lần cập nhật dữ liệu thất bại, trang vẫn công bố rõ trạng thái chưa hoàn tất và ngày của dữ liệu đang có.

Cấu hình Pages của repo dùng **Settings → Pages → Source: GitHub Actions**. Có thể chạy tay **Actions → Deploy dashboard to GitHub Pages → Run workflow**. Thiết lập này phục vụ website tĩnh; tác vụ lấy giá và thống kê vẫn chạy trong các workflow dữ liệu. [Tài liệu Pages](https://docs.github.com/en/pages/getting-started-with-github-pages/what-is-github-pages), [custom workflow Pages](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages).

## Đọc kết quả

| File | Nội dung |
| --- | --- |
| [`data/latest.csv`](data/latest.csv) | Mỗi chuỗi một dòng: giá gần nhất, ngày quan sát, tiền tệ/đơn vị, độ mới, biến động gần nhất, thống kê 30/60/365 ngày, chỉ báo kỹ thuật |
| [`data/index.json`](data/index.json) | Danh mục chuỗi, giá mới nhất, trạng thái và đường dẫn file riêng |
| [`data/assets/bitcoin.json`](data/assets/bitcoin.json) | Ví dụ thống kê đầy đủ của một tài sản; mỗi chuỗi có file `data/assets/<id>.json` riêng |
| [`data/statistics.json`](data/statistics.json) | Toàn bộ thống kê của tất cả các chuỗi trong một JSON |
| [`data/rolling.csv`](data/rolling.csv) | Mỗi tài sản/cửa sổ một dòng; dễ lọc, ghép bảng hoặc đọc bằng Excel |
| [`data/correlations.csv`](data/correlations.csv) | Tương quan và beta giữa các chuỗi giá gốc trong 90/365 ngày |
| [`data/skill_inputs.json`](data/skill_inputs.json) | Đầu vào gọn để skill đọc giá/ngày/đơn vị, EMA, SMA, RSI, ATR và thống kê rủi ro |
| [`data/source_manifest.json`](data/source_manifest.json) | Commit nguồn, trạng thái working tree và SHA-256 của từng file đầu vào |
| [`data/chart_series.json`](data/chart_series.json) | Lịch sử từng chuỗi và các quan sát ghép vàng `available` để dựng biểu đồ |
| [`reports/build_report.json`](reports/build_report.json) | Thời điểm chạy, kết quả từng chuỗi, lỗi hoặc dữ liệu quá cũ |

Các file rolling là **ảnh chụp các cửa sổ tại ngày nguồn mới nhất**, được tính lại khi chạy. Lịch sử giá thô vẫn ở repo `financial_data`; thống kê đã commit được giữ trong lịch sử Git của repo này.

## Các chuỗi đang có

- Vàng COMEX `GC=F`; USD/VND `VND=X`; SJC giá mua, giá bán, giá giữa và premium giữa theo cách ghép `available` của pipeline vàng.
- Tự nhận tất cả sản phẩm đang bật trong `financial_data/market_data/products.json`: hiện là đồng, bạc, Bitcoin, ETH, khí tự nhiên Henry Hub, dầu WTI và Brent NYMEX Last Day Financial.
- Tính thêm tỷ lệ vàng/bạc futures, ETH/BTC và chênh lệch Brent–WTI trên các ngày cùng có dữ liệu, không điền giá cho ngày thiếu.

Nhóm thống kê chung hiện có **17 chuỗi**, gồm tỷ lệ/chênh lệch, các phía báo giá và VN-Index. Khi thêm sản phẩm vào config nguồn và nguồn đã có CSV, lần chạy tiếp theo tự tính thống kê cho sản phẩm mới.

Nhóm `vietnam/` có riêng **1.517 cổ phiếu và 4 chỉ số**, được khám phá và cập nhật tự động theo toàn bộ danh sách HOSE/HNX/UPCoM. Không cần khai báo Yahoo từng mã. Các Excel trong `stocks/` là bộ dữ liệu lịch sử riêng; giá hiện tại và thống kê mới dùng collector thị trường Việt Nam.

## Những thống kê được tính

| Nhóm | Giá trị |
| --- | --- |
| Giá và dữ liệu | Giá cuối cùng, ngày/giờ báo giá nếu nguồn có, ngày quan sát trước, thay đổi tuyệt đối và %, số ngày giữa hai báo giá, volume, spread mua/bán, số dòng/cờ chất lượng |
| Thống kê giá | Mean, median, min, max, sample/population standard deviation, sample variance, MAD, IQR, coefficient of variation, skewness, excess kurtosis |
| Phân phối | P01/P05/P25/P50/P75/P95/P99, z-score và empirical percentile của giá cuối cùng |
| Cửa sổ | Toàn lịch sử; **7/30/60/90/180/365/1095/1825 ngày lịch**; **20/30/60/90/120/200/252/365 quan sát** |
| Biến động và rủi ro | Mean/std lợi suất, realized volatility năm hóa, downside deviation, Sharpe với risk-free=0, Sortino với target=0, tần suất tăng/giảm/không đổi, historical VaR95/ES95 |
| Drawdown | Max/current drawdown %, mức giảm tuyệt đối, ngày đỉnh/đáy/hồi phục, thời gian dưới đỉnh dài nhất |
| Kỹ thuật | SMA20/30/50/60/100/200/252/365; EMA20/50/200; khoảng cách đến MA; RSI14 Wilder; ATR14 Wilder; MACD12/26/9; Bollinger20; min/max **giá đóng cửa** 52 tuần; thống kê volume 20 quan sát |
| Thời gian nắm giữ | Lợi suất thực tế 1 tuần, 1/3/6 tháng, 1/3/5 năm và YTD; CAGR khi đường giá hợp lệ; phân phối các kỳ nắm giữ lịch sử 3/6/12 tháng |
| Theo lịch | Lợi suất từng tháng/năm và seasonality theo tháng, chỉ tổng hợp các tháng đã hoàn tất |
| Liên tài sản | Pearson correlation và beta từ các lợi suất có cùng cặp ngày bắt đầu/kết thúc |
| Quy đổi | Đồng USD/pound sang USD/tấn mét; vàng/bạc theo ounce và SJC theo lượng sang giá/gram |

`sample_std` của giá có cùng đơn vị với giá, còn `simple_return_pct.sample_std` là độ lệch chuẩn lợi suất theo điểm phần trăm. Ví dụ 30 ngày lịch có thể chỉ có khoảng 20–22 báo giá của hàng hóa, trong khi crypto có thể có 30 báo giá. Mỗi cửa sổ ghi số quan sát thật, số dòng loại và `full_history_available`.

Xem [định nghĩa/công thức](docs/metrics.md) và [đối chiếu với các skill](docs/skill-mapping.md).

## Chạy local

Với hai repo cùng nằm trong `D:\Coding\forex`:

```powershell
cd D:\Coding\forex\free_financial_data

# Kiểm tra cấu hình, không đọc dữ liệu giá hoặc ghi đầu ra
py -3 -m asset_stats --validate

# Mặc định đọc ../financial_data, ghi data/ và reports/
py -3 -m asset_stats

# Chỉ định đường dẫn nguồn hoặc ngày tính để tái lập kết quả
py -3 -m asset_stats --source-dir D:/Coding/forex/financial_data --as-of 2026-12-01

# Chạy kiểm thử offline
py -3 -m unittest discover -s tests -v
```

`--as-of` mặc định là ngày hiện tại tại Việt Nam và không được là ngày tương lai. Chỉ đọc các dòng có ngày không sau mốc này. `--output-dir` đổi thư mục dữ liệu; báo cáo được ghi ở `reports/build_report.json` cạnh thư mục đầu ra. Tên file nguồn và metadata được cấu hình tại [`statistics_config.json`](statistics_config.json).

## GitHub Actions

Workflow [`Update asset statistics`](.github/workflows/update-statistics.yml) chạy lúc **08:15 giờ Việt Nam**, với lượt thử lại nguồn công bố muộn lúc **23:15** (`15 1 * * *` và `15 16 * * *` UTC). Job chờ biên nhận hoàn tất cùng ngày/lượt từ repo nguồn rồi ghim đúng commit đó để tính toán. GitHub có thể xếp lịch trễ.

1. Chạy kiểm thử và validate config.
2. Đọc `upstream.repository`/`upstream.ref` từ `statistics_config.json`, checkout nguồn vào `_source/`.
3. Tính lại thống kê và lịch sử dùng vẽ trên dữ liệu nguồn mới nhất đã commit; ghi riêng ngày quan sát và commit nguồn.
4. Tạo lại `site/`, tự commit/push dữ liệu và trang khi kết quả thay đổi; report có timestamp chỉ commit kèm khi có thay đổi dữ liệu/trang. Workflow Pages tiếp tục xuất bản bản mới.
5. Khi có tài sản lỗi/quá cũ, vẫn lưu những kết quả tính được, trả trạng thái `incomplete` và lưu artifact chẩn đoán.

Push/PR sửa code/config chỉ chạy kiểm thử. Chạy tay: **Actions → Update asset statistics → Run workflow** trên nhánh mặc định. Workflow chỉ ghi repo này, không cập nhật hay push repo giá nguồn.

Để lịch hoạt động, đưa thay đổi của **cả repo nguồn lẫn repo này** lên nhánh mặc định trên GitHub và bật Actions. Dữ liệu/config sản phẩm còn ở local chưa thể được workflow trên GitHub đọc. Với repo nguồn public không cần secret bổ sung; nếu nguồn private, thêm secret `FINANCIAL_DATA_READ_TOKEN` có quyền đọc repo nguồn. Token mặc định của workflow dùng để ghi repo thống kê.

## Quy tắc chất lượng và cách sử dụng

Giữ nguyên metadata về futures, FX tham chiếu, giá mua/bán và đơn vị. Giá cuối cùng là giá nguồn gần nhất tại ngày tính; thời điểm chạy không biến nó thành báo giá live. `latest` giữ báo giá nguồn kể cả bị nghi ngờ, còn `latest_usable` ghi báo giá gần nhất vượt qua bộ lọc; hãy đọc cả trạng thái và ngày của từng trường.

`latest_age_calendar_days` được tính tại `as_of_date` của snapshot. Khi đọc file ở một ngày khác, cần so lại ngày quan sát với đồng hồ hiện tại; một file cũ không tự cập nhật tuổi dữ liệu nếu workflow chưa chạy thành công.

FX bị gắn `suspect_close_scale_or_jump_over_20pct` được loại khỏi các phép tính nhưng vẫn có trong thông tin giá cuối cùng. Giá WTI âm được giữ trong thống kê mức giá; các phép lợi suất %/log cần giá dương nên báo rõ các cặp/path bị loại. Nến Brent có lỗi high/low vẫn có thống kê close, nhưng không dùng để tính ATR. Giá SJC mang từ ngày trước được giữ, có cờ `carried_quote`; số quan sát và việc năm hóa phản ánh chuỗi snapshot ngày của SJC.

Thiếu dữ liệu thì trả `null` và trạng thái cụ thể. Không thay số thiếu bằng 0, không điền giá qua ngày nghỉ, không nối lợi suất qua một dòng đã bị loại. Các tỷ lệ cùng nhãn ngày chưa đồng bộ giờ đóng cửa giữa thị trường.

Đây là các thống kê lịch sử của benchmark giá. Realized volatility, VaR/ES và tần suất lỗ lịch sử khác σ/xác suất của kịch bản dự báo trong skill; biến động giá futures chưa bao gồm roll, collateral, phí hay tracking của sản phẩm đầu tư. `skill_inputs.json` cung cấp đầu vào lịch sử để nghiên cứu tiếp với benchmark và độ mới phù hợp.

## Dashboard vĩ mô và dữ liệu cho skill

Xem [trang vĩ mô](https://lvhanh270597.github.io/free_financial_data/macro.html) và [tài liệu macro](docs/macro.md): 32 chuỗi gốc, 29 chỉ báo tự tính, rolling thống kê và JSON/CSV cho skill. Luồng hằng ngày bắt đầu thu thập lúc 08:15 và thử lại lúc 23:15 giờ Việt Nam; thống kê chờ đúng biên nhận nguồn. Không cần thêm secret ngoài token đọc repo nguồn đã cấu hình.

## Snapshot và hợp đồng dữ liệu 1.2

Đọc [current.json](https://lvhanh270597.github.io/free_financial_data/data/current.json) để chọn một snapshot cố định. Mọi JSON/CSV trong build có cùng build_id; manifest đầu ra giữ hash/dung lượng. Pages xuất bản cả manifest nguồn, lịch sử biểu đồ và OHLCV theo tài sản. Workflow kiểm tra endpoint sau deploy.

Xem [hợp đồng 1.2 và hướng dẫn chuyển consumer](docs/data-contract-1.2.md), [script đọc snapshot](examples/read_snapshot.py), [chỉ mục lịch sử](https://lvhanh270597.github.io/free_financial_data/data/history/index.json). Chất lượng có scope/kỳ rõ ràng, readiness theo policy, số mẫu và trạng thái warm-up. Giá đầu vào hiện tại là null nếu không đáp ứng policy; giá lịch sử/raw vẫn giữ đúng ngày. Giữ ít nhất ba build và mọi build chưa quá 24 giờ. Thời điểm hoặc lịch phiên/công bố chưa có chứng cứ giữ null.

[Kết quả bàn giao và kiểm chứng đợt 1](docs/build-handoff-report.md) ghi các workflow đã chạy, ví dụ JSON thực tế và phạm vi còn thiếu.

[Báo cáo build 1.2](docs/next-build-report.md) đối chiếu từng yêu cầu R1–R10, kết quả kiểm thử, snapshot và các phần còn thiếu chứng cứ hoặc cần triển khai ở Frameworks.
