# Toàn bộ cổ phiếu Việt Nam và VN-Index

Danh sách hiện tại đối chiếu từ VNDIRECT và Vietcap gồm **1.517 cổ phiếu**: HOSE 412, HNX 299, UPCoM 806. Cả hai nguồn khớp mã và sàn. VN-Index, VN30, HNX-Index và UPCoM-Index có lịch sử riêng. Danh sách được lấy lại mỗi lần chạy; mã mới được thêm tự động. Chứng quyền, quỹ, trái phiếu và mã hủy niêm yết thuộc loại khác, được loại khỏi tập cổ phiếu hiện tại.

Collector `vietnam_data` trong repo nguồn lấy khoảng năm năm lịch sử lần đầu, sau đó cập nhật phần chồng lấn 14 ngày vào mỗi lượt hằng ngày. Nguồn có bản gốc gzip theo SHA, CSV OHLCV theo mã và manifest hash/dung lượng; giá gốc và giá điều chỉnh tách riêng. Lần thử thất bại giữ dữ liệu trước đó và chặn giá dùng hiện tại. Chi tiết thu thập và đối chiếu nằm trong `financial_data/vietnam_data/README.md`.

## Dữ liệu công khai

| Đường dẫn | Nội dung |
| --- | --- |
| `data/vietnam/index.json` | Toàn bộ danh sách mã/sàn, trạng thái, giá phiên hoàn tất, tóm tắt và hash/bytes từng file |
| `data/vietnam/assets/FPT.json` | Lịch sử OHLCV, thống kê, nguồn và điều kiện dùng của FPT |
| `data/vietnam/assets/VNINDEX.json` | VN-Index theo điểm; không nhân 1000 |
| `data/assets/vnindex.json` | VN-Index trong thống kê chung và ma trận liên tài sản |
| `data/catalog.json` | Các ID `vn:FPT`, `vn:HPG`, `vn:VNINDEX` và đường dẫn tương ứng |

Các file thuộc cùng snapshot/schema 1.3 và có mặt trong manifest chung. Reader ghim `current.json`, lấy đúng snapshot gzip, kiểm tra SHA/size và build identity như các tài sản cũ. Ví dụ:

```powershell
py -3 examples/read_vietnam.py VNINDEX FPT VNM HPG
```

`SnapshotSession.vietnam(symbol)` kiểm tra lại tuổi quan sát và lần tải theo đồng hồ reader, trả giá đã được duyệt hoặc `null` cùng lý do. Đọc `calendar_windows`, `technical` và `conventions` của từng mã để biết phạm vi thống kê. Tải raw JSON độc lập vẫn dùng các alias cũ/mới, nhưng đọc nhiều file nhất quán cần ghim snapshot.

## Thống kê và ranh giới

- Cửa sổ 7/30/60/90/180/365/1095/1825 ngày lịch: N, mean, median, min/max, std mẫu/tổng thể, variance, phân vị, IQR, MAD, z-score, percentile, skewness/kurtosis và thống kê khối lượng.
- Lợi suất quan sát theo cặp phiên VN-Index thực trùng kỳ, loại đầu mút thiếu/không khớp lệnh và điểm gãy hệ số điều chỉnh của nguồn phát hiện trên 0,5%. Có std lợi suất, VaR95/ES95 khi đủ mẫu, tương quan/beta so VN-Index.
- SMA, EMA, RSI14, ATR14, MACD, Bollinger và mức đóng cửa 52 tuần dùng giá gốc và các quy tắc warm-up/khoảng trống hiện có. Sự kiện doanh nghiệp có thể làm đổi thang giá; đây không phải bộ chỉ báo theo giá điều chỉnh đã xác minh.
- Giữ drawdown giá gốc trong namespace `raw_price_drawdown`, không diễn giải thành tổng lợi suất của cổ đông. Không năm hóa rủi ro khi chưa chứng nhận lịch giao dịch sàn.
- Phiên trong ngày hiện tại giữ `is_preliminary=true`; giá dùng hiện tại lấy đúng kỳ nguồn hoàn tất gần nhất. Nếu kỳ đó thiếu, không khớp lệnh, sai đơn vị, quá cũ hoặc nguồn lỗi, giá duyệt là `null`; không tự lùi về giá cũ có số.
- Bộ này mở rộng **giá, khối lượng và thống kê cho toàn bộ mã**. Báo cáo tài chính đã đối chiếu, VSDC và các trường kế toán chuyên biệt vẫn giữ phạm vi HPG riêng; không tự dựng P/E, P/B hay BCTC cho các doanh nghiệp khác.

## Giao diện và vận hành

`vietnam.html` có bốn chỉ số, chọn mã để vẽ, tìm kiếm tên/mã, lọc sàn/trạng thái, sắp xếp và phân trang 50 dòng. `asset.html?asset=vn_fpt` dùng bốn tab tài sản và tải riêng lịch sử FPT. Dữ liệu cổ phiếu tải từ snapshot gzip đã ghim, được kiểm tra hash/bytes/build ngay trong trình duyệt. Trang chủ không tải lịch sử cả thị trường.

Khi mở local, dùng `py -3 -m http.server 8000 --directory site`; các trang cổ phiếu mới cần HTTP để đọc JSON. Các trang cũ vẫn dùng payload JS như trước.

Collector đã nối vào hai slot 08:15 và 23:15 giờ Việt Nam trong workflow nguồn; public workflow đợi completion receipt, ghim commit rồi tính lại/xuất bản. Không thêm secret. Tập cổ phiếu nằm trong namespace riêng nên ma trận chung chỉ bổ sung VN-Index, tránh tạo hơn một triệu cặp cổ phiếu trong mỗi lần build.
