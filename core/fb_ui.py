"""Tab Facebook: kết nối trang, nhiệm vụ tuần, đăng Reels (AI viết caption, duyệt, xếp giờ)."""
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import streamlit as st


from . import db, facebook, fbq, ui, worker
from .config import FOLDER_DONE, FOLDER_ERR, FOLDER_TODO, MODELS, NO_AI, ai_key, save_settings, slug  # noqa: F401

FMT = db.TIME_FMT
VER = "v23.0"
TOKEN_GUIDE = """
**Lấy mã kết nối (làm 1 lần, khoảng 15 phút):**

1. Vào **developers.facebook.com**, đăng nhập bằng tài khoản Facebook đang quản trị trang. Lần đầu Facebook hỏi đăng ký nhà phát triển thì bấm theo, xác minh số điện thoại.
2. Bấm **Ứng dụng của tôi (My Apps) → Tạo ứng dụng (Create App)**. Ở mục trường hợp sử dụng chọn **Quản lý mọi thứ trên Trang (Manage everything on your Page)**, đặt tên ví dụ `Sonix Dang Video`, bấm tạo.
3. Vào **Công cụ (Tools) → Graph API Explorer**. Ô **Meta App** chọn ứng dụng vừa tạo. Ô **User or Page** chọn **Get User Access Token**.
4. Tick đủ các quyền: `pages_show_list`, `pages_read_engagement`, `pages_manage_posts`, `pages_read_user_content`, `pages_manage_engagement`, `business_management`, `read_insights` (xem lượt xem từng video, không bắt buộc). Bấm **Generate Access Token**, Facebook hỏi chọn trang thì chọn trang của bác, bấm đồng ý.
5. Bấm biểu tượng **(i)** cạnh mã → **Open in Access Token Tool**. Kéo xuống cuối bấm **Extend Access Token** (gia hạn mã) → bấm **Copy**.
6. Dán mã vừa copy vào ô bên dưới → bấm **Lấy mã trang**. Tool tự đổi sang mã trang **không hết hạn**.

Mã này như chìa khoá trang: chỉ dán vào tool, **không gửi cho ai, không dán vào khung chat**.
"""


def _open_folder(p):
    try:
        Path(p).mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(str(p))  # noqa
        else:
            subprocess.Popen(["xdg-open", str(p)])
    except Exception as e:
        st.error(f"Không mở được thư mục: {e}")


def _save_page(S, pg):
    pages = [p for p in S.get("facebook_pages", []) if p.get("page_id") != pg.get("page_id")
             and p.get("name") != pg.get("name")]
    S["facebook_pages"] = pages + [pg]
    save_settings(S)


# ------------------------------- kết nối -------------------------------
def _connect(S):
    _h = st.columns([12, 1])
    _h[0].markdown("**Lấy mã kết nối** (làm 1 lần, khoảng 15 phút)")
    with _h[1]:
        ui.help_pop(TOKEN_GUIDE, "Hướng dẫn lấy mã kết nối")
    tok = st.text_input("Mã người dùng (đã gia hạn)", type="password", key="fb_user_tok")
    if st.button("Lấy mã trang", type="primary", disabled=not tok.strip()):
        try:
            found = facebook.pages_from_user_token(tok.strip(), S.get("fb_graph_version", VER))
        except Exception as e:
            st.error(f"Không lấy được: {facebook.safe(e)}")
            return
        if not found:
            st.error("Mã đúng nhưng không thấy trang nào. Ở bước 4 bác nhớ chọn trang và tick đủ quyền.")
            return
        old = {p.get("page_id"): p for p in S.get("facebook_pages", [])}
        old_by_name = {p.get("name"): p for p in S.get("facebook_pages", [])}
        for f in found:
            base = old.get(f["id"]) or next((p for n, p in old_by_name.items()
                                             if p.get("page_id") in (f["id"], f.get("username"))
                                             or n.lower() == f["name"].lower()), {}) or {}
            pg = {**base, "name": f["name"], "page_id": f["id"], "token": f["access_token"]}
            pg.setdefault("times", "11:30, 19:30")
            _save_page(S, pg)
        st.success("Đã kết nối: " + ", ".join(f"{f['name']} ({f.get('followers_count', '?')} người theo dõi)"
                                               for f in found))
        st.cache_data.clear()
        st.rerun()


@st.cache_data(ttl=600, show_spinner=False)
def _remote(page_id, token, since_ts, ver):
    since = datetime.fromtimestamp(since_ts)
    out = {"err": ""}
    try:
        out["info"] = facebook.page_info(page_id, token, ver)
    except Exception as e:
        out["err"] = facebook.safe(e)
        return out
    out["counts"] = facebook.week_counts(page_id, token, since, ver)
    try:
        out["comments"] = facebook.unreplied_comments(page_id, token, 7, ver)
    except Exception as e:
        out["comments"], out["cmt_err"] = [], facebook.safe(e)
    out["expiry"] = facebook.token_expiry(token, ver)
    return out


# ------------------------------- nhiệm vụ tuần -------------------------------
def _tasks(S, pg):
    ver = S.get("fb_graph_version", VER)
    ws = facebook.week_start()
    we = ws + timedelta(days=6)
    left = (we.date() - datetime.now().date()).days + 1  # Facebook tính cả hôm nay
    with st.spinner("Đang đọc trang từ Facebook..."):
        R = _remote(pg["page_id"], pg["token"], int(ws.timestamp()), ver)
    if R.get("err"):
        st.error(f"Không đọc được trang: {R['err']}")
        return
    info, cnt = R["info"], R["counts"]
    tw = fbq.tool_week(pg["name"], ws)
    tg = {**fbq.DEFAULT_TARGETS, **(pg.get("targets") or {})}
    h = st.columns([3, 1])
    h[0].markdown(f"### Nhiệm vụ tuần {ws:%d/%m} – {we:%d/%m}\n"
                  f"*Còn {left} ngày · {info.get('followers_count', 0):,} người theo dõi".replace(',', '.')
                  + (f" · mã: {R['expiry']}" if R.get("expiry") else "") + "*")
    if h[1].button("Làm mới số liệu", key="fb_refresh"):
        st.cache_data.clear()
        st.rerun()
    replied_need = tg["replies"]
    rows = [
        ("Thước phim (Reels)", cnt.get("reels"), tg["reels"], tw["reels_planned"]),
        ("Bài viết công khai", cnt.get("posts"), tg["posts"], tw["reels_planned"]),
        ("Tin mới", cnt.get("stories"), tg["stories"], tw["stories_planned"]),
    ]
    tiles, todo = [], []
    for name, have, need, planned in rows:
        hv = "?" if have is None else have
        tiles.append((name, f"{hv}/{need}", "var(--sx-ok)" if have is not None and have >= need
                      else "var(--sx-purple)"))
        if have is not None and have < need:
            miss = need - have
            if planned >= miss:
                todo.append(f"**{name}**: còn thiếu {miss}, tool đã hẹn đủ {planned} trong tuần này.")
            else:
                todo.append(f"**{name}**: còn thiếu {miss}" + (f" (tool đã hẹn {planned})" if planned else "")
                            + f" → cần thêm {miss - planned}.")
    ncm = len(R.get("comments", []))
    tiles.append(("Bình luận chưa trả lời", ncm, "var(--sx-danger)" if ncm else "var(--sx-ok)"))
    st.markdown(ui.tiles_html(tiles, cols=4), unsafe_allow_html=True)
    if ncm:
        todo.append(f"**Trả lời bình luận**: có {ncm} bình luận chưa trả lời (nhiệm vụ cần {replied_need}).")
    if todo:
        st.markdown("**Còn phải làm:**\n" + "\n".join(f"- {t}" for t in todo))
    else:
        st.success("Đã đủ nhiệm vụ tuần này.")
    if tg["stories"] and not pg.get("story"):
        st.caption("Gợi ý: bật **Đăng kèm vào Tin** trong mục Cài đặt đăng phía trên để tool tự làm nhiệm vụ Tin.")
    with st.expander("Sửa chỉ tiêu tuần (xem ở Facebook → Bảng điều khiển → Trạng thái)"):
        c = st.columns(4)
        nt = {"reels": c[0].number_input("Thước phim", 0, 50, int(tg["reels"]), key="tg_r"),
              "posts": c[1].number_input("Bài viết", 0, 50, int(tg["posts"]), key="tg_p"),
              "stories": c[2].number_input("Tin", 0, 50, int(tg["stories"]), key="tg_s"),
              "replies": c[3].number_input("Trả lời bình luận", 0, 50, int(tg["replies"]), key="tg_c")}
        if st.button("Lưu chỉ tiêu", key="tg_save"):
            pg["targets"] = {k: int(v) for k, v in nt.items()}
            _save_page(S, pg)
            st.rerun()
        st.caption("Facebook đổi nhiệm vụ mỗi tuần (Chủ nhật). Số đã làm tool đọc thẳng từ trang; "
                   "bài viết tính cả Reels.")
    if R.get("cmt_err"):
        st.caption(f"Không đọc được bình luận: {R['cmt_err'][:150]}")
    if ncm:
        with st.expander(f"Trả lời {ncm} bình luận"):
            for c in R["comments"]:
                st.markdown(f"**{c['who']}** · {c['time']} · *{c['post']}*\n\n> {c['message'] or '(nhãn dán/ảnh)'}")
                a, b = st.columns([5, 1])
                txt = a.text_input("Trả lời", key=f"rp_{c['id']}", label_visibility="collapsed",
                                   placeholder="Nhập câu trả lời...")
                if b.button("Gửi", key=f"rs_{c['id']}", disabled=not txt.strip()):
                    try:
                        facebook.reply_comment(c["id"], pg["token"], txt.strip(), ver)
                        st.success("Đã trả lời")
                        st.cache_data.clear()
                    except Exception as e:
                        st.error(facebook.safe(e))
                if c.get("link"):
                    st.caption(f"[Mở bài trên Facebook]({c['link']})")


# ------------------------------- cài đặt đăng -------------------------------
def _settings(S, pg):
    with st.container(border=True):
        st.markdown("#### Cài đặt đăng cho trang này")
        _md = fbq.goc_mac_dinh(pg["name"], S.get("root_folder") or "")
        fd = st.text_input("Thư mục RIÊNG của trang này (để trống = dùng thư mục mặc định)",
                          pg.get("folder") or "", placeholder=str(_md) if _md else r"Ví dụ D:\REUP")
        if not fd.strip() and _md:
            st.caption(f"📁 Đang dùng thư mục mặc định: `{_md}` (trong có CHƯA UP · ĐÃ UP · VIDEO LỖI · ẢNH BÀI ĐĂNG)")
        c1, c2 = st.columns(2)
        story = c1.toggle("Đăng kèm vào Tin (Story) lúc tới giờ", bool(pg.get("story")),
                          help="Giúp làm nhiệm vụ 'Tạo tin mới'. Tin không hẹn giờ trước được nên máy phải bật lúc "
                               "tới giờ. Chỉ video từ 60 giây trở xuống.")
        from . import caption as cap
        tags = c2.text_input("Hashtag luôn có (cách nhau dấu phẩy)", pg.get("hashtags") or cap.TAG_GOI_Y["facebook"],
                             help="AI viết thêm 2-3 hashtag đúng chủ đề từng video. Tool tự bỏ tag vô ích trên Facebook (reels, fyp, tiktok...).")
        c2.caption("💡 Gợi ý: " + " ".join("#" + t for t in cap.parse_tags(cap.TAG_GOI_Y["facebook"])) + " + 2-3 tag đúng cây/việc trong video")
        bo = [t for t in cap.parse_tags(tags) if t not in cap.loc_tag(tags, "facebook", 99)]
        if bo:
            c2.warning("Khi lưu, tool bỏ: " + ", ".join("#" + t for t in bo) + " (không giúp video lên xu hướng trên Facebook).")
        tags = ", ".join(cap.loc_tag(tags, "facebook", 99))
        guide = st.text_area("Hướng dẫn riêng cho AI viết caption trang này (không bắt buộc)",
                             pg.get("caption_guide") or "", height=80,
                             placeholder="Ví dụ: xưng 'em', gọi 'bà con'; luôn kết bằng câu mời theo dõi trang.")
        mx = st.number_input("Caption tối đa (ký tự)", 40, 1500, int(pg.get("caption_max") or 350), 10,
                             help="Từ 160 trở xuống AI chỉ viết 1-2 câu ngắn. Sửa xong bấm Lưu rồi Viết lại caption.")
        if st.button("Lưu cài đặt trang", type="primary", key="fb_pg_save"):
            from . import channels as _chs
            if fd.strip() and _chs.check_root(fd):
                st.error(_chs.check_root(fd))
                return
            other = next((p["name"] for p in fbq.pages(S) if p["name"] != pg["name"] and fd.strip()
                          and (p.get("folder") or "").strip().lower() == fd.strip().lower()), "")
            if other:
                st.error(f"Thư mục này đang dùng cho trang «{other}». Mỗi trang 1 thư mục riêng để không đăng nhầm.")
                return
            pg.update(folder=fd.strip(), story=bool(story),
                      hashtags=tags.strip(), caption_guide=guide.strip(), caption_max=int(mx))
            _save_page(S, pg)
            try:
                fbq.ensure_folders(pg)
            except Exception as e:
                st.error(f"Không tạo được thư mục: {e}")
            st.success("Đã lưu")
            st.rerun()
        st.caption(f"Tool đẩy video lên Facebook trước giờ đăng tối đa {S.get('fb_max_ahead_days', 2)} ngày, "
                   "Facebook tự giữ lịch nên tới giờ máy tắt vẫn đăng. Đăng xong video được chuyển sang ĐÃ UP.")


