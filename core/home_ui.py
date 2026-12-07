"""Trang chủ: bối cảnh đứng bên ngoài "công ty Sonix". Mỗi mục lớn của app là 1 phòng ban.

Gồm: tranh tòa nhà (ngày/đêm theo giờ thật) + nhân vật là bác, danh sách việc trong ngày
(tự tính từ dữ liệu app) và các phòng ban để bấm vào làm việc.
"""
from datetime import date, datetime

import streamlit as st

from . import db, fbq, lich, stats, ui

# key mục -> (tên phòng, mô tả ngắn, màu, biểu tượng)
ROOMS = [
    ("tiktok", "Xưởng TikTok", "Duyệt video, hẹn giờ, kênh, sản phẩm", "#ec4899", ":material/music_video:"),
    ("facebook", "Phòng Truyền thông", "Bài viết, Reels, nhóm, hộp thư khách", "#1877f2", ":material/thumb_up:"),
    ("shopee", "Cửa hàng Shopee", "Đang xây, sẽ mở sau", "#f97316", ":material/shopping_bag:"),
    ("edit", "Studio dựng phim", "Dựng video CapCut, lồng tiếng", "#7c3aed", ":material/movie_edit:"),
    ("caidat", "Phòng Kỹ thuật", "AI, tài khoản, giờ vàng, cập nhật", "#475569", ":material/settings:"),
    ("nhatky", "Phòng Lưu trữ", "Nhật ký chạy, gói báo cáo lỗi", "#64748b", ":material/receipt_long:"),
    ("baoloi", "Bàn Hỗ trợ", "Gửi lỗi cho Admin", "#dc2626", ":material/support_agent:"),
]


def _gather(S, alive):
    """Việc trong ngày: [(đã xong?, nội dung, mục cần vào)] + số việc còn lại + số liệu hôm nay."""
    items = []
    live = {"draft": 0, "pending": 0}
    for j in db.list_jobs(["draft", "pending"], "tiktok"):
        live[j["status"]] += 1
    today = stats.day_detail(date.today().isoformat())
    late = len(lich.tre_lich())

    items.append((alive, "Bộ đăng tự động đang chạy" if alive else "Bật bộ đăng tự động (đang tắt)", None))
    items.append((live["draft"] == 0,
                  "Không còn video chờ duyệt" if not live["draft"] else f"{live['draft']} video TikTok chờ duyệt",
                  "tiktok"))
    items.append((late == 0, "Không có video trễ lịch" if not late else f"{late} video TikTok trễ lịch cần xử lý",
                  "tiktok"))
    n_err = today["loi"]["total"]
    items.append((n_err == 0, "Hôm nay chưa có lỗi đăng" if not n_err else f"Hôm nay có {n_err} lần đăng lỗi",
                  "nhatky"))

    pages = fbq.pages(S)
    if not pages:
        items.append((False, "Facebook: chưa kết nối trang nào", "facebook"))
    else:
        from . import facebook
        ws = facebook.week_start()
        for pg in pages:
            tg = {**fbq.DEFAULT_TARGETS, **(pg.get("targets") or {})}
            tw = fbq.tool_week(pg["name"], ws)
            got = tw["reels_done"] + tw["reels_planned"]
            need = int(tg.get("reels", 0))
            items.append((got >= need, f"Facebook «{pg['name']}»: Reels tuần này {got}/{need}", "facebook"))
    return items, live, today


