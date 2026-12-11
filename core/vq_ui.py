"""Giao diện Shopee / YouTube làm y như TikTok: 4 tab Đăng video · Duyệt & xác nhận · Hàng chờ · Tài khoản & cài đặt."""
import html
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import streamlit as st

from . import db, vq
from .config import FOLDER_DONE, FOLDER_ERR, FOLDER_TODO, slug

FMT = db.TIME_FMT
WD = ["Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7", "Chủ nhật"]
GHI_CHU = {
    "youtube": "Đăng video nông nghiệp lên YouTube Shorts để kéo người đăng ký (chưa bật kiếm tiền nên chưa gắn link Shopee). "
               "Tool tự chọn «không dành cho trẻ em» và để Công khai.",
    "shopee": "Đăng Shopee Video để xây kênh cho Shopee duyệt (chưa gắn giỏ hàng vì chưa mở được giỏ cho tiếp thị liên kết).",
}
BADGE = {"vq_ai": ("Đang phân tích", "#64748b"), "vq_nhap": ("Chờ duyệt", "#6d28d9"), "vq_cho": ("Chờ đăng", "#1d4ed8"),
         "vq_dang": ("Đang đăng", "#0e7490"), "vq_xong": ("Đã đăng", "#047857"), "vq_loi": ("Lỗi", "#be123c"),
         "vq_lo": ("Lỡ giờ", "#c2410c")}
GROUPS = {"sap": ("Sắp đăng", ["vq_cho", "vq_dang"]), "da": ("Đã đăng", ["vq_xong"]), "loi": ("Lỗi / lỡ giờ", ["vq_loi", "vq_lo"])}


# ---------------- tiện ích ----------------
def _spawn(args):
    from . import desktop
    from .config import BASE_DIR, LOG_DIR
    out = subprocess.DEVNULL
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        out = open(LOG_DIR / "viec_phu.log", "a", encoding="utf-8")
        out.write(f"\n=== {datetime.now():%d/%m %H:%M:%S} {' '.join(map(str, args))}\n")
        out.flush()
    except Exception:
        out = subprocess.DEVNULL
    subprocess.Popen([sys.executable, str(BASE_DIR / "runner.py"), *args], cwd=str(BASE_DIR), env=desktop.env(),
                     creationflags=desktop.no_window_flags(), stdout=out, stderr=out)
    if out is not subprocess.DEVNULL:
        out.close()


def _open_folder(path):
    import os
    try:
        Path(path).mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(str(path))  # noqa
        else:
            subprocess.Popen(["xdg-open", str(path)])
    except Exception as e:
        st.error(f"Không mở được thư mục: {e}")


def _when(j):
    try:
        return datetime.strptime(j.get("scheduled_at") or "", FMT)
    except ValueError:
        return None


def _thumb(j):
    from . import covers as cov
    for p in [j.get("cover_path")] + [f.get("thumb") for f in (j.get("frames") or [])]:
        if p and Path(p).exists():
            try:
                return cov.thumb(p)
            except Exception:
                return p
    return ""


def _ak(pf, name):
    return f"vq_{pf}_{slug(name)}"


# ---------------- trang chính ----------------
def render(S, pf):
    from .queue_ui import CSS
    st.markdown(CSS, unsafe_allow_html=True)
    ten = vq.PF[pf]["ten"]
    st.caption(GHI_CHU[pf])
    accs = vq.accounts(S, pf)
    t = st.tabs(["Đăng video", "Duyệt & xác nhận", "Hàng chờ", "Tài khoản & cài đặt"], key=f"vq_tabs_{pf}", on_change="rerun")
    if not accs:
        with t[3]:
            st.info(f"Chưa có tài khoản {ten} nào. Thêm tài khoản rồi bấm Đăng nhập.")
            _them(S, pf)
        with t[0]:
            st.info(f"Qua tab **Tài khoản & cài đặt** thêm tài khoản {ten} trước.")
        return
    for i, fn in enumerate((_tab_dang, _tab_duyet, _tab_hang_cho, _tab_tai_khoan)):
        if getattr(t[i], "open", True) is not False:
            with t[i]:
                fn(S, pf, accs)


