(() => {
  const {D, $, esc, fmt, pages} = window.Atlas;
  const windows = ["1d", "30d", "90d", "180d", "365d"];
  const labels = {
    by_definition: "Theo định nghĩa",
    insufficient_history: "Thiếu lịch sử",
    no_price_route: "Thiếu cặp quy đổi",
    insufficient_coverage: "Thiếu nến",
    zero_benchmark_variance: "Biến động BTC quá thấp"
  };
  pages["binance-beta"] = () => {
    const report = D.binance_beta || {};
    const rows = report.assets || [];
    const summary = $("beta-summary");
    if (!rows.length) {
      summary.textContent = report.status === "invalid_source" ? "Bản dữ liệu chưa qua kiểm tra." : "Chưa có bản dữ liệu Binance Spot.";
    } else {
      const flags = [
        report.stale ? "Dữ liệu đã quá hạn." : "",
        report.partial_universe ? "Lịch sử niêm yết còn thiếu bằng chứng." : "",
        report.data_errors?.length ? `${report.data_errors.length} yêu cầu dữ liệu gặp lỗi.` : ""
      ].filter(Boolean).join(" ");
      summary.textContent = `${rows.length} tài sản · Mốc UTC ${report.as_of_utc}. ${flags}`;
      $("beta-downloads").hidden = false;
    }
    function render() {
      const query = $("beta-query").value.trim().toUpperCase();
      const order = $("beta-sort").value;
      const visible = rows.filter(row => row.ticker.toUpperCase().includes(query));
      if (order !== "ticker") {
        const value = row => row[`beta_${order}`] ?? -Infinity;
        visible.sort((a, b) => value(b) - value(a) || a.ticker.localeCompare(b.ticker));
      }
      $("beta-rows").innerHTML = visible.map(row => {
        const cells = windows.map(window => {
          const status = row[`status_${window}`];
          const beta = row[`beta_${window}`];
          const count = `${row[`valid_pairs_${window}`]}/${row[`expected_pairs_${window}`]}`;
          const btc = row[`btc_routed_pairs_${window}`];
          const thin = row[`quality_flags_${window}`]?.includes("thin_trading");
          const detail = status === "by_definition" ? labels[status]
            : [count, labels[status], btc ? `${btc} qua BTC` : "", thin ? "Thanh khoản thấp" : ""].filter(Boolean).join(" · ");
          return `<td><strong>${beta == null ? "—" : esc(fmt(beta, 3))}</strong><br><small class="muted">${esc(detail)}</small></td>`;
        }).join("");
        return `<tr><th scope="row">${esc(row.ticker)}</th>${cells}</tr>`;
      }).join("") || '<tr><td colspan="6">Không có kết quả.</td></tr>';
    }
    $("beta-query").addEventListener("input", render);
    $("beta-sort").addEventListener("change", render);
    render();
  };
})();
