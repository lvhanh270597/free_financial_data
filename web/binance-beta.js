(() => {
  const {D, $, esc, fmt, finite, dayText, stamp, iso, empty, lineChart, resizeCallbacks, pages} = window.Atlas;
  const windows = {"1d": "24 giờ", "30d": "30 ngày", "90d": "90 ngày", "180d": "180 ngày", "365d": "365 ngày"};
  const expected = {"1d": 288, "30d": 30, "90d": 90, "180d": 180, "365d": 365};
  const labels = {
    by_definition: "Theo định nghĩa",
    insufficient_history: "Thiếu lịch sử niêm yết",
    no_price_route: "Thiếu cặp quy đổi",
    insufficient_coverage: "Thiếu cặp lợi suất",
    zero_benchmark_variance: "Biến động BTC quá thấp"
  };
  const dayMs = 86400000;
  const pageSize = 12;

  async function fetchHistory(ref) {
    const response = await fetch(ref.path + "?build=" + encodeURIComponent(D.build_id || "latest"));
    if (!response.ok) throw new Error("Không tải được chuỗi lịch sử.");
    const bytes = await response.arrayBuffer();
    if (window.crypto?.subtle && ref.sha256) {
      const digest = await crypto.subtle.digest("SHA-256", bytes);
      const hash = [...new Uint8Array(digest)].map(b => b.toString(16).padStart(2, "0")).join("");
      if (hash !== ref.sha256) throw new Error("Chuỗi lịch sử đang cập nhật. Hãy tải lại trang.");
    }
    const history = JSON.parse(new TextDecoder().decode(bytes));
    if (D.build_id && history.build_id !== D.build_id) throw new Error("Chuỗi lịch sử thuộc bản dữ liệu khác.");
    return history;
  }

  pages["binance-beta"] = () => {
    const report = D.binance_beta || {};
    const rows = report.assets || [];
    const assets = new Map(rows.map(row => [row.asset_id, row]));
    const ref = D.binance_beta_history;
    const params = new URLSearchParams(location.search);
    let assetId = assets.has(params.get("asset")) ? params.get("asset") : assets.has("ETH") ? "ETH" : rows[0]?.asset_id;
    let win = Object.hasOwn(windows, params.get("window")) ? params.get("window") : "30d";
    let page = 0;
    let history;
    let loading = false;
    let historyError;
    const fetchedHistory = new Map();
    let activeRequest = 0;
    const assetControl = $("beta-asset");
    const rangeControl = $("beta-range");
    const windowControls = $("beta-windows");
    const table = $("beta-rows");
    const summary = $("beta-summary");
    $("beta-downloads").hidden = !rows.length;
    $("beta-history-download").hidden = !ref;
    if (ref) $("beta-history-download").href = ref.path;
    windowControls.innerHTML = Object.entries(windows).map(([key, label]) =>
      `<button type="button" data-window="${key}" aria-pressed="false">${label}</button>`).join("");
    assetControl.innerHTML = rows.map(row =>
      `<option value="${esc(row.asset_id)}">${esc(row.ticker)}</option>`).join("");
    assetControl.disabled = !rows.length;
    assetControl.value = assetId || "";
    rangeControl.disabled = true;
    const notes = [
      report.stale ? "Mốc mới nhất đã quá hạn." : "",
      report.partial_universe ? "Danh sách niêm yết tại một số mốc cũ được suy ra từ bằng chứng hiện có." : "",
      report.unresolved_symbols?.length ? `${report.unresolved_symbols.length} symbol lịch sử chưa đối chiếu được danh tính.` : "",
      report.data_errors?.length ? `${report.data_errors.length} yêu cầu dữ liệu bị lỗi.` : ""
    ];
    $("beta-limitations").textContent = notes.filter(Boolean).join(" ");
    if (report.stale) summary.classList.add("beta-warning");

    function shareState() {
      const next = new URL(location.href);
      if (assetId) next.searchParams.set("asset", assetId);
      next.searchParams.set("window", win);
      if (location.protocol !== "file:") window.history.replaceState(null, "", next);
    }

    function renderChart() {
      const asset = assets.get(assetId);
      const label = asset ? `${asset.ticker} · Beta ${windows[win]}` : "Diễn biến beta";
      $("beta-chart-title").textContent = label;
      $("beta-current").textContent = fmt(asset?.[`beta_${win}`], 3);
      const status = asset?.[`status_${win}`];
      $("beta-pairs").textContent = !asset || status === "by_definition" ? "—" :
        `${asset[`valid_pairs_${win}`]} / ${expected[win]}`;
      for (const button of windowControls.querySelectorAll("button")) {
        button.setAttribute("aria-pressed", String(button.dataset.window === win));
      }
      const note = $("beta-chart-note");
      const chart = $("beta-chart");
      const cutoffs = history?.cutoffs || [];
      if (!cutoffs.length || !asset) {
        $("beta-valid").textContent = "—";
        $("beta-chart-period").textContent = report.as_of_utc ?
          `Bản gần nhất · ${dayText(report.as_of_utc.slice(0, 10))}` : "Chưa có dữ liệu";
        chart.innerHTML = empty(loading ? "Đang tải chuỗi lịch sử…" : historyError ||
          (report.history_error ? "Chuỗi lịch sử đang chờ xác minh." : "Chưa có chuỗi lịch sử được xuất bản."));
        note.textContent = labels[status] || "";
        return;
      }
      const lastDay = cutoffs.at(-1);
      const end = stamp(lastDay);
      const whole = rangeControl.value === "all";
      const first = whole ? stamp(cutoffs[0]) : Math.max(stamp(cutoffs[0]), end - (Number(rangeControl.value) - 1) * dayMs);
      const source = history.assets?.[assetId]?.series?.[win] || [];
      const values = new Map(source.map(([i, beta, pairs, status]) => [cutoffs[i], {beta, pairs, status: history.statuses[status]}]));
      const points = [];
      for (let t = first; t <= end; t += dayMs) {
        const day = iso(t);
        points.push([day, values.get(day)?.beta ?? null]);
      }
      const valid = points.filter(([, value]) => finite(value)).length;
      $("beta-valid").textContent = `${valid} / ${points.length}`;
      $("beta-chart-period").textContent = `${dayText(iso(first))} – ${dayText(lastDay)} · Mỗi điểm lúc 00:00 UTC`;
      note.textContent = [labels[status], asset[`quality_flags_${win}`]?.includes("thin_trading") ? "Thanh khoản thấp tại mốc mới nhất" : "",
        asset[`btc_routed_pairs_${win}`] ? `${asset[`btc_routed_pairs_${win}`]} cặp quy đổi qua BTC tại mốc mới nhất` : "",
        valid < points.length ? "Khoảng trống là mốc thiếu dữ liệu" : ""].filter(Boolean).join(" · ");
      if (!valid) {
        chart.innerHTML = empty("Không có ước lượng beta hợp lệ trong khoảng này.");
        return;
      }
      lineChart("beta-chart", [{name: asset.ticker, color: "#7ce6d8", points}], {
        range: "all", guide: 1, label, fill: true, noun: "beta", axis: value => fmt(value, 2),
        detail: day => {
          const point = values.get(day);
          if (!point) return "Chưa có mốc tính";
          if (point.status === "by_definition") return labels[point.status];
          return [`${point.pairs}/${expected[win]} cặp lợi suất`, labels[point.status]].filter(Boolean).join(" · ");
        }
      });
    }

    function renderTable() {
      const query = $("beta-query").value.trim().toUpperCase();
      const sort = $("beta-sort").value;
      const filtered = rows.filter(row => row.ticker.toUpperCase().includes(query));
      filtered.sort((a, b) => {
        const x = a[`beta_${win}`], y = b[`beta_${win}`];
        if (sort !== "ticker") {
          if (finite(x) !== finite(y)) return finite(x) ? -1 : 1;
          if (finite(x) && x !== y) return sort === "ascending" ? x - y : y - x;
        }
        return a.ticker.localeCompare(b.ticker);
      });
      const pageCount = Math.ceil(filtered.length / pageSize);
      page = Math.min(page, Math.max(0, pageCount - 1));
      const start = page * pageSize;
      const visible = filtered.slice(start, start + pageSize);
      const updated = report.as_of_utc ? dayText(report.as_of_utc.slice(0, 10)) : "—";
      summary.textContent = rows.length ? `${rows.length} tài sản · ${updated}, 07:00 giờ Việt Nam${report.stale ? " · Dữ liệu đã quá hạn" : ""}` :
        "Chưa có bản dữ liệu Binance Spot.";
      $("beta-table-head").innerHTML = '<th scope="col">Tài sản</th>' + Object.entries(windows).map(([key, name]) =>
        `<th scope="col" class="${key === win ? "beta-selected-window" : ""}"${key === win && sort !== "ticker" ?
          ` aria-sort="${sort === "ascending" ? "ascending" : "descending"}"` : ""}>${name}</th>`).join("");
      table.innerHTML = visible.map(row => {
        const body = Object.keys(windows).map(key => {
          const value = row[`beta_${key}`];
          const status = row[`status_${key}`];
          const detail = status === "by_definition" ? labels[status] :
            [`${row[`valid_pairs_${key}`]}/${expected[key]}`, labels[status]].filter(Boolean).join(" · ");
          return `<td class="${key === win ? "beta-selected-window" : ""}"><span title="${esc(detail)}" class="${finite(value) ? "" : "beta-missing"}">${esc(fmt(value, 3))}</span></td>`;
        }).join("");
        const selected = row.asset_id === assetId;
        return `<tr class="${selected ? "beta-selected-row" : ""}"><th scope="row"><button type="button" data-asset="${esc(row.asset_id)}" aria-pressed="${selected}">${esc(row.ticker)}</button></th>${body}</tr>`;
      }).join("") || '<tr><td colspan="6" class="beta-table-empty">Không có tài sản phù hợp.</td></tr>';
      $("beta-prev").disabled = page === 0;
      $("beta-next").disabled = page + 1 >= pageCount;
      $("beta-page").textContent = filtered.length ? `${start + 1}–${start + visible.length} / ${filtered.length}` : "0 kết quả";
    }

    function selectAsset(id) {
      if (!assets.has(id)) return;
      assetId = id;
      assetControl.value = id;
      shareState();
      loadAssetHistory();
      renderTable();
    }
    assetControl.addEventListener("change", () => selectAsset(assetControl.value));
    rangeControl.addEventListener("change", renderChart);
    windowControls.addEventListener("click", event => {
      const button = event.target.closest("button[data-window]");
      if (!button) return;
      win = button.dataset.window;
      page = 0;
      shareState();
      renderChart();
      renderTable();
    });
    table.addEventListener("click", event => {
      const button = event.target.closest("button[data-asset]");
      if (!button) return;
      selectAsset(button.dataset.asset);
      assetControl.focus({preventScroll: true});
      $("beta-chart-title").scrollIntoView({block: "start"});
    });
    for (const id of ["beta-query", "beta-sort"]) {
      $(id).addEventListener(id === "beta-query" ? "input" : "change", () => { page = 0; renderTable(); });
    }
    $("beta-prev").addEventListener("click", () => { page--; renderTable(); });
    $("beta-next").addEventListener("click", () => { page++; renderTable(); });
    resizeCallbacks.push(renderChart);
    async function loadAssetHistory() {
      if (!ref || !assetId) {
        renderChart();
        return;
      }
      const index = [...assetId].reduce((total, letter) => total + letter.codePointAt(0), 0);
      const part = ref.parts ? ref.parts[index % ref.parts.length] : ref;
      const request = ++activeRequest;
      if (history?.assets?.[assetId]) {
        loading = false;
        historyError = undefined;
        renderChart();
        return;
      }
      history = undefined;
      historyError = undefined;
      loading = true;
      renderChart();
      try {
        if (!fetchedHistory.has(part.path)) fetchedHistory.set(part.path, fetchHistory(part));
        const data = await fetchedHistory.get(part.path);
        if (request !== activeRequest) return;
        history = data;
        if (rangeControl.options.length === 1) {
          const span = Math.round((stamp(data.cutoffs.at(-1)) - stamp(data.cutoffs[0])) / dayMs) + 1;
          const ranges = [7, 30, 60, 90, 180, 365].filter(days => days <= span);
          for (const days of ranges) rangeControl.add(new Option(`${days} ngày`, String(days)));
          rangeControl.disabled = !ranges.length;
        }
      } catch (error) {
        fetchedHistory.delete(part.path);
        if (request !== activeRequest) return;
        historyError = error.message || "Không đọc được chuỗi lịch sử.";
      } finally {
        if (request === activeRequest) {
          loading = false;
          renderChart();
        }
      }
    }
    loadAssetHistory();
    renderTable();
  };
})();
