(() => {
  "use strict";
  const A=window.Atlas,{esc,finite,fmt,dayText,sparkline,palette}=A;
  const reasonText=reasons=>{
    const text=(reasons || []).join(" ");
    if(text.includes("source_policy_not_accepted"))return "Cần chấp nhận nguồn";
    if(text.includes("no_matched_trades"))return "Không có khớp lệnh";
    if(text.includes("restricted"))return "Hạn chế công bố";
    if(text.includes("preliminary"))return "Số liệu sơ bộ";
    if(text.includes("fetch") || text.includes("source_unavailable"))return "Nguồn cần cập nhật";
    if(text.includes("stale"))return "Dữ liệu đã cũ";
    if(text.includes("unverified") || text.includes("mismatch"))return "Cần xác minh";
    if(text.includes("forecast") || text.includes("acceptance"))return "Cần xem điều kiện";
    return "Chưa đủ dữ liệu";
  };
  const periodText=value=>{
    if(!value)return "Chưa có kỳ";
    if(!value.includes("T"))return dayText(value);
    const d=new Date(value);
    return Number.isNaN(+d)?"Chưa rõ thời điểm":new Intl.DateTimeFormat("vi-VN",{dateStyle:"short",timeStyle:"short",timeZone:"Asia/Ho_Chi_Minh"}).format(d);
  };
  const unitText=value=>({percent:"%",percent_per_year:"% / năm",percent_native_repo_rate:"% / kỳ hạn",ratio:"tỷ lệ",index:"điểm",index_points:"điểm",contracts:"hợp đồng",metric_tonnes:"tấn",Troy_Ounce:"oz t",BTC:"BTC",USD_per_BTC:"USD / BTC",USD_per_barrel:"USD / thùng",shares:"cổ phiếu"}[value] || String(value || "").replaceAll("_"," "));
  const nativeFormatters=new Map();
  function checked(quote){
    const q={...(quote || {})},reasons=[...(q.reasons || [])],now=new Date();
    if(q.period){
      try{
        const zone=q.source_timezone || 'UTC';
        if(!nativeFormatters.has(zone))nativeFormatters.set(zone,new Intl.DateTimeFormat("sv-SE",{timeZone:zone,year:"numeric",month:"2-digit",day:"2-digit"}));
        const nativeDay=nativeFormatters.get(zone).format(now);
        const age=q.period.includes("T")?(now-new Date(q.period))/86400000:(Date.parse(nativeDay)-Date.parse(q.period))/86400000;
        if(age<0)reasons.push("future_observation");
        if(age>(q.max_observation_age_days ?? 7))reasons.push("observation_stale");
      }catch(_){reasons.push("source_timezone_unverified");}
    }
    if(q.last_successful_fetch_at && (now-new Date(q.last_successful_fetch_at))/86400000>(q.max_fetch_age_days ?? 3))reasons.push("source_fetch_stale");
    q.ready=Boolean(q.ready && finite(q.value) && reasons.length===0);q.reasons=[...new Set(reasons)];
    if(!q.ready)q.value=null;
    return q;
  }
  const href=value=>typeof value==="string" && (/^https:\/\//.test(value) || /^data\/[a-zA-Z0-9_./-]+$/.test(value))?value:null;
  const viewPoints=view=>A.D.charts?.series?.[view.id]?.points || view.points || [];
  function sourceDetails(q){
    return `<details class="metric-source"><summary>Nguồn &amp; điều kiện</summary><p>${esc(q.note || "Giữ đúng ngày quan sát, đơn vị và định nghĩa của nguồn.")}</p>${q.last_successful_fetch_at?`<p>Lấy thành công: ${esc(periodText(q.last_successful_fetch_at))}</p>`:""}${q.reasons?.length?`<p class="source-reasons">${esc(q.reasons.join("; "))}</p>`:""}${href(q.source_url)?`<a href="${esc(q.source_url)}" target="_blank" rel="noopener">Nguồn gốc ↗</a>`:""}${href(q.download)?` <a href="${esc(q.download)}">JSON</a>`:""}</details>`;
  }
  function marketCard(view){
    const q=checked(view.quote),link=`asset.html?asset=${encodeURIComponent(view.id)}`;
    return `<article class="metric-card market-price-card"><div class="metric-card-top"><a class="table-link" href="${link}">${esc(view.label)}</a><span class="asset-badge">${esc(view.symbol)}</span></div><div class="metric-value">${fmt(q.value)}<small>${esc(view.unit)}</small></div><div class="metric-bottom"><span class="mini-status ${q.ready?"":"warn"}">${q.ready?"Có dữ liệu":esc(reasonText(q.reasons))}</span><span class="date">${esc(periodText(q.period))}</span></div>${sparkline(viewPoints(view),view.market==="gold"?palette.gold:palette.blue)}<a class="card-detail" href="${link}">Xem tài sản →</a></article>`;
  }
  function renderDrivers(id,cards){
    const host=A.$(id);if(!host)return;
    host.innerHTML=cards.length?cards.map(card=>{const q=checked(card),scale=card.display_multiplier ?? 1;return `<article class="driver-card"><div class="driver-heading">${esc(card.label)}</div><strong class="driver-value">${fmt(q.ready?q.value*scale:null)} <small>${esc(unitText(card.display_unit || card.unit))}</small></strong><div class="driver-meta"><span class="mini-status ${q.ready?"":"warn"}">${q.ready?"Có dữ liệu":esc(reasonText(q.reasons))}</span><span>${esc(periodText(q.period))}</span></div>${sourceDetails({...q,note:card.note})}</article>`;}).join(""):'<div class="empty-state">Chưa có chỉ tiêu phù hợp trong phạm vi dữ liệu hiện tại.</div>';
  }
  function marketRows(views,withUnit=false){
    return views.map(v=>{const q=checked(v.quote);return `<tr><td><a class="table-link asset-name" href="asset.html?asset=${encodeURIComponent(v.id)}">${esc(v.label)}</a><span class="unit-label">${esc(v.symbol)}</span></td><td class="table-value">${fmt(q.value)}</td>${withUnit?`<td>${esc(v.unit)}</td>`:""}<td>${esc(periodText(q.period))}</td><td><span class="mini-status ${q.ready?"":"warn"}">${q.ready?"Có dữ liệu":esc(reasonText(q.reasons))}</span></td><td><a class="text-link" href="asset.html?asset=${encodeURIComponent(v.id)}">Chi tiết →</a></td></tr>`;}).join("");
  }
  function setupTabs(){
    const tabs=[...document.querySelectorAll('[role="tab"]')];
    function activate(tab){tabs.forEach(t=>{const active=t===tab;t.setAttribute("aria-selected",String(active));t.tabIndex=active?0:-1;document.getElementById(t.getAttribute("aria-controls")).hidden=!active;});}
    tabs.forEach((tab,index)=>{tab.addEventListener("click",()=>activate(tab));tab.addEventListener("keydown",event=>{let next;if(event.key==="ArrowRight")next=(index+1)%tabs.length;else if(event.key==="ArrowLeft")next=(index+tabs.length-1)%tabs.length;else if(event.key==="Home")next=0;else if(event.key==="End")next=tabs.length-1;else return;event.preventDefault();activate(tabs[next]);tabs[next].focus();});});
  }
  Object.assign(A,{reasonText,periodText,unitText,checked,sourceDetails,marketCard,renderDrivers,marketRows,setupTabs,viewPoints});
})();