# ---------------- tab 1: Đăng video ----------------
def _tab_dang(S, pf, accs):
    from .config import MODELS, ai_key
    from . import fb_post
    st.header("Bước 1 · Chọn tài khoản cần đăng")
    moi = {a["name"]: vq.video_moi(S, a) for a in accs}
    dang_pt = {a["name"]: len(vq.jobs(pf, a["name"], ["vq_ai"])) for a in accs}
    names = [a["name"] for a in accs]

    def _lab(n):
        return f"{n} · {len(moi[n])} mới" + (f" · {dang_pt[n]} đang phân tích" if dang_pt[n] else "")

    sel = st.pills("Bấm để chọn / bỏ chọn tài khoản", names, selection_mode="multi", key=f"vq_pick_{pf}",
                   default=[n for n in names if moi[n]] or names, format_func=_lab) or []
    if not sel:
        st.info("Chưa chọn tài khoản nào. Bấm vào tên ở trên để chọn.")
    chon = {}
    for n in sel:
        a = vq.acc(S, pf, n)
        k = _ak(pf, n)
        r = st.columns([3, 1.1, 1.1, 2])
        r[0].markdown(f"**{n}** · {len(moi[n])} video mới trong `{vq.folder(S, a)}`"
                      + (f" · {dang_pt[n]} đang phân tích" if dang_pt[n] else ""))
        if r[1].button("Mở thư mục", key=k + "_open"):
            _open_folder(vq.folder(S, a))
        if a.get("nguon") == "chung" and r[2].button("Chép video mới", key=k + "_chep",
                                                     help=f"Chép video mới từ kênh TikTok «{a.get('kenh')}» sang"):
            st.toast(f"Đã chép {vq.chep_chung(S, a)} video")
            st.rerun()
        if not a.get("logged_in"):
            r[3].caption("⚠️ Chưa đăng nhập (tab Tài khoản & cài đặt)")
        vids = moi[n]
        if len(vids) > 1:
            q = st.columns([1.3, 1.2, 3])
            mode = q[0].segmented_control("Phân tích", ["all", "n", "pick"], default="all", key=k + "_md",
                                          label_visibility="collapsed",
                                          format_func={"all": "Tất cả", "n": "Số lượng", "pick": "Chọn video"}.get)
            if mode == "n":
                kk = q[1].number_input("Bao nhiêu video", 1, len(vids), min(10, len(vids)), key=k + "_nn",
                                       label_visibility="collapsed")
                q[2].caption(f"Phân tích **{kk}** video đầu (theo tên file), {len(vids) - kk} video còn lại để lần sau.")
                vids = vids[:int(kk)]
            elif mode == "pick":
                pk = st.multiselect(f"Chọn video của «{n}»", [v.name for v in vids], key=k + "_pk",
                                    placeholder="Bấm để chọn video (gõ tên file để tìm nhanh)")
                vids = [v for v in vids if v.name in set(pk)]
        chon[n] = vids
    st.header("Bước 2 · Chọn AI viết tiêu đề & mô tả")
    opts = [m for m in MODELS if ai_key(S, m)]
    if opts:
        cur = fb_post.fb_model(S)
        model = st.radio("AI viết bằng", opts, index=opts.index(cur) if cur in opts else 0, key=f"vq_mdl_{pf}",
                         format_func=lambda m: MODELS[m])
    else:
        model = ""
        st.warning("Chưa có API key AI (tab Cài đặt chung) → tool dùng mô tả mẫu, bác sửa tay ở tab Duyệt.")
    total = sum(len(v) for v in chon.values())
    if st.button(f"Bước 3 · Phân tích {total} video", type="primary", disabled=total == 0, key=f"vq_go_{pf}"):
        for n, vids in chon.items():
            if vids:
                vq.them_vao(S, vq.acc(S, pf, n), vids, model)
                _spawn(["--vq", f"ai:{pf}:{n}"])
        st.session_state[f"vq_msg_{pf}"] = total
        st.rerun()
    if st.session_state.pop(f"vq_msg_{pf}", 0):
        st.success("Đã đưa video vào phân tích **chạy ngầm**. Xong tool tự xếp lịch, video hiện ở tab **Duyệt & xác nhận**.")
    cho_ai = [(n, c) for n, c in dang_pt.items() if c]
    if cho_ai:
        st.info("Đang phân tích: " + " · ".join(f"{n}: {c} video" for n, c in cho_ai) + ". Bấm F5 sau ít phút.")
        if st.button("Phân tích lại video đang chờ (nếu bị dừng giữa chừng)", key=f"vq_rerun_{pf}"):
            for n, _ in cho_ai:
                _spawn(["--vq", f"ai:{pf}:{n}"])
            st.toast("Đã chạy lại phân tích ở nền.")


