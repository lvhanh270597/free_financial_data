(() => {
  const A=window.Atlas,{D,$,esc,fmt}=A;
  A.pages.index=()=>{
    $("market-overview").innerHTML=(D.market_summaries || []).map(m=>`<article class="market-tile"><div class="market-tile-heading"><span class="market-symbol" aria-hidden="true">${esc(m.icon)}</span><span class="scope-pill">${esc(m.scope)}</span></div><h2><a href="${esc(m.page)}.html">${esc(m.label)} →</a></h2><p>${esc(m.description)}</p><div class="market-tile-prices">${m.asset_views.map(v=>{const q=A.checked(v.quote);return `<div><a href="asset.html?asset=${encodeURIComponent(v.id)}">${esc(v.label)}</a><strong>${fmt(q.value)} <small>${esc(v.unit)}</small></strong><span>${esc(A.periodText(q.period))}${q.ready?"":" · "+esc(A.reasonText(q.reasons))}</span></div>`;}).join("")}</div><a class="market-open" href="${esc(m.page)}.html">Vào thị trường <span aria-hidden="true">↗</span></a></article>`).join("");
    A.renderDrivers("overview-context",D.context_cards || []);
    $("overview-table").innerHTML=A.marketRows(D.watchlist || [],true);
  };
})();
