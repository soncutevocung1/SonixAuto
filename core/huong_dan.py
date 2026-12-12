"""Hướng dẫn trực quan cho người dùng mới / máy vừa cập nhật.

Làm tối cả trang, chừa sáng đúng chỗ đang nói tới (kèm mũi tên + thẻ giải thích), có Quay lại · Bỏ qua · Tiếp.
Tới bước của khu nào thì tự mở khu đó (?go=<khu>) rồi chỉ tiếp. Bước đang xem lưu ở localStorage của cửa sổ app
nên mở khu khác (trang tải lại) vẫn chạy tiếp đúng bước.
Tự chạy 1 lần khi S["huong_dan_da_xem"] khác HD_VER (đổi HD_VER khi có khu mới để máy cũ được xem lại).
"""
import json
import time

import streamlit as st
import streamlit.components.v1 as components

from .config import save_settings

HD_VER = "2026-12-kho"
BAN = 2  # tăng mỗi lần sửa file này: app đang chạy thấy số khác thì tự nạp lại, khỏi tắt app
TABS = '[role="tablist"]||.sx-hero'  # "||": thử lần lượt, khu chưa có tab (chưa thêm tài khoản) thì chỉ biển tên khu

# go: khu cần mở ("" = ở đâu cũng được) · sel: chỗ cần chiếu sáng ("" = giữa màn hình) · t: tiêu đề · b: làm thế nào · c: chú ý
STEPS = [
    dict(go="home", sel="", t="Chào mừng bác đến Sonix Auto",
         b="Em dẫn bác đi một vòng các khu trong app, khoảng 2 phút. Bấm <b>Tiếp</b> để đi tiếp, "
           "<b>Quay lại</b> để xem lại bước trước.",
         c="Bấm <b>Bỏ qua</b> nếu bác đã quen. Muốn xem lại thì bấm nút <b>Hướng dẫn</b> trên thanh trên cùng."),
    dict(go="home", sel="[class*=st-key-top_runner]", t="Công tắc bộ đăng tự động",
         b="Gạt sang phải để <b>bật</b> bộ đăng. Bộ đăng chạy ngầm, tới giờ là tự đăng video, tự hẹn giờ trên kênh.",
         c="Bộ đăng tắt thì không có video nào được đăng. Sau mỗi lần cập nhật app: gạt tắt rồi bật lại."),
    dict(go="home", sel=".st-key-top_off", t="Tắt hẳn tool",
         b="Tắt cả bộ đăng lẫn cửa sổ app. Muốn mở lại thì bấm biểu tượng Sonix Auto ngoài màn hình.",
         c="Video đã hẹn giờ trên kênh vẫn tự đăng. Video chưa tải lên thì chờ tới khi mở lại tool."),
    dict(go="home", sel=".st-key-top_autostart", t="Tự bật khi mở máy",
         b="Bật để mở máy là Sonix Auto tự chạy, bộ đăng tự làm việc theo lịch.",
         c="Nên bật cho máy dùng hằng ngày, đỡ quên bật bộ đăng."),
    dict(go="home", sel=".hv-hero", t="Hôm nay làm được gì",
         b="Mỗi thẻ là một nền tảng: số video đã đăng / hẹn hôm nay, vòng tròn bên phải là số việc đã xong.",
         c="Thẻ màu hồng nhạt <b>Chưa làm gì hôm nay</b> là chỗ cần vào xem."),
    dict(go="home", sel=".hv-zones", t="Các khu làm việc",
         b="Bấm vào thẻ để vào khu. Dòng nhỏ dưới tên khu báo tình trạng: chờ duyệt, lỗi, chưa đăng nhập.",
         c="Trong khu, nhấn <b>Esc</b> hoặc nút <b>Trang chủ</b> để quay ra."),
    dict(go="home", sel="card:Biểu đồ", t="Biểu đồ và tiến độ toàn app",
         b="Xem theo Ngày / Tuần / Tháng. Bảng <b>Tiến độ từng phần</b> cho biết phần nào đã xong, đang chờ, lỗi "
           "và tỷ lệ thành công.",
         c="Vòng tròn đỏ = ngày trống, chưa có video nào. Tỷ lệ dưới 70% (đỏ) là cần vào xem lỗi."),
    dict(go="tiktok", sel=TABS, t="Vườn TikTok",
         b="Tab Kênh: thêm kênh, đăng nhập TikTok một lần. Bỏ video vào <b>CHƯA UP</b> → tab <b>Duyệt</b>: AI viết "
           "mô tả, hashtag → bác xem và Xác nhận → <b>Hàng chờ</b> tự đăng theo giờ.",
         c="Video chỉ đăng sau khi bác xác nhận. Gắn giỏ hàng: chọn sản phẩm ở tab Kênh & sản phẩm."),
    dict(go="facebook", sel=TABS, t="Vườn Facebook",
         b="Thêm nick Facebook, đăng nhập một lần trong app. Mỗi nick và Trang có: Tổng quan, Đăng bài, Tin nhắn, "
           "Reels, Thông báo, Quản lý nhóm.",
         c="Trang có mã kết nối thì đăng bằng mã; không có thì app dùng nick quản lý Trang. Đăng nhóm có giới hạn mỗi ngày."),
    dict(go="shopee", sel=TABS, t="Vườn Shopee",
         b="Tab <b>Tài khoản & cài đặt</b>: thêm tài khoản, đăng nhập. <b>Đăng video</b> → <b>Duyệt & xác nhận</b> → "
           "app tải lên và hẹn giờ ngay trên Shopee.",
         c="Shopee hẹn trước tối đa 7 ngày: mở máy mỗi ngày vài phút để app hẹn tiếp. Máy tắt lâu, app tự dời lịch."),
    dict(go="youtube", sel=TABS, t="Vườn YouTube",
         b="Giống Shopee: thêm kênh, đăng video, duyệt, app tải lên và hẹn giờ trên YouTube. Tắt máy vẫn đăng.",
         c="YouTube hẹn trước 3 ngày. Kênh cần xác minh số điện thoại mới tải được nhiều video mỗi ngày."),
    dict(go="edit", sel=TABS, t="Xưởng Dựng video",
         b="Chọn kênh, chủ đề, giọng đọc → app dựng video CapCut, lồng tiếng, xuất thẳng vào thư mục kênh. "
           "Tab Tự động: hẹn giờ tự dựng mỗi ngày.",
         c="Cần CapCut trên máy và khóa AI (Gemini/Claude) trong Cài đặt."),
    dict(go="reup", sel=TABS, t="Xưởng Reup",
         b="Tìm video Douyin dễ lên xu hướng → dịch, lồng tiếng Việt, che phụ đề gốc. Video xong tải về thư mục "
           "<b>REUP DOUYIN</b>.",
         c="Chọn đặt tên file theo tên app tự đặt hoặc số thứ tự 1, 2, 3. Xem lại bản dịch trước khi đăng."),
    dict(go="kho", sel=TABS, t="Kho video",
         b="Một video đăng nhiều nơi: tích video → chọn Shopee, YouTube, Trang, nick → <b>Đưa vào hàng chờ</b>. "
           "Bảng hiện video đã lên đâu: ⏳ chờ · ✅ đã đăng · ❌ lỗi.",
         c="Không chép file, không tốn thêm dung lượng. Đăng xong hết thì video tự sang ĐÃ ĐĂNG HẾT."),
    dict(go="quanly", sel=TABS, t="Ban quản lý vườn",
         b="Cài đặt khóa AI, thư mục gốc, Telegram (nhận báo cáo đăng bài về điện thoại). Nhật ký và Báo lỗi Admin.",
         c="Thiếu khóa AI thì app không tự viết mô tả, hashtag."),
    dict(go="home", sel=".st-key-top_guide", t="Xong rồi, bắt đầu thôi!",
         b="Bác đã đi hết các khu. Bắt đầu bằng việc gạt <b>bật bộ đăng</b> và thêm tài khoản ở từng khu.",
         c="Cần xem lại lúc nào thì bấm nút <b>Hướng dẫn</b> này."),
]

