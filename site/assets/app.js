(() => {
  "use strict";
  const A=window.Atlas;
  try{
    A.initHeader();
    const init=A.pages[document.body.dataset.page];
    if(!init)throw new Error("Trang chưa có bộ hiển thị.");
    init();
    let timer;
    window.addEventListener("resize",()=>{clearTimeout(timer);timer=setTimeout(()=>A.resizeCallbacks.forEach(callback=>callback()),120);});
    document.body.dataset.ready="true";
  }catch(error){
    console.error(error);
    const banner=document.createElement("div");banner.className="notice";banner.setAttribute("role","alert");banner.textContent="Trang hoặc dữ liệu đang được cập nhật. Hãy tải lại trang để dùng cùng một phiên dữ liệu.";
    document.getElementById("main").prepend(banner);
    document.getElementById("data-status").textContent="Cần kiểm tra dữ liệu";
  }
})();
