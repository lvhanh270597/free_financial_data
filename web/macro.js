(() => {
"use strict";
  const A=window.Atlas;
  const {D,$,esc,finite,fmt,pct,tone,dayText,stamp,iso,names,labels,core,palette,rangeNames,ranges,resizeCallbacks,asset,latest,good,name,short,points,unit,axisValue,todayVN,age,state,stateLabel,statusHtml,optionAssets,empty,subtractMonths,rangeStart,rangeControl,rollingMean,observationMean,reducedSegment,lineChart,sparkline,card,initHeader,heatmap}=A;
  function initMacro(){
    const current = s => s.target_period ? {date:s.target_period,value:s.target_value} : s.coverage?.last_source_period ? {date:s.coverage.last_source_period,value:s.coverage.latest_source_period_value} : s.latest;

    A.renderDrivers("macro-policy-cards",D.research_policy_cards || []);
    const M=D.macro, entries=Object.entries(M?.indicators || {});
    if(!entries.length){$("macro-status").textContent="Chưa có dữ liệu vĩ mô. Kiểm tra kết quả workflow cập nhật dữ liệu.";return;}
    const groupNames={rates:"Lãi suất",inflation:"Lạm phát",liquidity:"Thanh khoản",growth:"Lao động & tăng trưởng",usd:"USD",risk:"Rủi ro tài chính",fx:"Tỷ giá Fed",derived:"Tự tính"};
    const frequencies={daily:"Ngày",weekly:"Tuần",monthly:"Tháng",quarterly:"Quý"};
    const labelUnit=u=>({percent:"%",percentage_points:"điểm %",billion_USD:"tỷ USD",million_USD:"triệu USD",thousand_persons:"nghìn người",USD_per_hour:"USD/giờ",billion_chained_2017_USD_SAAR:"tỷ USD thực 2017, SAAR"}[u] || u);
    const macroAge=s=>current(s)?Math.max(0,Math.floor((stamp(todayVN())-stamp(current(s).date))/86400000)):null;
    const problems=entries.filter(([,s])=>s.status!=="ok" || macroAge(s)>s.indicator.max_age_days).length;
    $("macro-status").textContent=`${M.published_count} chuỗi công bố · ${M.computed_count} chỉ báo tự tính · ${problems?`${problems} chuỗi cần kiểm tra`:"Đã có dữ liệu cho tất cả chuỗi"}. Lấy dữ liệu mỗi ngày; chỉ số tháng/quý cập nhật theo lịch công bố.`;
    $("macro-status").classList.toggle("warning",problems>0);
    $("macro-coverage").textContent="Chu\u1ed7i v\u0129 m\u00f4 gi\u1eef ph\u1ea1m vi v\u00e0 k\u1ef3 c\u1ee7a ngu\u1ed3n; xem Ngu\u1ed3n & \u0111\u1ed9 ph\u1ee7 \u0111\u1ec3 tra c\u1ee9u d\u1eef li\u1ec7u chuy\u00ean bi\u1ec7t.";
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

  A.pages.macro=initMacro;
})();