# ---------------- tab 2: Duyệt & xác nhận ----------------
def _save(jid, field, key):
    db.update_job(jid, **{field: st.session_state.get(key, "")})


def _save_time(jid):
    d, t = st.session_state.get(f"vqd_{jid}"), st.session_state.get(f"vqt_{jid}")
    if d and t:
        db.update_job(jid, scheduled_at=datetime.combine(d, t).strftime(FMT), time_by_user=1)


def _init(j):
    jid = j["id"]
    for key, val in ((f"vqti_{jid}", j.get("cart_name") or ""), (f"vqca_{jid}", j.get("caption") or ""),
                     (f"vqha_{jid}", j.get("hashtags") or "")):
        st.session_state.setdefault(key, val)
    t = _when(j) or (datetime.now() + timedelta(hours=1)).replace(second=0, microsecond=0)
    st.session_state.setdefault(f"vqd_{jid}", t.date())
    st.session_state.setdefault(f"vqt_{jid}", t.time())


def _forget(jid):
    for p in ("vqti_", "vqca_", "vqha_", "vqd_", "vqt_", "vqsel_", "vqplay_"):
        st.session_state.pop(f"{p}{jid}", None)


def _tab_duyet(S, pf, accs):
    jobs_all = [j for a in accs for j in vq.jobs(pf, a["name"], ["vq_nhap"])]
    dang_pt = sum(len(vq.jobs(pf, a["name"], ["vq_ai"])) for a in accs)
    if dang_pt:
        st.info(f"Còn {dang_pt} video đang phân tích ở nền, xong sẽ hiện ở đây (bấm F5).")
    if not jobs_all:
        st.info("Chưa có video chờ duyệt. Qua tab **Đăng video** để phân tích.")
        return
    for a in accs:
        jobs = [j for j in jobs_all if j["channel"] == a["name"]]
        if jobs:
            _duyet_acc(S, pf, a, jobs)


def _duyet_acc(S, pf, a, jobs):
    name, ck = a["name"], _ak(pf, a["name"])
    st.divider()
    st.header(f"{name} · {len(jobs)} video")
    with st.expander("Xếp lịch tự động", expanded=False):
        c = st.columns(3)
        times = c[0].text_input("Giờ đăng trong ngày", a.get("times", "11:30, 19:30"), key=ck + "_ptm")
        per = c[1].number_input("Số video/ngày", 1, 10, int(a.get("per_day") or 3), key=ck + "_ppd")
        d0 = c[2].date_input("Bắt đầu từ ngày", datetime.now().date(), key=ck + "_pd0", format="DD/MM/YYYY")
        if st.button("Xếp lịch", key=ck + "_pgo", type="primary",
                     help="Xếp lại giờ cho video chờ duyệt (video bác tự đặt giờ thì giữ nguyên)"):
            vq.set_acc(S, pf, name, times=times, per_day=int(per))
            n = vq.xep_lai(S, vq.acc(S, pf, name), d0)
            for j in jobs:
                _forget(j["id"])
            st.toast(f"Đã xếp giờ cho {n} video")
            st.rerun()
    sel = [j["id"] for j in jobs if st.session_state.get(f"vqsel_{j['id']}")]

    def _sel_all(v=True):
        for j in jobs:
            st.session_state[f"vqsel_{j['id']}"] = v

    r = st.columns([1, 1, 1.5, 1.5])
    r[0].button("Chọn tất cả", key=ck + "_sa", on_click=_sel_all, width="stretch")
    r[1].button("Bỏ chọn", key=ck + "_sn", on_click=_sel_all, kwargs={"v": False}, width="stretch")
    if r[2].button("AI viết lại nội dung", key=ck + "_redo", disabled=not sel, width="stretch",
                   help="Viết lại tiêu đề + mô tả cho video đang chọn"):
        for i in sel:
            db.update_job(i, status="vq_ai")
            _forget(i)
        _spawn(["--vq", f"ai:{pf}:{name}"])
        st.toast("AI đang viết lại ở nền, bấm F5 sau ít phút.")
        st.rerun()
    with r[3].popover(f"Bỏ {len(sel)} video đã chọn", disabled=not sel, width="stretch"):
        st.write("Chuyển các video đang chọn vào thư mục **VIDEO LỖI** và bỏ khỏi danh sách duyệt?")
        if st.button("Xác nhận bỏ", key=ck + "_delx", type="primary"):
            for i in sel:
                j = db.get_job(i)
                vq.move(S, a, j["video_path"], FOLDER_ERR)
                db.delete_jobs([i])
                _forget(i)
            st.rerun()
    for j in jobs:
        _card_duyet(S, pf, a, j)

    def _confirm(ids):
        vq.xep_gio(S, vq.acc(S, pf, name))  # video chưa có giờ -> xếp giờ trước
        n = 0
        for i in ids:
            if vq.xac_nhan(i):
                n += 1
            _forget(i)
        st.session_state[ck + "_ok"] = n

    cc = st.columns(2)
    cc[0].button(f"Xác nhận đăng {len(sel)} video đã chọn", key=ck + "_cfs", disabled=not sel, on_click=_confirm, args=(sel,))
    cc[1].button(f"Xác nhận đăng TẤT CẢ {len(jobs)} video «{name}»", key=ck + "_cfa", type="primary",
                 on_click=_confirm, args=([j["id"] for j in jobs],))
    if st.session_state.get(ck + "_ok"):
        st.success(f"Đã xác nhận {st.session_state.pop(ck + '_ok')} video → tới giờ bộ đăng tự đăng. Theo dõi ở tab Hàng chờ.")