# ------------------------------- phân tích + duyệt -------------------------------
def _plan(S, pg):
    """Lịch đăng: từ ngày - đến ngày, khung giờ chung hoặc riêng từng thứ, xếp lại giờ cho video chưa đẩy lên FB."""
    jobs = [j for j in db.list_jobs(["draft", "pending"], "facebook", pg["name"])]
    with st.expander("Lịch đăng: từ ngày, đến ngày, khung giờ từng thứ", expanded=False):
        p_from, p_to = fbq.plan_range(pg)
        today = datetime.now().date()
        a, b, c = st.columns(3)
        d0 = a.date_input("Từ ngày", max(p_from or today, today), format="DD/MM/YYYY", key="fpl_d0")
        lim = b.toggle("Giới hạn đến ngày", bool(p_to), key="fpl_lim",
                       help="Đang bật chế độ Tự động thì video mới tự xếp nối tiếp, không theo 'Đến ngày'."
                       if pg.get("auto") else None)
        d1 = c.date_input("Đến ngày", p_to or today + timedelta(days=13), format="DD/MM/YYYY", key="fpl_d1",
                          disabled=not lim)
        mode = st.radio("Khung giờ", ["chung", "thu"], horizontal=True, index=1 if pg.get("by_day") else 0,
                        key="fpl_mode", format_func={"chung": "Giống nhau mọi ngày",
                                                     "thu": "Riêng từng thứ trong tuần"}.get)
        tbd = dict(pg.get("times_by_day") or {})
        if mode == "chung":
            tm = st.text_input("Giờ đăng mỗi ngày (cách nhau dấu phẩy, mỗi giờ 1 video)", pg.get("times") or "11:30, 19:30",
                               key="fpl_times")
        else:
            st.caption("Mỗi giờ là 1 video, cách nhau dấu phẩy. Để trống = ngày đó nghỉ, không đăng.")
            cols = st.columns(7)
            for i, wd in enumerate(fbq.WEEKDAYS):
                tbd[str(i)] = cols[i].text_input(wd, tbd.get(str(i), pg.get("times") or "11:30, 19:30"),
                                                 key=f"fpl_w{i}")
            tm = pg.get("times") or "11:30, 19:30"
        sel = [j["id"] for j in jobs if st.session_state.get(f"fsel_{j['id']}")]
        scope = st.radio("Xếp lại giờ cho", ["all", "sel"], horizontal=True, key="fpl_scope",
                         format_func={"all": f"Tất cả video chưa đẩy lên Facebook ({len(jobs)})",
                                      "sel": f"Video đang chọn ({len(sel)})"}.get)
        new_pg = {**pg, "times": ", ".join(fbq.parse_times(tm)) or "11:30, 19:30", "by_day": mode == "thu",
                  "times_by_day": {k: ", ".join(fbq.parse_times(v)) for k, v in tbd.items()},
                  "plan_from": d0.isoformat(), "plan_to": d1.isoformat() if lim else ""}
        per_week = sum(len(fbq.times_for(new_pg, d0 + timedelta(days=i))) for i in range(7))
        st.caption(f"Lịch này đăng **{per_week} video/tuần**. Lưu xong, video phân tích sau cũng tự xếp theo lịch này.")
        x, y = st.columns(2)
        if x.button("Lưu lịch", key="fpl_save"):
            _save_page(S, new_pg)
            st.success("Đã lưu lịch")
            st.rerun()
        target = jobs if scope == "all" else [j for j in jobs if j["id"] in sel]
        if y.button(f"Lưu lịch và xếp lại giờ ({len(target)} video)", type="primary", key="fpl_go",
                    disabled=not target or per_week == 0):
            _save_page(S, new_pg)
            start = max(datetime.combine(d0, datetime.min.time()), datetime.now() + timedelta(minutes=30))
            ok, miss = fbq.replan(new_pg, target, start, d1 if lim else None)
            if miss:  # không đủ chỗ trong lịch -> bỏ khỏi hàng, video vẫn nằm trong CHƯA UP đợi lịch sau
                db.delete_jobs([j["id"] for j in db.list_jobs(["draft", "pending"], "facebook", pg["name"])
                                if not j.get("scheduled_at")])
            st.success(f"Đã xếp {ok} video." + (f" {miss} video ngoài khoảng ngày đã trả về CHƯA UP, "
                                                 "lần sau lên lịch tiếp sẽ phân tích lại." if miss else ""))
            st.rerun()
        rows = {}
        for j in db.list_jobs(["draft", "pending", "scheduled_fb"], "facebook", pg["name"]):
            if j.get("scheduled_at") and j["scheduled_at"] >= datetime.now().strftime("%Y-%m-%d"):
                d, t = j["scheduled_at"].split(" ")
                rows.setdefault(d, []).append(t + ("" if j["status"] != "scheduled_fb" else " (đã lên FB)"))
        if rows:
            import pandas as pd
            st.dataframe(pd.DataFrame([{"Ngày": fbq.WEEKDAYS[datetime.strptime(d, "%Y-%m-%d").weekday()] + " "
                                        + datetime.strptime(d, "%Y-%m-%d").strftime("%d/%m"),
                                        "Số video": len(v), "Giờ đăng": "  ·  ".join(sorted(v))}
                                       for d, v in sorted(rows.items())]), hide_index=True, width="stretch")
        no_time = [j for j in jobs if not j.get("scheduled_at")]
        if no_time:
            st.warning(f"{len(no_time)} video chưa có giờ đăng (không đủ chỗ trong lịch).")
        st.caption("Video đã đẩy lên Facebook (đã lên FB) thì đổi giờ trong Meta Business Suite.")


def _new(S, pg):
    if fbq.base(pg) is None:
        st.info("Chưa có thư mục gốc. Vào **Cài đặt** chung, chọn thư mục gốc (vd D:\\SONIX_UP_VIDEO) rồi bấm Lưu.")
        return
    try:
        fbq.ensure_folders(pg)
    except Exception:
        pass
    vids = fbq.new_videos(pg)
    ov = fbq.overview(pg)
    st.markdown(f"### Video của trang\n`{fbq.base(pg)}`")
    st.markdown(ui.tiles_html([
        ("Trong CHƯA UP", ov["chua_up"], "var(--sx-blue)"),
        ("Chưa phân tích", ov["moi"], "var(--sx-purple)"),
        ("Đang phân tích", ov["analyzing"], "var(--sx-purple)"),
        ("Chờ duyệt", ov["draft"], "var(--sx-blue)"),
        ("Chờ đăng", ov["pending"], "var(--sx-cyan)"),
        ("Đã lên Facebook", ov["scheduled_fb"], "var(--sx-ok)"),
        ("ĐÃ UP", ov["da_up"], "var(--sx-ok)"),
        ("Lỗi", ov["loi"] + ov["error"], "var(--sx-danger)")], cols=4), unsafe_allow_html=True)
    if ov["het_lich"]:
        st.caption(f"Lịch hiện có tới **{datetime.strptime(ov['het_lich'], FMT):%H:%M %d/%m/%Y}**.")
    c1, c2 = st.columns([1, 1])
    if c1.button("Mở thư mục CHƯA UP", key="fb_open"):
        _open_folder(fbq.folder(pg))
    opts = list(MODELS) + [NO_AI]
    dm = S.get("ai_model") if S.get("ai_model") in MODELS and ai_key(S, S.get("ai_model")) else NO_AI
    # ----- chế độ tự động -----
    with st.container(border=True):
        auto = st.toggle("Tự động: đọc toàn bộ video trong CHƯA UP, AI viết caption và lên lịch nối tiếp",
                         bool(pg.get("auto")), key="fb_auto")
        am = pg.get("auto_model") if pg.get("auto_model") in opts else dm
        am = st.selectbox("Mức AI cho chế độ tự động", opts, index=opts.index(am), key="fb_auto_model",
                          format_func=lambda m: MODELS.get(m, "Không dùng AI · caption mẫu (miễn phí)"))
        if auto != bool(pg.get("auto")) or (auto and am != pg.get("auto_model")):
            pg.update(auto=bool(auto), auto_model=am)
            _save_page(S, pg)
            if auto:
                st.session_state["_fb_auto_now"] = True
            st.rerun()
        if auto:
            st.caption("Tool kiểm tra thư mục mỗi phút. Video mới chép vào (chép xong được 1 phút) sẽ được phân tích "
                       "và xếp vào các ngày tiếp theo, bỏ qua 'Đến ngày' của lịch. Video chỉ đăng sau khi bác bấm "
                       "Xác nhận. Cửa sổ tool cần được mở ít nhất 1 lần sau khi bật máy.")
            if st.session_state.pop("_fb_auto_now", False) or (vids and c2.button(
                    f"Phân tích ngay {len(vids)} video", key="fb_auto_go")):
                n_ = fbq.auto_scan({**S, "facebook_pages": [pg]})
                worker.start()
                if n_:
                    st.rerun()
            return
    if not vids:
        return
    a, b = st.columns([3, 1])
    model = a.selectbox("Mức AI viết caption", opts, index=opts.index(dm), key="fb_model",
                        format_func=lambda m: MODELS.get(m, "Không dùng AI · caption mẫu (miễn phí)"))
    today = datetime.now().date()
    per_week = sum(len(fbq.times_for(pg, today + timedelta(days=i))) for i in range(7)) or 7
    p_to = fbq.plan_range(pg)[1]
    free = len(fbq.next_slots(pg, len(vids))) if p_to else len(vids)
    if p_to and free == 0:
        st.warning(f"Lịch đăng đã kín tới {p_to:%d/%m}. Qua tab «Duyệt & xác nhận», mở mục Lịch đăng, kéo dài 'Đến ngày' để lên lịch tiếp.")
        return
    n = b.number_input("Số video", 1, max(1, free), min(free, per_week), key="fb_n",
                       help=f"Mặc định đủ 1 tuần theo lịch đăng ({per_week} video/tuần)."
                       + (f" Lịch tới {p_to:%d/%m} còn {free} khung trống." if p_to else ""))
    if p_to:
        st.caption(f"Lịch tới {p_to:%d/%m} còn **{free} khung giờ trống**.")
    has_key = model == NO_AI or bool(ai_key(S, model))
    if not has_key:
        st.error("Chưa có API key cho mức AI này → vào tab Cài đặt dán key, hoặc chọn mức khác.")
    if st.button(f"Phân tích {n} video", type="primary", disabled=not has_key, key="fb_go"):
        for v in vids[:n]:
            db.add_job(platform="facebook", channel=pg["name"], video_path=str(v), status="analyzing",
                       ai_model=model, fb_story=1 if pg.get("story") else 0)
        worker.start()
        st.success(f"Đã đưa {n} video vào phân tích. Xong video nào hiện ngay bên dưới để bác duyệt.")
        st.rerun()


def _cover_picker(j):
    """Chọn ảnh bìa: 1 khung hình trong video, tự tải ảnh lên, hoặc để Facebook tự chọn."""
    from . import analyze as ana
    from .config import WORK_DIR
    with st.expander("Ảnh bìa"):
        frames = [(i, f) for i, f in enumerate(j.get("frames") or []) if Path(f.get("thumb", "")).exists()][:8]
        if frames:
            cols = st.columns(len(frames))
            for c_, (i, f) in zip(cols, frames):
                c_.image(f["thumb"], width="stretch")
                if c_.button(f"Khung {i + 1}", key=f"fcv_{j['id']}_{i}"):
                    try:
                        db.update_job(j["id"], cover_path=ana.set_cover(j, i), cover_by_user=1)
                    except Exception as e:
                        st.error(f"Không cắt được khung: {e}")
                    st.rerun()
        up = st.file_uploader("Hoặc tải ảnh bìa lên (dọc 9:16 đẹp nhất)", type=["jpg", "jpeg", "png", "webp"],
                              key=f"fup_{j['id']}")
        a, b = st.columns(2)
        if up is not None and a.button("Dùng ảnh này", key=f"fupok_{j['id']}", type="primary"):
            from PIL import Image, ImageOps
            import io
            im = ImageOps.exif_transpose(Image.open(io.BytesIO(up.getvalue()))).convert("RGB")
            im.thumbnail((1080, 1920))
            out = WORK_DIR / str(j["id"]) / "cover_rieng.jpg"
            out.parent.mkdir(parents=True, exist_ok=True)
            im.save(out, "JPEG", quality=90)
            db.update_job(j["id"], cover_path=str(out), cover_by_user=1)
            st.rerun()
        _ai = ana.ai_cover(j)
        if _ai and j.get("cover_path") != _ai and st.button("Trả về ảnh bìa AI chọn (rõ sản phẩm nhất)",
                                                             key=f"fcvai_{j['id']}"):
            db.update_job(j["id"], cover_path=_ai, cover_by_user=1)
            st.rerun()
        if int(j.get("cover_by_user") or 0) and b.button("Để Facebook tự chọn bìa", key=f"fcvoff_{j['id']}"):
            db.update_job(j["id"], cover_by_user=0)
            st.rerun()


def _review(S, pg):
    drafts = sorted(db.list_jobs(["draft"], "facebook", pg["name"]), key=lambda j: j.get("scheduled_at") or "z")
    busy = len(db.list_jobs(["analyzing"], "facebook", pg["name"]))
    if busy:
        worker.start()

        def _wait():  # tự kiểm tra 3 giây/lần, AI viết xong thì tải lại để hiện caption mới
            left = len(db.list_jobs(["analyzing"], "facebook", pg["name"]))
            if left:
                st.info(f"AI đang viết {left} caption... xong sẽ tự hiện, bác không cần bấm gì.")
                if worker.redo_counts("facebook").get(pg["name"]) and st.button(
                        "Dừng viết lại caption", key=f"fb_redo_stop_{pg['name']}", type="primary",
                        help="Dừng ngay. Video đã viết lại giữ caption mới, video chưa viết giữ caption cũ."):
                    worker.stop_redo("facebook", pg["name"])
                    st.rerun(scope="app")
            else:
                st.rerun(scope="app")
        st.fragment(run_every=3)(_wait)()
    if not drafts:
        if not busy:
            st.caption("Chưa có video chờ duyệt. Qua tab «Đăng video» bấm Phân tích (hoặc bật Tự động) để AI viết caption.")
        return
    st.markdown(f"### Chờ duyệt ({len(drafts)} video)")
    c = st.columns([2, 2, 2])
    if c[2].button(f"Viết lại caption cả đợt ({len(drafts)})", key="fb_redo_all",
                   help="AI viết lại theo giới hạn ký tự và hướng dẫn riêng đang lưu. Giữ nguyên giờ đăng."):
        for j in drafts:
            db.update_job(j["id"], status="analyzing", redo_caption=1)
        worker.start()
        st.rerun()
    no_t = [j for j in drafts if not j.get("scheduled_at")]
    if no_t:
        st.warning(f"{len(no_t)} video chưa có giờ vì ngoài khoảng ngày của lịch đăng.")
        if st.button(f"Trả {len(no_t)} video này về CHƯA UP (đợi lịch sau)", key="fb_back"):
            db.delete_jobs([j["id"] for j in no_t])
            st.rerun()
    n_ok = len(drafts) - len(no_t)
    if c[0].button(f"Xác nhận tất cả {n_ok} video có giờ", type="primary", key="fb_all", disabled=not n_ok):
        for j in drafts:
            if j.get("scheduled_at"):
                db.update_job(j["id"], status="pending", reviewed=1)
        st.rerun()
    story_all = c[1].toggle("Đăng kèm vào Tin cho cả đợt", all(int(j.get("fb_story") or 0) for j in drafts),
                            key="fb_story_all")
    if story_all != all(int(j.get("fb_story") or 0) for j in drafts):
        for j in drafts:
            db.update_job(j["id"], fb_story=1 if story_all else 0)
        st.rerun()
    for j in drafts[:30]:
        with st.container(border=True):
            l, r = st.columns([1, 4])
            l.checkbox("Chọn", key=f"fsel_{j['id']}")
            own = int(j.get("cover_by_user") or 0)
            if j.get("cover_path") and Path(j["cover_path"]).exists():
                l.image(j["cover_path"], width="stretch")
            l.caption("Bìa: tự chọn" if own else "Bìa: Facebook tự chọn")
            r.markdown(f"**{Path(j['video_path']).name}** · {j.get('ai_note') or ''}")
            v = abs(hash((j.get("caption"), j.get("hashtags"), j.get("scheduled_at")))) % 10**8  # đổi nội dung -> ô mới
            capt = r.text_area("Caption", j.get("caption") or "", key=f"fc_{j['id']}_{v}", height=130)
            x, y, z = r.columns([3, 2, 2])
            tags = x.text_input("Hashtag", j.get("hashtags") or "", key=f"fh_{j['id']}_{v}")
            has_t = bool(j.get("scheduled_at"))
            set_t = has_t or y.toggle("Tự đặt giờ", key=f"fst_{j['id']}_{v}")
            if not has_t:
                z.warning("Chưa có giờ (ngoài lịch)")
            if set_t:
                t0 = datetime.strptime(j["scheduled_at"], FMT) if has_t else datetime.now() + timedelta(hours=1)
                d = y.date_input("Ngày", t0.date(), format="DD/MM/YYYY", key=f"fd_{j['id']}_{v}")
                tm = z.time_input("Giờ", t0.time(), step=300, key=f"ft_{j['id']}_{v}")
                when = datetime.combine(d, tm).strftime(FMT)
            else:
                when = ""
            r.caption(f"{len(capt)} ký tự")
            s1, s2, s3, s4, s5 = r.columns(5)
            sto = s1.checkbox("Kèm Tin", bool(int(j.get("fb_story") or 0)), key=f"fs_{j['id']}_{v}")
            new = dict(caption=capt, hashtags=tags, scheduled_at=when, fb_story=1 if sto else 0)
            if s2.button("Xác nhận", key=f"fok_{j['id']}", type="primary", disabled=not when):
                db.update_job(j["id"], status="pending", reviewed=1, **new)
                st.rerun()
            if s3.button("Lưu", key=f"fsv_{j['id']}"):
                db.update_job(j["id"], **new)
                st.rerun()
            if s5.button("Viết lại", key=f"fre_{j['id']}"):
                db.update_job(j["id"], status="analyzing", redo_caption=1, hashtags=tags,
                              scheduled_at=new["scheduled_at"], fb_story=new["fb_story"])
                worker.start()
                st.rerun()
            if s4.button("Bỏ video", key=f"fdel_{j['id']}"):
                db.delete_jobs([j["id"]])
                st.rerun()
            _cover_picker(j)
    if len(drafts) > 30:
        st.caption(f"Còn {len(drafts) - 30} video nữa, duyệt xong đợt này sẽ hiện tiếp.")


