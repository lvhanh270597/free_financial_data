/* Classic scripts work on GitHub Pages and when the packaged HTML opens offline. */
(() => {
  "use strict";
  const routes=window.ATLAS_ROUTES, page=document.body.dataset.page;
  const menu=document.getElementById("nav-toggle"), sidebar=document.querySelector(".sidebar");
  menu?.addEventListener("click",()=>{const open=sidebar.classList.toggle("open");menu.setAttribute("aria-expanded",String(open));});
  document.addEventListener("keydown",event=>{if(event.key==="Escape" && sidebar.classList.contains("open")){sidebar.classList.remove("open");menu.setAttribute("aria-expanded","false");menu.focus();}});
  const load=src=>new Promise((resolve,reject)=>{const script=document.createElement("script");script.src=src;script.onload=resolve;script.onerror=()=>reject(new Error("Không tải được tệp của trang. Hãy tải lại để dùng cùng một phiên dữ liệu."));document.head.append(script);});
  async function start(){
    if(!routes?.pages)throw new Error("Thiếu danh mục trang.");
    let route=routes.pages[page],stockSymbol=null;
    if(page==="asset"){
      const id=new URLSearchParams(location.search).get("asset") || "gold_world";
      if(/^vn_[a-z][a-z0-9]{1,11}$/.test(id) && routes.vietnam){stockSymbol=id.slice(3).toUpperCase();route=routes.pages.asset.vietnam;}
      else{
        if(!Object.prototype.hasOwnProperty.call(routes.assets,id))throw new Error("Tài sản chưa có trong danh mục. Về trang thị trường để chọn tài sản được hỗ trợ.");
        route=routes.assets[id];
      }
    }
    if(!route)throw new Error("Trang chưa được cấu hình.");
    await load(route.payloads[0]);
    await Promise.all(route.payloads.slice(1).map(load));
    if(routes.vietnam && (page==='vietnam' || stockSymbol)){
      await load(`assets/vietnam-data.js?v=${routes.ui_version}`);
      window.MARKET_DATA.stock_index=await VietnamData.index();
      if(stockSymbol){
        const doc=await VietnamData.asset(stockSymbol),view=VietnamData.view(doc),data=window.MARKET_DATA;
        if(stockSymbol==='HPG')view.drivers.push(...(data.stock_drivers_hpg || []));
        data.asset_view=view;data.charts={series:{[view.id]:{points:view.points}}};
        data.asset_index.push(...data.stock_index.instruments.map(item=>({id:VietnamData.id(item.symbol),label:item.name,symbol:item.symbol,market:'vietnam'})));
      }
    }
    if(routes.build_id!=="legacy" && window.MARKET_DATA?.build_id!==routes.build_id)throw new Error("Dữ liệu và trang thuộc hai phiên khác nhau. Hãy tải lại trang.");
    if(Object.values(window.ATLAS_CHUNK_BUILDS || {}).some(build=>build!==routes.build_id))throw new Error("Lịch sử giá và trang thuộc hai phiên khác nhau. Hãy tải lại trang.");
    for(const name of ["shared.js","market-common.js",...route.scripts,"app.js"])await load(`assets/${name}?v=${routes.ui_version}`);
    document.getElementById("load-status").hidden=true;
  }
  start().catch(error=>{const status=document.getElementById("load-status");status.hidden=false;status.className="notice";status.setAttribute("role","alert");status.textContent=error.message;document.getElementById("data-status").textContent="Cần tải lại dữ liệu";});
})();