def _card_duyet(S, pf, a, j):
    from .video_utils import make_preview
    from . import analyze as ana
    jid = j["id"]
    _init(j)
    with st.container(border=True, key=f"vqcard_{jid}"):
        c0, c1, c2, c3 = st.columns([0.3, 1.25, 2.3, 2.6])
        c0.checkbox("chọn", key=f"vqsel_{jid}", label_visibility="collapsed")
        with c1:
            th = _thumb(j)
            if th:
                st.image(th, width=170)
            st.caption(Path(j["video_path"]).name)
            with st.popover("Xem video"):
                if st.session_state.get(f"vqplay_{jid}"):
                    try:
                        prv = ana.WORK_DIR / str(jid) / "xem_thu.mp4"
                        prv.parent.mkdir(parents=True, exist_ok=True)
                        st.video(make_preview(j["video_path"], str(prv)))
                    except Exception as e:
                        st.error(str(e))
                else:
                    st.button("Phát", key=f"vqpl_{jid}", on_click=lambda i=jid: st.session_state.__setitem__(f"vqplay_{i}", True))
        with c2:
            st.text_input("Tiêu đề" if pf == "youtube" else "Tiêu đề / dòng đầu", key=f"vqti_{jid}", max_chars=100,
                          on_change=_save, args=(jid, "cart_name", f"vqti_{jid}"))
            if j.get("ai_note"):
                st.caption(j["ai_note"])
            if j.get("result"):
                st.caption("Lần soạn gần nhất: " + str(j["result"])[:200])
            b = st.columns(2)
            if b[0].button("📝 Soạn sẵn", key=f"vqso_{jid}", width="stretch",
                           help="Mở Chrome, tải video, điền nội dung rồi chờ bác tự bấm Đăng (để thử trước)"):
                _spawn(["--vq", f"soan:{jid}"])
                st.toast("Đang mở Chrome soạn sẵn…")
        with c3:
            st.text_area("Mô tả", key=f"vqca_{jid}", height=105, on_change=_save, args=(jid, "caption", f"vqca_{jid}"))
            st.text_input("Hashtag (cách nhau dấu phẩy)", key=f"vqha_{jid}", on_change=_save, args=(jid, "hashtags", f"vqha_{jid}"))
            cc = st.columns([1.35, 0.9])
            cc[0].date_input("Ngày đăng", key=f"vqd_{jid}", format="DD/MM/YYYY", on_change=_save_time, args=(jid,))
            cc[1].time_input("Giờ", key=f"vqt_{jid}", step=300, on_change=_save_time, args=(jid,))
            t = _when(j)
            st.caption(f"Lịch: {WD[t.weekday()]} {t:%d/%m %H:%M}" if t else "Chưa có giờ: bấm Xác nhận tool tự xếp giờ.")