def _queue(pg):
    rows = sorted(db.list_jobs(["pending", "running", "scheduled_fb", "error"], "facebook", pg["name"]),
                  key=lambda j: j.get("scheduled_at") or "")
    upcoming = [j for j in rows if j["status"] != "error" and (j.get("scheduled_at") or "") >= datetime.now().strftime(FMT)]
    errs = [j for j in rows if j["status"] == "error"]
    if not upcoming and not errs:
        st.caption("Chưa có video nào chờ đăng. Video bác xác nhận ở tab «Duyệt & xác nhận» sẽ hiện ở đây.")
    if upcoming:
        st.markdown(f"### Lịch đăng sắp tới ({len(upcoming)} video)")
        lines = []
        for j in upcoming[:14]:
            t = datetime.strptime(j["scheduled_at"], FMT)
            lines.append(f"- {t:%a %d/%m %H:%M} · {Path(j['video_path']).name} · "
                         f"{db.STATUS_LABELS.get(j['status'], j['status'])}"
                         + (" · kèm Tin" if int(j.get("fb_story") or 0) else ""))
        st.markdown("\n".join(lines).replace("Mon", "T2").replace("Tue", "T3").replace("Wed", "T4")
                    .replace("Thu", "T5").replace("Fri", "T6").replace("Sat", "T7").replace("Sun", "CN"))
        if upcoming[-1:]:
            last = datetime.strptime(upcoming[-1]["scheduled_at"], FMT)
            st.caption(f"Đã có lịch tới {last:%d/%m}. Còn {len(fbq.new_videos(pg))} video chưa phân tích.")
    if errs:
        with st.expander(f"{len(errs)} video lỗi"):
            for j in errs[-10:]:
                st.markdown(f"- **{Path(j['video_path']).name}**: {j.get('result', '')[:200]}")
            if st.button("Đăng lại các video lỗi (xếp giờ mới)", key="fb_retry"):
                slots = fbq.next_slots(pg, len(errs))
                for j, t in zip(errs, slots):
                    db.update_job(j["id"], status="pending", scheduled_at=t.strftime(FMT), result="")
                st.rerun()


def _spawn(args):
    """Chạy việc phụ của nick Facebook ở nền (không bật cửa sổ đen); lỗi khởi động ghi vào data/logs/viec_phu.log."""
    import time
    from . import desktop
    from .config import BASE_DIR, LOG_DIR
    out = subprocess.DEVNULL
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        out = open(LOG_DIR / "viec_phu.log", "a", encoding="utf-8")
        out.write(f"\n=== {time.strftime('%d/%m %H:%M:%S')} {' '.join(map(str, args))}\n")
        out.flush()
    except Exception:
        out = subprocess.DEVNULL
    subprocess.Popen([sys.executable, str(BASE_DIR / "runner.py"), *args], cwd=str(BASE_DIR), env=desktop.env(),
                     creationflags=desktop.no_window_flags(), stdout=out, stderr=out)
    if out is not subprocess.DEVNULL:
        out.close()


NICK_HELP = """
**Nick Facebook cá nhân** là tài khoản Facebook của bác (không phải Fanpage). Mỗi nick có **một cửa sổ Chrome riêng**,
giống mỗi kênh TikTok, nên các nick không lẫn vào nhau.

1. Gõ tên nick (tự đặt, ví dụ *Nick phụ*) rồi bấm **Thêm nick**.
2. Bấm **Đăng nhập**: Chrome mở ra, bác **tự gõ tài khoản và mật khẩu** trong cửa sổ đó (tool không thấy mật khẩu).
   Xong bấm nút vàng ở đầu trang.
3. Bấm **Đọc thử**: tool mở vài trang (bảng tin, thông báo, tin nhắn, Business Suite) như người thật, **chỉ đọc, không đăng,
   không bấm gì**. Gặp trang xác minh của Facebook là dừng ngay.

Tool giữ tốc độ chậm và ngẫu nhiên để tài khoản an toàn. Nên dùng nick phụ để thử trước.
"""


def _last_log(n=6):
    from .config import LOG_DIR
    try:
        lines = (LOG_DIR / "viec_phu.log").read_text(encoding="utf-8", errors="replace").splitlines()
        return "\n".join(lines[-n:])
    except Exception:
        return ""


def _wait_file(path, since, secs=80):
    """Chờ việc nền ghi xong file (mới hơn mốc `since`). True nếu có."""
    import time
    end = time.time() + secs
    while time.time() < end:
        try:
            if path.stat().st_mtime > since:
                return True
        except Exception:
            pass
        time.sleep(1.5)
    return False


def _posts_table(ov):
    import pandas as pd
    rows = ov.get("bai_viet", [])
    if not rows:
        st.caption("Chưa có bài nào trong 90 ngày qua.")
        return
    keep = [("tieu_de", "Bài"), ("loai", "Loại"), ("ngay", "Ngày đăng"), ("Lượt xem", "Lượt xem"),
            ("Lượt tương tác", "Tương tác"), ("Lượt thích và cảm xúc", "Thích"), ("Bình luận", "Bình luận"),
            ("Lượt chia sẻ", "Chia sẻ")]
    df = pd.DataFrame([{v: r.get(k) for k, v in keep} for r in rows])
    st.dataframe(df, hide_index=True, width="stretch")


def _chart28(ov):
    import pandas as pd
    ts = ov.get("thong_ke", {})
    names = [k for k in ("Lượt xem", "Lượt tương tác với nội dung", "Lượt theo dõi") if k in ts]
    if not names:
        st.caption("Chưa có số liệu 28 ngày.")
        return
    data = {k: ts[k]["so"] for k in names}
    df = pd.DataFrame(data, index=pd.to_datetime(ts[names[0]]["ngay"]))
    st.caption(" · ".join(f"{k}: {sum(v)}" for k, v in data.items()))
    st.bar_chart(df, height=240)


def _posts_and_chart(ov):
    """(giữ cho trang cũ) bảng từng bài + biểu đồ."""
    _posts_table(ov)
    _chart28(ov)


_FBX_CSS = """<style>
.fbx-tiles{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin:6px 0 14px}
.fbx-t{border-radius:16px;padding:12px 16px;color:#fff;background:linear-gradient(135deg,var(--a),var(--b));
  box-shadow:0 8px 20px color-mix(in srgb,var(--a) 35%,transparent)}
.fbx-t .l{font-size:12.5px;font-weight:600;opacity:.92}.fbx-t .v{font:800 28px/1.15 Montserrat,sans-serif}
.fbx-h{display:flex;align-items:center;gap:10px;border-radius:14px;padding:9px 14px;color:#fff;font:800 1.05rem Montserrat,sans-serif;
  background:linear-gradient(135deg,var(--a),var(--b));box-shadow:0 6px 16px color-mix(in srgb,var(--a) 30%,transparent);margin-bottom:8px}
.fbx-b{display:inline-grid;place-items:center;min-width:24px;height:24px;padding:0 7px;border-radius:99px;background:#ef4444;color:#fff;
  font:800 13px/1 Montserrat,sans-serif;border:2px solid #fff;box-shadow:0 2px 6px rgba(0,0,0,.25)}
@media (max-width:900px){.fbx-tiles{grid-template-columns:repeat(2,1fr)}}
</style>"""


def _tiles(ov, tb_n, ms_n):
    pc = ov.get("trang_ca_nhan", {})
    _tiles_raw([("Thông báo liên quan chưa đọc", tb_n, "#f97316", "#ef4444"), ("Tin nhắn chưa đọc", ms_n, "#1877f2", "#8b5cf6"),
                ("Người theo dõi", pc.get("followers", "–"), "#10b981", "#06b6d4"), ("Bạn bè", pc.get("friends", "–"), "#ec4899", "#f59e0b")])


def _tiles_raw(data):
    st.markdown(_FBX_CSS + '<div class="fbx-tiles">' + "".join(
        f'<div class="fbx-t" style="--a:{a};--b:{b}"><div class="l">{l}</div><div class="v">{v}</div></div>' for l, v, a, b in data) + "</div>",
        unsafe_allow_html=True)


def _head(title, n, a, b):
    badge = f'<span class="fbx-b">{n}</span>' if n else ""
    st.markdown(_FBX_CSS + f'<div class="fbx-h" style="--a:{a};--b:{b}">{title}{badge}</div>', unsafe_allow_html=True)


def _notif_box(nm, ov):
    """Thông báo liên quan đến bài viết của mình. Bấm vào = đánh dấu đã đọc + mở đúng chỗ trong Chrome của nick."""
    from . import fb_nick, fb_parse
    rel = fb_parse.lien_quan(ov.get("thongbao", []))
    done = set(fb_nick.read_state(nm).get("tb", []))
    unread = [n for n in rel if n.get("unread") and fb_nick.tb_key(n) not in done]
    _head("Thông báo", len(unread), "#f97316", "#ef4444")
    if not rel:
        st.caption("Chưa có thông báo nào về bài viết của mình (đã lọc bỏ nhóm, kết bạn, quảng cáo).")
        return
    a, b = st.columns([1, 1])
    a.caption(f"{len(rel)} thông báo liên quan · bấm vào để mở đúng bài")
    if unread and b.button("Đánh dấu đã đọc hết", key=f"tb_all_{nm}", width="stretch"):
        fb_nick.mark_notifs(nm, [fb_nick.tb_key(n) for n in unread])
        st.rerun()
    for i, n in enumerate(rel[:20]):
        new = n.get("unread") and fb_nick.tb_key(n) not in done
        if st.button(("🔴 " if new else "⚪ ") + n["text"][:140] + f"  ·  {n['when']}", key=f"tb_{nm}_{i}", width="stretch"):
            fb_nick.mark_notifs(nm, [fb_nick.tb_key(n)])
            _spawn(["--fb-open", nm, "--fb-url", n.get("url") or "https://www.facebook.com/notifications"])
            st.toast("Đang mở trong Chrome của nick." + ("" if n.get("url") else " (chưa có đường dẫn riêng, mở trang Thông báo; bấm Đọc thử lại để lấy đường dẫn)"))
            st.rerun()


@st.fragment(run_every=2)
def _progress(nm):
    from . import fb_nick
    pr = fb_nick.progress(nm)
    if not pr:
        if st.session_state.pop(f"_fbp_{nm}", False):
            st.rerun()  # vừa đọc xong: tải lại để hiện số liệu mới
        return
    st.session_state[f"_fbp_{nm}"] = True
    tot = max(pr.get("total", 1), 1)
    st.progress(min(pr.get("i", 0) / tot, 0.98), text=f"Đang đọc thử ({pr.get('i', 0)}/{tot}): {pr.get('text', '')}")


