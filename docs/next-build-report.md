# Bàn giao build 1.2 — ngày 02/12/2026

Yêu cầu đối chiếu: `Frameworks/research/free-financial-data-next-build.md`. Bản này sửa trong hai repo dữ liệu; không thay mã, bản cài hoặc ZIP của Frameworks.

## Kết quả theo yêu cầu

| ID | Kết quả | Bằng chứng/phạm vi |
|---|---|---|
| R1 | Đã sửa | Dòng nguồn cuối, báo giá cuối có số, giá lịch sử dùng được tách riêng. Null/excluded không được chấp thuận làm đầu vào kỳ mới. Fixture cả nhiều null cuối và toàn null. |
| R2 | Đã sửa | Target giữ kỳ nguồn có null; dependency có current/lag/role/reason. Test tháng, quý, daily không đồng bộ, weekly liquidity và synthetic FX. |
| R3 | Đã sửa cơ chế; thiếu lịch phiên production | Crypto gap 7 ngày không có daily annualized risk. Calendar session có version/coverage được hỗ trợ và thử bằng fixture; lịch nghỉ chính thức futures/FX chưa thu thập. Khoảng trống chưa xác minh không bị coi là zero missing sessions. |
| R4 | Đã sửa | OHLC eligibility khác ATR numerical availability và readiness. Có warm-up/sample counts/reasons cho các chỉ báo; lỗi OHLC tự phát hiện có issue riêng. |
| R5 | Đã sửa | Last attempt/success, tuổi quan sát và tuổi fetch tách biệt; derived kiểm tra từng thành phần. Policy trả approved value hoặc structured refusals; timestamp build không làm mới nguồn. |
| R6 | Có mẫu end-to-end; còn thiếu bằng chứng | Raw Yahoo timestamp, timezone, symbol/currency/instrument và payload lưu xuyên suốt. BTC/WTI đã đối chiếu với bytes gốc. BEA có release time/next scheduled event theo header thật. Closure, hợp đồng/expiry/roll, lịch phiên, fixing FX chưa có chứng cứ vẫn null/unverified. |
| R7 | Bàn giao reader mẫu; chưa migration Frameworks | `SnapshotSession`, cache/replay, bounded retry, restart rõ ràng, policy theo mục đích, fixtures. Chưa sửa shared reader/providers, bản cài hoặc ZIP Frameworks. |
| R8 | Đã tăng bảo vệ; đối chiếu có giới hạn | Retention ≥3 build và mọi build <24h; failure injection, validator và cross-file invariants, health, post-deploy smoke. 14 mẫu macro với BLS/Fed/BEA khớp; chưa có đối chiếu độc lập đầy đủ mọi giá/benchmark/technical. |
| R9 | Đã bắt đầu cho macro FRED | Baseline nhập lần đầu có first-seen quá khứ null; theo dõi kỳ mới và revision old/new với detection time/hash. Hai lượt giả lập có sửa kỳ đã qua test. Không dựng lại vintage trước thời điểm tracking. |
| R10 | Chưa triển khai các adapter chuyên biệt | COT, ETF flows/holdings/AUM, tồn kho, AISC/breakeven, crypto fundamentals mở rộng, chứng khoán/báo cáo Việt Nam và lịch sự kiện tổng quát cần các đợt riêng. Metadata sự kiện PCE chỉ là phần đã có chứng cứ. |

## Kiểm thử và cách chạy lại

Kho thống kê: **93 tests**. Kho nguồn: **28 market + 33 gold + 7 macro = 68 tests**. Các ca lỗi gồm nguồn thiếu/lỗi, giá cuối null/excluded/all-null, current/lag macro thiếu, nhiều tần suất, calendar gap, warm-up reset, policy SJC, flag chưa biết, component stale, pointer đổi, endpoint 503, hash sai, producer identity sai và prune giữa session. Test dùng fixture được phân biệt với dữ liệu thật đang công bố.

```powershell
py -3 -m unittest discover -s tests -v
py -3 -m asset_stats --validate
py -3 -m asset_stats --source-dir ..\financial_data
py -3 -m asset_stats.site --require-snapshot
py -3 -m asset_stats.smoke --data-dir site/data
py -3 examples/verify_price_evidence.py --data-dir data
py -3 examples/read_snapshot.py --cache-dir .preview/assessment-cache --asset bitcoin --macro DFII10
```

Chrome headless đã kiểm tra cả năm trang ở 1440px và 390px: biểu đồ, lọc/chọn tài sản, correlation, bảng 16 tài sản/61 macro, không lỗi JavaScript hoặc tràn ngang. Ca CPI YoY tháng 10/2026 được kiểm tra trực tiếp trên giao diện: kỳ đích tháng 10, giá trị trống và kết quả lịch sử giữ nhãn kỳ riêng.

CI lần đầu phát hiện runner Linux thiếu backward alias `Asia/Saigon`. Đã sửa validator tra canonical `Asia/Ho_Chi_Minh`, giữ nguyên identity đã công bố và thêm regression test. Các run thất bại trước sửa còn lưu trong Actions; kết quả cuối được ghi dưới đây.

## Nguồn và kiểm chứng kinh tế

