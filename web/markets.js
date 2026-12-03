(() => {
  const A=window.Atlas,{D,$,esc,palette,lineChart,rangeControl,ranges,resizeCallbacks}=A;
  function init(){
    const m=D.market,views=m?.asset_views || [];
    $("market-title").textContent=m?.label || "Thị trường";$("market-description").textContent=m?.description || "";$("market-scope").textContent=m?.scope || "";
    if(m?.notice){$("market-notice").textContent=m.notice;$("market-notice").hidden=false;}
    $("market-cards").innerHTML=views.filter(v=>m.primary_assets.includes(v.id)).map(A.marketCard).join("");
    $("market-asset").innerHTML=views.map(v=>`<option value="${esc(v.id)}">${esc(v.label)}</option>`).join("");
    function chart(){const v=views.find(v=>v.id===$("market-asset").value);if(!v)return;$("market-chart-title").textContent=v.label+" · "+v.unit;$("market-detail-link").href=`asset.html?asset=${encodeURIComponent(v.id)}`;lineChart("market-chart",[{name:v.label,color:palette.blue,points:A.viewPoints(v)}],{range:ranges.market,label:v.label});$("market-chart-note").textContent=v.description || v.quote.note || "Lịch sử theo các quan sát thực có; giữ nguyên khoảng trống.";}
    rangeControl("market",chart);resizeCallbacks.push(chart);$("market-asset").addEventListener("change",chart);chart();
    A.renderDrivers("market-drivers",m?.drivers || []);$("market-table").innerHTML=A.marketRows(views);
  }
  for(const id of ["crypto","vietnam","commodities"])A.pages[id]=init;
})();
