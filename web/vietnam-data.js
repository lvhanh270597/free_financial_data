/* Verified on-demand reads from the same immutable snapshot as the page. */
(() => {
  const routes=window.ATLAS_ROUTES;
  const safe=path=>/^vietnam\/(index|assets\/[A-Z][A-Z0-9]{1,11})\.json$/.test(path);
  async function read(entry){
    if(!safe(entry.path) || !Number.isSafeInteger(entry.bytes) || entry.bytes<1 || entry.bytes>4000000)throw new Error('Tham chiếu dữ liệu cổ phiếu không hợp lệ.');
    const packed=typeof DecompressionStream!=='undefined';
    const path=packed?`data/snapshots/${routes.build_id}/${entry.path}.gz`:`data/${entry.path}`;
    const response=await fetch(path,{cache:'no-cache'});
    if(!response.ok)throw new Error('Chưa tải được dữ liệu cổ phiếu. Hãy tải lại trang.');
    let stream=response.body;
    if(packed)stream=stream.pipeThrough(new DecompressionStream('gzip'));
    const reader=stream.getReader(),chunks=[];let size=0;
    while(true){const {done,value}=await reader.read();if(done)break;size+=value.byteLength;if(size>entry.bytes){await reader.cancel();throw new Error('Dữ liệu vượt dung lượng đã xác minh.');}chunks.push(value);}
    if(size!==entry.bytes)throw new Error('Dữ liệu tải về chưa đầy đủ.');
    const raw=new Uint8Array(size);let offset=0;for(const chunk of chunks){raw.set(chunk,offset);offset+=chunk.length;}
    const digest=[...new Uint8Array(await crypto.subtle.digest('SHA-256',raw))].map(v=>v.toString(16).padStart(2,'0')).join('');
    if(digest!==entry.sha256)throw new Error('Dữ liệu không khớp phiên đã xác minh. Hãy tải lại trang.');
    const doc=JSON.parse(new TextDecoder().decode(raw));
    if(doc.build_id!==routes.build_id)throw new Error('Dữ liệu cổ phiếu thuộc phiên khác. Hãy tải lại trang.');
    return doc;
  }
  let indexPromise;
  const index=()=>indexPromise ||= read(routes.vietnam);
  const cache=new Map();
  async function asset(symbol){
    if(!/^[A-Z][A-Z0-9]{1,11}$/.test(symbol))throw new Error('Mã cổ phiếu không hợp lệ.');
    if(cache.has(symbol))return cache.get(symbol);
    const list=await index(),entry=list.instruments.find(item=>item.symbol===symbol);
    if(!entry)throw new Error('Mã này không thuộc danh sách hiện tại của thị trường.');
    const promise=read(entry).then(doc=>{if(doc.asset.symbol!==symbol)throw new Error('Mã dữ liệu không khớp.');return doc;});
    cache.set(symbol,promise);try{return await promise;}catch(error){cache.delete(symbol);throw error;}
  }
  const id=symbol=>'vn_'+symbol.toLowerCase();
  const points=doc=>doc.history.rows.map(r=>[r[0],r[0]<doc.as_of_date && r[4]>0 && !r[7].some(f=>['missing_or_nonpositive_close','no_matched_trades','trade_value_unit_mismatch','preliminary_source_bar'].includes(f))?r[4]:null]);
  function view(doc){
    const meta=doc.asset,source=doc.source,quote={...doc.quote,source_url:source.source_url,download:`data/vietnam/assets/${meta.symbol}.json`,
      max_observation_age_days:source.max_observation_age_days,max_fetch_age_days:source.max_fetch_age_days,
      last_successful_fetch_at:source.last_successful_fetch_at,source_timezone:'Asia/Ho_Chi_Minh',
      note:'Giá gốc theo phiên hoàn tất; phiên hiện tại và phiên không khớp lệnh giữ trạng thái riêng.'};
    const w=doc.calendar_windows['365'],rows=Object.entries(doc.calendar_windows).map(([days,w])=>({days:+days,...w.price,complete:w.full_history_available,first:w.start,last:w.end}));
    const drivers=[];
    for(const days of ['30','60','365']){
      const w=doc.calendar_windows[days];
      for(const [label,value,unit] of [[`Z-score giá · ${days} ngày`,w.price.current_zscore,'ratio'],[`Tương quan VN-Index · ${days} ngày`,w.benchmark.pearson_correlation,'ratio'],[`Beta VN-Index · ${days} ngày`,w.benchmark.beta_on_vnindex,'ratio']]){
        drivers.push({...quote,label,value,unit,ready:quote.ready && typeof value==='number',period:w.end,note:`${w.benchmark.pairs} cặp lợi suất trùng kỳ; giá gốc, loại điểm gãy điều chỉnh đã phát hiện.`});
      }
    }
    return {id:id(meta.symbol),stock_symbol:meta.symbol,label:meta.name,symbol:meta.symbol+' · '+meta.exchange,market:'vietnam',market_page:'vietnam.html',market_label:'Chứng khoán VN',
      unit:meta.kind==='index'?'điểm':'VND / cổ phiếu',quote,points:points(doc),stats_rows:rows,drivers,
      description:meta.company_name || meta.name,technical:doc.technical,source_doc:doc,
      risk:w?[{label:'Độ lệch chuẩn lợi suất ngày',value:w.returns.simple_return_pct.sample_std,unit:'%'},{label:'VaR lịch sử 95%',value:w.returns.historical_var95_loss_pct,unit:'%'},{label:'Drawdown giá gốc',value:w.raw_price_drawdown.max_drawdown_pct,unit:'%'}]:[],
      source_note:'Thống kê giá gốc; sự kiện doanh nghiệp có thể làm thay đổi thang giá. Chưa xác minh phương pháp tổng lợi suất hoặc lịch giao dịch để năm hóa rủi ro. Báo cáo tài chính giữ phạm vi công bố riêng.',
      stats_scope:'Thống kê mô tả giá gốc theo ngày lịch. N chỉ gồm giá hợp lệ, không điền giá qua phiên thiếu.'};
  }
  window.VietnamData={index,asset,view,points,id};
})();