def _post_box(S, nm, trang=None):
    """Đăng bài lên tường nick (hoặc lên Trang nick quản lý, trang=(tên Trang, mã Business Suite)):
    AI viết nháp -> bác đọc, sửa -> soạn sẵn trong Chrome hoặc đăng tự động (có xác nhận)."""
    import time
    from . import fb_post
    tt, ta = (trang or ("", ""))
    k = fb_nick_key(nm) + (f"_tr_{slug(tt)}" if tt else "")
    _head(f"Đăng bài lên Trang «{tt}»" if tt else "Đăng bài lên tường", 0, "#10b981", "#06b6d4")
    if tt:
        st.caption(f"Tool đăng bằng Chrome của nick «{nm}» qua Meta Business Suite (chạy ngầm khi đăng tự động).")
    ui.help_pop(f"""1. Nhập chủ đề, chọn kiểu bài, bấm **AI viết bài**. AI viết nháp giọng miền Nam, tránh từ dễ vi phạm.
2. **Bác đọc và sửa** trong ô. Tool không tự đăng bài bác chưa bấm.
3. **Soạn sẵn trong Chrome**: mở Chrome của nick, gõ sẵn bài vào khung đăng, bác tự xem và bấm **Đăng** (an toàn nhất, nên dùng lúc đầu).
4. **Đăng tự động**: tool gõ chậm như người thật rồi bấm Đăng. Phải tick ô xác nhận. Mỗi nick tối đa {fb_post.MAX_NGAY} bài/ngày.

Gặp trang xác minh của Facebook là dừng ngay. Nên thử bằng nick phụ trước.""", "Hướng dẫn đăng bài")
    from .config import MODELS, ai_key
    a, b, m_ = st.columns([3, 2, 2])
    de = a.text_input("Chủ đề bài", key=f"fbp_de_{k}", placeholder="ví dụ: chăm cà phê mùa mưa, kích rễ sầu riêng")
    kieu = b.selectbox("Kiểu bài", list(fb_post.KIEU), key=f"fbp_kieu_{k}")
    opts = [x for x in MODELS if ai_key(S, x)]
    cur = fb_post.fb_model(S)
    if opts:
        def _chon(k=k):
            S["fb_ai_chon"] = st.session_state[f"fbp_mdl_{k}"]
            save_settings(S)
        mdl = m_.selectbox("AI viết bằng", opts, index=opts.index(cur) if cur in opts else 0, key=f"fbp_mdl_{k}",
                           format_func=lambda x: MODELS[x].split(" · ")[0], on_change=_chon)
    else:
        mdl = cur
        m_.caption("Chưa có Gemini API key (⚙️ Cài đặt) nên dùng bài mẫu.")
    c1, c2 = st.columns([1, 3])
    if c1.button("AI viết bài", key=f"fbp_ai_{k}", type="primary", width="stretch"):
        with st.spinner("AI đang viết..."):
            txt, note = fb_post.viet_bai(S, de, kieu, mdl)
        st.session_state[f"fbp_txt_{k}"] = txt
        st.session_state[f"fbp_note_{k}"] = note
        st.rerun()
    c2.caption(st.session_state.get(f"fbp_note_{k}", "Hoặc bác tự viết trong ô bên dưới."))
    txt = st.text_area("Nội dung bài (bác sửa thoải mái)", key=f"fbp_txt_{k}", height=170)
    bad = fb_post.caption.check_policy(txt)
    if bad:
        st.warning("Bài có từ dễ bị Facebook đánh vi phạm: " + ", ".join(bad) + ". Nên sửa lại.")
    imgs = st.file_uploader("Ảnh kèm theo (không bắt buộc)", type=["jpg", "jpeg", "png"], accept_multiple_files=True, key=f"fbp_img_{k}")
    nay = fb_post.da_dang_hom_nay(nm, tt)
    st.caption(f"Hôm nay {'Trang' if tt else 'nick'} này đã đăng {nay}/{fb_post.MAX_NGAY} bài.")
    ok = st.checkbox("Em đã đọc lại bài, cho phép tool đăng tự động", key=f"fbp_ok_{k}")
    x, y = st.columns(2)
    go = None
    if x.button("Soạn sẵn trong Chrome (bác tự bấm Đăng)", key=f"fbp_soan_{k}", width="stretch", disabled=not txt.strip()):
        go = "soan"
    if y.button("Đăng tự động", key=f"fbp_dang_{k}", width="stretch", disabled=not (txt.strip() and nay < fb_post.MAX_NGAY)):
        if ok:
            go = "dang"
        else:
            st.warning("Bác tick ô «Em đã đọc lại bài, cho phép tool đăng tự động» ngay phía trên rồi bấm lại nút này.")
    if go:
        paths = []
        if imgs:
            fb_post.VIEC_DIR.mkdir(parents=True, exist_ok=True)
            for i, f in enumerate(imgs):
                pth = fb_post.VIEC_DIR / f"{int(time.time())}_{i}_{f.name}"
                pth.write_bytes(f.getvalue())
                paths.append(str(pth))
        vid = fb_post.tao_viec(nm, txt, paths, go, trang_ten=tt, trang_asset=ta)
        _spawn(["--fb-post", vid])
        with st.spinner("Đang " + ("soạn bài trong Chrome..." if go == "soan" else "đăng bài (gõ chậm như người thật, khoảng 1-2 phút)...")):
            done = _wait_file(fb_post.ket_qua_file(vid), 0, secs=240)
        if done:
            r = json.loads(fb_post.ket_qua_file(vid).read_text(encoding="utf-8"))
            st.session_state[f"fbp_res_{k}"] = r
        else:
            st.session_state[f"fbp_res_{k}"] = {"ok": False, "loi": "Quá lâu chưa có kết quả. Xem Nhật ký việc nền."}
        st.rerun()
    with st.expander("⏰ Hẹn giờ đăng bài này"):
        from datetime import datetime as _dt, timedelta as _td
        d1, d2, d3 = st.columns([1, 1, 1], vertical_alignment="bottom")
        ngay = d1.date_input("Ngày", value=_dt.now().date(), key=f"fbp_ngay_{k}", format="DD/MM/YYYY")
        gio = d2.time_input("Giờ", value=(_dt.now() + _td(hours=1)).time().replace(second=0, microsecond=0), key=f"fbp_gio_{k}", step=900)
        hen = d3.button("Hẹn giờ", key=f"fbp_hen_{k}", width="stretch", disabled=not txt.strip())
        if hen and not ok:
            st.warning("Bác tick ô xác nhận «Em đã đọc lại bài…» ở phía trên rồi bấm Hẹn giờ lại.")
        elif hen:
            paths = []
            if imgs:
                fb_post.VIEC_DIR.mkdir(parents=True, exist_ok=True)
                for i, f in enumerate(imgs):
                    pth = fb_post.VIEC_DIR / f"{int(time.time())}_{i}_{f.name}"
                    pth.write_bytes(f.getvalue())
                    paths.append(str(pth))
            err = fb_post.hen_gio(nm, txt, paths, _dt.combine(ngay, gio), trang_ten=tt, trang_asset=ta)
            if err:
                st.warning(err)
            else:
                st.success("Đã hẹn giờ. Bộ đăng tự động phải đang BẬT thì tới giờ mới đăng (giờ thật lệch ngẫu nhiên 0-7 phút).")
        st.caption("Cần tick ô xác nhận ở trên. Tới giờ tool tự gõ và đăng như nút «Đăng tự động».")
        cho = [x for x in fb_post.lich() if x["nick"] == nm and (x.get("trang_ten") or "") == tt and x["trang_thai"] in ("chờ", "đang đăng")]
        for x in cho:
            c1, c2 = st.columns([5, 1], vertical_alignment="center")
            c1.markdown(f"🕒 **{x['gio']}** · {x['trang_thai']}  \n{x['text'][:100]}")
            if x["trang_thai"] == "chờ" and c2.button("Hủy", key=f"fbp_huy_{x['id']}", width="stretch"):
                fb_post.huy_hen(x["id"])
                st.rerun()
        xong = [x for x in fb_post.lich() if x["nick"] == nm and (x.get("trang_ten") or "") == tt and x["trang_thai"] in ("đã đăng", "lỗi", "bỏ lỡ")][-5:][::-1]
        for x in xong:
            st.caption(f"{x['gio']} · {x['trang_thai']}" + (f" · ⚠ {x['loi']}" if x.get("loi") else "") + f" · {x['text'][:60]}")
    r = st.session_state.get(f"fbp_res_{k}")
    if r:
        if r.get("ok"):
            st.success("Đã gõ sẵn bài trong Chrome của nick. Bác xem và bấm Đăng." if r.get("che_do") == "soan"
                       else ("Đã đăng bài lên Trang. Bác kiểm tra trên Trang." if tt else "Đã đăng bài. Bác kiểm tra trên tường nick."))
        else:
            st.error(r.get("loi") or "Chưa làm được.")
        if r.get("canh_bao"):
            st.warning(r["canh_bao"])
    hs = [h for h in fb_post.lich_su() if h.get("nick") == nm and (h.get("trang") or "") == tt][-8:][::-1]
    if hs:
        with st.expander(f"Bài đã làm ({len(hs)} gần nhất)"):
            for h in hs:
                st.markdown(f"**{h['luc']}** · {h['trang_thai']}" + (f" · ⚠ {h['loi']}" if h.get("loi") else "") + f"  \n{h['text'][:140]}")


def _post_box_token(S, pg):
    """Đăng bài (chữ + ảnh) lên Trang qua mã kết nối: đăng ngay hoặc hẹn giờ ngay trên Facebook."""
    import time
    from datetime import datetime as _dt, timedelta as _td
    from . import fb_post
    k = "fbtk_" + slug(pg["name"])
    _head(f"Đăng bài lên Trang «{pg['name']}»", 0, "#10b981", "#06b6d4")
    st.caption("Đăng qua mã kết nối (không cần mở trình duyệt). Hẹn giờ thì Facebook tự giữ lịch, máy tắt vẫn đăng.")
    from .config import MODELS, ai_key
    a, b = st.columns([3, 2])
    de = a.text_input("Chủ đề bài", key=f"{k}_de", placeholder="ví dụ: chăm cà phê mùa mưa")
    kieu = b.selectbox("Kiểu bài", list(fb_post.KIEU), key=f"{k}_kieu")
    if st.button("AI viết bài", key=f"{k}_ai", type="primary"):
        mdl = fb_post.fb_model(S)
        with st.spinner("AI đang viết..."):
            txt, note = fb_post.viet_bai(S, de, kieu, mdl if mdl in MODELS and ai_key(S, mdl) else mdl)
        st.session_state[f"{k}_txt"] = txt
        st.session_state[f"{k}_note"] = note
        st.rerun()
    if st.session_state.get(f"{k}_note"):
        st.caption(st.session_state[f"{k}_note"])
    txt = st.text_area("Nội dung bài (bác sửa thoải mái)", key=f"{k}_txt", height=170)
    bad = fb_post.caption.check_policy(txt)
    if bad:
        st.warning("Bài có từ dễ bị Facebook đánh vi phạm: " + ", ".join(bad) + ". Nên sửa lại.")
    imgs = st.file_uploader("Ảnh kèm theo (không bắt buộc)", type=["jpg", "jpeg", "png"], accept_multiple_files=True, key=f"{k}_img")
    hen = st.toggle("Hẹn giờ đăng", key=f"{k}_hen")
    when = None
    if hen:
        d1, d2 = st.columns(2)
        ngay = d1.date_input("Ngày", value=_dt.now().date(), key=f"{k}_ngay", format="DD/MM/YYYY")
        gio = d2.time_input("Giờ", value=(_dt.now() + _td(hours=1)).time().replace(second=0, microsecond=0), key=f"{k}_gio", step=900)
        when = _dt.combine(ngay, gio)
    ok = st.checkbox("Em đã đọc lại bài, cho phép tool đăng", key=f"{k}_ok")
    if st.button("Hẹn giờ trên Facebook" if hen else "Đăng ngay", key=f"{k}_go", disabled=not (txt.strip() and ok and not bad)):
        paths = []
        for i, f in enumerate(imgs or []):
            fb_post.VIEC_DIR.mkdir(parents=True, exist_ok=True)
            pth = fb_post.VIEC_DIR / f"{int(time.time())}_{i}_{f.name}"
            pth.write_bytes(f.getvalue())
            paths.append(str(pth))
        try:
            if when and when < _dt.now() + _td(minutes=15):
                raise ValueError("Giờ hẹn phải sau bây giờ ít nhất 15 phút (Facebook yêu cầu).")
            pid = facebook.post_text(pg["page_id"], pg["token"], txt.strip(), paths, when, S.get("fb_graph_version", VER))
            st.success(("Đã hẹn giờ trên Facebook" if when else "Đã đăng bài") + f" (mã bài {pid}).")
        except Exception as e:
            st.error(facebook.safe(e) if hasattr(facebook, "safe") else str(e))


def _model_pick(S, k, label="AI viết bằng", sfx="x"):
    """Ô chọn AI cho Facebook (nhớ lựa chọn). Trả về tên model."""
    from .config import MODELS, ai_key
    opts = [x for x in MODELS if ai_key(S, x)]
    from . import fb_post
    cur = fb_post.fb_model(S)
    if not opts:
        st.caption("Chưa có Gemini API key (⚙️ Cài đặt) nên chưa nhờ AI được.")
        return cur

    def _chon():
        S["fb_ai_chon"] = st.session_state[f"fbp_mdl_{k}_{sfx}"]
        save_settings(S)
    return st.selectbox(label, opts, index=opts.index(cur) if cur in opts else 0, key=f"fbp_mdl_{k}_{sfx}",
                        format_func=lambda x: MODELS[x].split(" · ")[0], on_change=_chon)


def _luu_anh(files) -> list:
    """Lưu ảnh đã chọn vào thư mục cố định (chiến dịch dùng lại nhiều ngày). Trả về danh sách đường dẫn."""
    import time
    if not files:
        return []
    d = fb_post_dir()
    out = []
    for i, f in enumerate(files):
        pth = d / f"{int(time.time())}_{i}_{f.name}"
        pth.write_bytes(f.getvalue())
        out.append(str(pth))
    return out


def fb_post_dir():
    from . import fb_post
    d = fb_post.DATA_DIR / "fb_anh"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _group_post_box(S, nm):
    """Đăng bài vào nhóm: chọn nhóm thủ công, lặp hằng ngày hoặc 1 lần, số nhóm mỗi ngày, bài giống nhau hay AI nhân bản từ bài mẫu."""
    from . import fb_nhom, fb_post
    k = fb_nick_key(nm)
    _head("Đăng bài vào nhóm", 0, "#8b5cf6", "#ec4899")
    gs = [g for g in fb_nhom.nhom(nm) if not g.get("tam_dung")]
    ts = f"fbc_txt_{k}"
    if ts not in st.session_state:
        st.session_state[ts] = ""
    mau = fb_post.mau_list()

    def _nap():
        v = st.session_state.get(f"fbc_mau_{k}")
        m = next((x for x in fb_post.mau_list() if x["ten"] == v), None)
        if m:
            st.session_state[ts] = m["text"]
            st.session_state[f"fbc_ten_{k}"] = m["ten"]

    def _tu_o_tren():
        st.session_state[ts] = st.session_state.get(f"fbp_txt_{k}", "")
    a, b = st.columns([3, 2], vertical_alignment="bottom")
    a.selectbox("Bài mẫu đã lưu", [""] + [m["ten"] for m in mau], key=f"fbc_mau_{k}", on_change=_nap,
                format_func=lambda x: x or "(chọn để nạp vào ô bên dưới)")
    b.button("Lấy bài đang soạn ở khung trên", key=f"fbc_lay_{k}", width="stretch", on_click=_tu_o_tren)
    txt = st.text_area("Bài mẫu", key=ts, height=150, placeholder="Dán hoặc viết bài mẫu. Nếu chọn «AI nhân bản», AI sẽ viết mỗi nhóm một bản khác dựa trên bài này.")
    bad = fb_post.caption.check_policy(txt)
    if bad:
        st.warning("Bài có từ dễ bị Facebook đánh vi phạm: " + ", ".join(bad) + ". Nên sửa lại.")
    c1, c2, c3 = st.columns([3, 1.4, 1.4], vertical_alignment="bottom")
    c1.text_input("Tên để lưu bài mẫu", key=f"fbc_ten_{k}", placeholder="ví dụ: Giới thiệu đạm cá")
    if c2.button("Lưu bài mẫu", key=f"fbc_luu_{k}", width="stretch", disabled=not txt.strip()):
        err = fb_post.mau_luu(st.session_state.get(f"fbc_ten_{k}", ""), txt)
        st.toast(err or "Đã lưu bài mẫu.")
        st.rerun()
    if c3.button("Xóa bài mẫu", key=f"fbc_xoa_{k}", width="stretch", disabled=not st.session_state.get(f"fbc_mau_{k}")):
        fb_post.mau_xoa(st.session_state[f"fbc_mau_{k}"])
        st.rerun()
    if not gs:
        st.info("Chưa có danh sách nhóm. Sang tab **Quản lý nhóm**, bấm «Đọc danh sách nhóm».")
    else:
        pick = st.multiselect("Chọn các nhóm muốn đăng", [g["ten"] for g in gs], key=f"fbc_pick_{k}", placeholder="Bấm để chọn nhóm (chọn nhiều được)")
        x, y, z = st.columns(3)
        lap = x.radio("Lặp lại", ["Hằng ngày", "Chỉ 1 lần"], key=f"fbc_lap_{k}", horizontal=True)
        so = y.number_input(f"1 ngày đăng mấy nhóm (tối đa {fb_nhom.NHOM_NGAY})", 1, fb_nhom.NHOM_NGAY, 3, key=f"fbc_so_{k}")
        kieu = z.radio("Nội dung các nhóm", ["Giống nhau", "Khác nhau (AI nhân bản)"], key=f"fbc_kieu_{k}")
        mdl = _model_pick(S, k, "AI nhân bản bằng", "cd") if kieu.startswith("Khác") else ""
        st.caption("Mỗi nhóm đăng tối đa 1 bài/ngày. Tool đăng từng nhóm một, cách nhau 30-90 phút, trong khung 7h-21h, và bộ đăng tự động phải đang BẬT. "
                   "Nên để nội dung **khác nhau** để Facebook không coi là spam.")
        tren = st.session_state.get(f"fbp_img_{k}") or []
        up = st.file_uploader("Ảnh kèm theo bài (đăng cùng bài ở mỗi nhóm)", type=["jpg", "jpeg", "png"], accept_multiple_files=True, key=f"fbc_img_{k}")
        dung_tren = False
        if tren and not up:
            dung_tren = st.checkbox(f"Dùng luôn {len(tren)} ảnh đang chọn ở khung «Đăng bài lên tường» phía trên", value=True, key=f"fbc_dt_{k}")
        files = list(up or []) or (list(tren) if dung_tren else [])
        st.caption(f"Sẽ đăng kèm {len(files)} ảnh." if files else "Không có ảnh: bài đăng chỉ có chữ.")
        ok = st.checkbox("Em đã đọc lại bài mẫu và nội quy các nhóm đã chọn, cho phép tool tự đăng", key=f"fbc_ok_{k}")
        p1, p2 = st.columns(2)
        if p1.button("Soạn thử vào nhóm đầu tiên (bác tự bấm Đăng)", key=f"fbc_thu_{k}", width="stretch", disabled=not (txt.strip() and pick)):
            g = next(g for g in gs if g["ten"] == pick[0])
            vid = fb_post.tao_viec(nm, txt, _luu_anh(files), "soan", g["url"], g["ten"])
            _spawn(["--fb-post", vid])
            with st.spinner("Đang mở nhóm và gõ sẵn bài..."):
                done = _wait_file(fb_post.ket_qua_file(vid), 0, secs=240)
            st.session_state[f"fbc_res_{k}"] = (json.loads(fb_post.ket_qua_file(vid).read_text(encoding="utf-8")) if done
                                                else {"ok": False, "loi": "Quá lâu chưa có kết quả. Xem Nhật ký việc nền."})
            st.rerun()
        if p2.button("Tạo chiến dịch đăng tự động", key=f"fbc_tao_{k}", type="primary", width="stretch", disabled=not (txt.strip() and pick)):
            err = "" if ok else "Bác tick ô «Em đã đọc lại bài mẫu và nội quy…» ngay phía trên rồi bấm lại."
            if not err:
                err = fb_post.tao_chien_dich(nm, [{"url": g["url"], "ten": g["ten"]} for g in gs if g["ten"] in pick],
                                             "hang_ngay" if lap == "Hằng ngày" else "mot_lan", so, kieu.startswith("Giống"), txt, mdl, _luu_anh(files))
            if err:
                st.warning(err)
            else:
                st.success("Đã tạo chiến dịch. Bật bộ đăng tự động thì tới giờ tool sẽ đăng.")
                st.rerun()
        r = st.session_state.get(f"fbc_res_{k}")
        if r:
            st.success("Đã gõ sẵn trong Chrome của nick, bác xem và bấm Đăng.") if r.get("ok") else st.error(r.get("loi") or "Chưa làm được.")
    cds = [c for c in fb_post.chien_dich() if c["nick"] == nm]
    if cds:
        st.markdown("**Chiến dịch đã tạo**")
        for c in cds[::-1]:
            hom = fb_post.datetime.now().strftime("%Y-%m-%d")
            nay = sum(1 for v in c.get("gan_nhat", {}).values() if v == hom)
            with st.container(border=True):
                u1, u2, u3 = st.columns([5, 1.2, 1.2], vertical_alignment="center")
                u1.markdown(("🟢 Đang chạy" if c.get("bat") else "⏸ Dừng") + f" · {len(c['nhom'])} nhóm · "
                            + ("hằng ngày" if c["lap"] == "hang_ngay" else "1 lần") + f" · {c['so_nhom_ngay']} nhóm/ngày · "
                            + ("giống nhau" if c.get("giong") else "AI nhân bản") + f" · hôm nay {nay}/{c['so_nhom_ngay']} · tổng {c.get('da_dang', 0)} bài"
                            + (f"  \n⚠ {c['loi']}" if c.get("loi") else ""))
                if u2.button("Tạm dừng" if c.get("bat") else "Bật lại", key=f"fbc_bat_{c['id']}", width="stretch"):
                    fb_post.dat_chien_dich(c["id"], bat=not c.get("bat"))
                    st.rerun()
                if u3.button("Xóa", key=f"fbc_del_{c['id']}", width="stretch"):
                    fb_post.dat_chien_dich(c["id"], xoa=True)
                    st.rerun()
                st.caption(("Kèm %d ảnh. " % len(c.get("anh") or []) if c.get("anh") else "Không kèm ảnh. ") + "Nhóm: " + ", ".join(g["ten"] for g in c["nhom"])[:300])