def _scene(greet, sub, avatar, night):
    sky = ("linear-gradient(180deg,#0f172a 0%,#312e81 70%,#4c1d95 100%)" if night
           else "linear-gradient(180deg,#7dd3fc 0%,#bae6fd 62%,#e0f2fe 100%)")
    orb = ("<div class='o moon'></div>" if night else "<div class='o sun'></div>")
    wins = "".join(f"<i style='background:{c};opacity:{'1' if (k * 7 + n) % 3 else '.35'}'></i>"
                   for k, (_key, _t, _d, c, _ic) in enumerate(ROOMS[:7]) for n in range(1))
    wins += "".join("<i style='background:#fde68a;opacity:.8'></i>" for _ in range(5))
    img = f'<img src="{avatar}" alt="">' if avatar else "<div class='ph'></div>"
    return f"""<style>
.sx-scene{{position:relative;height:300px;border-radius:22px;overflow:hidden;background:{sky};
  border:1px solid var(--sx-line);box-shadow:0 10px 30px rgba(30,30,80,.12)}}
.sx-scene .o{{position:absolute;top:26px;right:70px;width:58px;height:58px;border-radius:50%}}
.sx-scene .sun{{background:#fde047;box-shadow:0 0 50px 18px rgba(253,224,71,.55)}}
.sx-scene .moon{{background:#f1f5f9;box-shadow:0 0 40px 10px rgba(226,232,240,.35)}}
.sx-scene .cloud{{position:absolute;height:20px;border-radius:20px;background:rgba(255,255,255,.75);
  filter:blur(.3px)}}
.sx-scene .ground{{position:absolute;left:0;right:0;bottom:0;height:62px;background:linear-gradient(180deg,#86efac,#4ade80)}}
.sx-scene .road{{position:absolute;left:0;right:0;bottom:0;height:24px;background:#475569}}
.sx-scene .road::after{{content:'';position:absolute;left:0;right:0;top:11px;height:3px;
  background:repeating-linear-gradient(90deg,#f8fafc 0 26px,transparent 26px 52px)}}
.sx-scene .bld{{position:absolute;left:50%;bottom:60px;transform:translateX(-50%);width:min(560px,70%);height:196px;
  border-radius:12px 12px 0 0;background:linear-gradient(180deg,#e2e8f0,#cbd5e1);border:2px solid #94a3b8;
  box-shadow:0 8px 24px rgba(15,23,42,.25)}}
.sx-scene .sign{{position:absolute;left:50%;top:-16px;transform:translateX(-50%);padding:5px 18px;border-radius:10px;
  background:linear-gradient(135deg,#2563eb,#7c3aed);color:#fff;font:800 14px Montserrat,sans-serif;
  letter-spacing:.06em;white-space:nowrap;box-shadow:0 4px 12px rgba(37,99,235,.4)}}
.sx-scene .wins{{position:absolute;left:18px;right:18px;top:30px;display:grid;grid-template-columns:repeat(6,1fr);
  gap:10px}}
.sx-scene .wins i{{display:block;height:32px;border-radius:5px;border:2px solid rgba(255,255,255,.7)}}
.sx-scene .door{{position:absolute;left:50%;bottom:0;transform:translateX(-50%);width:64px;height:62px;
  border-radius:8px 8px 0 0;background:linear-gradient(180deg,#7c3aed,#4c1d95);border:2px solid #4c1d95}}
.sx-scene .who{{position:absolute;left:5%;bottom:30px;display:flex;align-items:flex-end;gap:10px}}
.sx-scene .who img,.sx-scene .who .ph{{width:78px;height:78px;border-radius:50%;object-fit:cover;
  border:3px solid #fff;box-shadow:0 6px 16px rgba(0,0,0,.3);background:#a78bfa}}
.sx-scene .bubble{{position:absolute;left:calc(5% + 40px);bottom:122px;width:min(250px,28vw);
  background:#fff;color:#1e1b4b;padding:9px 13px;border-radius:14px 14px 14px 3px;font-size:13.5px;line-height:1.35;
  box-shadow:0 6px 16px rgba(0,0,0,.2)}}
.sx-scene .bubble b{{font-family:Montserrat,sans-serif}}
@media (max-width:900px){{.sx-scene .bld{{width:62%;left:62%}}.sx-scene .who{{left:8px}}.sx-scene .bubble{{left:48px;width:44vw}}}}
.sx-room{{border-radius:16px;padding:12px 14px;border:1px solid var(--sx-line);background:var(--sx-card);
  border-left:6px solid var(--c);margin-bottom:6px}}
.sx-room .n{{font:800 15px Montserrat,sans-serif}} .sx-room .d{{font-size:12.5px;color:var(--sx-muted)}}
.sx-todo{{display:flex;gap:9px;align-items:flex-start;padding:7px 2px;border-top:1px solid var(--sx-line);font-size:14px}}
.sx-todo:first-of-type{{border-top:0}}
.sx-todo .ck{{flex:none;width:20px;height:20px;border-radius:6px;text-align:center;font-size:13px;line-height:20px;
  font-weight:800}}
.sx-todo .ok{{background:#10b98122;color:#047857}} .sx-todo .no{{background:#f59e0b2a;color:#b45309}}
</style>
<div class="sx-scene">
 {orb}
 <div class="cloud" style="left:8%;top:40px;width:90px"></div><div class="cloud" style="left:22%;top:78px;width:60px"></div>
 <div class="cloud" style="left:74%;top:120px;width:80px"></div>
 <div class="ground"></div><div class="road"></div>
 <div class="bld"><div class="sign">CÔNG TY SONIX AUTO</div>
  <div class="wins">{wins}</div><div class="door"></div></div>
 <div class="who">{img}</div>
 <div class="bubble"><b>{greet}</b><br>{sub}</div>
</div>"""