# ---------------- tab 3: Hàng chờ ----------------
def _card_q(j):
    s_ = j["status"]
    lab, col = BADGE.get(s_, (s_, "#64748b"))
    t = _when(j)
    with st.container(border=True):
        th = _thumb(j)
        if th:
            st.image(th, width="stretch")
        ti = (j.get("cart_name") or "").strip()
        cap = (j.get("caption") or "").strip()
        st.markdown(f'<span class="qx-b" style="background:{col}">{lab}</span>'
                    + (f'<div class="qx-t">{t:%H:%M} <span class="qx-d">{t:%d/%m}</span></div>' if t else '<div class="qx-t">--:--</div>'),
                    unsafe_allow_html=True)
        st.markdown(f'<div class="qx-m">{html.escape(j["channel"])}</div>'
                    f'<div class="qx-f" title="{html.escape(Path(j["video_path"]).name)}">{html.escape(Path(j["video_path"]).name)}</div>'
                    f'<div class="qx-c">{html.escape(ti or cap) or "<i>(chưa có nội dung)</i>"}</div>'
                    + (f'<div class="qx-r">{html.escape(str(j.get("result") or "")[:130])}</div>'
                       if s_ in ("vq_loi", "vq_lo") and j.get("result") else ""),
                    unsafe_allow_html=True)
        a, b = st.columns([1, 1])
        a.checkbox("Chọn", key=f"vqq_{j['id']}")
        with b.popover("⋯", width="stretch", help="Xem đủ tiêu đề, mô tả, kết quả"):
            st.markdown(f"**#{j['id']} · {Path(j['video_path']).name}**")
            if ti:
                st.markdown(f"**{ti}**")
            st.write(cap or "(chưa có mô tả)")
            if j.get("hashtags"):
                st.caption(" ".join("#" + x.strip().lstrip("#") for x in str(j["hashtags"]).split(",") if x.strip()))
            if j.get("result"):
                st.info(str(j["result"]))