def _muc_tieu_nhom(S, nm):
    """Mục tiêu + tự tìm nhóm. Chạy riêng (fragment) để lúc AI / tìm nhóm đang chạy, phần danh sách bên dưới không bị mờ."""
    import time
    from . import fb_nhom
    k = fb_nick_key(nm)
    kh = fb_nhom.ke_hoach(nm)
    muc_tieu = min(int(kh.get("moi_ngay", 3)), fb_nhom.JOIN_NGAY)
    with st.expander("🎯 Mục tiêu tham gia và tự tìm nhóm theo mô tả", expanded=bool(kh.get("bat"))):
        mo_ta = st.text_area("Mô tả nhóm cần tham gia", value=kh.get("mo_ta", ""), key=f"fbg_mota_{k}", height=80,
                             placeholder="ví dụ: trồng cà phê, rau màu, sầu riêng ở Tây Nguyên")
        c1, c2 = st.columns(2)
        moi = c1.number_input(f"Mục tiêu: xin vào mấy nhóm mỗi ngày (tối đa {fb_nhom.JOIN_NGAY})", 1, fb_nhom.JOIN_NGAY, muc_tieu, key=f"fbg_moi_{k}")
        bat = c2.toggle("Bật tự xin vào nhóm (khi bộ đăng tự động đang chạy)", value=bool(kh.get("bat")), key=f"fbg_bat_{k}")
        x, y = st.columns(2)
        if x.button("Lưu mục tiêu và kế hoạch", key=f"fbg_save_{k}", width="stretch", disabled=not mo_ta.strip()):
            with st.spinner("AI đang lập từ khóa tìm nhóm..."):
                tk = fb_nhom.tao_tu_khoa(S, mo_ta)
            fb_nhom.luu_ke_hoach(nm, mo_ta=mo_ta, tu_khoa=tk, bat=bat, moi_ngay=int(moi), ung_vien=[], sau=0)
            st.success("Đã lưu. Từ khóa tìm nhóm: " + ", ".join(tk))
            st.rerun()
        if y.button("Tìm nhóm gợi ý ngay", key=f"fbg_tim_{k}", width="stretch", disabled=not mo_ta.strip()):
            if not kh.get("tu_khoa") or mo_ta.strip() != (kh.get("mo_ta") or "").strip():  # chưa lưu / đổi mô tả -> lập từ khóa trước
                with st.spinner("AI đang lập từ khóa tìm nhóm..."):
                    tk = fb_nhom.tao_tu_khoa(S, mo_ta)
                fb_nhom.luu_ke_hoach(nm, mo_ta=mo_ta, tu_khoa=tk, bat=bat, moi_ngay=int(moi), ung_vien=[], sau=0)
            fb_nhom.luu_ke_hoach(nm, tim_tt="⏳ Đang mở tìm nhóm...")
            _spawn(["--fb-nhom-tim", nm])
            st.session_state[f"fbg_dangtim_{k}"] = time.time()
            st.rerun()
        tt_tim = str(kh.get("tim_tt") or "")
        dang = tt_tim.startswith("⏳") and time.time() - st.session_state.get(f"fbg_dangtim_{k}", time.time()) < 25 * 60
        if tt_tim:
            (st.info if dang else st.error if tt_tim.startswith("✖") else st.success)(tt_tim)
        if st.session_state.get(f"fbg_dangtim_{k}") and not dang:  # vừa tìm xong -> cập nhật cả trang 1 lần
            st.session_state.pop(f"fbg_dangtim_{k}", None)
            st.rerun()
        if kh.get("tu_khoa"):
            st.caption("Từ khóa đang dùng: " + ", ".join(kh["tu_khoa"]))
        elif not mo_ta.strip():
            st.caption("Gõ mô tả nhóm cần tham gia (ví dụ: trồng cà chua, rau màu Lâm Đồng) rồi bấm «Tìm nhóm gợi ý ngay».")
        uv = kh.get("ung_vien", [])
        if uv:
            st.markdown(f"**{len(uv)} nhóm gợi ý sắp xin vào** (nhiều thành viên xếp trước):")
            for g in uv[:12]:
                st.caption(f"• {g['ten']} · {g.get('thanh_vien', 0):,} thành viên · từ khóa «{g.get('tu_khoa', '')}»")
        st.caption("Tool xin vào mỗi lần 1 nhóm, cách nhau 40-120 phút, từ 7h đến 21h. Nhóm có câu hỏi thì dừng ở đó, bác mở Chrome nick trả lời.")


def _groups_box(S, nm):
    """Quản lý nhóm: tổng quan tình trạng + tiến trình tham gia, mục tiêu mỗi ngày, danh sách (tích chọn để rời hàng loạt / xem chi tiết)."""
    import time
    import pandas as pd
    from . import fb_nhom, fb_post
    k = fb_nick_key(nm)
    gs = fb_nhom.nhom(nm)
    kh = fb_nhom.ke_hoach(nm)
    tt = fb_nhom.tom_tat(nm)
    da_xin = fb_nhom.da_xin_hom_nay(nm)
    muc_tieu = min(int(kh.get("moi_ngay", 3)), fb_nhom.JOIN_NGAY)
    for g in fb_nhom.tat_ca_canh_bao(nm):
        c1, c2 = st.columns([4, 1.2], vertical_alignment="center")
        c1.error(f"⚠ Nhóm «{g['ten']}»: {fb_nhom.CANH_BAO_LIEN_TIEP} bài liên tiếp chưa được duyệt. Nên dừng đăng nhóm này.")
        if c2.button("Tạm dừng nhóm", key=f"fbg_stop_{k}_{g['url']}", width="stretch"):
            fb_nhom.dat_tam_dung(nm, g["url"])
            st.rerun()
    _head("Tổng quan nhóm", len(tt["cho"]), "#8b5cf6", "#ec4899")
    tong_bai = sum(fb_nhom.so_bai_nhom(nm).values())
    _tiles_raw([("Đã tham gia", tt["tham_gia"], "#10b981", "#06b6d4"), ("Đang chờ duyệt", len(tt["cho"]), "#f97316", "#ef4444"),
                ("Xin vào hôm nay", f"{da_xin}/{muc_tieu}", "#1877f2", "#8b5cf6"), ("Bài đã đăng vào nhóm", tong_bai, "#ec4899", "#f59e0b")])
    st.progress(min(da_xin / max(muc_tieu, 1), 1.0), text=f"Tiến trình tham gia hôm nay: {da_xin}/{muc_tieu} nhóm"
                + (" · đang BẬT tự xin vào" if kh.get("bat") else " · tự xin vào đang TẮT"))
    tr = fb_nhom.tien_trinh_7ngay(nm)
    if any(n for _, n in tr):
        st.caption("Số nhóm xin vào 7 ngày gần nhất")
        st.bar_chart(pd.DataFrame({"Nhóm xin vào": [n for _, n in tr]}, index=[d for d, _ in tr]), height=140)
    # ---- mục tiêu + tự tìm và xin vào theo mô tả (fragment: không làm mờ phần dưới)
    st.fragment(_muc_tieu_nhom, run_every=5 if st.session_state.get(f"fbg_dangtim_{k}") else None)(S, nm)
    if tt["cho"] or tt["da_vao"]:
        with st.expander(f"📋 Nhóm đã xin vào ({len(tt['cho'])} chờ duyệt)"):
            for x in tt["cho"][::-1]:
                st.markdown(("⏳ " if x["tt"] == "chờ duyệt" else "❓ ") + f"**{x.get('ten') or x['url']}** · {x['tt']} · {x['luc']}")
            for x in tt["da_vao"][::-1]:
                st.markdown(f"✅ **{x.get('ten') or x['url']}** · đã tham gia · {x['luc']}")
    # ---- danh sách nhóm
    _head("Danh sách nhóm", 0, "#1877f2", "#38bdf8")
    a, b = st.columns([4, 1.6], vertical_alignment="center")
    a.caption((f"{len(gs)} nhóm. " if gs else "Chưa có danh sách nhóm. ") + "Tích ô bên trái dòng để chọn. Chọn **1 nhóm** = xem chi tiết bài và tương tác. Chọn **nhiều nhóm** = rời hàng loạt.")
    if b.button("Đọc danh sách nhóm", key=f"fbg_doc_{k}", width="stretch"):
        t0 = time.time()
        _spawn(["--fb-nhom-doc", nm])
        with st.spinner("Đang đọc danh sách nhóm (ẩn)..."):
            _wait_file(fb_nhom.FILE, t0, secs=100)
        st.rerun()
    if gs:
        sb = fb_nhom.so_bai_nhom(nm)
        df = pd.DataFrame([{"Nhóm": g["ten"], "Tình trạng": ("⏸ tạm dừng" if g.get("tam_dung") else fb_nhom.nhan(g)), "Điểm": fb_nhom.diem(g),
                            "Bài đã đăng": sb.get(g["ten"], 0) + (sb.get(g["url"], 0) if g["url"] != g["ten"] else 0),
                            "Duyệt": g["ok"], "Từ chối": g["tu_choi"], "Chờ": g["cho"], "Đăng lần cuối": g.get("lan_cuoi", "")} for g in gs])
        ev = st.dataframe(df, hide_index=True, width="stretch", key=f"fbg_tbl_{k}", on_select="rerun", selection_mode="multi-row")
        rows = list(ev.selection.rows)
        chon = [gs[i] for i in rows if i < len(gs)]
        if len(chon) == 1:
            _group_detail(nm, k, chon[0])
        if chon:
            da_roi = fb_nhom.da_roi_hom_nay(nm)
            con = max(0, fb_nhom.LEAVE_NGAY - da_roi)
            st.warning(f"Đã chọn {len(chon)} nhóm để rời (hôm nay còn được rời {con} nhóm). Rời xong muốn vào lại phải xin tham gia lại.")
            ok_r = st.checkbox("Em chắc chắn muốn rời các nhóm đã chọn", key=f"fbg_roi_ok_{k}")
            if st.button(f"Rời {min(len(chon), con)} nhóm đã chọn", key=f"fbg_roi_{k}", type="primary", disabled=not ok_r or con <= 0):
                fb_post.VIEC_DIR.mkdir(parents=True, exist_ok=True)
                vid = fb_post.datetime.now().strftime("%Y%m%d%H%M%S") + "r"
                lst = [{"url": g["url"], "ten": g["ten"]} for g in chon][:con]
                (fb_post.VIEC_DIR / f"{vid}.json").write_text(json.dumps({"nick": nm, "nhom": lst}, ensure_ascii=False), encoding="utf-8")
                _spawn(["--fb-nhom-roi", vid])
                with st.spinner("Đang rời nhóm (ẩn, có nghỉ giữa các nhóm)..."):
                    done = _wait_file(fb_post.ket_qua_file(vid), 0, secs=70 * len(lst) + 60)
                st.session_state[f"fbg_roi_res_{k}"] = (json.loads(fb_post.ket_qua_file(vid).read_text(encoding="utf-8")).get("kq", []) if done else
                                                        [{"ten": "", "kq": "Quá lâu chưa có kết quả. Xem Nhật ký việc nền."}])
                st.rerun()
        for x in st.session_state.get(f"fbg_roi_res_{k}", []):
            st.caption(f"{x['ten'][:50]} → {x['kq']}")
        paused = [g for g in gs if g.get("tam_dung")]
        if paused:
            with st.expander(f"Nhóm đang tạm dừng đăng bài ({len(paused)})"):
                for g in paused:
                    c1, c2 = st.columns([5, 1.3], vertical_alignment="center")
                    c1.markdown(f"⏸ {g['ten']}")
                    if c2.button("Cho đăng lại", key=f"fbg_resume_{k}_{g['url']}", width="stretch"):
                        fb_nhom.dat_tam_dung(nm, g["url"], False)
                        st.rerun()
    with st.expander("➕ Xin vào nhóm thủ công"):
        da = fb_nhom.da_xin_hom_nay(nm)
        st.caption(f"Hôm nay đã xin {da}/{fb_nhom.JOIN_NGAY} nhóm (trần an toàn). Dán đường dẫn nhóm (mỗi dòng 1 nhóm).")
        urls = st.text_area("Đường dẫn nhóm", key=f"fbg_urls_{k}", height=90, placeholder="https://www.facebook.com/groups/...")
        if st.button("Xin vào các nhóm này", key=f"fbg_join_{k}", disabled=not urls.strip() or da >= fb_nhom.JOIN_NGAY):
            lst = [u.strip() for u in urls.splitlines() if u.strip()][: fb_nhom.JOIN_NGAY - da]
            fb_post.VIEC_DIR.mkdir(parents=True, exist_ok=True)
            vid = fb_post.datetime.now().strftime("%Y%m%d%H%M%S") + "j"
            (fb_post.VIEC_DIR / f"{vid}.json").write_text(json.dumps({"nick": nm, "urls": lst}, ensure_ascii=False), encoding="utf-8")
            _spawn(["--fb-nhom-vao", vid])
            with st.spinner("Đang xin vào nhóm (ẩn, có nghỉ giữa các nhóm)..."):
                done = _wait_file(fb_post.ket_qua_file(vid), 0, secs=60 * len(lst) + 60)
            st.session_state[f"fbg_join_res_{k}"] = (json.loads(fb_post.ket_qua_file(vid).read_text(encoding="utf-8")).get("kq", []) if done else
                                                     [{"url": "", "kq": "Quá lâu chưa có kết quả. Xem Nhật ký việc nền."}])
            st.rerun()
        for x in st.session_state.get(f"fbg_join_res_{k}", []):
            st.caption(f"{x['url'][-40:]} → {x['kq']}")