- [BLS API](https://www.bls.gov/developers/api_signature_v2.htm): CPI SA, cùng period/định nghĩa với CPIAUCSL; 10 điểm tháng năm 2026.
- [Fed H.15](https://www.federalreserve.gov/releases/h15/): nominal và real 10 năm, đối chiếu đúng cột ngày; hai điểm, đơn vị percent.
- [BEA PCE tháng 10/2026](https://www.bea.gov/news/2026/personal-income-and-outlays-october-2026): MoM/YoY, hai điểm; kiểm tra sai số làm tròn 1 chữ số thập phân, không sửa chỉ số FRED để ép trùng.
- [BLS — CPI và shutdown 2025](https://www.bls.gov/cpi/additional-resources/2025-federal-government-shutdown-impact-cpi-faq.htm): giải thích baseline tháng 10/2025 thiếu. CPI YoY tháng 10/2026 tiếp tục null.

`source_comparison.json` giữ URL, thời điểm lấy, hash, bytes gốc và warehouse input hashes. BTC/WTI dùng `examples/verify_price_evidence.py` kiểm tra epoch → UTC → nhãn ngày và giá close đã làm tròn so với payload gốc. Đây là kiểm chứng provenance cùng nhà cung cấp, không phải xác nhận settlement/venue độc lập. Các kiểm thử công thức bằng fixture không thay thế việc đối chiếu tất cả định nghĩa kinh tế.

## Snapshot công khai và workflow

Build: **`20261202T015837Z-efb9215ca276`**, schema 1/revision 1.2, tạo lúc **08:58:37 ngày 02/12/2026, Asia/Saigon**. Producer commit `ce4d4644c5b32a657b09218dea399e24a04bc58b`; upstream commit `ab1cc0bafa7a45265a36e11ee37837031873c58d`; cả hai `working_tree_dirty=false`. Data commit `1bfdc2a5f4c99eb0a88065228a7b2aa6041f4f06`.

- [Pointer công khai](https://lvhanh270597.github.io/free_financial_data/data/current.json).
- [Manifest cố định của build](https://lvhanh270597.github.io/free_financial_data/data/snapshots/20261202T015837Z-efb9215ca276/output_manifest.json).
- [Action tính thống kê](https://github.com/lvhanh270597/free_financial_data/actions/runs/46791347992): success, 93 tests và build/site/package verification thành công.
- [Action deploy và kiểm tra endpoint](https://github.com/lvhanh270597/free_financial_data/actions/runs/46791565786): **success**, xác minh **113 endpoint / 55 file** (aliases và URL snapshot, cùng pointer/manifest). [Bản sao kết quả smoke từ artifact](evidence/deploy-smoke-1.2.json).
- [Dashboard](https://lvhanh270597.github.io/free_financial_data/).

Có **55 file dữ liệu**, 16 tài sản và 61 chuỗi/chỉ báo vĩ mô. Health tại thời điểm build: không có lỗi chuỗi, 16 current asset inputs và 59 current macro inputs đáp ứng default daily-context policy; hai CPI YoY có target thiếu được từ chối đúng. Đây là policy bối cảnh ngày, không xác nhận giao dịch trong phiên hoặc nến đóng.

[JSON mẫu thực tế](evidence/contract-1.2-samples.json) giữ identity, health, Bitcoin/WTI timestamps, CPI missing dependency, PCE release/tracking và kết quả đối chiếu. Một phần đầu ra của snapshot:

```json
{
  "bitcoin": {
    "date": "2026-11-30",
    "value": 59535.6601562,
    "source_timestamp_utc": "2026-11-30T00:00:00+00:00",
    "timestamp_kind": "provider_chart_timestamp; boundary_semantics_unverified",
    "is_closed": null
  },
  "cpi_yoy": {
    "target_period": "2026-10-01",
    "target_value": null,
    "last_computable_period": "2026-09-01",
    "missing_period": "2025-10-01",
    "missing_reason": "publisher_data_unavailable_shutdown_2025",
    "ready_for_use": false
  },
  "pce": {
    "observation_period": "2026-10-01",
    "released_at": "2026-11-25T08:30:00-05:00",
    "first_seen_at": null,
    "initial_import_at": "2026-12-02T01:01:41+00:00"
  }
}
```

Mẫu provenance được đối chiếu trực tiếp từ Pages: **4.458 quan sát BTC và 4.253 quan sát WTI** khớp epoch/ngày/giá close với payload gốc, theo dung sai làm tròn 12 chữ số có nghĩa. Reader đọc trực tiếp Bitcoin và DFII10 đã thành công; cache replay offline giữ nguyên build, policy từ chối CPI target thiếu. Một lượt full-smoke từ máy local gặp timeout/reset kết nối ở nhiều file; không ghi nhận lượt đó là pass. Bằng chứng full-smoke xuất bản dùng kết quả runner GitHub và artifact sau deploy.

Kho nguồn đã chạy thành công:

- [Macro fetch + đối chiếu nguồn](https://github.com/lvhanh270597/financial_data/actions/runs/46787195576).
- [Market fetch + raw metadata](https://github.com/lvhanh270597/financial_data/actions/runs/46787469774).
- [Gold fetch + trạng thái từng nguồn](https://github.com/lvhanh270597/financial_data/actions/runs/46788125480).
- [Kiểm thử metadata BEA release](https://github.com/lvhanh270597/financial_data/actions/runs/46788990698).

Hợp đồng và bảng migration: [data-contract-1.2.md](data-contract-1.2.md). Field cũ `latest`/macro CSV `date,value` giữ nghĩa last-computable để tương thích; consumer hiện tại phải dùng newest source/target và đánh giá policy. Reader mẫu không tự fallback sang build khác khi một file lỗi.