def render(S, alive, goto, start, avatar):
    now = datetime.now()
    night = now.hour >= 18 or now.hour < 5
    items, live, today = _gather(S, alive)
    todo = [i for i in items if not i[0]]
    name = (S.get("ten_nguoi_dung") or "bác").strip()
    part = "sáng" if now.hour < 11 else "trưa" if now.hour < 14 else "chiều" if now.hour < 18 else "tối"
    greet = f"Chào {name}, buổi {part} nhé!"
    sub = (f"Hôm nay còn <b>{len(todo)}</b> việc cần xử lý. Bác chọn phòng bên dưới để vào làm."
           if todo else "Mọi việc hôm nay đã ổn. Bác nghỉ ngơi hoặc ghé phòng nào đó làm thêm.")
    st.markdown(_scene(greet, sub, avatar, night), unsafe_allow_html=True)

    left, right = st.columns([1, 1.25], gap="large")
    with left:
        with st.container(border=True):
            st.markdown("**Việc trong ngày**")
            for ok, text, to in items:
                st.markdown(f'<div class="sx-todo"><span class="ck {"ok" if ok else "no"}">'
                            f'{"✓" if ok else "!"}</span><span>{text}</span></div>', unsafe_allow_html=True)
                if not ok:
                    if to is None:
                        st.button("Bật bộ đăng tự động", icon=":material/play_arrow:", key="home_start",
                                  type="primary", on_click=start)
                    else:
                        st.button("Vào xử lý", key=f"home_go_{text}", on_click=goto, args=(to,),
                                  icon=":material/arrow_forward:")
        with st.container(border=True):
            st.markdown("**Hôm nay đã đăng / hẹn giờ**")
            ch = today["hen_gio"]["channels"]
            if ch:
                st.markdown(ui.table_html("Kênh", sorted(ch.items(), key=lambda x: -x[1])), unsafe_allow_html=True)
            else:
                st.caption("Chưa có video nào được đăng hoặc hẹn giờ hôm nay.")
    with right:
        st.markdown("**Các phòng ban**")
        cols = st.columns(2)
        for k, (key, title, desc, color, icon) in enumerate(ROOMS):
            with cols[k % 2]:
                st.markdown(f'<div class="sx-room" style="--c:{color}"><div class="n">{title}</div>'
                            f'<div class="d">{desc}</div></div>', unsafe_allow_html=True)
                st.button("Vào phòng", key=f"room_{key}", icon=icon, on_click=goto, args=(key,), width="stretch")