def _group_detail(nm, k, g):
    """Chi tiết 1 nhóm: các bài đã đăng, lượt tương tác / bình luận đọc từ Facebook."""
    import time
    import pandas as pd
    from . import fb_nhom
    with st.container(border=True):
        st.markdown(f"### {g['ten']}")
        st.caption(g["url"])
        bai = fb_nhom.bai_cua_nhom(nm, g)
        _tiles_raw([("Bài đã đăng", len(bai), "#1877f2", "#8b5cf6"), ("Được duyệt", g["ok"], "#10b981", "#06b6d4"),
                    ("Chờ duyệt", g["cho"], "#f97316", "#ef4444"), ("Bị từ chối", g["tu_choi"], "#ec4899", "#f59e0b")])
        u1, u2 = st.columns(2)
        if u1.button("Mở nhóm trong Chrome của nick", key=f"fbg_mo_{k}", width="stretch"):
            _spawn(["--fb-open", nm, "--fb-url", g["url"]])
            st.toast("Đang mở nhóm trong Chrome của nick.")
        if u2.button("Đọc lượt tương tác và bình luận", key=f"fbg_tt_{k}", type="primary", width="stretch"):
            f = fb_nhom.tuong_tac_file(nm, g["url"])
            t0 = time.time()
            _spawn(["--fb-nhom-bai", nm, "--fb-url", g["url"]])
            with st.spinner("Đang đọc các bài của nick trong nhóm (ẩn)..."):
                _wait_file(f, t0, secs=120)
            st.rerun()
        if bai:
            st.markdown("**Bài tool đã đăng vào nhóm này**")
            st.dataframe(pd.DataFrame([{"Lúc": h["luc"], "Nội dung": h["text"][:120]} for h in bai[:15]]), hide_index=True, width="stretch")
        else:
            st.caption("Tool chưa đăng bài nào vào nhóm này.")
        f = fb_nhom.tuong_tac_file(nm, g["url"])
        if f.exists():
            d = json.loads(f.read_text(encoding="utf-8"))
            st.markdown(f"**Tương tác đọc từ Facebook** (lúc {d.get('luc', '')})")
            if d.get("bai"):
                st.dataframe(pd.DataFrame([{"Bài": r["noi_dung"], "Thích/cảm xúc": r["tuong_tac"], "Bình luận": r["binh_luan"], "Chia sẻ": r["chia_se"]}
                                           for r in d["bai"]]), hide_index=True, width="stretch")
            else:
                st.caption("Chưa đọc được bài nào (nhóm chưa duyệt bài, hoặc Facebook chưa hiện).")


def _mkt_box(S, nm):
    """Marketplace: chỉ đăng phân bón. Soạn tin, AI viết mô tả, soạn sẵn hoặc đăng tự động."""
    import time
    from . import fb_mkt, fb_post
    k = fb_nick_key(nm)
    _head("Marketplace (chỉ phân bón)", 0, "#f97316", "#facc15")
    ui.help_pop(f"""1. Nhập tên sản phẩm phân bón, giá, khu vực. Bấm **AI viết mô tả** hoặc tự viết.
2. Thêm ảnh sản phẩm (nên có), bấm **Lưu tin nháp**.
3. Ở danh sách bên dưới: **Soạn sẵn trong Chrome** (tool điền sẵn, bác kiểm tra rồi tự bấm Đăng, nên dùng lúc đầu) hoặc **Đăng tự động**.
Chỉ nhận phân bón, không nhận thuốc BVTV. Mỗi nick tối đa {fb_mkt.MKT_NGAY} tin/ngày. Facebook hay đổi giao diện, ô nào tool điền không được sẽ báo để bác điền nốt.""", "Hướng dẫn Marketplace")
    a, b, c = st.columns([3, 1.5, 2])
    ten = a.text_input("Tên sản phẩm (tiêu đề tin)", key=f"mk_ten_{k}", placeholder="ví dụ: Đạm cá amino 1 lít")
    gia = b.text_input("Giá (đồng, chỉ số)", key=f"mk_gia_{k}", placeholder="120000")
    kv = c.text_input("Khu vực", key=f"mk_kv_{k}", placeholder="ví dụ: Buôn Ma Thuột")
    y = st.text_input("Thông tin thêm cho AI (không bắt buộc)", key=f"mk_y_{k}", placeholder="ví dụ: dùng cho cà phê, sầu riêng; chai 1 lít")
    m1, m2 = st.columns([2, 1], vertical_alignment="bottom")
    with m1:
        mdl = _model_pick(S, k, sfx="mk")
    if m2.button("AI viết mô tả", key=f"mk_ai_{k}", type="primary", width="stretch", disabled=not (ten.strip() and gia.strip().isdigit())):
        with st.spinner("AI đang viết..."):
            txt, note = fb_mkt.viet_mo_ta(S, ten, gia, y, mdl)
        st.session_state[f"mk_mt_{k}"] = txt
        st.session_state[f"mk_note_{k}"] = note
        st.rerun()
    st.caption(st.session_state.get(f"mk_note_{k}", "Hoặc bác tự viết mô tả trong ô bên dưới."))
    mt = st.text_area("Mô tả tin", key=f"mk_mt_{k}", height=150)
    imgs = st.file_uploader("Ảnh sản phẩm", type=["jpg", "jpeg", "png"], accept_multiple_files=True, key=f"mk_img_{k}")
    loi = fb_mkt.kiem_tra(ten, mt, gia) if (ten or mt or gia) else []
    for e in loi:
        st.warning(e)
    if st.button("Lưu tin nháp", key=f"mk_luu_{k}", disabled=bool(loi) or not mt.strip()):
        paths = []
        if imgs:
            fb_post.VIEC_DIR.mkdir(parents=True, exist_ok=True)
            for i, f in enumerate(imgs):
                pth = fb_post.VIEC_DIR / f"mk{int(time.time())}_{i}_{f.name}"
                pth.write_bytes(f.getvalue())
                paths.append(str(pth))
        fb_mkt.them(nm, ten, gia, mt, paths, kv)
        st.success("Đã lưu tin nháp.")
        st.rerun()
    items = [x for x in fb_mkt.tai() if x["nick"] == nm][::-1]
    if items:
        _head(f"Tin của nick ({len(items)})", 0, "#8b5cf6", "#ec4899")
        st.caption(f"Hôm nay đã đăng {fb_mkt.da_dang_hom_nay(nm)}/{fb_mkt.MKT_NGAY} tin.")
        ok = st.checkbox("Em đã đọc lại các tin, cho phép tool đăng tự động", key=f"mk_ok_{k}")
        for x in items[:12]:
            with st.container(border=True):
                st.markdown(f"**{x['tieu_de']}** · {int(x['gia']):,} đ · {x['trang_thai']} · {x['luc']}" + (f"  \n⚠ {x['loi']}" if x.get("loi") else ""))
                st.caption(x["mo_ta"][:160])
                q1, q2, q3 = st.columns(3)
                go = None
                if q1.button("Soạn sẵn trong Chrome", key=f"mk_soan_{x['id']}", width="stretch"):
                    go = "soan"
                if q2.button("Đăng tự động", key=f"mk_dang_{x['id']}", width="stretch",
                             disabled=fb_mkt.da_dang_hom_nay(nm) >= fb_mkt.MKT_NGAY):
                    if ok:
                        go = "dang"
                    else:
                        st.warning("Bác tick ô «Em đã đọc lại các tin…» ở phía trên danh sách rồi bấm lại.")
                if q3.button("Xóa", key=f"mk_xoa_{x['id']}", width="stretch"):
                    fb_mkt.xoa(x["id"])
                    st.rerun()
                if go:
                    fb_post.VIEC_DIR.mkdir(parents=True, exist_ok=True)
                    vid = fb_post.datetime.now().strftime("%Y%m%d%H%M%S") + "m"
                    (fb_post.VIEC_DIR / f"{vid}.json").write_text(json.dumps({"mid": x["id"], "che_do": go}), encoding="utf-8")
                    _spawn(["--fb-mkt", vid])
                    with st.spinner("Đang làm việc với Marketplace..."):
                        done = _wait_file(fb_post.ket_qua_file(vid), 0, secs=240)
                    st.session_state[f"mk_res_{k}"] = (json.loads(fb_post.ket_qua_file(vid).read_text(encoding="utf-8")) if done
                                                       else {"ok": False, "loi": "Quá lâu chưa có kết quả. Xem Nhật ký việc nền."})
                    st.rerun()
    r = st.session_state.get(f"mk_res_{k}")
    if r:
        if r.get("ok"):
            st.success("Đã điền sẵn trong Chrome của nick, bác kiểm tra và bấm Đăng." if r.get("che_do") == "soan" else "Đã đăng tin.")
        else:
            st.error(r.get("loi") or "Chưa làm được.")
        if r.get("thieu"):
            st.warning("Tool chưa điền được: " + ", ".join(r["thieu"]) + ". Bác điền nốt trong Chrome.")


def fb_nick_key(nm):
    from . import fb_nick
    return fb_nick.key(nm)


def _nick_head(S, n):
    """Hàng đăng nhập / đọc thử / xóa của 1 nick."""
    from . import fb_nick
    nm = n["name"]
    c = st.columns([3, 2.2, 1.5, 1.5, 1.2], vertical_alignment="center")
    c[0].markdown(f"**{nm}**" + (f" · mã {n['uid']}" if n.get("uid") else ""))
    c[1].markdown(f"✅ Đã đăng nhập ({n.get('login_at', '')})" if n.get("logged_in") else "⚪ Chưa đăng nhập")
    if c[2].button("Đăng nhập" if not n.get("logged_in") else "Đăng nhập lại", key=f"fbn_login_{nm}", width="stretch"):
        _spawn(["--fb-login", nm])
        st.toast("Đã mở Chrome của nick. Bác đăng nhập trong cửa sổ đó rồi bấm nút vàng.")
    if c[3].button("Đọc thử", key=f"fbn_doc_{nm}", width="stretch", disabled=not n.get("logged_in") or bool(fb_nick.progress(nm)),
                   help="Chỉ đọc, chạy ẩn, không đăng gì" if n.get("logged_in") else "Đăng nhập nick trước"):
        fb_nick.start_progress(nm)
        _spawn(["--fb-doc", nm])
        st.rerun()
    with c[4].popover("Xóa", width="stretch"):
        st.caption(f"Xóa nick «{nm}» khỏi tool?")
        dele = st.checkbox("Xóa luôn hồ sơ Chrome (mất đăng nhập)", key=f"fbn_dp_{nm}")
        if st.button("Xóa nick", key=f"fbn_rm_{nm}", type="primary"):
            fb_nick.remove(S, nm, delete_profile=dele)
            st.rerun()
    _progress(nm)
    lr = fb_nick.last_read(nm)
    if lr:
        doc = lr.get("doc", {})
        st.caption(f"Lần đọc gần nhất: {lr.get('luc', '')} · " + (
            "bị Facebook chặn/xác minh, đã dừng" if "_dung" in doc else f"{len(doc)} trang đã đọc"))


_PICK_CSS = """<style>
.fbc-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:14px;margin:8px 0 20px}
.fbc{position:relative;display:block;border-radius:20px;padding:16px;color:#fff!important;overflow:hidden;text-decoration:none!important;
  background:linear-gradient(145deg,var(--a),var(--b));box-shadow:0 12px 26px -10px var(--a);transition:transform .18s ease,box-shadow .18s ease;min-height:130px}
.fbc:hover{transform:translateY(-4px) scale(1.015);box-shadow:0 18px 32px -10px var(--a)}
.fbc::after{content:'';position:absolute;right:-30px;bottom:-40px;width:130px;height:130px;border-radius:50%;background:rgba(255,255,255,.16)}
.fbc .av{width:44px;height:44px;border-radius:14px;background:rgba(255,255,255,.25);border:1px solid rgba(255,255,255,.4);display:grid;place-items:center;
  font:800 20px Montserrat,sans-serif;margin-bottom:10px}
.fbc .n{font:800 16px/1.2 Montserrat,sans-serif;color:#fff}.fbc .d{font-size:12px;opacity:.92;margin-top:3px;color:#fff}
.fbc .go{position:absolute;right:14px;top:16px;font-size:18px;font-weight:800;opacity:.85;color:#fff}
.fbc .bd{position:absolute;right:14px;bottom:12px;display:flex;gap:6px;z-index:1}
.fbc .bd b{display:inline-grid;place-items:center;min-width:24px;height:24px;padding:0 7px;border-radius:99px;background:#ef4444;color:#fff;
  font:800 13px/1 Montserrat,sans-serif;border:2px solid #fff}
</style>"""
_PAL = [("#1877f2", "#38bdf8"), ("#8b5cf6", "#ec4899"), ("#10b981", "#06b6d4"), ("#f97316", "#ef4444"), ("#ec4899", "#f59e0b"), ("#6366f1", "#06b6d4")]


def _card(href, i, title, sub, badges=()):
    from html import escape
    a, b = _PAL[i % len(_PAL)]
    bd = "".join(f'<b title="{escape(t)}">{n}</b>' for n, t in badges if n)
    return (f'<a class="fbc" href="{href}" target="_self" style="--a:{a};--b:{b}"><div class="go">→</div>'
            f'<div class="av">{escape((title or "?")[:1].upper())}</div><div class="n">{escape(title)}</div>'
            f'<div class="d">{sub}</div><div class="bd">{bd}</div></a>')


def _found_pages(S):
    """[(tên Trang, nick đọc được, số liệu)] từ lần đọc của các nick."""
    from . import fb_nick
    found = []
    for n in fb_nick.nicks(S):
        ov = fb_nick.overview(n["name"])
        pf = ov.get("trang_fanpage", {})
        if pf.get("page") and all(pf["page"] != f[0] for f in found):
            found.append((pf["page"], n["name"], ov))
        for x in ov.get("trang_khac", []):
            if x.get("name") and all(x["name"] != f[0] for f in found):
                found.append((x["name"], n["name"], x))
    return found


def _counts(nm):
    """(thông báo liên quan chưa đọc, tin nhắn chưa đọc) của 1 nick."""
    from . import fb_nick as _fn, fb_parse as _fp
    ov = _fn.overview(nm)
    if not ov:
        return 0, 0
    done = set(_fn.read_state(nm).get("tb", []))
    tb = len([x for x in _fp.lien_quan(ov.get("thongbao", [])) if x.get("unread") and _fn.tb_key(x) not in done])
    return tb, max(0, ov.get("tin_nhan_chua_doc", 0) - len(_fn.chat_da_xem(nm)))


def _nhom_tong_quan(S):
    """Báo cáo nhóm của mọi nick: đã tham gia, đang chờ duyệt, mới vào hôm nay."""
    from . import fb_nhom, fb_nick
    rows = []
    tong = {"tg": 0, "cho": 0, "hn": 0}
    for n in fb_nick.nicks(S):
        t = fb_nhom.tom_tat(n["name"])
        tong["tg"] += t["tham_gia"]
        tong["cho"] += len(t["cho"])
        tong["hn"] += len(t["hom_nay"])
        for x in t["cho"]:
            rows.append((n["name"], x))
    _head("Nhóm", tong["cho"], "#8b5cf6", "#ec4899")
    _tiles_raw([("Đã tham gia", tong["tg"], "#10b981", "#06b6d4"), ("Đang chờ duyệt", tong["cho"], "#f97316", "#ef4444"),
                ("Xin vào hôm nay", tong["hn"], "#1877f2", "#8b5cf6"), ("Số nick", len(fb_nick.nicks(S)), "#ec4899", "#f59e0b")])
    if rows:
        with st.expander(f"Nhóm đang chờ duyệt ({len(rows)})"):
            for nick, x in rows[::-1][:30]:
                st.markdown(("⏳ " if x["tt"] == "chờ duyệt" else "❓ ") + f"**{x.get('ten') or x['url']}** · {x['tt']} · nick «{nick}» · {x['luc']}")


