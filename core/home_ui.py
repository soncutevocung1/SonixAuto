"""Trang chủ: bối cảnh đứng bên ngoài "công ty Sonix". Mỗi mục lớn của app là 1 phòng ban.

Gồm: tranh tòa nhà (ngày/đêm theo giờ thật) + nhân vật là bác, danh sách việc trong ngày
(tự tính từ dữ liệu app) và các phòng ban để bấm vào làm việc.
"""
from datetime import date, datetime

import streamlit as st

from . import db, fbq, garden, lich, stats, ui

# key mục -> (tên phòng, mô tả ngắn, màu, biểu tượng)
ROOMS = [
    ("tiktok", "Vườn TikTok", "Duyệt video, hẹn giờ, kênh, sản phẩm", "#ec4899", ":material/music_video:"),
    ("facebook", "Vườn Facebook", "Bài viết, Reels, nhóm, hộp thư khách", "#1877f2", ":material/thumb_up:"),
    ("shopee", "Vườn Shopee", "Đang xây, sẽ khai trương sau", "#f97316", ":material/shopping_bag:"),
    ("edit", "Xưởng Dựng Phim", "Dựng video CapCut, lồng tiếng", "#7c3aed", ":material/movie_edit:"),
    ("quanly", "Ban quản lý vườn", "Cài đặt, nhật ký, báo lỗi Admin", "#475569", ":material/admin_panel_settings:"),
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
    n_err = today["loi"]["total"]
    pages = fbq.pages(S)
    fb_item = next((i for i in items if i[1].startswith("Facebook")), None)
    states = {"tiktok": "sleep" if not alive else ("working" if live["pending"] or today["hen_gio"]["total"] else "idle"),
              "facebook": "sleep" if not pages else "idle", "shopee": "sleep", "edit": "idle",
              "quanly": "working" if (n_err or not alive) else "idle"}
    bubbles = {"main": greet + " " + (f"Còn {len(todo)} việc." if todo else "Mọi việc ổn."),
               "tiktok": (f"Chờ duyệt {live['draft']} · hẹn giờ {today['hen_gio']['total']} hôm nay" if alive
                          else "Zzz... bộ đăng đang tắt"),
               "facebook": (fb_item[1].split(": ", 1)[-1].capitalize() if fb_item else "Chưa nối trang"),
               "shopee": "Sắp khai trương!",
               "quanly": (f"{n_err} lỗi cần xem" if n_err else "Mọi thứ ổn")}
    st.markdown(garden.scene(states, bubbles, night), unsafe_allow_html=True)
    st.caption("Bấm vào từng khu trong vườn (hoặc nút bên dưới) để vào làm việc.")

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
