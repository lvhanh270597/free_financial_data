(() => {
"use strict";
  const A=window.Atlas;
  const {D,$,esc,finite,fmt,pct,tone,dayText,stamp,iso,names,labels,core,palette,rangeNames,ranges,resizeCallbacks,asset,latest,good,name,short,points,unit,axisValue,todayVN,age,state,stateLabel,statusHtml,optionAssets,empty,subtractMonths,rangeStart,rangeControl,rollingMean,observationMean,reducedSegment,lineChart,sparkline,card,initHeader,heatmap}=A;
  function initGold(){
    $("gold-cards").innerHTML=card("sjc_mid","SJC giá giữa",true)+card("gold_world","Vàng quốc tế",true)+card("sjc_premium_mid_pct","Premium SJC",true)+card("gold_silver_ratio","Tỷ lệ vàng / bạc");
    A.renderDrivers("gold-drivers",D.drivers || []);
    const comparison=D.charts?.gold_comparison?.points || [];
    function compare(){lineChart("gold-comparison-chart",[{name:"SJC giá giữa",color:palette.gold,points:comparison.map(r=>[r[0],r[2]])},{name:"Quốc tế quy đổi",color:palette.blue,points:comparison.map(r=>[r[0],r[4]])},{name:"SJC mua",color:palette.gray,width:1,points:comparison.map(r=>[r[0],r[1]])},{name:"SJC bán",color:palette.gray,width:1,points:comparison.map(r=>[r[0],r[3]])}],{range:ranges["gold-comparison"],fill:false,label:"SJC và giá quốc tế quy đổi, VND trên lượng"});}
    function premium(){const p=points("sjc_premium_mid_pct");lineChart("gold-premium-chart",[{name:"Premium",color:palette.gold,points:p},{name:"Mean 30 ngày lịch",color:palette.blue,dash:true,points:rollingMean(p,30)}],{range:ranges["gold-premium"],zero:true,suffix:"%",label:"Premium SJC giá giữa"});}
    function ratio(){const p=points("gold_silver_ratio");lineChart("gold-ratio-chart",[{name:"Vàng / Bạc",color:palette.blue,points:p},{name:"SMA 200 quan sát",color:palette.gold,dash:true,points:observationMean(p,200)}],{range:ranges["gold-ratio"],label:"Tỷ lệ futures vàng bạc"});}
    rangeControl("gold-comparison",compare);rangeControl("gold-premium",premium);rangeControl("gold-ratio",ratio);resizeCallbacks.push(compare,premium,ratio);compare();premium();ratio();
    const p=asset("sjc_premium_mid_pct")?.calendar_windows?.["365"]?.price;
    $("premium-summary").textContent=p?`365 ngày lịch: mean ${fmt(p.mean,2)} điểm %, P05 ${fmt(p.p05,2)}, P95 ${fmt(p.p95,2)} · ${p.count} quan sát hợp lệ.`:"Chưa có thống kê premium.";
    $("gold-seasonality-asset").addEventListener("change",event=>heatmap(event.target.value));heatmap($("gold-seasonality-asset").value);
  }


  A.pages.gold=initGold;
})();