def _picker(S):
    """Màn chọn: các tài khoản cá nhân và các Fanpage hiện thành thẻ như Trang chủ, bấm thẻ nào vào đúng tài khoản đó."""
    from . import fb_nick
    from urllib.parse import quote
    if st.session_state.pop("_fbn_clear", False):
        st.session_state["fbn_new"] = ""
    st.markdown(_PICK_CSS, unsafe_allow_html=True)
    ui.help_pop(NICK_HELP, "Hướng dẫn")
    _head("Facebook cá nhân", 0, "#1877f2", "#38bdf8")
    items = fb_nick.nicks(S)
    cards = ""
    for i, n in enumerate(items):
        tb, ms = _counts(n["name"])
        sub = ("✅ Đã đăng nhập" if n.get("logged_in") else "⚪ Chưa đăng nhập") + (f" · mã {n['uid']}" if n.get("uid") else "")
        try:
            from . import fb_nhom as _fg
            cho = len(_fg.tom_tat(n["name"])["cho"])
            sub += f" · {cho} nhóm chờ duyệt" if cho else ""
        except Exception:
            pass
        cards += _card(f"?go=facebook&fb={quote('n:' + n['name'])}", i, n["name"], sub, [(tb, "Thông báo chưa đọc"), (ms, "Tin nhắn chưa đọc")])
    if cards:
        st.markdown(f'<div class="fbc-grid">{cards}</div>', unsafe_allow_html=True)
    with st.expander("➕ Thêm nick Facebook", expanded=not items):
        a, b = st.columns([4, 1.3], vertical_alignment="bottom")
        new = a.text_input("Tên nick mới (tự đặt)", key="fbn_new", placeholder="ví dụ: Nick phụ")
        if b.button("Thêm nick", key="fbn_add", type="primary", width="stretch"):
            err = fb_nick.add(S, new)
            if err:
                st.warning(err)
            else:
                st.session_state["_fbn_clear"] = True
                st.rerun()
    _head("Fanpage", 0, "#10b981", "#06b6d4")
    found = _found_pages(S)
    ten_found = {f[0] for f in found}
    reels = {p["name"]: p for p in fbq.pages(S) if p.get("token") and str(p.get("page_id", "")).isdigit()}

    _dem_reels = _dem_trang
    cards = ""
    i = 2
    for pg, nick, ov in found:
        pf = ov.get("trang_fanpage", {})
        cho, hen, loi = _dem_reels(pg)
        badges = [(pf.get("binh_luan_moi", 0), "Bình luận mới"), (pf.get("tin_nhan_moi", 0), "Tin nhắn chưa đọc"),
                  (cho, "Reels chờ duyệt"), (hen, "Reels đã lên lịch"), (loi, "Reels lỗi")]
        cards += _card(f"?go=facebook&fb={quote('p:' + pg)}", i, pg, f"{pf.get('followers', '–')} người theo dõi · đọc qua «{nick}»", badges)
        i += 1
    for name, p in reels.items():
        if name in ten_found:
            continue
        cho, hen, loi = _dem_reels(name)
        sub = "🟢 Đăng Reels qua mã kết nối · thư mục " + __import__("html").escape(str(fbq.base(p) or "chưa có"))
        cards += _card(f"?go=facebook&fb={quote('p:' + name)}", i, name, sub, [(cho, "Reels chờ duyệt"), (hen, "Reels đã lên lịch"), (loi, "Reels lỗi")])
        i += 1
    if cards:
        st.markdown(f'<div class="fbc-grid">{cards}</div>', unsafe_allow_html=True)
    else:
        st.info("Chưa thấy Fanpage nào. Vào 1 tài khoản có quản lý Trang, bấm **Đọc thử** là Trang hiện ở đây.")
    with st.expander("➕ Kết nối thêm Fanpage bằng mã kết nối (cách cũ)"):
        _connect(S)
    tail = _last_log()
    if tail:
        with st.expander("Nhật ký việc nền gần nhất"):
            st.code(tail, language=None)


def _back(label="Chọn tài khoản khác"):
    if st.button(label, icon=":material/arrow_back:", key="fb_back"):
        st.session_state["fb_view"] = ""
        st.rerun()


@st.fragment(run_every=40)
def _watch(nm):
    """Không hiện gì: mỗi 40 giây đọc lại số liệu đã lưu, có thông báo / tin nhắn mới thì báo góc màn hình."""
    cur = _counts(nm)
    prev = st.session_state.get(f"_live_{nm}")
    if prev is not None:
        if cur[1] > prev[1]:
            st.toast(f"💬 Có tin nhắn mới ở nick «{nm}»")
        if cur[0] > prev[0]:
            st.toast(f"🔔 Có thông báo mới ở nick «{nm}»")
    st.session_state[f"_live_{nm}"] = cur


@st.fragment(run_every=40)
def _frag_msg(S, nm):
    from . import fb_nick as _fn
    ov = _fn.overview(nm)
    if not ov:
        st.info("Chưa có số liệu. Bấm **Đọc thử** ở trên.")
        return
    _inbox(S, nm, ov, _counts(nm)[1])


@st.fragment(run_every=40)
def _frag_notif(S, nm):
    from . import fb_nick as _fn
    ov = _fn.overview(nm)
    if not ov:
        st.info("Chưa có số liệu. Bấm **Đọc thử** ở trên.")
        return
    _notif_box(nm, ov)


def _tong_quan_tab(S, nm):
    import time
    from . import fb_nick as _fn, fb_nhom, fb_post
    ov = _fn.overview(nm)
    tb, ms = _counts(nm)
    a, b = st.columns([4, 1.4], vertical_alignment="center")
    a.caption("Cập nhật lần cuối: " + ((ov or {}).get("cap_nhat_nhanh") or _fn.last_read(nm).get("luc", "chưa đọc"))
              + " · bộ đăng tự động đang bật thì tự cập nhật mỗi ~10 phút")
    if b.button("Làm mới ngay", key=f"fbn_nhanh_{nm}", width="stretch", help="Đọc ẩn thông báo + tin nhắn, khoảng 40 giây"):
        f = _fn.OUT_DIR / _fn.slug(nm) / "tong_quan.json"
        t0 = time.time()
        _spawn(["--fb-doc", nm, "--fb-nhanh"])
        with st.spinner("Đang cập nhật thông báo và tin nhắn (ẩn)..."):
            _wait_file(f, t0, secs=120)
        st.rerun()
    if ov:
        _tiles(ov, tb, ms)
    else:
        st.info("Chưa có số liệu. Bấm **Đọc thử** ở trên.")
    from . import fb_mkt, fb_reels
    _head("Việc đã làm hôm nay", 0, "#1877f2", "#38bdf8")
    _tiles_raw([("Bài lên tường", f"{fb_post.da_dang_hom_nay(nm)}/{fb_post.MAX_NGAY}", "#10b981", "#06b6d4"),
                ("Bài vào nhóm", f"{fb_nhom.hom_nay_nhom(nm)[0]}/{fb_nhom.NHOM_NGAY}", "#8b5cf6", "#ec4899"),
                ("Reels", f"{fb_reels.da_dang_hom_nay(nm)}/{fb_reels.REELS_NGAY}", "#f97316", "#ef4444"),
                ("Tin Marketplace", f"{fb_mkt.da_dang_hom_nay(nm)}/{fb_mkt.MKT_NGAY}", "#ec4899", "#f59e0b")])
    t = fb_nhom.tom_tat(nm)
    _head("Nhóm", len(t["cho"]), "#8b5cf6", "#ec4899")
    _tiles_raw([("Đã tham gia", t["tham_gia"], "#10b981", "#06b6d4"), ("Đang chờ duyệt", len(t["cho"]), "#f97316", "#ef4444"),
                ("Xin vào hôm nay", len(t["hom_nay"]), "#1877f2", "#8b5cf6"), ("Bài nhóm hôm nay", fb_nhom.hom_nay_nhom(nm)[0], "#ec4899", "#f59e0b")])
    for x in t["cho"][::-1][:8]:
        st.markdown(("⏳ " if x["tt"] == "chờ duyệt" else "❓ ") + f"**{x.get('ten') or x['url']}** · {x['tt']} · {x['luc']}")
    hs = [h for h in fb_post.lich_su() if h.get("nick") == nm][-5:][::-1]
    if hs:
        _head("Bài đăng gần đây", 0, "#10b981", "#06b6d4")
        for h in hs:
            st.markdown(f"**{h['luc']}** · {h['trang_thai']}" + (f" · nhóm {h['nhom']}" if h.get("nhom") else "") + f"  \n{h['text'][:120]}")


def _reels_box(S, nm):
    """Reels: chọn video, AI viết lời mô tả, nhắm vào trang cá nhân hoặc Fanpage, soạn sẵn hoặc đăng tự động."""
    import time
    from . import fb_reels, fb_post
    k = fb_nick_key(nm)
    _head("Reels (video ngắn)", 0, "#ec4899", "#f59e0b")
    ui.help_pop(f"""1. Chọn video (tải lên hoặc dán đường dẫn file trên máy), nhập chủ đề rồi bấm **AI viết mô tả** (hoặc tự viết).
2. Chọn đăng lên **trang cá nhân** hay **Fanpage** (Fanpage hiện ra sau khi bác bấm Đọc thử ở nick quản lý Trang).
3. Bấm **Lưu reels nháp**, rồi ở danh sách: **Soạn sẵn trong Chrome** (tool đưa video và mô tả vào, bác kiểm tra rồi tự bấm Đăng, nên dùng lúc đầu) hoặc **Đăng tự động**.
Mỗi nick tối đa {fb_reels.REELS_NGAY} reels/ngày. Facebook hay đổi giao diện, bước nào tool không làm được sẽ báo.""", "Hướng dẫn Reels")
    pages = [(n, (ov.get("trang_id") or ov.get("id") or "")) for n, nick, ov in _found_pages(S) if nick == nm]
    pages = [(n, i) for n, i in pages if i]
    dich = st.selectbox("Đăng lên", ["Trang cá nhân"] + [f"Fanpage: {n}" for n, _ in pages], key=f"rl_dich_{k}")
    up = st.file_uploader("Video (mp4/mov)", type=["mp4", "mov", "m4v"], key=f"rl_up_{k}")
    duong = st.text_input("Hoặc dán đường dẫn file video trên máy", key=f"rl_path_{k}", placeholder=r"ví dụ: D:\Video\dam_ca.mp4")
    a, b = st.columns([3, 2], vertical_alignment="bottom")
    de = a.text_input("Chủ đề video (cho AI)", key=f"rl_de_{k}", placeholder="ví dụ: cách pha đạm cá cho cà phê")
    with b:
        mdl = _model_pick(S, k, sfx="rl")
    if st.button("AI viết mô tả", key=f"rl_ai_{k}", type="primary", disabled=not de.strip()):
        with st.spinner("AI đang viết..."):
            txt, note = fb_reels.viet_mo_ta(S, de, mdl)
        st.session_state[f"rl_mt_{k}"] = txt
        st.session_state[f"rl_note_{k}"] = note
        st.rerun()
    st.caption(st.session_state.get(f"rl_note_{k}", "Hoặc bác tự viết lời mô tả trong ô bên dưới."))
    mt = st.text_area("Lời mô tả", key=f"rl_mt_{k}", height=100)
    video = duong.strip().strip('"')
    if up is not None:
        fb_post.VIEC_DIR.mkdir(parents=True, exist_ok=True)
        pth = fb_post.VIEC_DIR / f"rl{up.file_id}_{up.name}"
        if not pth.exists():
            pth.write_bytes(up.getvalue())
        video = str(pth)
    loi = fb_reels.kiem_tra(video, mt) if (video or mt) else []
    for e in loi:
        st.warning(e)
    if st.button("Lưu reels nháp", key=f"rl_luu_{k}", disabled=bool(loi) or not video):
        pid, pten = next(((i, n) for n, i in pages if dich == f"Fanpage: {n}"), ("", ""))
        fb_reels.them(nm, video, mt, pid, pten)
        st.success("Đã lưu reels nháp.")
        st.rerun()
    items = [x for x in fb_reels.tai() if x["nick"] == nm][::-1]
    if items:
        _head(f"Reels của nick ({len(items)})", 0, "#8b5cf6", "#ec4899")
        st.caption(f"Hôm nay đã đăng {fb_reels.da_dang_hom_nay(nm)}/{fb_reels.REELS_NGAY} reels.")
        ok = st.checkbox("Em đã xem lại video và mô tả, cho phép tool đăng tự động", key=f"rl_ok_{k}")
        for x in items[:10]:
            with st.container(border=True):
                st.markdown(f"**{x['video'].replace(chr(92), '/').split('/')[-1]}** · " + (f"Fanpage {x['trang_ten']}" if x.get("trang_id") else "trang cá nhân")
                            + f" · {x['trang_thai']} · {x['luc']}" + (f"  \n⚠ {x['loi']}" if x.get("loi") else ""))
                st.caption(x["mo_ta"][:160])
                q1, q2, q3 = st.columns(3)
                go = None
                if q1.button("Soạn sẵn trong Chrome", key=f"rl_soan_{x['id']}", width="stretch"):
                    go = "soan"
                if q2.button("Đăng tự động", key=f"rl_dang_{x['id']}", width="stretch",
                             disabled=fb_reels.da_dang_hom_nay(nm) >= fb_reels.REELS_NGAY):
                    if ok:
                        go = "dang"
                    else:
                        st.warning("Bác tick ô «Em đã xem lại video và mô tả…» ở phía trên danh sách rồi bấm lại.")
                if q3.button("Xóa", key=f"rl_xoa_{x['id']}", width="stretch"):
                    fb_reels.xoa(x["id"])
                    st.rerun()
                if go:
                    fb_post.VIEC_DIR.mkdir(parents=True, exist_ok=True)
                    vid = fb_post.datetime.now().strftime("%Y%m%d%H%M%S") + "v"
                    (fb_post.VIEC_DIR / f"{vid}.json").write_text(json.dumps({"rid": x["id"], "che_do": go}), encoding="utf-8")
                    _spawn(["--fb-reels", vid])
                    with st.spinner("Đang làm việc với Reels (tải video lên có thể mất 1-3 phút)..."):
                        done = _wait_file(fb_post.ket_qua_file(vid), 0, secs=420)
                    st.session_state[f"rl_res_{k}"] = (json.loads(fb_post.ket_qua_file(vid).read_text(encoding="utf-8")) if done
                                                       else {"ok": False, "loi": "Quá lâu chưa có kết quả. Xem Nhật ký việc nền."})
                    st.rerun()
    r = st.session_state.get(f"rl_res_{k}")
    if r:
        if r.get("ok"):
            st.success("Đã đưa video và mô tả vào Chrome của nick, bác kiểm tra và bấm Đăng." if r.get("che_do") == "soan" else "Đã đăng reels.")
        else:
            st.error(r.get("loi") or "Chưa làm được.")
        if r.get("thieu"):
            st.warning("Tool chưa điền được: " + ", ".join(r["thieu"]) + ". Bác điền nốt trong Chrome.")


