(() => {
  const A=window.Atlas,{D,$,esc,fmt}=A;
  A.pages.updates=()=>{
    const o=D.operations || {},r=o.receipt || {},h=o.health || {},summary=h.summary || {};
    $("operation-cards").innerHTML=[["Tài sản theo ngày",`${summary.asset_current_ready ?? "—"} / ${D.asset_count || 16}`,"Đủ điều kiện tại lần tính"],["Chỉ tiêu vĩ mô",summary.macro_current_ready ?? "—","Đủ điều kiện tại lần tính"],["Dataset chuyên biệt",o.specialist_count ?? 0,"Kiểm tra từng trường trong độ phủ"],["Nguồn cần kiểm tra",o.source_issues?.length ?? 0,"Lần tải cuối thất bại"]].map(([label,value,note])=>`<article class="metric-card"><div class="metric-card-top">${esc(label)}</div><div class="metric-value">${esc(value)}</div><p class="muted">${esc(note)}</p></article>`).join("");
    $("operation-receipt").innerHTML=`<p>Ngày dữ liệu: <strong>${esc(A.dayText(D.as_of_date))}</strong></p><p>Thu thập kết thúc: ${esc(A.periodText(r.finished_at))}</p><p>${r.status==='completed_with_gaps'?"Đã thu thập xong; một số nguồn hoặc trường còn thiếu.":r.status==='completed'?"Đã thu thập xong.":"Chưa có biên nhận hoàn tất trong phiên này."}</p><p>Đọc cùng phiên: <a href="data/current.json">current.json</a> · <a href="data/pipeline_receipt.json">Biên nhận JSON</a></p>`;
    if(o.vietnam)$('operation-receipt').insertAdjacentHTML('beforeend',`<p>Cổ phiếu Việt Nam: <strong>${fmt(o.vietnam.stock_count,0)}</strong> mã và ${o.vietnam.index_count} chỉ số · ${fmt(o.vietnam.ready_count,0)} giá phiên hoàn tất đủ điều kiện tại lần tính. <a href="vietnam.html">Xem toàn thị trường</a></p>`);
    $("operation-issues").innerHTML=(o.source_issues || []).map(row=>`<tr><td>${esc(row.name || row.id)}</td><td>${esc(A.periodText(row.at))}</td><td><a href="coverage.html?q=${encodeURIComponent(row.id)}">Xem nguồn →</a></td></tr>`).join("") || '<tr><td colspan="3">Chưa ghi nhận nguồn tải thất bại.</td></tr>';
  };
  A.pages.downloads=()=>{$("download-list").innerHTML=(D.downloads || []).map(item=>`<a class="download-card" href="data/${esc(item.path)}"><strong>${esc(item.label)} <span aria-hidden="true">↗</span></strong><p>${esc(item.description)}</p><code>${esc(item.path)}</code></a>`).join("");};
})();
