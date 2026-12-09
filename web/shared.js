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
  const core = ["gold_world","silver","copper","wti","brent","natural_gas","bitcoin","ethereum","usdvnd","vnindex"];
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
    if (m.currency === "index_points") return "điểm";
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
    if(!usable.length){host.innerHTML=empty(`Không có ${config.noun || "giá"} hợp lệ trong khoảng đã chọn.`);return;}
    const width=Math.max(300,host.clientWidth-32),height=285,left=73,right=25,top=20,bottom=40;
    const startTime=Math.min(...sources.flatMap(s=>s.points.length?[stamp(s.points[0][0])]:[]));
    const endTime=Math.max(stamp(end),startTime+86400000);
    let low=Math.min(...usable.map(p=>p[1])),high=Math.max(...usable.map(p=>p[1]));
    if(config.zero){low=Math.min(0,low);high=Math.max(0,high);}
    if(finite(config.guide)){low=Math.min(config.guide,low);high=Math.max(config.guide,high);}
    const pad=high===low?Math.abs(high)*.07 || 1:(high-low)*.12;
    low-=pad;high+=pad;
    const x=day=>left+(stamp(day)-startTime)/(endTime-startTime)*(width-left-right);
    const y=value=>top+(high-value)/(high-low)*(height-top-bottom);
    let svg=`<svg viewBox="0 0 ${width} ${height}" role="img" tabindex="0" aria-label="${esc(config.label || "Biểu đồ giá")}. Từ ${dayText(iso(startTime))} đến ${dayText(end)}. Dùng phím trái/phải để xem ${esc(config.noun || "giá")}."><defs><linearGradient id="${id}-fill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="${sources[0].color}" stop-opacity=".13"/><stop offset="100%" stop-color="${sources[0].color}" stop-opacity="0"/></linearGradient></defs>`;
    for(let i=0;i<5;i++){
      const value=low+(high-low)*i/4,py=y(value);
      svg+=`<line class="chart-grid" x1="${left}" x2="${width-right}" y1="${py}" y2="${py}"/><text class="chart-axis" x="${left-12}" y="${py+4}" text-anchor="end">${esc(config.axis ? config.axis(value) : axisValue(value))}</text>`;
    }
    for(let i=0;i<5;i++){
      const time=startTime+(endTime-startTime)*i/4,day=iso(time);
      const text=(endTime-startTime)>650*86400000?`${day.slice(5,7)}/${day.slice(0,4)}`:`${day.slice(8)}/${day.slice(5,7)}`;
      svg+=`<text class="chart-axis" x="${left+(width-left-right)*i/4}" y="${height-12}" text-anchor="middle">${text}</text>`;
    }
    if(low<0 && high>0)svg+=`<line x1="${left}" x2="${width-right}" y1="${y(0)}" y2="${y(0)}" stroke="#b5c2d3" stroke-dasharray="4 4"/>`;
    if(finite(config.guide))svg+=`<line class="chart-guide" x1="${left}" x2="${width-right}" y1="${y(config.guide)}" y2="${y(config.guide)}" stroke="#d6ac65" stroke-dasharray="5 5"/>`;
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
      if(config.detail)tooltip.insertAdjacentHTML("beforeend",`<span>${esc(config.detail(p[0]))}</span>`);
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
    const meta=D.asset_index?.find(item=>item.id===id) || {id,label:title,symbol:id,unit:unit(asset(id))};
    return window.Atlas.marketCard({...meta,label:title,quote:D.quote_views?.[id] || {ready:false,value:null,reasons:['source_field_missing']},points:points(id).slice(-90),market:gold?'gold':meta.market});
  }
  function initHeader(){
    $("asof-date").textContent=dayText(D.as_of_date);
    $("data-status").textContent=D.pipeline_status && D.pipeline_status!=="ok" ? "Cập nhật chưa đầy đủ" : "Dữ liệu theo ngày";
    $("data-status").classList.toggle("warning",Boolean(D.pipeline_status && D.pipeline_status!=="ok"));
    $("source-summary").textContent=`Financial data · ${dayText(D.as_of_date)}`;
  }
  function heatmap(id){
    const months=asset(id)?.historical_periods?.monthly || [],years=[...new Set(months.map(r=>r.period.slice(0,4)))].sort().reverse(),map=new Map(months.map(r=>[r.period,r]));
    let html='<table class="heatmap"><caption class="sr-only">Lợi suất giá từng tháng, phần trăm</caption><thead><tr><th scope="col">Năm</th>'+Array.from({length:12},(_,i)=>`<th scope="col">T${i+1}</th>`).join("")+'</tr></thead><tbody>';
    for(const year of years){html+=`<tr><th scope="row" class="year">${year}</th>`;for(let month=1;month<=12;month++){const row=map.get(`${year}-${String(month).padStart(2,"0")}`),v=row?.return_pct;const color=finite(v)?v>=0?`rgba(65,139,121,${Math.min(.6,.08+Math.abs(v)/18)})`:`rgba(189,119,113,${Math.min(.6,.08+Math.abs(v)/18)})`:"";html+=`<td class="${finite(v)?row.complete_calendar_period?"":"cell-incomplete":"missing"}" style="background:${color}" title="${finite(v)?`${esc(row.period)}: ${pct(v)}${row.complete_calendar_period?"":"; kỳ chưa hoàn tất"}`:"Thiếu baseline hoặc dữ liệu"}">${finite(v)?fmt(v,2):"—"}</td>`;}html+='</tr>';}
    $("gold-monthly-heatmap").innerHTML=html+'</tbody></table>';
  }

  window.Atlas={D,$,esc,finite,fmt,pct,tone,dayText,stamp,iso,names,labels,core,palette,rangeNames,ranges,resizeCallbacks,asset,latest,good,name,short,points,unit,axisValue,todayVN,age,state,stateLabel,statusHtml,optionAssets,empty,subtractMonths,rangeStart,rangeControl,rollingMean,observationMean,reducedSegment,lineChart,sparkline,card,initHeader,heatmap,pages:{}};
})();