_ENGINE = r"""(function(){var P=window,D=document,LS=localStorage;

  var T=P.__sxTour={active:false,i:0,timer:null,ver:''};
  var css=D.createElement('style');
  css.textContent='#sxT-block{position:fixed;inset:0;z-index:99990;background:transparent}'+
   '#sxT-dim{position:fixed;inset:0;z-index:99991;background:rgba(2,6,23,.74);pointer-events:none;transition:opacity .2s}'+
   '#sxT-hole{position:fixed;z-index:99992;border-radius:16px;border:3px solid #facc15;pointer-events:none;'+
   'box-shadow:0 0 0 9999px rgba(2,6,23,.74),0 0 28px 6px rgba(250,204,21,.55);transition:all .3s ease}'+
   '#sxT-card{position:fixed;z-index:99994;width:min(430px,92vw);background:#fff;color:#0f172a;border-radius:18px;'+
   'padding:16px 18px 14px;box-shadow:0 24px 60px rgba(0,0,0,.45);font-family:inherit;transition:top .3s,left .3s}'+
   '#sxT-card .s{font-size:12px;font-weight:800;color:#16a34a;letter-spacing:.4px}'+
   '#sxT-card .t{font:800 18px/1.25 Montserrat,sans-serif;text-transform:uppercase;margin:3px 0 8px}'+
   '#sxT-card .b{font-size:14px;line-height:1.55}'+
   '#sxT-card .c{margin-top:9px;border-left:4px solid #f59e0b;background:#fef3c7;border-radius:10px;padding:7px 11px;font-size:13px;line-height:1.5}'+
   '#sxT-card .dots{display:flex;gap:4px;margin:11px 0 10px}#sxT-card .dots i{flex:1;height:5px;border-radius:99px;background:#e2e8f0}'+
   '#sxT-card .dots i.on{background:linear-gradient(90deg,#10b981,#84cc16)}'+
   '#sxT-card .row{display:flex;gap:8px}#sxT-card button{flex:1;border-radius:11px;padding:8px 10px;font-weight:700;'+
   'font-size:14px;cursor:pointer;border:1px solid #cbd5e1;background:#fff;color:#0f172a}'+
   '#sxT-card button.go{flex:1.4;border:0;color:#fff;background:linear-gradient(135deg,#16a34a,#84cc16)}'+
   '#sxT-card button:disabled{opacity:.4;cursor:default}'+
   '#sxT-arrow{position:fixed;z-index:99995;font-size:40px;line-height:1;color:#facc15;pointer-events:none;'+
   'text-shadow:0 2px 8px rgba(0,0,0,.6);transition:all .3s;animation:sxTb 1s ease-in-out infinite}'+
   '@keyframes sxTb{0%,100%{transform:translate(0,0)}50%{transform:translate(var(--dx),var(--dy))}}'+
   '#sxT-wait{position:fixed;z-index:99994;left:50%;top:50%;transform:translate(-50%,-50%);color:#fff;font-weight:800;font-size:16px}';
  D.head.appendChild(css);
  function el(id,tag){var e=D.getElementById(id);if(!e){e=D.createElement(tag||'div');e.id=id;D.body.appendChild(e);}return e;}
  function find(sel){
    if(!sel) return null;
    if(sel.indexOf('||')>=0){var ps=sel.split('||');for(var q=0;q<ps.length;q++){var f=find(ps[q]);if(f)return f;}return null;}
    if(sel.indexOf('card:')===0){
      var w=sel.slice(5), hs=D.querySelectorAll('.hv-card-t');
      for(var k=0;k<hs.length;k++){if(hs[k].textContent.indexOf(w)>=0){
        return hs[k].closest('[data-testid="stVerticalBlockBorderWrapper"]')||hs[k].closest('[data-testid="stVerticalBlock"]')||hs[k];}}
      return null;
    }
    var e=D.querySelector(sel);
    if(e && e.getBoundingClientRect().width===0) return null;
    return e;
  }
  T.clear=function(){['sxT-block','sxT-dim','sxT-hole','sxT-card','sxT-arrow','sxT-wait'].forEach(function(id){
    var e=D.getElementById(id);if(e)e.remove();}); if(T.timer){clearInterval(T.timer);T.timer=null;}};
  T.end=function(){T.active=false;T.clear();LS.removeItem('sxTour');LS.setItem('sxTourSeen_'+T.ver,'1');
    var b=D.querySelector('.st-key-hd_xong button'); if(b) b.click();};
  T.place=function(){
    var s=P.__sxTourSteps[T.i], tgt=find(s.sel), hole=el('sxT-hole'), card=el('sxT-card'), ar=el('sxT-arrow'), dim=el('sxT-dim');
    var vw=P.innerWidth, vh=P.innerHeight, cw=card.offsetWidth, ch=card.offsetHeight;
    if(!tgt){hole.style.display='none';ar.style.display='none';dim.style.display='block';
      card.style.left=((vw-cw)/2)+'px';card.style.top=Math.max(20,(vh-ch)/2)+'px';return;}
    dim.style.display='none';hole.style.display='block';ar.style.display='block';
    var r=tgt.getBoundingClientRect(), pad=8;
    var top=Math.max(4,r.top-pad), left=Math.max(4,r.left-pad), h=Math.min(r.height+2*pad, vh-top-4), w=Math.min(r.width+2*pad, vw-left-4);
    hole.style.top=top+'px';hole.style.left=left+'px';hole.style.width=w+'px';hole.style.height=h+'px';
    var below=(vh-(top+h))>ch+60, above=top>ch+60, x=Math.min(Math.max(12,r.left+r.width/2-cw/2),vw-cw-12), y;
    if(below){y=top+h+46;ar.textContent='⬆';ar.style.top=(top+h+2)+'px';ar.style.setProperty('--dx','0px');ar.style.setProperty('--dy','-8px');}
    else if(above){y=top-ch-46;ar.textContent='⬇';ar.style.top=(top-44)+'px';ar.style.setProperty('--dx','0px');ar.style.setProperty('--dy','8px');}
    else{y=Math.max(12,Math.min(vh-ch-12,top+h/2-ch/2));
      if(left>cw+70){x=left-cw-56;ar.textContent='➡';ar.style.left=(left-46)+'px';ar.style.setProperty('--dx','8px');}
      else{x=Math.min(left+w+56,vw-cw-12);ar.textContent='⬅';ar.style.left=(left+w+6)+'px';ar.style.setProperty('--dx','-8px');}
      ar.style.setProperty('--dy','0px');ar.style.top=(top+h/2-20)+'px';}
    if(below||above) ar.style.left=(Math.min(Math.max(r.left+r.width/2,30),vw-30)-18)+'px';
    card.style.left=x+'px';card.style.top=Math.max(8,y)+'px';
  };
  T.show=function(i){
    var S=P.__sxTourSteps; i=Math.max(0,Math.min(i,S.length-1)); T.i=i; T.active=true; LS.setItem('sxTour',String(i));
    var s=S[i]; T.clear(); el('sxT-block'); el('sxT-dim');
    if(s.go && s.go!==P.__sxTourCur){
      el('sxT-wait').textContent='Đang mở khu tiếp theo…';
      var a=D.createElement('a');a.href='?go='+s.go;a.target='_self';a.style.display='none';D.body.appendChild(a);a.click();return;}
    var tries=0, wait=setInterval(function(){
      var tgt=find(s.sel); tries++;
      if(tgt||!s.sel||tries>30){clearInterval(wait); if(tgt) tgt.scrollIntoView({block:'center',behavior:'smooth'});
        setTimeout(function(){T.draw(i);},tgt?450:0);}
    },250);
  };
  T.draw=function(i){
    var S=P.__sxTourSteps, s=S[i], card=el('sxT-card'); card.setAttribute('role','dialog');
    var dots=''; for(var k=0;k<S.length;k++) dots+='<i class="'+(k<=i?'on':'')+'"></i>';
    card.innerHTML='<div class="s">BƯỚC '+(i+1)+'/'+S.length+'</div><div class="t">'+s.t+'</div><div class="b">'+s.b+'</div>'+
      (s.c?'<div class="c">⚠️ '+s.c+'</div>':'')+'<div class="dots">'+dots+'</div><div class="row">'+
      '<button data-a="back"'+(i===0?' disabled':'')+'>← Quay lại</button><button data-a="skip">✕ Bỏ qua</button>'+
      '<button class="go" data-a="next">'+(i===S.length-1?'✓ Bắt đầu dùng':'Tiếp →')+'</button></div>';
    card.onclick=function(e){var a=e.target.getAttribute&&e.target.getAttribute('data-a');
      if(a==='back')T.show(T.i-1); else if(a==='skip')T.end(); else if(a==='next'){if(T.i>=S.length-1)T.end(); else T.show(T.i+1);}};
    T.place(); T.timer=setInterval(T.place,350);
  };
  D.addEventListener('keydown',function(e){ if(!T.active) return;
    if(e.key==='ArrowRight'){e.preventDefault();var S=P.__sxTourSteps;if(T.i>=S.length-1)T.end();else T.show(T.i+1);}
    else if(e.key==='ArrowLeft'){e.preventDefault();T.show(T.i-1);}
    else if(e.key==='Escape'){e.preventDefault();e.stopImmediatePropagation();T.end();}},true);

T.kick=function(CFG){T.ver=CFG.ver;var cur=LS.getItem('sxTour');
  if(CFG.start){ if(!T.active||CFG.start!==T.startId){T.startId=CFG.start; T.show(0);} }
  else if(cur!==null){ if(!T.active) T.show(+cur); }
  else if(CFG.auto && !LS.getItem('sxTourSeen_'+CFG.ver) && !T.active){ T.show(0); }};
})();"""

