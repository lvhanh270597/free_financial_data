# Dashboard theo thị trường

Giao diện được tổ chức theo ba nhu cầu: chọn thị trường, phân tích tài sản và kiểm tra dữ liệu. Trang chủ có Vàng, Crypto và Chứng khoán VN, ba chỉ tiêu bối cảnh và sáu tài sản theo dõi. Hàng hóa & năng lượng có trang riêng trong menu.

## Các trang

| Nhóm | Đường dẫn | Phạm vi |
| --- | --- | --- |
| Tổng quan | `index.html` | Ba thị trường chính và danh sách theo dõi |
| Thị trường | `gold.html` | Biểu đồ SJC/quốc tế, premium, GSR, mùa vụ và dữ liệu chuyên sâu |
| Thị trường | `crypto.html` | BTC, ETH, ETH/BTC; Bitview, IBIT và Deribit |
| Thị trường | `vietnam.html` | Toàn bộ cổ phiếu HOSE/HNX/UPCoM và bốn chỉ số; giá gốc và thống kê từng mã |
| Thị trường | `commodities.html` | Bạc, đồng, WTI, Brent, khí tự nhiên và Brent–WTI |
| Tài sản | `asset.html?asset=bitcoin` | Mẫu dùng chung cho 17 tài sản/chuỗi hiển thị |
| Phân tích | `macro.html` | Vĩ mô và lãi suất công cụ gốc Fed, ECB, BoJ, PBOC |
| Phân tích | `statistics.html` | Bảng thống kê đầy đủ, bộ lọc và so sánh |
| Phân tích | `correlations.html` | Ma trận, cặp lợi suất và scatter plot |
| Dữ liệu | `coverage.html` | Nguồn, phạm vi và điều kiện từng trường; hỗ trợ `?q=dataset_id` |
| Dữ liệu | `updates.html` | Biên nhận cập nhật và các nguồn tải thất bại |
| Dữ liệu | `downloads.html` | Các JSON/CSV và đầu vào cho reader |

Trang tài sản có bốn tab: Giá & thống kê, Chuyên sâu, Rủi ro, Nguồn & chất lượng. Thống kê mô tả dùng cửa sổ 30/60/365 ngày lịch, hiển thị N và ngày kết thúc. Trang thống kê tổng hợp vẫn giữ các cửa sổ và chỉ báo đầy đủ.

Phạm vi giá VN đã mở rộng sang [toàn bộ danh sách mã và VN-Index](vietnam-whole-market.md). Các trang `asset.html?asset=vn_fpt` dùng thống kê giá gốc và tải riêng dữ liệu từng mã. Các trang tài sản cũ vẫn giữ đường dẫn. Phiên sơ bộ, giá sai đơn vị và kỳ thiếu giữ khoảng trống; không lùi sang một giá cũ có số để thay thế kỳ thiếu. Báo cáo doanh nghiệp đã đối chiếu hiện có riêng HPG, giữ đúng kỳ lũy kế; giao diện đổi VND sang tỷ VND chỉ lúc trình bày. Rủi ro năm hóa HPG và định giá TTM chưa xác minh không được hiển thị thành kết quả sẵn dùng.

## Cấu trúc mã và dữ liệu tải

- `web/markets.json` khai báo nhóm thị trường, danh sách tài sản, chỉ tiêu chuyên sâu, đơn vị yêu cầu và tỷ lệ hiển thị. Thêm dữ liệu nguồn vẫn đi qua pipeline/adapter và hợp đồng dữ liệu hiện có.
- `asset_stats/site_views.py` tạo phần dữ liệu phục vụ giao diện, tái sử dụng chính sách readiness và kiểm tra theo từng trường. Giá hiện tại bị từ chối sẽ có giá trị `null`; lịch sử hợp lệ vẫn dùng cho biểu đồ và thống kê mô tả.
- `asset_stats/site.py` xuất 12 HTML, payload từng trang và lịch sử giá dùng chung cho các trang có cùng tài sản. File `assets/data.js` cũ được thay bằng `assets/routes.js` và các `assets/payloads/*.js`.
- `web/shared.js` cung cấp định dạng/biểu đồ; `market-common.js` cung cấp thành phần thị trường; các module còn lại phụ trách từng trang. `loader.js` chỉ tải dữ liệu và module cần thiết.

HTML/CSS/JS dùng đường dẫn tương đối, mở trực tiếp bằng `file://` hoặc chạy qua HTTP. Các payload có hash trong URL để đổi cache khi nội dung thay đổi; loader từ chối dữ liệu thuộc build khác. Tab hỗ trợ phím mũi tên/Home/End; menu điện thoại hỗ trợ Escape.

Không có lần thu thập hay tính lại snapshot số liệu trong đợt refactor giao diện này. Các alias JSON/CSV, schema 1.3, manifest, hash gốc và snapshot gzip giữ nguyên. Nguồn lỗi, hạn chế công bố, sơ bộ và chính sách chưa chấp nhận vẫn chặn giá dùng hiện tại. Trạng thái và tuổi dữ liệu được kiểm tra thêm khi mở trang; dữ liệu cũ không tự chuyển thành dữ liệu mới.

## Kiểm tra và xuất bản

```powershell
py -3 -m unittest discover -s tests -v
py -3 -m asset_stats.site --require-snapshot
py -3 -m asset_stats.smoke --data-dir site/data
```

Workflow Pages hiện có tiếp tục kiểm thử, tạo site và triển khai khi push thay đổi mã/giao diện; lịch cập nhật dữ liệu không thay đổi. Bằng chứng dung lượng, kiểm thử giao diện và xác minh sau triển khai nằm trong `docs/evidence/dashboard-markets*.json`.

Đã triển khai commit `5a1b2936bcba4d533323b07624bacaf3e557e232` qua [run Pages thành công](https://github.com/lvhanh270597/free_financial_data/actions/runs/47148344796). 144 kiểm thử qua trên GitHub; 435 endpoint khớp snapshot gồm 216 artifact. Trình duyệt kiểm tra 62 lượt trang trên HTTPS, gồm 12 HTML ở 320/390/1440 px và 17 tài sản; không gặp lỗi console hoặc tràn ngang. Xem [bằng chứng triển khai](evidence/dashboard-markets-deployment.json).

Payload dữ liệu riêng của trang chủ là **24.436 byte**, thay cho bundle chung **11.052.761 byte** trước đây; CSS và các module hiển thị tải riêng. Lịch sử mỗi tài sản chỉ xuất một lần để các trang dùng chung. Gói Pages sau build trên Linux là **252.589.012 byte** (khoảng 253 MB), vẫn dùng snapshot gzip và giữ nguyên toàn bộ alias dữ liệu. Đây là thay đổi giao diện và cách tải dữ liệu khi xem web; API cho skill giữ nguyên.