def _account(S, nm):
    """Bên trong 1 tài khoản: các tab riêng cho từng việc."""
    from . import fb_nick
    n = fb_nick.find(S, nm)
    _back()
    _nick_head(S, n)
    _watch(nm)
    tb, ms = _counts(nm)
    tabs = st.tabs(["📊 Tổng quan", "✍️ Đăng bài", "💬 Messenger" + (f" ({ms})" if ms else ""), "🎬 Reels", "🛒 Marketplace",
                    "🔔 Thông báo" + (f" ({tb})" if tb else ""), "👥 Quản lý nhóm"], key=f"tab_fb_acc_{nm}", on_change="rerun")
    with tabs[0]:
        _tong_quan_tab(S, nm)
    with tabs[1]:
        _post_box(S, nm)
        _group_post_box(S, nm)
    with tabs[2]:
        _frag_msg(S, nm)
    with tabs[3]:
        from . import vq, vq_ui
        vq_ui.render_trang(S, vq.dam_bao_nick(S, nm))
        with st.expander("Đăng 1 video lẻ bằng tay (cách cũ: chọn file, soạn sẵn hoặc đăng ngay)"):
            _reels_box(S, nm)
    with tabs[4]:
        _mkt_box(S, nm)
    with tabs[5]:
        _frag_notif(S, nm)
    with tabs[6]:
        _groups_box(S, nm)


def _dem_trang(name):
    """(Reels chờ duyệt, đã lên lịch, lỗi) của 1 Trang: gồm cả đăng qua mã kết nối và đăng bằng trình duyệt."""
    rows = db.list_jobs(["draft", "pending", "scheduled_fb", "error"], "facebook", name)
    rows2 = db.list_jobs(["vq_ai", "vq_nhap", "vq_cho", "vq_hen", "vq_loi", "vq_lo"], "fbpage", name)
    cho = sum(j.get("status") == "draft" for j in rows) + sum(j.get("status") in ("vq_ai", "vq_nhap") for j in rows2)
    hen = sum(j.get("status") in ("pending", "scheduled_fb") for j in rows) + sum(j.get("status") in ("vq_cho", "vq_hen") for j in rows2)
    loi = sum(j.get("status") == "error" for j in rows) + sum(j.get("status") in ("vq_loi", "vq_lo") for j in rows2)
    return cho, hen, loi


def _trang_info(S, name):
    """(nick quản lý, mã Trang trong Business Suite, số liệu) của 1 Trang mà nick trong app đọc được; không có thì (None, '', {})."""
    from . import fb_nick
    for n in fb_nick.nicks(S):
        ov = fb_nick.overview(n["name"])
        if (ov.get("trang_fanpage") or {}).get("page") == name:
            return n["name"], str(ov.get("trang_id") or ""), ov
        for x in ov.get("trang_khac", []) or []:
            if x.get("name") == name:
                return n["name"], str(x.get("id") or ""), x
    return None, "", {}


def _thong_bao_trang(S, name, nick, pf, tok):
    """Tab Thông báo của Trang: bình luận/tin nhắn mới, Reels lỗi, Reels sắp đăng, mã kết nối sắp hết hạn."""
    _head("Thông báo", 0, "#f59e0b", "#ef4444")
    items = []
    if pf.get("binh_luan_moi"):
        items.append(("💬", f"{pf['binh_luan_moi']} bình luận mới trên Trang", "Xem tab Bình luận & tin nhắn"))
    if pf.get("tin_nhan_moi"):
        items.append(("✉️", f"{pf['tin_nhan_moi']} tin nhắn Trang chưa đọc", "Mở hộp thư Trang trong Business Suite"))
    for j in db.list_jobs(["error"], "facebook", name) + db.list_jobs(["vq_loi", "vq_lo"], "fbpage", name):
        items.append(("⚠️", f"Reels lỗi: {Path(j.get('video_path') or '').name}", str(j.get("result") or "")[:160]))
    sap = sorted(db.list_jobs(["pending", "scheduled_fb"], "facebook", name) + db.list_jobs(["vq_cho", "vq_hen"], "fbpage", name),
                 key=lambda j: j.get("scheduled_at") or "")[:5]
    for j in sap:
        items.append(("🗓", f"Reels sắp đăng {(j.get('scheduled_at') or '')[11:16]} {(j.get('scheduled_at') or '')[8:10]}/{(j.get('scheduled_at') or '')[5:7]}",
                      Path(j.get("video_path") or "").name))
    if tok and tok.get("token_expiry"):
        items.append(("🔑", "Mã kết nối", f"Hết hạn: {tok['token_expiry']}"))
    if not items:
        st.caption("Chưa có thông báo nào." + ("" if nick else " Đăng nhập nick quản lý Trang trong app để có thêm bình luận và tin nhắn của Trang."))
    for ic, t, d in items:
        st.markdown(f"{ic} **{t}**  \n<span style='color:#64748b;font-size:.9em'>{d}</span>", unsafe_allow_html=True)


def _reels_trang(S, name, nick, asset):
    """Tab Reels: Trang có mã kết nối -> đăng qua mã (giữ nguyên); không có mã -> đăng bằng Chrome của nick quản lý Trang."""
    tok = next((p for p in fbq.pages(S) if p["name"] == name and p.get("token") and str(p.get("page_id", "")).isdigit()), None)
    if tok:
        _reels_fanpage(S, name)
        return
    if nick and asset:
        from . import vq, vq_ui
        vq_ui.render_trang(S, vq.dam_bao_trang(S, name, nick, asset))
        with st.expander("🔑 Muốn đăng qua mã kết nối (cách cũ) thay vì trình duyệt?"):
            _connect(S)
        return
    st.info("Trang này chưa có mã kết nối và chưa có nick quản lý Trang trong app. Cách 1: thêm và đăng nhập nick quản lý Trang "
            "(Vườn Facebook → ➕ Thêm nick Facebook) rồi bấm Đọc thử, tool sẽ tự đăng bằng trình duyệt. Cách 2: dán mã kết nối bên dưới.")
    _connect(S)


def _page_view(S, name):
    """Mọi Fanpage dùng chung 6 tab như nick cá nhân: Tổng quan · Đăng bài · Bình luận & tin nhắn · Reels · Thông báo · Biểu đồ."""
    _back("Chọn Fanpage khác")
    nick, asset, ov = _trang_info(S, name)
    tok = next((p for p in fbq.pages(S) if p["name"] == name and p.get("token") and str(p.get("page_id", "")).isdigit()), None)
    pf = ov.get("trang_fanpage", {}) if nick else {}
    ts = ov.get("thong_ke", {}) if nick else {}
    tot = lambda k: sum(ts.get(k, {}).get("so", [])) if ts.get(k) else "–"
    st.markdown(f"## {name}")
    cach = []
    if nick:
        cach.append(f"đọc và đăng qua nick «{nick}» (Meta Business Suite)")
    if tok:
        cach.append("Reels đăng qua mã kết nối")
    st.caption(("Trang này: " + " · ".join(cach) + ".") if cach else "Chưa có nick quản lý Trang và chưa có mã kết nối.")
    cho, hen, loi = _dem_trang(name)
    n_tb = int(pf.get("binh_luan_moi") or 0) + int(pf.get("tin_nhan_moi") or 0) + loi
    names = ["📊 Tổng quan", "✍️ Đăng bài", "💬 Bình luận & tin nhắn" + (f" ({pf.get('binh_luan_moi')})" if pf.get("binh_luan_moi") else ""),
             "🎬 Reels" + (f" ({cho})" if cho else ""), "🔔 Thông báo" + (f" ({n_tb})" if n_tb else ""), "📈 Biểu đồ"]
    tabs = st.tabs(names, key=f"tab_fb_page_{name}", on_change="rerun")
    def mo(i):
        return getattr(tabs[i], "open", True) is not False
    if mo(0):
        with tabs[0]:
            _tiles_raw([("Người theo dõi Trang", pf.get("followers", "–"), "#10b981", "#06b6d4"),
                        ("Lượt xem (28 ngày)", tot("Lượt xem"), "#1877f2", "#8b5cf6"),
                        ("Tương tác (28 ngày)", tot("Lượt tương tác với nội dung"), "#ec4899", "#f59e0b"),
                        ("Reels chờ duyệt / đã lên lịch / lỗi", f"{cho} / {hen} / {loi}", "#f97316", "#ef4444")])
            if tok:
                _tasks(S, tok)
            if nick:
                _head("Bài viết gần đây", 0, "#1877f2", "#38bdf8")
                _posts_table(ov)
            if not nick and not tok:
                st.caption("Đăng nhập nick quản lý Trang trong app rồi bấm Đọc thử để có số liệu.")
    if mo(1):
        with tabs[1]:
            if nick and asset:
                _post_box(S, nick, trang=(name, asset))
            elif tok:
                _post_box_token(S, tok)
            else:
                st.info("Cần nick quản lý Trang (đã đăng nhập trong app) hoặc mã kết nối để đăng bài lên Trang.")
    if mo(2):
        with tabs[2]:
            _head("Bình luận mới", pf.get("binh_luan_moi", 0), "#f97316", "#ef4444")
            if pf.get("tin_nhan_moi"):
                st.caption(f"Tin nhắn Trang chưa đọc: {pf['tin_nhan_moi']}")
            for c in pf.get("binh_luan", []) or []:
                st.markdown(f"**{c['name']}** · {c['when']}  \n{c['text'][:160]}")
            if nick and not pf.get("binh_luan"):
                st.caption("Chưa có bình luận mới." if pf else "Chưa đọc được. Bấm Đọc thử lại trong nick quản lý Trang.")
            if tok and not nick:
                st.caption("Bình luận chưa trả lời (đọc qua mã kết nối) nằm ở tab Tổng quan, mục «Trả lời bình luận».")
    if mo(3):
        with tabs[3]:
            _reels_trang(S, name, nick, asset)
    if mo(4):
        with tabs[4]:
            _thong_bao_trang(S, name, nick, pf, tok)
    if mo(5):
        with tabs[5]:
            _head("Biểu đồ 28 ngày", 0, "#8b5cf6", "#ec4899")
            if nick:
                _chart28(ov)
            else:
                st.caption("Biểu đồ cần nick quản lý Trang đã đăng nhập trong app (đọc qua Business Suite).")


def _inbox(S, nm, ov, ms_n=0):
    """Messenger của 1 nick: chỉ đoạn chat có lời nhắn thật. Đọc nội dung ngay trong app, AI gợi ý, bác sửa rồi tự gửi."""
    from . import fb_inbox_ai, fb_nick, fb_parse, fb_post
    import time
    _head("Messenger", ms_n, "#1877f2", "#8b5cf6")
    chats = fb_parse.chat_that(ov.get("doan_chat", []))
    if not chats:
        st.caption("Chưa có cuộc trò chuyện nào có nội dung (đã bỏ đoạn trống và tin quảng cáo của Trang).")
        return
    st.caption(f"{len(chats)} cuộc trò chuyện có nội dung. «Đọc nội dung» chạy ngầm, chữ hiện ngay trong app. Tool chưa tự gửi tin.")
    model = fb_post.fb_model(S)
    seen = set(fb_nick.chat_da_xem(nm))
    for i, c in enumerate(chats):
        k = f"{fb_nick.key(nm)}_{i}"
        with st.container(border=True):
            st.markdown(("🔵 " if c["name"] not in seen else "⚪ ") + f"**{c['name']}** · {c['when']}  \n{c['snippet']}")
            th = {}
            tf = fb_nick.thread_file(nm, c["url"]) if c.get("url") else None
            if tf:
                try:
                    th = json.loads(tf.read_text(encoding="utf-8"))
                except Exception:
                    th = {}
            r, b, d = st.columns(3)
            if r.button("Đọc nội dung", key=f"fbi_rd_{k}", width="stretch", disabled=not c.get("url"),
                        help="Đọc ngầm, chỉ đọc chữ, không gõ không gửi. Khoảng 20-40 giây."):
                fb_nick.mark_chat(nm, c["name"])
                t0 = time.time()
                _spawn(["--fb-thread", nm, "--fb-url", c["url"]])
                with st.spinner("Đang đọc cuộc trò chuyện (ngầm)..."):
                    _wait_file(tf, t0)
                st.rerun()
            if b.button("Gợi ý trả lời", key=f"fbi_ai_{k}", width="stretch"):
                ctxt = th.get("text") if th.get("ok") else c["snippet"]
                txt, note = fb_inbox_ai.goi_y(S, c["name"], ctxt, model)
                st.session_state[f"fbi_txt_{k}"] = txt
                st.session_state[f"fbi_note_{k}"] = note
            if d.button("Mở trò chuyện", key=f"fbi_open_{k}", width="stretch", disabled=not c.get("url"),
                        help=None if c.get("url") else "Lần đọc trước chưa lấy được đường dẫn đoạn chat này"):
                fb_nick.mark_chat(nm, c["name"])
                _spawn(["--fb-open", nm, "--fb-url", c["url"]])
                st.toast("Đã mở cuộc trò chuyện trong Chrome của nick.")
                st.rerun()
            if th.get("loi"):
                st.caption("⚠ " + th["loi"])
            elif th.get("ok"):
                with st.expander(f"Nội dung đã đọc ({th.get('luc', '')})", expanded=True):
                    st.text(th.get("text", "")[-2500:])
            if f"fbi_txt_{k}" in st.session_state:
                st.text_area("Câu trả lời (bác sửa rồi copy)", key=f"fbi_txt_{k}", height=90)
                st.caption(st.session_state.get(f"fbi_note_{k}", ""))


def render(S):
    from . import fb_nick
    v = st.session_state.get("fb_view", "")
    if v.startswith("n:") and fb_nick.find(S, v[2:]):
        _account(S, v[2:])
    elif v.startswith("p:"):
        _page_view(S, v[2:])
    elif v.startswith("r:"):
        _back("Chọn Fanpage khác")
        _head(f"Đăng Reels: {v[2:]}", 0, "#ec4899", "#f59e0b")
        _reels_fanpage(S, v[2:])
    else:
        _picker(S)


def _reels_fanpage(S, name):
    """Đăng Reels lên Fanpage qua mã kết nối, chia 4 tab giống Vườn Shopee / YouTube."""
    ready = [p for p in fbq.pages(S) if p.get("token") and str(p.get("page_id", "")).isdigit()]
    pg = next((p for p in ready if p["name"] == name), None)
    if pg is None and len(ready) == 1 and not any(p["name"] == name for p in fbq.pages(S)):
        pg = ready[0]
    if pg is None:
        st.markdown("### Kết nối Fanpage để đăng Reels")
        st.caption(f"Trang «{name}» chưa có mã kết nối. Dán mã kết nối của trang (lấy 1 lần) để tool tự đăng và hẹn giờ Reels trên Facebook.")
        _connect(S)
        return
    t = st.tabs(["Đăng video", "Duyệt & xác nhận", "Hàng chờ", "Tài khoản & cài đặt"], key=f"fb_rl_tabs_{pg['name']}", on_change="rerun")
    with t[0]:
        _new(S, pg)
    with t[1]:
        _plan(S, pg)
        _review(S, pg)
    with t[2]:
        _queue(pg)
    with t[3]:
        h = st.columns([3, 1.4])
        h[0].markdown(f"### Trang: {pg['name']}  \n🟢 Đã kết nối (mã kết nối)")
        with h[1].popover("Kết nối lại / thêm trang", width="stretch"):
            _connect(S)
        _settings(S, pg)
        _tasks(S, pg)


def _render_pages(S):
    pages = fbq.pages(S)
    ready = [p for p in pages if p.get("token") and str(p.get("page_id", "")).isdigit()]
    if not ready:
        st.markdown("## Kết nối trang Facebook")
        if pages:
            st.caption("Trang " + ", ".join(p["name"] for p in pages) + " chưa có mã kết nối.")
        _connect(S)
        return
    names = [p["name"] for p in ready]
    a, b = st.columns([3, 1])
    first = next((i for i, p in enumerate(ready) if p.get("folder")), 0)
    name = a.selectbox("Trang", names, index=first, key="fb_page") if len(names) > 1 else names[0]
    if len(names) == 1:
        a.markdown(f"## {name}")
    with b.popover("Kết nối lại / thêm trang"):
        _connect(S)
    pg = fbq.page(S, name)
    _tasks(S, pg)
    st.divider()
    _settings(S, pg)
    _plan(S, pg)
    _new(S, pg)
    _review(S, pg)
    _queue(pg)
