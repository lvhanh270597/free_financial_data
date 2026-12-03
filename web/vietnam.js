(() => {
  const A=window.Atlas,{D,$,esc,fmt,dayText,lineChart,palette,ranges,rangeControl,resizeCallbacks}=A;
  A.pages.vietnam=()=>{
    const index=D.stock_index,items=index.instruments;let page=0,filtered=[],token=0;
    let bucket=0;const quotes=new Map();
    const quote=item=>{const next=Math.floor(Date.now()/60000);if(next!==bucket){quotes.clear();bucket=next;}if(!quotes.has(item.symbol))quotes.set(item.symbol,A.checked({...item.quote,last_successful_fetch_at:item.source_fetch.last_successful_fetch_at,max_observation_age_days:7,max_fetch_age_days:3,source_timezone:'Asia/Ho_Chi_Minh'}));return quotes.get(item.symbol);};
    $('vn-scope').textContent=`${index.stock_count.toLocaleString('vi-VN')} cổ phiếu · ${Object.entries(index.counts).map(([k,v])=>`${k}: ${v}`).join(' · ')} · ${index.index_count} chỉ số`;
    const indexOrder=['VNINDEX','VN30','HNX','UPCOM'];
    $('vn-cards').innerHTML=items.filter(item=>item.kind==='index').sort((a,b)=>indexOrder.indexOf(a.symbol)-indexOrder.indexOf(b.symbol)).map(item=>A.marketCard({id:VietnamData.id(item.symbol),label:item.name,symbol:item.symbol,unit:'điểm',quote:quote(item)})).join('');
    $('vn-asset').innerHTML=[...items].sort((a,b)=>(a.kind==='index'?0:1)-(b.kind==='index'?0:1)||a.symbol.localeCompare(b.symbol)).map(item=>`<option value="${esc(item.symbol)}">${esc(item.symbol)} · ${esc(item.name)}</option>`).join('');
    $('vn-asset').value='VNINDEX';
    async function chart(){
      const symbol=$('vn-asset').value,request=++token;const item=items.find(i=>i.symbol===symbol);
      $('vn-chart-title').textContent=`${symbol} · ${item.kind==='index'?'điểm':'VND / cổ phiếu'}`;$('vn-detail-link').href=`asset.html?asset=${VietnamData.id(symbol)}`;
      try{
        const doc=await VietnamData.asset(symbol);if(request!==token)return;
        lineChart('vn-chart',[{name:symbol,color:item.kind==='index'?palette.gold:palette.blue,points:VietnamData.points(doc)}],{range:ranges['vn-market'],label:symbol});
        const q=quote(item);$('vn-chart-note').textContent=`${q.ready?'Giá phiên hoàn tất: '+fmt(q.value):A.reasonText(q.reasons)} · ${dayText(q.period)}. Lịch sử giá gốc; giữ khoảng trống, không nối qua phiên thiếu.`;
      }catch(error){if(request===token){$('vn-chart').textContent=error.message;$('vn-chart-note').textContent='Hãy thử tải lại mã này.';}}
    }
    rangeControl('vn-market',chart);resizeCallbacks.push(chart);$('vn-asset').addEventListener('change',chart);chart();
    function render(){
      const q=$('vn-search').value.toLocaleLowerCase('vi-VN'),exchange=$('vn-exchange').value,state=$('vn-state').value,sort=$('vn-sort').value;
      filtered=items.filter(item=>(!exchange||item.exchange===exchange)&&`${item.symbol} ${item.name}`.toLocaleLowerCase('vi-VN').includes(q)&&(!state || (state==='ready')===quote(item).ready));
      const metric=item=>sort==='price'?quote(item).value:sort==='std'?item.summary_365.sample_std:item.summary_365.correlation_vnindex;
      filtered.sort((a,b)=>sort==='symbol'?a.symbol.localeCompare(b.symbol):(metric(b)??-Infinity)-(metric(a)??-Infinity)||a.symbol.localeCompare(b.symbol));
      const pages=Math.max(1,Math.ceil(filtered.length/50));page=Math.min(page,pages-1);
      $('vn-count').textContent=`${filtered.length.toLocaleString('vi-VN')} / ${items.length.toLocaleString('vi-VN')} mã`;
      $('vn-table').innerHTML=filtered.slice(page*50,(page+1)*50).map(item=>{const q=quote(item);return `<tr><td><a class="table-link" href="asset.html?asset=${VietnamData.id(item.symbol)}">${esc(item.symbol)}</a></td><td class="vn-company">${esc(item.name)}</td><td>${esc(item.exchange)}</td><td class="table-value">${fmt(q.value)}</td><td>${dayText(q.period)}</td><td>${fmt(item.summary_365.mean)}</td><td>${fmt(item.summary_365.sample_std)}</td><td>${fmt(item.summary_365.correlation_vnindex,3)}</td><td><span class="mini-status ${q.ready?'':'warn'}">${q.ready?'Có dữ liệu':esc(A.reasonText(q.reasons))}</span></td></tr>`;}).join('') || '<tr><td colspan="9">Không có mã phù hợp.</td></tr>';
      $('vn-page').textContent=`${page+1} / ${pages}`;$('vn-prev').disabled=page===0;$('vn-next').disabled=page===pages-1;
    }
    ['vn-search','vn-exchange','vn-state','vn-sort'].forEach(id=>$(id).addEventListener(id==='vn-search'?'input':'change',()=>{page=0;render();}));
    $('vn-prev').addEventListener('click',()=>{page--;render();});$('vn-next').addEventListener('click',()=>{page++;render();});render();
  };
})();
