/* Financial Atlas: static, local-file compatible, no requests or external scripts. */
(() => {
  "use strict";
  const D = window.MARKET_DATA;
  const $ = id => document.getElementById(id);
  const esc = value => String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const finite = value => typeof value === "number" && Number.isFinite(value);
  const fmt = (value, digits) => {
    if (!finite(value)) return "—";
    const a = Math.abs(value);
    const n = digits ?? (a >= 1000 ? 2 : a >= 1 ? 3 : a ? Math.min(12, Math.ceil(-Math.log10(a)) + 2) : 2);
    return new Intl.NumberFormat("vi-VN", {maximumFractionDigits:n}).format(value);
  };
  const pct = (value, signed = true) => finite(value) ? `${signed && value > 0 ? "+" : ""}${fmt(value, 2)}%` : "—";
  const tone = value => !finite(value) || Math.abs(value) < 1e-10 ? "neutral" : value > 0 ? "positive" : "negative";
  const dayText = iso => /^\d{4}-\d{2}-\d{2}$/.test(iso ?? "") ? `${iso.slice(8)}/${iso.slice(5,7)}/${iso.slice(0,4)}` : "—";
  const stamp = day => Date.parse(`${day}T00:00:00Z`);
  const iso = value => new Date(value).toISOString().slice(0,10);
  const names = {gold_world:"Vàng COMEX",sjc_buy:"SJC giá mua",sjc_sell:"SJC giá bán",sjc_mid:"SJC giá giữa",sjc_premium_mid_pct:"Premium SJC",usdvnd:"USD/VND",bitcoin:"Bitcoin",ethereum:"Ethereum",copper:"Đồng",silver:"Bạc",natural_gas:"Khí tự nhiên",wti:"Dầu WTI",brent:"Dầu Brent",gold_silver_ratio:"Vàng / Bạc",brent_wti_spread:"Brent − WTI",eth_btc_ratio:"ETH / BTC"};
  const labels = {gold_world:"Vàng",sjc_buy:"SJC mua",sjc_sell:"SJC bán",sjc_mid:"SJC giữa",usdvnd:"USD/VND",bitcoin:"BTC",ethereum:"ETH",copper:"Đồng",silver:"Bạc",natural_gas:"Gas",wti:"WTI",brent:"Brent"};
  const core = ["gold_world","silver","copper","wti","brent","natural_gas","bitcoin","ethereum","usdvnd"];
  const palette = {gold:"#bc8728",blue:"#4775c4",gray:"#bbc7d5",red:"#bd7771",green:"#418b79"};
  const rangeNames = {"1m":"1T","3m":"3T","6m":"6T","1y":"1N","3y":"3N",all:"Tất cả"};
  const ranges = {};
  const resizeCallbacks = [];
  const asset = id => D.assets[id];
  const latest = s => s?.latest_source_observation || s?.latest;
  const good = s => Boolean(latest(s) && s?.asset);
  const name = id => names[id] || asset(id)?.asset?.name || id;
  const short = id => labels[id] || name(id);
  const points = id => D.charts?.series?.[id]?.points || [];
  const unit = s => {
    const m = s?.asset || {};
    if (m.currency === "percentage_points") return "điểm %";
    if (m.unit === "silver_troy_ounces_per_gold_troy_ounce") return "oz bạc / oz vàng";
    return `${m.currency || ""} / ${{troy_ounce:"oz t",pound:"lb",barrel:"thùng",luong:"lượng"}[m.unit] || m.unit || "đơn vị"}`;
  };
  const axisValue = v => Math.abs(v) >= 1e9 ? `${fmt(v/1e9,1)} tỷ` : Math.abs(v) >= 1e6 ? `${fmt(v/1e6,1)} tr` : Math.abs(v) >= 1e4 ? `${fmt(v/1e3,1)}k` : fmt(v,Math.abs(v)<1?4:1);
  const todayVN = () => {
    const parts = new Intl.DateTimeFormat("en",{timeZone:"Asia/Ho_Chi_Minh",year:"numeric",month:"2-digit",day:"2-digit"}).formatToParts(new Date());
    const value = type => parts.find(p => p.type === type).value;
    return `${value("year")}-${value("month")}-${value("day")}`;
  };
  const age = s => good(s) ? Math.max(0,Math.floor((stamp(todayVN())-stamp(latest(s).date))/86400000)) : null;
  const state = s => !good(s) ? "error" : age(s) > (D.freshness_max_age_days ?? 7) ? "stale" : s.status;
  const stateLabel = value => ({ok:"Có dữ liệu",stale:"Giá đã cũ",latest_excluded:"Giá bị loại",no_usable_values:"Chưa đủ dữ liệu",error:"Lỗi nguồn"}[value] || value);
  const statusHtml = s => {const v=state(s);return `<span class="mini-status ${v === "ok" ? "" : v === "stale" ? "warn" : "bad"}">${esc(stateLabel(v))}</span>`;};
  const optionAssets = (select, selected) => {
    select.innerHTML = Object.keys(D.assets).filter(id => good(asset(id))).map(id => `<option value="${esc(id)}">${esc(name(id))}</option>`).join("");
    if (selected && good(asset(selected))) select.value = selected;
  };
  const empty = text => `<div class="chart-empty">${esc(text)}</div>`;

  function subtractMonths(day, n) {
    const d=new Date(stamp(day)),y=d.getUTCFullYear(),m=d.getUTCMonth()-n;
    return iso(Date.UTC(y,m,Math.min(d.getUTCDate(),new Date(Date.UTC(y,m+1,0)).getUTCDate())));
  }
  function rangeStart(end, range) {
    return range === "all" ? "0001-01-01" : subtractMonths(end, {"1m":1,"3m":3,"6m":6,"1y":12,"3y":36}[range] || 12);
  }
  function rangeControl(key, callback, initial="1y") {
    ranges[key] = initial;
    const holder = document.querySelector(`.range-control[data-for="${key}"]`);
    if (!holder) return;
    holder.innerHTML = Object.entries(rangeNames).map(([id,label]) => `<button type="button" data-range="${id}" class="${id===initial?"active":""}" aria-pressed="${id===initial}">${label}</button>`).join("");
    holder.addEventListener("click", event => {
      const button = event.target.closest("button[data-range]");
      if (!button) return;
      ranges[key] = button.dataset.range;
      holder.querySelectorAll("button").forEach(item => {item.classList.toggle("active",item===button);item.setAttribute("aria-pressed",String(item===button));});
      callback();
    });
  }
  function rollingMean(data, days) {
    let first=0,total=0,count=0;
    return data.map((point,index) => {
      if (finite(point[1])) {total+=point[1];count++;}
      const start = stamp(point[0])-(days-1)*86400000;
      while (first<index && stamp(data[first][0])<start) {if(finite(data[first][1])){total-=data[first][1];count--;}first++;}
      return [point[0],finite(point[1]) && count && stamp(data[0][0])<=start ? total/count : null];
    });
  }
  function observationMean(data, count) {
    let queue=[],total=0;
    return data.map(point => {
      if(!finite(point[1])) {queue=[];total=0;return [point[0],null];}
      queue.push(point[1]);total+=point[1];if(queue.length>count)total-=queue.shift();
      return [point[0],queue.length===count?total/count:null];
    });
  }
  function reducedSegment(data) {
    if(data.length<=650)return data;
    const out=[data[0]],step=Math.ceil(data.length/300);
    for(let i=1;i<data.length-1;i+=step){
      const bucket=data.slice(i,Math.min(i+step,data.length-1));
      if(!bucket.length)continue;
      let low=bucket[0],high=bucket[0];
      for(const p of bucket){if(p[1]<low[1])low=p;if(p[1]>high[1])high=p;}
      if(low[0]===high[0])out.push(low);else out.push(...[low,high].sort((a,b)=>a[0].localeCompare(b[0])));
    }
    out.push(data[data.length-1]);return out;
  }
  function lineChart(id, datasets, config={}) {
    const host=$(id);
    if(!host)return;
    const end = datasets.flatMap(s => s.points.length ? [s.points[s.points.length-1][0]] : []).sort().at(-1);
    if(!end){host.innerHTML=empty("Chưa có lịch sử cho chuỗi này.");return;}
    const begin=rangeStart(end,config.range || "1y");
    const sources=datasets.map(s => ({...s,points:s.points.filter(p=>p[0]>=begin && p[0]<=end)}));
    const usable=sources.flatMap(s=>s.points.filter(p=>finite(p[1])));
    if(!usable.length){host.innerHTML=empty("Không có giá hợp lệ trong khoảng đã chọn.");return;}
    const width=Math.max(300,host.clientWidth-32),height=285,left=73,right=25,top=20,bottom=40;
    const startTime=Math.min(...sources.flatMap(s=>s.points.length?[stamp(s.points[0][0])]:[]));
    const endTime=Math.max(stamp(end),startTime+86400000);
    let low=Math.min(...usable.map(p=>p[1])),high=Math.max(...usable.map(p=>p[1]));
    if(config.zero){low=Math.min(0,low);high=Math.max(0,high);}
    const pad=high===low?Math.abs(high)*.07 || 1:(high-low)*.12;
    low-=pad;high+=pad;
    const x=day=>left+(stamp(day)-startTime)/(endTime-startTime)*(width-left-right);
    const y=value=>top+(high-value)/(high-low)*(height-top-bottom);
    let svg=`<svg viewBox="0 0 ${width} ${height}" role="img" tabindex="0" aria-label="${esc(config.label || "Biểu đồ giá")}. Từ ${dayText(iso(startTime))} đến ${dayText(end)}. Dùng phím trái/phải để xem giá."><defs><linearGradient id="${id}-fill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="${sources[0].color}" stop-opacity=".13"/><stop offset="100%" stop-color="${sources[0].color}" stop-opacity="0"/></linearGradient></defs>`;
    for(let i=0;i<5;i++){
      const value=low+(high-low)*i/4,py=y(value);
      svg+=`<line class="chart-grid" x1="${left}" x2="${width-right}" y1="${py}" y2="${py}"/><text class="chart-axis" x="${left-12}" y="${py+4}" text-anchor="end">${esc(axisValue(value))}</text>`;
    }
    for(let i=0;i<5;i++){
      const time=startTime+(endTime-startTime)*i/4,day=iso(time);
      const text=(endTime-startTime)>650*86400000?`${day.slice(5,7)}/${day.slice(0,4)}`:`${day.slice(8)}/${day.slice(5,7)}`;
      svg+=`<text class="chart-axis" x="${left+(width-left-right)*i/4}" y="${height-12}" text-anchor="middle">${text}</text>`;
    }
    if(low<0 && high>0)svg+=`<line x1="${left}" x2="${width-right}" y1="${y(0)}" y2="${y(0)}" stroke="#b5c2d3" stroke-dasharray="4 4"/>`;
    sources.forEach((source,index)=>{
      const segments=[];let active=[];
      for(const p of source.points){if(finite(p[1]))active.push(p);else if(active.length){segments.push(active);active=[];}}
      if(active.length)segments.push(active);
      for(const segment of segments){
        const sample=reducedSegment(segment),path=sample.map((p,i)=>`${i?"L":"M"}${x(p[0]).toFixed(2)},${y(p[1]).toFixed(2)}`).join(" ");
        if(index===0 && config.fill!==false && datasets.length<=2 && sample.length>1)svg+=`<path d="${path} L${x(sample.at(-1)[0])},${height-bottom} L${x(sample[0][0])},${height-bottom} Z" fill="url(#${id}-fill)"/>`;
        svg+=`<path d="${path}" fill="none" stroke="${source.color}" stroke-width="${source.width || (index?1.5:2.1)}"${source.dash?' stroke-dasharray="5 4"':""} stroke-linejoin="round"/>`;
        if(sample.length===1)svg+=`<circle cx="${x(sample[0][0])}" cy="${y(sample[0][1])}" r="3" fill="${source.color}"/>`;
      }
    });
    svg+=`<line class="hover-line" x1="0" x2="0" y1="${top}" y2="${height-bottom}" stroke="#98a7bc" stroke-dasharray="3 3" visibility="hidden"/><circle class="hover-dot" r="4" fill="${sources[0].color}" stroke="white" stroke-width="2" visibility="hidden"/><rect class="chart-hit" x="${left}" y="${top}" width="${width-left-right}" height="${height-top-bottom}" fill="transparent"/></svg><div class="chart-tooltip" hidden></div>`;
    host.innerHTML=svg;
    const drawing=host.querySelector("svg"),hit=host.querySelector(".chart-hit"),tooltip=host.querySelector(".chart-tooltip"),cross=host.querySelector(".hover-line"),dot=host.querySelector(".hover-dot");
    const reference=sources[0].points.length?sources[0].points:sources.find(s=>s.points.length).points;
    const maps=sources.map(s=>new Map(s.points.map(p=>[p[0],p[1]])));
    let currentIndex=reference.length-1;
    function show(index){
      currentIndex=Math.max(0,Math.min(reference.length-1,index));const p=reference[currentIndex],px=x(p[0]);
      cross.setAttribute("x1",px);cross.setAttribute("x2",px);cross.setAttribute("visibility","visible");
      dot.setAttribute("visibility",finite(p[1])?"visible":"hidden");if(finite(p[1])){dot.setAttribute("cx",px);dot.setAttribute("cy",y(p[1]));}
      tooltip.innerHTML=`${dayText(p[0])}${sources.map((s,i)=>`<strong>${esc(s.name)}: ${esc(fmt(maps[i].get(p[0])))}${config.suffix?` ${esc(config.suffix)}`:""}</strong>`).join("")}`;
      tooltip.hidden=false;const scaled=px/width*drawing.getBoundingClientRect().width;
      tooltip.style.left=`${Math.max(8,Math.min(scaled+10,host.clientWidth-tooltip.offsetWidth-12))}px`;tooltip.style.top="8px";
    }
    hit.addEventListener("pointermove",event=>{
      const bounds=drawing.getBoundingClientRect(),px=(event.clientX-bounds.left)/bounds.width*width;
      const time=startTime+(px-left)/(width-left-right)*(endTime-startTime);
      let lo=0,hi=reference.length-1;while(lo<hi){const mid=Math.floor((lo+hi)/2);if(stamp(reference[mid][0])<time)lo=mid+1;else hi=mid;}
      if(lo>0 && Math.abs(stamp(reference[lo-1][0])-time)<Math.abs(stamp(reference[lo][0])-time))lo--;
      show(lo);
    });
    hit.addEventListener("pointerleave",()=>{tooltip.hidden=true;cross.setAttribute("visibility","hidden");dot.setAttribute("visibility","hidden");});
    drawing.addEventListener("keydown",event=>{if(event.key==="ArrowLeft" || event.key==="ArrowRight"){event.preventDefault();show(currentIndex+(event.key==="ArrowLeft"?-1:1));}});
  }
  function sparkline(data,color){
    const values=data.slice(-50).filter(p=>finite(p[1]));if(values.length<2)return "";
    const low=Math.min(...values.map(p=>p[1])),high=Math.max(...values.map(p=>p[1])),span=high-low || 1;
    const path=values.map((p,i)=>`${i?"L":"M"}${(i/(values.length-1)*240).toFixed(2)},${(27-(p[1]-low)/span*23).toFixed(2)}`).join(" ");
    return `<div class="sparkline" aria-hidden="true"><svg viewBox="0 0 240 30" preserveAspectRatio="none"><path d="${path}" fill="none" stroke="${color}" stroke-width="1.5" vector-effect="non-scaling-stroke"/></svg></div>`;
  }
  function card(id,title,gold=false){
    const s=asset(id);if(!good(s))return `<article class="metric-card"><div class="metric-card-top">${esc(title)}</div><div class="metric-value">—</div><div class="muted">Chưa có dữ liệu</div></article>`;
    const change=latest(s).return_from_previous_observation_pct;
    const move=finite(change)?pct(change):finite(latest(s).change_from_previous_observation)?`${latest(s).change_from_previous_observation>0?"+":""}${fmt(latest(s).change_from_previous_observation,2)} điểm %`:"—";
    return `<article class="metric-card ${gold?"gold-accent":""}"><div class="metric-card-top"><a class="table-link" href="statistics.html?asset=${encodeURIComponent(id)}">${esc(title)}</a><span class="asset-badge">${esc(s.asset.symbol)}</span></div><div class="metric-value">${fmt(latest(s).value)}<small>${esc(unit(s))}</small></div><div class="metric-bottom"><span class="${tone(change ?? latest(s).change_from_previous_observation)}">${esc(move)}</span><span class="date">${dayText(latest(s).date)}</span></div>${sparkline(points(id),gold?palette.gold:palette.blue)}</article>`;
  }
  function initHeader(){
    $("asof-date").textContent=dayText(D.as_of_date);
    const stale=Object.values(D.assets).filter(s=>state(s)!=="ok").length;
      const pipelineBad=D.pipeline_status && D.pipeline_status!=="ok";
      const macroBad=D.macro && D.macro.status!=="ok";
      $("data-status").textContent=stale?`${stale} chuỗi cần kiểm tra`:pipelineBad?"Lần cập nhật cần kiểm tra":macroBad?"Một số chỉ số thiếu kỳ mới":`${Object.keys(D.assets).length} chuỗi tài sản${D.macro?` · ${D.macro.indicator_count} vĩ mô`:""}`;
      $("data-status").classList.toggle("warning",stale>0 || pipelineBad || macroBad);
    $("source-summary").textContent=`Nguồn: financial_data · Ngày thống kê ${dayText(D.as_of_date)}`;
    const banner=$("freshness-banner") || $("gold-banner");
      if(banner && (stale || pipelineBad || macroBad)){banner.hidden=false;banner.textContent=stale?`Có ${stale} chuỗi bị lỗi, bị loại hoặc giá đã cũ so với ngày hiện tại. Kiểm tra trạng thái và ngày giá trước khi sử dụng.`:pipelineBad?"Lần cập nhật gần nhất chưa hoàn tất. Trang đang hiển thị phần dữ liệu đã lưu; kiểm tra ngày giá và trạng thái của từng tài sản.":"Một số chỉ số vĩ mô chưa tính được kỳ mới nhất do thiếu dữ liệu đầu vào. Xem ngày và trạng thái cụ thể trên trang Vĩ mô.";}
  }
  function initOverview(){
    $("headline-cards").innerHTML=card("gold_world","Vàng quốc tế",true)+card("sjc_mid","Vàng SJC giá giữa",true)+card("bitcoin","Bitcoin")+card("wti","Dầu WTI");
    optionAssets($("overview-asset"),good(asset("gold_world"))?"gold_world":null);
    function renderChart(){const id=$("overview-asset").value,s=asset(id);if(!good(s))return;const data=points(id),sets=[{name:name(id),color:id.startsWith("gold") || id.startsWith("sjc")?palette.gold:palette.blue,points:data}];if($("overview-ma").checked)sets.push({name:"Mean 30 ngày lịch",color:palette.blue,dash:true,points:rollingMean(data,30)});$("overview-chart-title").textContent=`${name(id)} · ${unit(s)}`;lineChart("overview-chart",sets,{range:ranges.overview,label:`Lịch sử ${name(id)}`});$("overview-chart-note").textContent=`${s.asset.symbol} · ${s.coverage.source_rows.toLocaleString("vi-VN")} quan sát nguồn · Dòng nguồn cuối ${dayText(latest(s).date)} · Khoảng trống được giữ nguyên.`;}
    rangeControl("overview",renderChart);resizeCallbacks.push(renderChart);$("overview-asset").addEventListener("change",renderChart);$("overview-ma").addEventListener("change",renderChart);renderChart();
    function rank(){const period=$("ranking-period").value,data=core.filter(id=>good(asset(id))).map(id=>({id,value:asset(id).momentum?.[period]?.return_pct})).filter(r=>finite(r.value)).sort((a,b)=>b.value-a.value),max=Math.max(...data.map(r=>Math.abs(r.value)),1);$("performance-ranking").innerHTML=data.length?data.map(r=>`<div class="ranking-row"><a class="table-link" href="statistics.html?asset=${r.id}">${esc(short(r.id))}</a><div class="bar-track"><div class="bar ${r.value<0?"loss":""}" style="width:${Math.max(2,Math.abs(r.value)/max*100)}%"></div></div><span class="ranking-value ${tone(r.value)}">${pct(r.value)}</span></div>`).join(""):empty("Chưa đủ lịch sử cho kỳ đang chọn.");}
    $("ranking-period").addEventListener("change",rank);rank();
    $("overview-table").innerHTML=Object.keys(D.assets).map(id=>{const s=asset(id);if(!good(s))return `<tr><td class="asset-name">${esc(name(id))}</td><td colspan="5" class="muted">Chưa tính được dữ liệu</td><td>${statusHtml(s)}</td></tr>`;const change=latest(s).return_from_previous_observation_pct,vol=s.calendar_windows?.["365"]?.returns?.annualized_log_volatility_pct;return `<tr><td><a class="table-link" href="statistics.html?asset=${id}"><div class="asset-name">${esc(name(id))}</div><div class="asset-sub">${esc(s.asset.symbol)}</div></a></td><td class="table-value">${fmt(latest(s).value)}<span class="unit-label">${esc(unit(s))}</span></td><td class="${tone(change)}">${pct(change)}<div class="asset-sub">${finite(change)?`${latest(s).return_gap_calendar_days} ngày lịch`:s.asset.kind==="signed_metric"?"Thống kê mức":""}</div></td><td class="${tone(s.momentum?.["3_months"]?.return_pct)}">${pct(s.momentum?.["3_months"]?.return_pct)}</td><td>${pct(vol,false)}</td><td class="table-date">${dayText(latest(s).date)}</td><td>${statusHtml(s)}</td></tr>`;}).join("");
  }
  function heatmap(id){
    const months=asset(id)?.historical_periods?.monthly || [],years=[...new Set(months.map(r=>r.period.slice(0,4)))].sort().reverse(),map=new Map(months.map(r=>[r.period,r]));
    let html='<table class="heatmap"><caption class="sr-only">Lợi suất giá từng tháng, phần trăm</caption><thead><tr><th scope="col">Năm</th>'+Array.from({length:12},(_,i)=>`<th scope="col">T${i+1}</th>`).join("")+'</tr></thead><tbody>';
    for(const year of years){html+=`<tr><th scope="row" class="year">${year}</th>`;for(let month=1;month<=12;month++){const row=map.get(`${year}-${String(month).padStart(2,"0")}`),v=row?.return_pct;const color=finite(v)?v>=0?`rgba(65,139,121,${Math.min(.6,.08+Math.abs(v)/18)})`:`rgba(189,119,113,${Math.min(.6,.08+Math.abs(v)/18)})`:"";html+=`<td class="${finite(v)?row.complete_calendar_period?"":"cell-incomplete":"missing"}" style="background:${color}" title="${finite(v)?`${esc(row.period)}: ${pct(v)}${row.complete_calendar_period?"":"; kỳ chưa hoàn tất"}`:"Thiếu baseline hoặc dữ liệu"}">${finite(v)?fmt(v,2):"—"}</td>`;}html+='</tr>';}
    $("gold-monthly-heatmap").innerHTML=html+'</tbody></table>';
  }
  function initGold(){
    $("gold-cards").innerHTML=card("sjc_mid","SJC giá giữa",true)+card("gold_world","Vàng quốc tế",true)+card("sjc_premium_mid_pct","Premium SJC",true)+card("gold_silver_ratio","Tỷ lệ vàng / bạc");
    const comparison=D.charts?.gold_comparison?.points || [];
    function compare(){lineChart("gold-comparison-chart",[{name:"SJC giá giữa",color:palette.gold,points:comparison.map(r=>[r[0],r[2]])},{name:"Quốc tế quy đổi",color:palette.blue,points:comparison.map(r=>[r[0],r[4]])},{name:"SJC mua",color:palette.gray,width:1,points:comparison.map(r=>[r[0],r[1]])},{name:"SJC bán",color:palette.gray,width:1,points:comparison.map(r=>[r[0],r[3]])}],{range:ranges["gold-comparison"],fill:false,label:"SJC và giá quốc tế quy đổi, VND trên lượng"});}
    function premium(){const p=points("sjc_premium_mid_pct");lineChart("gold-premium-chart",[{name:"Premium",color:palette.gold,points:p},{name:"Mean 30 ngày lịch",color:palette.blue,dash:true,points:rollingMean(p,30)}],{range:ranges["gold-premium"],zero:true,suffix:"%",label:"Premium SJC giá giữa"});}
    function ratio(){const p=points("gold_silver_ratio");lineChart("gold-ratio-chart",[{name:"Vàng / Bạc",color:palette.blue,points:p},{name:"SMA 200 quan sát",color:palette.gold,dash:true,points:observationMean(p,200)}],{range:ranges["gold-ratio"],label:"Tỷ lệ futures vàng bạc"});}
    rangeControl("gold-comparison",compare);rangeControl("gold-premium",premium);rangeControl("gold-ratio",ratio);resizeCallbacks.push(compare,premium,ratio);compare();premium();ratio();
    const p=asset("sjc_premium_mid_pct")?.calendar_windows?.["365"]?.price;
    $("premium-summary").textContent=p?`365 ngày lịch: mean ${fmt(p.mean,2)} điểm %, P05 ${fmt(p.p05,2)}, P95 ${fmt(p.p95,2)} · ${p.count} quan sát hợp lệ.`:"Chưa có thống kê premium.";
    $("gold-seasonality-asset").addEventListener("change",event=>heatmap(event.target.value));heatmap($("gold-seasonality-asset").value);
  }

  function initStatistics(){
    const initial=new URLSearchParams(location.search).get("asset");
    optionAssets($("detail-asset"),good(asset(initial))?initial:good(asset("gold_world"))?"gold_world":null);
    const currencies=[...new Set(Object.values(D.assets).filter(good).map(s=>s.asset.currency))].sort();
    $("stats-currency").innerHTML='<option value="all">Tất cả</option>'+currencies.map(c=>`<option value="${esc(c)}">${esc(c==="percentage_points"?"Điểm %":c==="ratio"?"Tỷ lệ":c)}</option>`).join("");
    let sortKey="name",direction=1;
    const selectedWindow=s=>$("stats-basis").value==="all_history"?s?.all_history:s?.[$("stats-basis").value]?.[$("stats-window").value];
    function updateWindows(){const basis=$("stats-basis").value,old=$("stats-window").value;const sample=Object.values(D.assets).find(good);const values=basis==="all_history"?[]:Object.keys(sample?.[basis] || {}).sort((a,b)=>Number(a)-Number(b));$("stats-window").innerHTML=values.map(v=>`<option value="${v}">${v} ${basis==="calendar_windows"?"ngày":"quan sát"}</option>`).join("");$("stats-window").disabled=basis==="all_history";if(values.includes(old))$("stats-window").value=old;else if(values.includes("365"))$("stats-window").value="365";}
    function renderTable(){
      const query=$("stats-search").value.trim().toLocaleLowerCase("vi"),currency=$("stats-currency").value,basis=$("stats-basis").value;
      const rows=Object.keys(D.assets).filter(id=>good(asset(id))).map(id=>{const s=asset(id),w=selectedWindow(s);return {id,s,w,name:name(id),count:w?.price?.count,mean:w?.price?.mean,min:w?.price?.min,max:w?.price?.max,std:w?.price?.sample_std,vol:w?.returns?.annualized_log_volatility_pct,drawdown:w?.drawdown?.max_drawdown_pct};}).filter(r=>(currency==="all" || r.s.asset.currency===currency) && `${r.name} ${r.s.asset.symbol} ${r.id}`.toLocaleLowerCase("vi").includes(query));
      rows.sort((a,b)=>{const av=a[sortKey],bv=b[sortKey];if(av==null && bv==null)return 0;if(av==null)return 1;if(bv==null)return -1;return direction*(typeof av==="string"?av.localeCompare(bv,"vi"):av-bv);});
      $("stats-table").innerHTML=rows.length?rows.map(r=>`<tr><td><button class="text-button asset-name" data-detail="${r.id}" type="button">${esc(r.name)}</button><span class="unit-label">${esc(unit(r.s))}</span></td><td>${fmt(r.count,0)}</td><td class="table-value">${fmt(r.mean)}</td><td>${fmt(r.min)}</td><td>${fmt(r.max)}</td><td>${fmt(r.std)}</td><td>${pct(r.vol,false)}</td><td class="${finite(r.drawdown)&&r.drawdown<0?"negative":"neutral"}">${pct(r.drawdown,false)}</td><td><span class="mini-status ${r.w?.status==="ok"?"":"warn"}">${r.w?.full_history_available?r.w?.excluded_observations?`${r.w.excluded_observations} dòng loại`:"Đủ lịch sử":"Chưa đủ lịch sử"}</span></td></tr>`).join(""):'<tr class="empty-row"><td colspan="9">Không có tài sản phù hợp bộ lọc.</td></tr>';
      $("stats-window-note").textContent=basis==="all_history"?`${rows.length} chuỗi · Toàn bộ lịch sử khả dụng; cửa sổ cụ thể theo ngày của từng nguồn.`:`${rows.length} chuỗi · ${$("stats-window").value} ${basis==="calendar_windows"?"ngày lịch, gồm hai đầu mút; số báo giá thực tế thay đổi theo lịch giao dịch.":"dòng nguồn cuối; các dòng bị loại được công bố trong kết quả."}`;
      document.querySelectorAll("[data-sort]").forEach(button=>{button.classList.toggle("active",button.dataset.sort===sortKey);button.classList.toggle("ascending",direction===1);button.closest("th").setAttribute("aria-sort",button.dataset.sort===sortKey?direction===1?"ascending":"descending":"none");});
      renderDistribution();
    }
    function renderDistribution(){const s=asset($("detail-asset").value),w=selectedWindow(s);if(!w){$("distribution-cards").innerHTML=empty("Chưa có cửa sổ thống kê này.");return;}const p=w.price,r=w.returns;
      const items=[["Trung vị",fmt(p.median),unit(s)],["Khoảng P05 – P95",`${fmt(p.p05)} – ${fmt(p.p95)}`,unit(s)],["Z-score giá cuối",fmt(p.current_zscore,2),"Mean/std bao gồm quan sát cuối"],["Percentile giá cuối",pct(p.current_percentile_le,false),"Tỷ lệ các giá không lớn hơn giá cuối"],["Historical VaR95",pct(r.historical_var95_loss_pct,false),`${r.valid_pairs} cặp return hợp lệ`],["Historical ES95",pct(r.historical_es95_loss_pct,false),r.tail_status==="insufficient_returns"?"Chưa đủ mẫu đuôi":`Khối đuôi ${fmt(r.tail_effective_observations,2)} quan sát`],["Tần suất giảm",pct(r.negative_return_frequency_pct,false),"Giữa các quan sát giá kề nhau"],["Drawdown tuyệt đối",fmt(w.drawdown.max_drawdown_absolute),unit(s)]];
      $("distribution-cards").innerHTML=items.map(([label,value,note])=>`<div class="distribution-card"><span class="label">${esc(label)}</span><strong>${esc(value)}</strong><small>${esc(note)}</small></div>`).join("");
    }
    function renderDetail(){
      const id=$("detail-asset").value,s=asset(id);if(!good(s))return;
      $("detail-heading").textContent=name(id);$("detail-meta").innerHTML=`${esc(s.asset.symbol)} · ${esc(unit(s))} · Dòng nguồn cuối <strong>${fmt(latest(s).value)}</strong> ngày ${dayText(latest(s).date)} · ${statusHtml(s)}`;
      lineChart("detail-chart",[{name:name(id),color:id.startsWith("sjc") || id.startsWith("gold")?palette.gold:palette.blue,points:points(id)}],{range:ranges.detail,label:`Lịch sử ${name(id)}`});
      const retained=s.retained_previous_observation?.observation;
      if(retained)$("detail-meta").append(document.createTextNode(` · Giá lịch sử giữ lại ${fmt(retained.value)} ngày ${dayText(retained.date)}`));
      const readiness=s.quality?.readiness?.daily_price;
      if(readiness && !readiness.ready_for_use)$("detail-meta").append(document.createTextNode(" · Cần kiểm tra trước khi dùng cho hiện tại"));
      const t=s.technical,indicators=[["EMA20",fmt(t.ema?.["20"])],["EMA50",fmt(t.ema?.["50"])],["SMA200",fmt(t.sma?.["200"])],["RSI14 Wilder",fmt(t.rsi14_wilder,2)],["ATR14 Wilder",fmt(t.atr14_wilder)],["MACD 12/26",fmt(t.macd_12_26)],["Close thấp 52 tuần",fmt(t.close_52_week_low)],["Close cao 52 tuần",fmt(t.close_52_week_high)]];
      $("detail-indicators").innerHTML=indicators.map(([label,value])=>`<div class="indicator-row"><span>${label}</span><strong>${value}</strong></div>`).join("");
      const periods=[["1_week","1 tuần"],["1_month","1 tháng"],["3_months","3 tháng"],["6_months","6 tháng"],["1_year","1 năm"],["year_to_date","YTD"]];
      $("detail-momentum").innerHTML=periods.map(([key,label])=>{const r=s.momentum[key];return `<div class="momentum-item" title="${esc(r?.status || "Thiếu dữ liệu")}${r?.baseline_date?`; baseline ${dayText(r.baseline_date)}`:""}"><span>${label}</span><strong class="${tone(r?.return_pct)}">${pct(r?.return_pct)}</strong></div>`;}).join("");
      $("detail-quality").textContent=`${s.coverage.usable_price_rows.toLocaleString("vi-VN")} mức giá dùng được / ${s.coverage.source_rows.toLocaleString("vi-VN")} dòng nguồn. ${s.coverage.excluded_rows} dòng loại; ${s.coverage.flagged_rows} dòng có cờ. Các phép tính % bỏ cặp có giá không dương. Chi tiết cờ và đơn vị có trong JSON.`;
      $("detail-download").href=`data/assets/${encodeURIComponent(id)}.json`;renderDistribution();
      try{const url=new URL(location.href);url.searchParams.set("asset",id);history.replaceState(null,"",url);}catch(_){/* local-file browsers may restrict History API */}
    }
    rangeControl("detail",renderDetail);resizeCallbacks.push(renderDetail);updateWindows();renderTable();renderDetail();
    $("stats-basis").addEventListener("change",()=>{updateWindows();renderTable();});$("stats-window").addEventListener("change",renderTable);$("stats-currency").addEventListener("change",renderTable);$("stats-search").addEventListener("input",renderTable);
    document.querySelectorAll("[data-sort]").forEach(button=>button.addEventListener("click",()=>{if(sortKey===button.dataset.sort)direction*=-1;else {sortKey=button.dataset.sort;direction=sortKey==="name"?1:-1;}renderTable();}));
    $("detail-asset").addEventListener("change",renderDetail);$("stats-table").addEventListener("click",event=>{const button=event.target.closest("button[data-detail]");if(!button)return;$("detail-asset").value=button.dataset.detail;renderDetail();$("detail-heading").scrollIntoView({behavior:"smooth",block:"center"});});
  }

  function matchedReturns(left,right,days){
    const start=stamp(D.as_of_date)-(days-1)*86400000;
    const build=id=>{const out=new Map(),p=points(id);for(let i=1;i<p.length;i++){const a=p[i-1],b=p[i];if(stamp(a[0])>=start && b[0]<=D.as_of_date && finite(a[1])&&finite(b[1])&&a[1]>0&&b[1]>0)out.set(`${a[0]}|${b[0]}`,{value:(b[1]/a[1]-1)*100,date:b[0]});}return out;};
    const l=build(left),r=build(right),out=[];for(const [key,value]of l){if(r.has(key))out.push({x:value.value,y:r.get(key).value,date:value.date});}return out;
  }
  function scatter(id,data,leftLabel,rightLabel){
    const host=$(id);if(data.length<2){host.innerHTML=empty("Chưa đủ cặp lợi suất chung để vẽ phân tán.");return;}
    const w=Math.max(300,host.clientWidth-32),h=280,l=62,r=20,t=17,b=49,xv=data.map(p=>p.x),yv=data.map(p=>p.y);
    let xmin=Math.min(...xv,0),xmax=Math.max(...xv,0),ymin=Math.min(...yv,0),ymax=Math.max(...yv,0);
    const xp=(xmax-xmin)*.12 || 1,yp=(ymax-ymin)*.12 || 1;xmin-=xp;xmax+=xp;ymin-=yp;ymax+=yp;
    const x=v=>l+(v-xmin)/(xmax-xmin)*(w-l-r),y=v=>t+(ymax-v)/(ymax-ymin)*(h-t-b);
    let html=`<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="Biểu đồ phân tán ${esc(leftLabel)} và ${esc(rightLabel)}, ${data.length} cặp lợi suất">`;
    for(let i=0;i<5;i++){const xx=xmin+(xmax-xmin)*i/4,yy=ymin+(ymax-ymin)*i/4;html+=`<line class="chart-grid" x1="${x(xx)}" x2="${x(xx)}" y1="${t}" y2="${h-b}"/><line class="chart-grid" x1="${l}" x2="${w-r}" y1="${y(yy)}" y2="${y(yy)}"/><text class="chart-axis" x="${x(xx)}" y="${h-b+19}" text-anchor="middle">${fmt(xx,1)}</text><text class="chart-axis" x="${l-10}" y="${y(yy)+4}" text-anchor="end">${fmt(yy,1)}</text>`;}
    html+=`<line x1="${x(0)}" x2="${x(0)}" y1="${t}" y2="${h-b}" stroke="#b8c5d6"/><line x1="${l}" x2="${w-r}" y1="${y(0)}" y2="${y(0)}" stroke="#b8c5d6"/>`;
    html+=data.map(p=>`<circle cx="${x(p.x)}" cy="${y(p.y)}" r="3.2" fill="#b68025" fill-opacity=".6"><title>${dayText(p.date)} · ${esc(leftLabel)} ${pct(p.x)} · ${esc(rightLabel)} ${pct(p.y)}</title></circle>`).join("");
    html+=`<text class="scatter-axis-label" x="${(w+l-r)/2}" y="${h-6}" text-anchor="middle">${esc(leftLabel)} · lợi suất %</text><text class="scatter-axis-label" transform="translate(15 ${(h-b+t)/2}) rotate(-90)" text-anchor="middle">${esc(rightLabel)} · lợi suất %</text></svg>`;host.innerHTML=html;
  }
  function initCorrelations(){
    if(!D.correlations?.length){$("correlation-matrix").innerHTML=empty("Chưa có cặp tài sản đủ dữ liệu để lập ma trận.");$("pair-scatter").innerHTML=empty("Chưa có dữ liệu lợi suất chung.");$("corr-window-note").textContent="Các tài sản hợp lệ sẽ được bổ sung ở lần cập nhật tiếp theo.";return;}
    const ids=[...new Set(D.correlations.flatMap(r=>[r.left,r.right]))],selected=new Set(core.filter(id=>ids.includes(id)));
    const windows=[...new Set(D.correlations.map(r=>r.calendar_days))].sort((a,b)=>a-b);let windowSize=windows.includes(365)?365:windows[0],selectedPair=null;
    const pairKey=r=>`${r.left}|${r.right}`;
    const find=(a,b)=>D.correlations.find(r=>r.calendar_days===windowSize && ((r.left===a&&r.right===b)||(r.left===b&&r.right===a)));
    $("corr-window-control").innerHTML=windows.map(n=>`<button type="button" data-window="${n}" class="${n===windowSize?"active":""}" aria-pressed="${n===windowSize}">${n===365?"1 năm":`${n} ngày`}</button>`).join("");
    $("corr-assets").innerHTML=ids.map(id=>`<label><input type="checkbox" value="${id}" ${selected.has(id)?"checked":""}>${esc(name(id))}</label>`).join("");
    function choosePair(row){
      if(!row)return;selectedPair=pairKey(row);$("pair-title").textContent=`${name(row.left)} × ${name(row.right)}`;
      $("pair-metrics").innerHTML=`<div><span class="label">Tương quan Pearson</span><strong>${fmt(row.pearson_correlation,2)}</strong><small>${row.status==="ok"?"Lợi suất cùng khoảng ngày":"Chưa đủ mẫu hoặc variance = 0"}</small></div><div><span class="label">Số cặp quan sát</span><strong>${fmt(row.pairs,0)}</strong><small>Tối thiểu ${D.correlation_min_pairs}</small></div><div><span class="label">Beta ${esc(short(row.left))} / ${esc(short(row.right))}</span><strong>${fmt(row.beta_left_on_right,2)}</strong><small>${dayText(row.first_return_end)} – ${dayText(row.last_return_end)}</small></div>`;
      scatter("pair-scatter",matchedReturns(row.left,row.right,windowSize),short(row.left),short(row.right));
      document.querySelectorAll(".matrix button[data-left]").forEach(button=>button.classList.toggle("selected",pairKey(find(button.dataset.left,button.dataset.right) || {})===selectedPair));
    }
    function render(){
      const chosen=ids.filter(id=>selected.has(id));$("corr-selection-count").textContent=`(${chosen.length}/${ids.length})`;
      let html='<table class="matrix"><caption class="sr-only">Ma trận hệ số tương quan Pearson giữa các tài sản</caption><thead><tr><th scope="col">Tài sản</th>'+chosen.map(id=>`<th scope="col" title="${esc(name(id))}">${esc(short(id))}</th>`).join("")+'</tr></thead><tbody>';
      for(const left of chosen){html+=`<tr><th scope="row">${esc(short(left))}</th>`;for(const right of chosen){
        if(left===right){const self=D.correlation_diagonal.find(r=>r.id===left && r.calendar_days===windowSize);html+=`<td class="diagonal" title="${esc(name(left))}: ${self?.pairs || 0} cặp; tự tương quan khi đủ mẫu và variance > 0">${finite(self?.value)?fmt(self.value,2):"—"}</td>`;continue;}
        const row=find(left,right),v=row?.pearson_correlation,valid=row?.status==="ok" && finite(v);const opacity=valid ? .1+Math.abs(v)*.77 : 0;
        const bg=valid?v>=0?`rgba(188,135,40,${opacity})`:`rgba(71,117,196,${opacity})`:"";
        html+=`<td class="${valid?"":"empty"}" style="background:${bg};color:${valid&&Math.abs(v)>.72?"#fff":"#40516a"}"><button type="button" data-left="${left}" data-right="${right}" title="${esc(name(left))} / ${esc(name(right))} · ${row?.pairs || 0} cặp · ${valid?fmt(v,3):"Chưa đủ dữ liệu"}" aria-label="${esc(name(left))} và ${esc(name(right))}, tương quan ${valid?fmt(v,2):"chưa đủ dữ liệu"}">${valid?fmt(v,2):"—"}</button></td>`;
      }html+='</tr>';}
      $("correlation-matrix").innerHTML=chosen.length?html+'</tbody></table>':empty("Chọn ít nhất một tài sản để xem ma trận.");
      $("corr-window-note").textContent=`Cửa sổ ${windowSize} ngày lịch đến ${dayText(D.as_of_date)}. Chỉ ghép return có cùng cả ngày trước và ngày sau. Ô “—” giữ nguyên khi thiếu ${D.correlation_min_pairs} cặp hoặc variance bằng 0.`;
      const available=D.correlations.filter(r=>r.calendar_days===windowSize && selected.has(r.left)&&selected.has(r.right));const ranked=available.filter(r=>r.status==="ok"&&finite(r.pearson_correlation)).sort((a,b)=>Math.abs(b.pearson_correlation)-Math.abs(a.pearson_correlation));
      $("correlation-ranking").innerHTML=ranked.length?ranked.slice(0,7).map(row=>`<button type="button" class="corr-rank-row" data-key="${pairKey(row)}"><span>${esc(short(row.left))} · ${esc(short(row.right))}<small>${row.pairs} cặp · ${windowSize} ngày lịch</small></span><strong class="corr-rank-value" style="color:${row.pearson_correlation>=0?palette.gold:palette.blue}">${fmt(row.pearson_correlation,2)}</strong></button>`).join(""):empty("Chưa có đủ dữ liệu cho các cặp đang chọn.");
      const current=available.find(r=>pairKey(r)===selectedPair) || ranked[0] || available[0];
      if(current)choosePair(current);else{selectedPair=null;$("pair-title").textContent="Chọn hai tài sản trong ma trận";$("pair-metrics").innerHTML="";$("pair-scatter").innerHTML=empty("Không có cặp được chọn.");}
    }
    $("corr-window-control").addEventListener("click",event=>{const button=event.target.closest("button[data-window]");if(!button)return;windowSize=Number(button.dataset.window);$("corr-window-control").querySelectorAll("button").forEach(b=>{b.classList.toggle("active",b===button);b.setAttribute("aria-pressed",String(b===button));});render();});
    $("corr-assets").addEventListener("change",event=>{const input=event.target;if(input.type!=="checkbox")return;if(input.checked)selected.add(input.value);else selected.delete(input.value);render();});
    function setSelection(values){selected.clear();values.forEach(id=>selected.add(id));$("corr-assets").querySelectorAll("input").forEach(input=>input.checked=selected.has(input.value));render();}
    $("corr-default").addEventListener("click",()=>setSelection(core.filter(id=>ids.includes(id))));$("corr-all").addEventListener("click",()=>setSelection(ids));
    $("correlation-matrix").addEventListener("click",event=>{const button=event.target.closest("button[data-left]");if(button)choosePair(find(button.dataset.left,button.dataset.right));});
    $("correlation-ranking").addEventListener("click",event=>{const button=event.target.closest("button[data-key]");if(button)choosePair(D.correlations.find(r=>r.calendar_days===windowSize && pairKey(r)===button.dataset.key));});resizeCallbacks.push(render);render();
  }
  function initMacro(){
    const current = s => s.target_period ? {date:s.target_period,value:s.target_value} : s.coverage?.last_source_period ? {date:s.coverage.last_source_period,value:s.coverage.latest_source_period_value} : s.latest;

    const M=D.macro, entries=Object.entries(M?.indicators || {});
    if(!entries.length){$("macro-status").textContent="Chưa có dữ liệu vĩ mô. Kiểm tra kết quả workflow cập nhật dữ liệu.";return;}
    const groupNames={rates:"Lãi suất",inflation:"Lạm phát",liquidity:"Thanh khoản",growth:"Lao động & tăng trưởng",usd:"USD",risk:"Rủi ro tài chính",fx:"Tỷ giá Fed",derived:"Tự tính"};
    const frequencies={daily:"Ngày",weekly:"Tuần",monthly:"Tháng",quarterly:"Quý"};
    const labelUnit=u=>({percent:"%",percentage_points:"điểm %",billion_USD:"tỷ USD",million_USD:"triệu USD",thousand_persons:"nghìn người",USD_per_hour:"USD/giờ",billion_chained_2017_USD_SAAR:"tỷ USD thực 2017, SAAR"}[u] || u);
    const macroAge=s=>current(s)?Math.max(0,Math.floor((stamp(todayVN())-stamp(current(s).date))/86400000)):null;
    const problems=entries.filter(([,s])=>s.status!=="ok" || macroAge(s)>s.indicator.max_age_days).length;
    $("macro-status").textContent=`${M.published_count} chuỗi công bố · ${M.computed_count} chỉ báo tự tính · ${problems?`${problems} chuỗi cần kiểm tra`:"Đã có dữ liệu cho tất cả chuỗi"}. Lấy dữ liệu mỗi ngày; chỉ số tháng/quý cập nhật theo lịch công bố.`;
    $("macro-status").classList.toggle("warning",problems>0);
    $("macro-coverage").textContent="Phạm vi hiện có: dữ liệu Mỹ, lãi suất tiền gửi ECB và sáu tỷ giá Fed. Chưa có quyết định BoE/BoJ/PBoC, CPI ngoài Mỹ, PMI, MOVE, COT, dòng ETF, tồn kho vật chất và lịch sự kiện.";
    const pick=id=>M.indicators[id];
    $("macro-cards").innerHTML=["us_10y_real_yield","us_cpi_yoy_pct","fed_funds","us_net_liquidity_proxy","synthetic_dxy","vix"].filter(id=>pick(id)).map(id=>{
      const s=pick(id),m=s.indicator;
      return `<article class="metric-card"><div class="metric-card-top"><button class="text-link" type="button" data-macro="${esc(id)}">${esc(m.name)}</button><span class="asset-badge">${m.source_type==="computed"?"Tự tính":esc(m.code)}</span></div><div class="metric-value">${fmt(current(s)?.value)}<small>${esc(labelUnit(m.unit))}</small></div><div class="metric-bottom"><span>${s.status!=="ok"?"Thiếu kỳ mới":frequencies[m.frequency]}</span><span>${dayText(current(s)?.date)}</span></div>${sparkline(s.points || [],palette.blue)}</article>`;
    }).join("");
    $("macro-indicator").innerHTML=entries.map(([id,s])=>`<option value="${esc(id)}">${esc(s.indicator.name)}${s.status==="error"?" · lỗi nguồn":""}</option>`).join("");
    $("macro-indicator").value=pick("us_10y_real_yield")?"us_10y_real_yield":entries[0][0];
    $("macro-group").innerHTML+=[...new Set(entries.map(([,s])=>s.indicator.group))].map(g=>`<option value="${esc(g)}">${esc(groupNames[g] || g)}</option>`).join("");
    function renderChart(){
      const s=pick($("macro-indicator").value),m=s.indicator,p=s.points || [];
      $("macro-meta").textContent=`${m.name} · ${labelUnit(m.unit)} · Tần suất ${frequencies[m.frequency]} · Kỳ nguồn/đích cuối ${dayText(current(s)?.date)} · ${s.coverage?.observations || 0} quan sát`;
      if(current(s)?.value==null && s.latest?.value!=null)$("macro-meta").append(document.createTextNode(` · Kết quả lịch sử ${fmt(s.latest.value)} kỳ ${dayText(s.latest.date)}; kỳ đích đang thiếu`));
      const sets=[{name:m.name,color:palette.blue,points:p}];
      if($("macro-ma").checked)sets.push({name:"SMA 20 quan sát",color:palette.gold,dash:true,points:observationMean(p.filter(p=>finite(p[1])),20)});
      lineChart("macro-chart",sets,{range:ranges.macro,label:m.name});
      $("macro-formula").textContent=m.formula || `Chuỗi gốc ${m.code} · ${m.publisher} · Điều chỉnh mùa vụ: ${m.seasonal_adjustment}`;
      const prov=s.provenance || {},url=m.source_url;
      $("macro-source").innerHTML=url && /^https:\/\//.test(url)?`<a class="text-link" href="${esc(url)}" target="_blank" rel="noopener">Nguồn ${esc(m.code)}</a> · Lấy thành công: ${esc(prov.last_successful_fetch_at)}`:`Đầu vào: ${esc((m.component_ids || []).map(id=>pick(id)?.indicator.code || id).join(", "))} · Ghép đúng cùng kỳ quan sát.`;
      if(s.status!=="ok")$("macro-source").append(document.createTextNode(` · Cần kiểm tra: ${(s.issues || []).join(", ")}`));
    }
    function renderTable(){
      const q=$("macro-search").value.trim().toLocaleLowerCase("vi-VN"),g=$("macro-group").value,w=$("macro-window").value;
      const filtered=entries.filter(([id,s])=>(g==="all" || s.indicator.group===g) && `${id} ${s.indicator.name} ${s.indicator.code || ""}`.toLocaleLowerCase("vi-VN").includes(q));
      $("macro-table").innerHTML=filtered.map(([id,s])=>{
        const m=s.indicator,v=s.calendar_windows?.[w] || {},bad=s.status!=="ok" || macroAge(s)>m.max_age_days;
        return `<tr><td><button class="table-link" type="button" data-macro="${esc(id)}">${esc(m.name)}</button><small class="macro-unit">${esc(m.code || "Tự tính")} · ${esc(labelUnit(m.unit))} · ${frequencies[m.frequency]}</small></td><td>${dayText(current(s)?.date)}</td><td>${fmt(current(s)?.value)}</td><td>${v.count ?? "—"}</td><td>${fmt(v.mean)}</td><td>${fmt(v.min)}</td><td>${fmt(v.max)}</td><td>${fmt(v.sample_std)}</td><td>${fmt(v.current_zscore,2)}</td><td>${finite(v.current_percentile_le)?pct(v.current_percentile_le,false):"—"}</td><td><span class="mini-status ${bad?"warn":""}" title="${esc((s.issues || []).join(", "))}">${bad?"Kiểm tra":"Có dữ liệu"}</span></td></tr>`;
      }).join("") || '<tr><td colspan="11">Không có chỉ số phù hợp.</td></tr>';
    }
    function selectIndicator(event){const button=event.target.closest("button[data-macro]");if(button){$("macro-indicator").value=button.dataset.macro;renderChart();$("macro-chart").scrollIntoView({behavior:"smooth",block:"center"});}}
    $("macro-cards").addEventListener("click",selectIndicator);$("macro-table").addEventListener("click",selectIndicator);
    $("macro-indicator").addEventListener("change",renderChart);$("macro-ma").addEventListener("change",renderChart);
    $("macro-search").addEventListener("input",renderTable);$("macro-group").addEventListener("change",renderTable);$("macro-window").addEventListener("change",renderTable);
    rangeControl("macro",renderChart,"3y");resizeCallbacks.push(renderChart);renderChart();renderTable();
  }
  function initCoverage(){
    const entries=(D.research_catalog?.datasets || []).filter(r=>!r.id.includes(":"));
    $("coverage-group").innerHTML += [...new Set(entries.map(r=>r.group))].sort().map(g=>`<option>${esc(g)}</option>`).join("");
    function fieldDecision(r,f){
      const reasons=[...(f.consumer_default?.reasons || [])], now=new Date();
      const fetched=r.source_fetch?.last_successful_fetch_at;
      if(!fetched || (now-new Date(fetched))/86400000>(r.max_fetch_age_days ?? 3))reasons.push("source_fetch_stale_at_view_time");
      const period=f.latest_source_field_period || f.latest_source_period;
      if(period){
        try{
          const nativeDay=new Intl.DateTimeFormat("sv-SE",{timeZone:r.source_timezone || "UTC",year:"numeric",month:"2-digit",day:"2-digit"}).format(now);
          const age=period.includes("T")?(now-new Date(period))/86400000:(Date.parse(nativeDay)-Date.parse(period))/86400000;
          if(age>(r.max_observation_age_days ?? 7))reasons.push("observation_stale_at_view_time");
          if(age<0 && r.data_kind!=="forecast")reasons.push("future_observation_at_view_time");
        }catch(error){reasons.push("source_timezone_unverified");}
      }
      return reasons.length?esc([...new Set(reasons)].join("; ")):"Dùng được";
    }
    function render(){
      const query=$("coverage-search").value.toLowerCase(), group=$("coverage-group").value, state=$("coverage-state").value;
      const rows=entries.filter(r=>(!group || r.group===group)&&(!state || r.implementation_status===state)&&`${r.id} ${Object.keys(r.fields || {}).join(" ")}`.toLowerCase().includes(query));
      $("coverage-count").textContent=`${rows.length} / ${entries.length} dataset · Build ${D.build_id} · Đánh giá khi mở trang: ${new Date().toLocaleString("vi-VN")}`;
      $("coverage-list").innerHTML=rows.map(r=>`<details class="coverage-item"><summary><strong>${esc(r.id)}</strong> <span class="mini-status ${r.implementation_status!=="implemented"?"warn":""}">${esc(r.implementation_status)}</span><small>${esc(r.group)} · ${esc(r.frequency)} · ${esc(r.data_kind)}</small></summary><p>${esc(r.scope)}</p><p>Kỳ nguồn cuối: ${esc(r.coverage?.last_source_period || "Chưa có")} · Lấy thành công: ${esc(r.source_fetch?.last_successful_fetch_at || "Chưa có")} · Lần thử cuối: ${esc(r.source_fetch?.last_attempt_at || "Chưa có")}</p>${(r.related_verified_datasets || []).length?`<p>Dữ liệu liên quan có cấu trúc: ${(r.related_verified_datasets || []).map(id=>`<a class="text-link" href="data/datasets/${esc(id)}.json">${esc(id)}</a>`).join(" \u00b7 ")}. Phạm vi và định nghĩa có thể khác; xem từng dataset.</p>`:""}<div class="table-wrap"><table><thead><tr><th>Trường</th><th>Đơn vị</th><th>Kỳ nguồn</th><th>Giá trị nguồn</th><th>Chính sách mặc định</th></tr></thead><tbody>${Object.entries(r.fields || {}).map(([key,f])=>`<tr><td>${esc(key)}</td><td>${esc(f.unit || "Chưa xác minh")}</td><td>${esc(f.latest_source_period || "—")}</td><td>${typeof f.latest_source_value==="number"?fmt(f.latest_source_value):esc(f.latest_source_value ?? "—")}</td><td>${fieldDecision(r,f)}</td></tr>`).join("")}</tbody></table></div><p><a class="text-link" href="data/${esc(r.output)}">Dataset JSON</a> · ${(r.urls || []).filter(u=>u.startsWith("https://")).map(u=>`<a class="text-link" href="${esc(u)}" target="_blank" rel="noopener">Nguồn gốc</a>`).join(" · ")}</p></details>`).join("") || "Không có dataset phù hợp.";
    }
    ["coverage-search","coverage-group","coverage-state"].forEach(id=>$(id).addEventListener(id==="coverage-search"?"input":"change",render));render();
  }
  try {
    if(!D || !D.assets)throw new Error("Không đọc được dữ liệu trang. Hãy tạo lại site từ các file thống kê.");
    initHeader();
    ({index:initOverview,gold:initGold,statistics:initStatistics,correlations:initCorrelations,macro:initMacro,coverage:initCoverage}[document.body.dataset.page] || initOverview)();
    let resizeTimer;
    window.addEventListener("resize",()=>{clearTimeout(resizeTimer);resizeTimer=setTimeout(()=>resizeCallbacks.forEach(callback=>callback()),120);});
  } catch(error) {
    console.error(error);
    const banner=document.createElement("div");banner.className="notice";banner.setAttribute("role","alert");banner.textContent=`Không thể hiển thị đầy đủ: ${error.message}`;$("main").prepend(banner);
    $("data-status").textContent="Cần kiểm tra dữ liệu";$("data-status").classList.add("error");
  }
})();
