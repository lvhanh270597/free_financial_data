(() => {
  const A=window.Atlas,{D,$,esc,fmt,finite,palette,rangeControl,ranges,lineChart,resizeCallbacks}=A;
  A.pages.asset=()=>{
    const v=D.asset_view,q=A.checked(v.quote);
    document.title=`${v.label} · ${v.market_label} · Financial Atlas`;
    $("asset-title").textContent=v.label;$("asset-description").textContent=v.description || v.symbol;
    $("asset-parent").textContent=v.market_label+" →";$("asset-parent").href=v.market_page;
    document.querySelectorAll('.nav-link').forEach(link=>{const active=link.dataset.route===v.market;link.classList.toggle('active',active);if(active)link.setAttribute('aria-current','page');else link.removeAttribute('aria-current');});
    $("asset-selector").innerHTML=(D.asset_index || []).map(item=>`<option value="${esc(item.id)}"${item.id===v.id?" selected":""}>${esc(item.label)} · ${esc(item.symbol)}</option>`).join("");
    $("asset-selector").addEventListener("change",()=>{location.href=`asset.html?asset=${encodeURIComponent($("asset-selector").value)}`;});
    $("asset-quote").innerHTML=`<div><span class="eyebrow">${esc(v.symbol)}</span><strong>${fmt(q.value)} <small>${esc(v.unit)}</small></strong></div><div><span class="mini-status ${q.ready?"":"warn"}">${q.ready?"Có dữ liệu":esc(A.reasonText(q.reasons))}</span><p>Quan sát ${esc(A.periodText(q.period))}</p></div>`;
    if(v.source_doc?.latest_source_observation){const latest=v.source_doc.latest_source_observation;const host=$('asset-latest-source');host.hidden=false;host.textContent=`Quan sát nguồn mới nhất: ${fmt(latest.value)} ${v.unit} · ${A.periodText(latest.period)}${latest.is_preliminary?' · phiên hiện tại, chưa duyệt đóng cửa':''}.`}
    function chart(){lineChart("asset-chart",[{name:v.label,color:v.market==="gold"?palette.gold:palette.blue,points:A.viewPoints(v)}],{range:ranges['asset-price'],label:v.label});}
    rangeControl('asset-price',chart);resizeCallbacks.push(chart);chart();
    $("asset-chart-note").textContent=v.quote.note || "Khoảng trống được giữ nguyên. Giá và benchmark theo nguồn, phù hợp bối cảnh dữ liệu ngày.";
    $("asset-statistics").innerHTML=(v.stats_rows || []).map(r=>`<tr><td>${r.days} ngày lịch</td><td>${fmt(r.count,0)}</td><td>${fmt(r.mean)}</td><td>${fmt(r.min)}</td><td>${fmt(r.max)}</td><td>${fmt(r.sample_std)}</td><td>${r.complete?"Đủ khoảng lịch sử":"Chưa đủ khoảng lịch sử"}</td></tr>`).join("");
    $("asset-statistics-note").textContent=(v.stats_scope || `Đơn vị ${v.unit}. Std mẫu dùng các quan sát thực có; N là số giá hợp lệ trong cửa sổ.`)+` Cửa sổ kết thúc ${A.periodText(v.stats_rows?.[0]?.last)}.`;
    A.renderDrivers('asset-drivers',v.drivers || []);$("asset-drivers-note").textContent=v.source_note || "";
    $("asset-risk").innerHTML=(v.risk || []).length?v.risk.map(r=>`<div class="distribution-card"><span class="label">${esc(r.label)}</span><strong>${fmt(r.value)} ${esc(r.unit)}</strong><small>${finite(r.value)?"Cửa sổ lịch sử 365 ngày":"Chưa đủ dữ liệu phù hợp"}</small></div>`).join(""):'<div class="empty-state">Chưa có bộ đo rủi ro chuẩn hóa cho tài sản này.</div>';
    $("asset-risk-note").textContent=v.stock_symbol?v.source_note:v.id==='hpg'?"Chưa hiển thị volatility năm hóa hoặc VaR khi chưa xác minh đầy đủ lịch giao dịch và phép ghép return. Báo cáo tài chính giữ nguyên kỳ; định giá TTM cần đối chiếu thêm.":"Các con số mô tả lịch sử theo quy ước của nguồn. Lợi suất tương lai có thể khác; khoảng trống và số quan sát ảnh hưởng kết quả.";
    $("asset-source").innerHTML=`<p><strong>${esc(v.symbol)}</strong> · ${esc(v.unit)} · ${esc(A.periodText(q.period))}</p><p>${esc(v.source_note || "")}</p>${A.sourceDetails(q)}<p><a href="coverage.html">Tra cứu toàn bộ nguồn &amp; độ phủ →</a></p><details><summary>Thông tin phiên dữ liệu</summary><p>${esc(D.build_id || "")}</p></details>`;
    A.setupTabs();
  };
})();