def _tab_hang_cho(S, pf, accs):
    now = datetime.now()
    jobs = [j for a in accs for j in vq.jobs(pf, a["name"]) if j["status"] in ("vq_cho", "vq_dang", "vq_xong", "vq_loi", "vq_lo")]
    names = [a["name"] for a in accs]
    opts = ["Tất cả"] + names
    cnt = {o: (len(jobs) if o == "Tất cả" else sum(1 for j in jobs if j["channel"] == o)) for o in opts}
    top = st.columns([5, 1])
    pick = top[0].pills("Tài khoản", opts, default="Tất cả", key=f"vqq_ch_{pf}", format_func=lambda o: f"{o} ({cnt[o]})") or "Tất cả"
    if top[1].button("Làm mới", key=f"vqq_ref_{pf}"):
        st.rerun()
    js = jobs if pick == "Tất cả" else [j for j in jobs if j["channel"] == pick]
    gc = {g: sum(1 for j in js if j["status"] in GROUPS[g][1]) for g in GROUPS}
    f1, f2 = st.columns([2.6, 2.4])
    grp = f1.segmented_control("Xem", list(GROUPS), default="sap", key=f"vqq_grp_{pf}",
                               format_func=lambda g: f"{GROUPS[g][0]} ({gc[g]})") or "sap"
    q = f2.text_input("Tìm theo tiêu đề / mô tả / tên file", key=f"vqq_q_{pf}")
    js = [j for j in js if j["status"] in GROUPS[grp][1]]
    if q.strip():
        qq = q.strip().lower()
        js = [j for j in js if qq in ((j.get("cart_name") or "") + (j.get("caption") or "")).lower() or qq in Path(j["video_path"]).name.lower()]
    js.sort(key=lambda j: j.get("scheduled_at") or "9999", reverse=grp == "da")
    sel = [j["id"] for j in js if st.session_state.get(f"vqq_{j['id']}")]
    c = st.columns([1, 0.9, 1, 1, 1.1, 1, 2])
    if c[0].button("Chọn tất cả", key=f"vqq_all_{pf}", disabled=not js):
        for j in js:
            st.session_state[f"vqq_{j['id']}"] = True
        st.rerun()
    if c[1].button("Bỏ chọn", key=f"vqq_none_{pf}", disabled=not sel):
        for j in js:
            st.session_state[f"vqq_{j['id']}"] = False
        st.rerun()
    if c[2].button("Đăng ngay", key=f"vqq_now_{pf}", disabled=not sel, help="Bộ đăng đăng các video này ở vòng kế tiếp"):
        for i in sel:
            if db.get_job(i)["status"] in ("vq_cho", "vq_loi", "vq_lo"):
                db.update_job(i, status="vq_cho", result="", scheduled_at=now.strftime(FMT))
        st.rerun()
    if c[3].button("Về Duyệt", key=f"vqq_back_{pf}", disabled=not sel):
        for i in sel:
            if db.get_job(i)["status"] in ("vq_cho", "vq_loi", "vq_lo"):
                db.update_job(i, status="vq_nhap")
        st.rerun()
    if c[4].button("Đăng lại (giờ mới)", key=f"vqq_retry_{pf}", disabled=not sel):
        for i in sel:
            j = db.get_job(i)
            if j["status"] in ("vq_loi", "vq_lo"):
                t = vq.next_slots(vq.acc(S, pf, j["channel"]), 1, exclude=[i])
                db.update_job(i, status="vq_cho", result="", scheduled_at=t[0].strftime(FMT) if t else now.strftime(FMT))
        st.rerun()
    if c[5].button("Xoá", key=f"vqq_del_{pf}", disabled=not sel, help="Bỏ khỏi hàng chờ (file video giữ nguyên)"):
        db.delete_jobs([i for i in sel if db.get_job(i)["status"] != "vq_dang"])
        st.rerun()
    c[6].caption(f"**{len(js)} video** · chọn {len(sel)}")
    if not js:
        st.info("Không có video nào ở mục này.")
        return
    today = now.date()
    by_day = {}
    for j in js[:120]:
        t = _when(j)
        by_day.setdefault(t.date() if t else None, []).append(j)
    for d, items in by_day.items():
        if d:
            rel = {0: "hôm nay", 1: "ngày mai", -1: "hôm qua"}.get((d - today).days, "")
            st.markdown(f'<div class="qx-day">{WD[d.weekday()]} · {d:%d/%m}<i>{rel + " · " if rel else ""}{len(items)} video</i></div>',
                        unsafe_allow_html=True)
        else:
            st.markdown('<div class="qx-day">Chưa có giờ</div>', unsafe_allow_html=True)
        with st.container(key=f"qgrid_vq_{pf}_{d or 'x'}"):
            for r0 in range(0, len(items), 8):
                cols = st.columns(8)
                for c_, j in zip(cols, items[r0:r0 + 8]):
                    with c_:
                        _card_q(j)
    st.caption("Video chờ đăng: tới giờ bộ đăng tự đăng (bộ đăng phải đang bật). Lỡ giờ quá 3 tiếng thì tool không đăng muộn, "
               "bác chọn Đăng ngay hoặc Đăng lại.")


# ---------------- tab 4: Tài khoản & cài đặt ----------------
def _them(S, pf):
    ten = vq.PF[pf]["ten"]
    n = st.text_input("Tên tài khoản (tự đặt)", key=f"vq_{pf}_new_n", placeholder="Làm Vườn Dễ Ẹt" if pf == "youtube" else "Sơn Phân Thuốc")
    u = st.text_input("Đường dẫn trang đăng video", key=f"vq_{pf}_new_u", value=vq.DEFAULT_URL[pf] if pf == "shopee" else "",
                      placeholder="https://studio.youtube.com/channel/UC..." if pf == "youtube" else "")
    if st.button(f"Thêm tài khoản {ten}", key=f"vq_{pf}_new_b", type="primary"):
        m = vq.add_acc(S, pf, n, u)
        if m:
            st.warning(m)
        else:
            st.rerun()


