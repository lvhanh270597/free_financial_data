(() => {
"use strict";
  const A=window.Atlas;
  const {D,$,esc,finite,fmt,pct,tone,dayText,stamp,iso,names,labels,core,palette,rangeNames,ranges,resizeCallbacks,asset,latest,good,name,short,points,unit,axisValue,todayVN,age,state,stateLabel,statusHtml,optionAssets,empty,subtractMonths,rangeStart,rangeControl,rollingMean,observationMean,reducedSegment,lineChart,sparkline,card,initHeader,heatmap}=A;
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

  A.pages.correlations=initCorrelations;
})();
