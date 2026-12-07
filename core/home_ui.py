"""Trang chủ "Vườn Vui Vẻ": bảng điều khiển đầu ngày.

Gồm: banner chào + vòng tiến độ + số liệu nhanh, các khu (bấm cả thẻ để vào), việc trong ngày
(tự tính từ dữ liệu app) và số video đăng hôm nay theo kênh.
"""
from datetime import date, datetime

import streamlit as st

from . import db, fbq, lich, stats, ui

# key mục -> (tên khu, mô tả ngắn, màu 1, màu 2, biểu tượng emoji)
ROOMS = [
    ("tiktok", "Vườn TikTok", "Duyệt video, hẹn giờ, kênh, sản phẩm", "#ec4899", "#f97316", "🎬"),
    ("facebook", "Vườn Facebook", "Bài viết, Reels, nhóm, hộp thư khách", "#1877f2", "#06b6d4", "👍"),
    ("shopee", "Vườn Shopee", "Sắp khai trương", "#f97316", "#facc15", "🛍️"),
    ("edit", "Xưởng Dựng Phim", "Dựng video CapCut, lồng tiếng", "#7c3aed", "#6366f1", "✂️"),
    ("quanly", "Ban quản lý vườn", "Cài đặt, nhật ký, báo lỗi Admin", "#475569", "#64748b", "🧰"),
]

CSS = """<style>
.hv-hero{position:relative;overflow:hidden;border-radius:26px;padding:26px 30px;color:#fff;
  background:linear-gradient(120deg,#059669 0%,#10b981 38%,#06b6d4 100%);
  box-shadow:0 18px 40px -12px rgba(5,150,105,.55)}
.hv-hero::before{content:'';position:absolute;right:-60px;top:-80px;width:300px;height:300px;border-radius:50%;
  background:radial-gradient(circle,rgba(255,255,255,.35),transparent 68%)}
.hv-hero::after{content:'';position:absolute;left:30%;bottom:-120px;width:340px;height:240px;border-radius:50%;
  background:radial-gradient(circle,rgba(253,224,71,.30),transparent 70%)}
.hv-top{position:relative;z-index:1;display:flex;align-items:center;gap:20px;flex-wrap:wrap}
.hv-av{width:84px;height:84px;border-radius:50%;object-fit:cover;border:4px solid rgba(255,255,255,.9);
  box-shadow:0 8px 22px rgba(0,0,0,.25);background:#a7f3d0;flex:none}
.hv-hi{flex:1;min-width:240px}
.hv-date{font-size:12.5px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;opacity:.85}
.hv-h1{font:800 29px/1.15 Montserrat,sans-serif;margin:3px 0 4px;color:#fff}
.hv-sub{font-size:14.5px;opacity:.95}
.hv-ring{flex:none;width:96px;height:96px;border-radius:50%;display:grid;place-items:center;
  background:conic-gradient(#fde047 var(--p),rgba(255,255,255,.28) 0);box-shadow:0 8px 22px rgba(0,0,0,.2)}
.hv-ring div{width:74px;height:74px;border-radius:50%;background:#047857;display:grid;place-items:center;text-align:center;
  font:800 22px/1 Montserrat,sans-serif}
.hv-ring small{display:block;font:600 10.5px 'Be Vietnam Pro',sans-serif;opacity:.85;margin-top:2px}
.hv-stats{position:relative;z-index:1;display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin-top:20px}
.hv-stat{border-radius:16px;padding:12px 15px;background:rgba(255,255,255,.17);border:1px solid rgba(255,255,255,.35);
  backdrop-filter:blur(8px)}
.hv-stat .l{font-size:12px;font-weight:600;opacity:.92}.hv-stat .v{font:800 28px/1.1 Montserrat,sans-serif}
.hv-zones{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:14px;margin:18px 0 22px}
@media (max-width:1100px){.hv-zones{grid-template-columns:repeat(3,minmax(0,1fr))}.hv-stats{grid-template-columns:repeat(2,1fr)}}
.hv-zone{position:relative;display:block;border-radius:20px;padding:16px 16px 14px;color:#fff!important;overflow:hidden;
  text-decoration:none!important;background:linear-gradient(145deg,var(--a),var(--b));
  box-shadow:0 12px 26px -10px var(--a);transition:transform .18s ease,box-shadow .18s ease;min-height:150px}
.hv-zone:hover{transform:translateY(-4px) scale(1.015);box-shadow:0 18px 32px -10px var(--a)}
.hv-zone::after{content:'';position:absolute;right:-30px;bottom:-40px;width:130px;height:130px;border-radius:50%;
  background:rgba(255,255,255,.16)}
.hv-zone .ic{width:46px;height:46px;border-radius:14px;background:rgba(255,255,255,.25);display:grid;place-items:center;
  font-size:25px;margin-bottom:10px;border:1px solid rgba(255,255,255,.4)}
.hv-zone .n{font:800 16px/1.2 Montserrat,sans-serif;color:#fff}
.hv-zone .d{font-size:12px;opacity:.9;margin-top:2px;color:#fff}
.hv-zone .st{position:relative;z-index:1;display:inline-flex;align-items:center;gap:6px;margin-top:11px;padding:3px 10px;
  border-radius:99px;background:rgba(0,0,0,.22);font-size:12px;font-weight:700;color:#fff}
.hv-zone .st i{width:8px;height:8px;border-radius:50%;background:var(--c)}
.hv-zone .go{position:absolute;right:14px;top:16px;font-size:18px;font-weight:800;opacity:.85;color:#fff}
.hv-card-t{font:800 16px Montserrat,sans-serif;margin:2px 0 10px}
.hv-bar{height:9px;border-radius:99px;background:var(--sx-line);overflow:hidden;margin:2px 0 10px}
.hv-bar b{display:block;height:100%;border-radius:99px;background:linear-gradient(90deg,#10b981,#84cc16)}
.sx-todo{display:flex;gap:10px;align-items:flex-start;padding:8px 2px;border-top:1px solid var(--sx-line);font-size:14px}
.sx-todo .ck{flex:none;width:22px;height:22px;border-radius:7px;text-align:center;font-size:13px;line-height:22px;font-weight:800}
.sx-todo .ok{background:#10b98122;color:#047857}.sx-todo .no{background:#f59e0b2a;color:#b45309}
.hv-row{display:grid;grid-template-columns:150px 1fr 34px;gap:10px;align-items:center;font-size:13.5px;margin:7px 0}
.hv-row .t{height:12px;border-radius:99px;background:var(--sx-line);overflow:hidden}
.hv-row .t b{display:block;height:100%;border-radius:99px;background:linear-gradient(90deg,#ec4899,#06b6d4)}
.hv-row .c{font:800 14px Montserrat,sans-serif;text-align:right}
</style>"""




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
                  "quanly"))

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


