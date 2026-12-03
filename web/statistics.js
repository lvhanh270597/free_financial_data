(() => {
"use strict";
  const A=window.Atlas;
  const {D,$,esc,finite,fmt,pct,tone,dayText,stamp,iso,names,labels,core,palette,rangeNames,ranges,resizeCallbacks,asset,latest,good,name,short,points,unit,axisValue,todayVN,age,state,stateLabel,statusHtml,optionAssets,empty,subtractMonths,rangeStart,rangeControl,rollingMean,observationMean,reducedSegment,lineChart,sparkline,card,initHeader,heatmap}=A;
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


  A.pages.statistics=initStatistics;
})();