_JS = r"""
<script>
(function(){
var P=window.parent, D=P.document, CFG=__CFG__;
P.__sxTourSteps=CFG.steps; P.__sxTourCur=CFG.cur;
if(!P.__sxTour||!P.__sxTour.kick){  // chạy thẳng trên trang chính: trang vẽ lại (khung này bị thay) vẫn không mất
  var sc=D.createElement('script'); sc.textContent=__ENGINE__; D.head.appendChild(sc);
}
P.__sxTour.kick(CFG);
})();
</script>
"""


def mo():
    st.session_state["hd_start"] = str(time.time())


def chen(S, sec):
    """Gọi trên mọi trang: chạy / chạy tiếp hướng dẫn. Kèm nút ẩn để lưu 'đã xem' vào cài đặt."""
    st.markdown("<style>.st-key-hd_xong{display:none!important}</style>", unsafe_allow_html=True)
    if st.button("hd_xong", key="hd_xong"):
        S["huong_dan_da_xem"] = HD_VER
        save_settings(S)
    cfg = dict(steps=STEPS, cur=sec, ver=HD_VER, start=st.session_state.pop("hd_start", ""),
               auto=sec == "home" and S.get("huong_dan_da_xem") != HD_VER)
    components.html(_JS.replace("__ENGINE__", json.dumps(_ENGINE)).replace("__CFG__", json.dumps(cfg, ensure_ascii=False)), height=0)
