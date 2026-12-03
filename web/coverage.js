(() => {
"use strict";
  const A=window.Atlas;
  const {D,$,esc,finite,fmt,pct,tone,dayText,stamp,iso,names,labels,core,palette,rangeNames,ranges,resizeCallbacks,asset,latest,good,name,short,points,unit,axisValue,todayVN,age,state,stateLabel,statusHtml,optionAssets,empty,subtractMonths,rangeStart,rangeControl,rollingMean,observationMean,reducedSegment,lineChart,sparkline,card,initHeader,heatmap}=A;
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
    $("coverage-search").value=new URLSearchParams(location.search).get("q") || "";
    ["coverage-search","coverage-group","coverage-state"].forEach(id=>$(id).addEventListener(id==="coverage-search"?"input":"change",render));render();
  }

  A.pages.coverage=initCoverage;
})();