def _zone_status(key, S, alive, live, today, n_err, fb_item):
    """(chữ trạng thái, màu chấm) của từng khu."""
    if key == "tiktok":
        return ((f"{live['draft']} chờ duyệt · {today['hen_gio']['total']} hẹn giờ", "#4ade80") if alive
                else ("Bộ đăng đang tắt", "#fbbf24"))
    if key == "facebook":
        if fb_item:
            return fb_item[1].split(": ", 1)[-1].capitalize(), ("#4ade80" if fb_item[0] else "#fbbf24")
        return "Chưa nối trang", "#fbbf24"
    if key == "shopee":
        return "Sắp khai trương", "#cbd5e1"
    if key == "edit":
        return "Sẵn sàng", "#4ade80"
    return (f"{n_err} lỗi cần xem", "#f87171") if n_err else ("Mọi thứ ổn", "#4ade80")


def render(S, alive, goto, start, avatar):
    now = datetime.now()
    items, live, today = _gather(S, alive)
    todo = [i for i in items if not i[0]]
    done_n = len(items) - len(todo)
    pct = int(round(100 * done_n / len(items))) if items else 100
    name = (S.get("ten_nguoi_dung") or "bác").strip()
    part = "sáng" if now.hour < 11 else "trưa" if now.hour < 14 else "chiều" if now.hour < 18 else "tối"
    wd = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật"][now.weekday()]
    sub = (f"Hôm nay còn <b>{len(todo)}</b> việc cần xử lý. Bác chọn khu bên dưới để vào làm nhé."
           if todo else "Mọi việc hôm nay đã ổn. Bác nghỉ ngơi hoặc ghé khu nào đó làm thêm.")
    n_err = today["loi"]["total"]
    fb_item = next((i for i in items if i[1].startswith("Facebook")), None)
    img = f'<img class="hv-av" src="{avatar}" alt="">' if avatar else '<div class="hv-av"></div>'
    stats_html = "".join(f'<div class="hv-stat"><div class="l">{l}</div><div class="v">{v}</div></div>' for l, v in (
        ("Chờ duyệt", live["draft"]), ("Chờ đăng", live["pending"]),
        ("Hẹn giờ hôm nay", today["hen_gio"]["total"]), ("Lỗi hôm nay", n_err)))
    st.markdown(CSS + f"""<div class="hv-hero"><div class="hv-top">{img}
<div class="hv-hi"><div class="hv-date">{wd}, {now:%d/%m/%Y}</div>
<div class="hv-h1">Chào {name}, buổi {part} nhé!</div><div class="hv-sub">{sub}</div></div>
<div class="hv-ring" style="--p:{pct}%"><div><span>{done_n}/{len(items)}<small>việc xong</small></span></div></div></div>
<div class="hv-stats">{stats_html}</div></div>""", unsafe_allow_html=True)

    zones = ""
    for key, title, desc, c1, c2, ico in ROOMS:
        txt, dot = _zone_status(key, S, alive, live, today, n_err, fb_item)
        zones += (f'<a class="hv-zone" href="?go={key}" target="_self" style="--a:{c1};--b:{c2};--c:{dot}">'
                  f'<div class="go">→</div><div class="ic">{ico}</div><div class="n">{title}</div>'
                  f'<div class="d">{desc}</div><div class="st"><i></i>{txt}</div></a>')
    st.markdown(f'<div class="hv-zones">{zones}</div>', unsafe_allow_html=True)

    left, right = st.columns([1.15, 1], gap="large")
    with left:
        with st.container(border=True):
            st.markdown('<div class="hv-card-t">Việc trong ngày</div>'
                        f'<div class="hv-bar"><b style="width:{pct}%"></b></div>', unsafe_allow_html=True)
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
    with right:
        with st.container(border=True):
            st.markdown('<div class="hv-card-t">Hôm nay đã đăng / hẹn giờ</div>', unsafe_allow_html=True)
            ch = sorted(today["hen_gio"]["channels"].items(), key=lambda x: -x[1])
            if ch:
                mx = max(n for _k, n in ch) or 1
                st.markdown("".join(f'<div class="hv-row"><span>{k}</span><div class="t"><b style="width:{100 * n / mx}%"></b>'
                                    f'</div><span class="c">{n}</span></div>' for k, n in ch), unsafe_allow_html=True)
            else:
                st.caption("Chưa có video nào được đăng hoặc hẹn giờ hôm nay.")