def _tab_tai_khoan(S, pf, accs):
    ten = vq.PF[pf]["ten"]
    h = st.columns([4, 1.4])
    h[0].header("Tài khoản")
    with h[1].popover(f"➕ Thêm tài khoản {ten}", width="stretch"):
        _them(S, pf)
    for a in accs:
        name, k = a["name"], _ak(pf, a["name"])
        with st.container(border=True):
            r = st.columns([3, 1.2, 1.2])
            r[0].markdown(f"**{name}**  \n" + (f"🟢 Đã đăng nhập ({a.get('login_at', '')})" if a.get("logged_in")
                                               else "🟠 Chưa đăng nhập"))
            if r[1].button("🔑 Đăng nhập" if not a.get("logged_in") else "🔑 Đăng nhập lại", key=k + "_login", width="stretch"):
                _spawn(["--vq", f"login:{pf}:{name}"])
                st.toast("Đang mở Chrome, bác đăng nhập xong bấm nút vàng trong cửa sổ đó.")
            with r[2].popover("🗑 Xóa", width="stretch"):
                st.write(f"Xóa «{name}» khỏi tool? (Video và hàng chờ vẫn giữ.)")
                if st.button("Xóa tài khoản", key=k + "_del", type="primary"):
                    vq.remove_acc(S, pf, name)
                    st.rerun()
            with st.expander("Cài đặt: nguồn video, lịch đăng, đường dẫn"):
                _settings(S, pf, a)


def _settings(S, pf, a):
    name, k = a["name"], _ak(pf, a["name"])
    nguon = st.radio("Video lấy từ đâu?", ["rieng", "chung"], horizontal=True, key=k + "_ng",
                     index=0 if a.get("nguon") != "chung" else 1,
                     format_func=lambda x: "Thư mục riêng" if x == "rieng" else "Dùng chung video với 1 kênh TikTok (tool chép sang, không đụng file gốc)")
    kenh, gd = a.get("kenh", ""), a.get("giai_doan") or [FOLDER_DONE]
    if nguon == "chung":
        kenhs = [c["name"] for c in S.get("channels", []) if c.get("enabled", True)]
        if kenhs:
            kenh = st.selectbox("Lấy video của kênh TikTok", kenhs, index=kenhs.index(kenh) if kenh in kenhs else 0, key=k + "_kenh")
        else:
            st.caption("Chưa có kênh TikTok nào trong tool.")
        gd = st.multiselect("Lấy video ở thư mục nào của kênh đó?", [FOLDER_DONE, FOLDER_TODO],
                            default=[g for g in gd if g in (FOLDER_DONE, FOLDER_TODO)] or [FOLDER_DONE], key=k + "_gd")
    mf = st.text_input("Thư mục video (để trống = tự tạo trong thư mục gốc)", value=a.get("folder", ""), key=k + "_fd",
                       help="Trỏ thẳng vào thư mục chứa video (vd D:\\REUP\\CHƯA UP) cũng được.")
    st.caption(f"Tool lấy video trong: {vq.folder(S, {**a, 'folder': mf}, FOLDER_TODO)}")
    chung = vq._chung_thu_muc(S, a)
    if chung:
        st.caption("📂 Thư mục này dùng chung với: " + ", ".join(f"{vq.PF[o['pf']]['ten']} «{o['name']}»" for o in chung)
                   + ". Đăng xong video vẫn để nguyên chỗ cũ để bên kia còn đăng; mỗi bên tự nhớ video nào đã đăng.")
    c1, c2 = st.columns(2)
    times = c1.text_input("Giờ đăng trong ngày (cách nhau dấu phẩy)", value=a.get("times", "11:30, 19:30"), key=k + "_tm")
    per = c2.number_input("Tối đa mỗi ngày", 1, 10, int(a.get("per_day") or 3), key=k + "_pd")
    url = st.text_input("Đường dẫn trang đăng video", value=a.get("url", ""), key=k + "_url",
                        help="YouTube: đường dẫn kênh trong YouTube Studio. Shopee: trang đăng video của Shopee.")
    if st.button("💾 Lưu cài đặt", key=k + "_save", type="primary"):
        vq.set_acc(S, pf, name, nguon=nguon, kenh=kenh, giai_doan=gd, folder=mf.strip(), times=times, per_day=int(per),
                   url=url.strip() or vq.DEFAULT_URL[pf])
        st.success("Đã lưu.")
        st.rerun()
    if pf == "shopee":
        st.caption("🛒 Gắn giỏ hàng: chưa dùng (Shopee chưa mở giỏ cho tiếp thị liên kết).")
