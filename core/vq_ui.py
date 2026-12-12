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
    "fbnick": "Đăng Reels lên trang cá nhân bằng Chrome của nick, chạy ngầm. Facebook cá nhân không hẹn giờ trước được nên "
              "tới giờ tool mới đăng (máy và bộ đăng phải đang bật). Mỗi nick tối đa vài reels/ngày cho an toàn.",
    "fbpage": "Trang này chưa có mã kết nối nên tool đăng Reels bằng Chrome của nick quản lý Trang (Meta Business Suite), "
              "chạy ngầm. Video đã duyệt được tải lên sớm và hẹn giờ ngay trên Facebook, tới giờ Facebook tự đăng.",
}
BADGE = {"vq_ai": ("Đang phân tích", "#64748b"), "vq_nhap": ("Chờ duyệt", "#6d28d9"), "vq_cho": ("Chờ đăng", "#1d4ed8"),
         "vq_dang": ("Đang đăng", "#0e7490"), "vq_hen": ("Đã hẹn giờ trên kênh", "#7c3aed"), "vq_xong": ("Đã đăng", "#047857"), "vq_loi": ("Lỗi", "#be123c"),
         "vq_lo": ("Lỡ giờ", "#c2410c")}
GROUPS = {"sap": ("Sắp đăng", ["vq_cho", "vq_dang"]), "hen": ("Đã lên lịch", ["vq_hen"]), "da": ("Đã đăng", ["vq_xong"]), "loi": ("Lỗi / lỡ giờ", ["vq_loi", "vq_lo"])}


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
    for _a in vq.accounts(S, pf):  # tạo sẵn thư mục CHƯA UP / ĐÃ UP / VIDEO LỖI cho từng tài khoản
        vq.tao_thu_muc(S, _a)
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


def render_trang(S, a):
    """Đăng Reels cho 1 Trang Facebook (không có mã kết nối) hoặc 1 nick cá nhân: giống Vườn Shopee/YouTube, dùng Chrome của nick."""
    from .queue_ui import CSS
    pf = a.get("pf") or "fbpage"
    vq.tao_thu_muc(S, a)
    st.markdown(CSS, unsafe_allow_html=True)
    st.caption(GHI_CHU[pf])
    accs = [a]
    t = st.tabs(["Đăng video", "Duyệt & xác nhận", "Hàng chờ", "Cài đặt"], key=f"vq_tabs_{pf}_{slug(a['name'])}", on_change="rerun")
    for i, fn in enumerate((_tab_dang, _tab_duyet, _tab_hang_cho)):
        if getattr(t[i], "open", True) is not False:
            with t[i]:
                fn(S, pf, accs)
    if getattr(t[3], "open", True) is not False:
        with t[3]:
            with st.container(border=True):
                _settings(S, pf, a)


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


# ---------------- tab 2: Duyệt & xác nhận (y như TikTok) ----------------
PER_PAGE = 10


def _k(p, jid):
    return f"vq2{p}_{jid}"


def _sig(j):
    """Dấu nhận biết nội dung trong máy (không chỉ theo phút: AI viết xong cùng phút vẫn nhận ra)."""
    return "|".join(str(j.get(k) or "") for k in ("updated_at", "status", "cart_name", "caption", "hashtags", "scheduled_at"))


def _vua_ve(jid, lui=0):
    """Thẻ video này có được vẽ ở lần chạy trước không. Chuyển tab/trang rồi quay lại, Streamlit có thể gửi về giá trị ô cũ
    (trống) như thể bác vừa sửa -> không được lưu những giá trị đó."""
    return st.session_state.get(_k("ve", jid)) == st.session_state.get("_lan_chay", 0) - lui


def _fresh(jid):
    """True nếu ô trên màn hình đang khớp bản trong máy (tránh ô cũ còn sót ghi đè nội dung AI vừa viết)."""
    if not _vua_ve(jid):
        return False
    j = db.get_job(jid)
    return bool(j) and st.session_state.get(_k("sig", jid)) == _sig(j)


def _mark(jid):
    j = db.get_job(jid)
    if j:
        st.session_state[_k("sig", jid)] = _sig(j)


def _save(jid, field, p):
    if not _fresh(jid):
        return
    db.update_job(jid, **{field: st.session_state.get(_k(p, jid), "")})
    _mark(jid)


def _save_time(jid):
    if not _fresh(jid):
        return
    d, t = st.session_state.get(_k("d", jid)), st.session_state.get(_k("t", jid))
    if d and t:
        db.update_job(jid, scheduled_at=datetime.combine(d, t).strftime(FMT), time_by_user=1)
        _mark(jid)


def _init(j):
    """Đổ nội dung trong máy vào ô. Nội dung trong máy đổi (AI viết xong, xếp lịch...) thì ô cập nhật theo."""
    jid = j["id"]
    ve = _vua_ve(jid, 1)
    st.session_state[_k("ve", jid)] = st.session_state.get("_lan_chay", 0)
    if ve and st.session_state.get(_k("sig", jid)) == _sig(j) and _k("ti", jid) in st.session_state:
        return
    st.session_state[_k("ti", jid)] = j.get("cart_name") or ""
    st.session_state[_k("ca", jid)] = j.get("caption") or ""
    st.session_state[_k("ha", jid)] = j.get("hashtags") or ""
    t = _when(j) or (datetime.now() + timedelta(hours=1)).replace(second=0, microsecond=0)
    st.session_state[_k("d", jid)] = t.date()
    st.session_state[_k("t", jid)] = t.time()
    st.session_state[_k("sig", jid)] = _sig(j)


def _forget(jid):
    for p in ("ti", "ca", "ha", "d", "t", "sig", "play"):
        st.session_state.pop(_k(p, jid), None)


def _plan(a):
    return {"per_day": int(a.get("per_day") or vq.PF[a["pf"]]["tối_đa"]), "gap_min": int(a.get("gap_min") or 120),
            "start": a.get("p_start") or "07:00", "end": a.get("p_end") or "21:30",
            "golden_first": bool(a.get("golden_first", True)), "golden_per_slot": int(a.get("golden_per_slot") or 1)}


def _xep(S, a, target, start_dt, p):
    """Xếp giờ như TikTok: ưu tiên giờ vàng, mỗi ngày tối đa N video, cách nhau ít nhất X phút."""
    from . import schedule as sch
    ids = {j["id"] for j in target}
    target = sorted(target, key=lambda j: vq._natural(Path(j["video_path"])))
    times = sch.plan(len(target), start_dt, S.get("golden_hours") or [], p["per_day"], p["gap_min"], p["start"], p["end"],
                     p["golden_first"], p["golden_per_slot"], taken=vq.taken(a["pf"], a["name"], exclude=ids))
    for j, t in zip(target, times):
        db.update_job(j["id"], scheduled_at=t.strftime(FMT), time_by_user=0)
        _forget(j["id"])
    return len(times)


def _gold(S, s):
    from . import schedule as sch
    try:
        return " <span class='gold'>giờ vàng</span>" if sch.is_golden(datetime.strptime(s, FMT), S.get("golden_hours") or []) else ""
    except Exception:
        return ""


def _root(S):
    return S.get("root_folder", "")


def _use_theme(ids, theme, mk):
    from . import covers as cov
    ok, err = 0, ""
    for i in ids:
        j = db.get_job(i)
        if not j:
            continue
        try:
            db.update_job(i, cover_path=cov.make_cover(j, theme), cover_by_user=1)
            _forget(i)
            ok += 1
        except Exception as e:
            err = str(e)[:150]
    st.session_state[mk] = (f"Đã đặt ảnh bìa «{Path(theme).name}» cho {ok} video." if ok else "") + (f" Lỗi: {err}" if err else "")


def _ai_cover(ids, mk):
    from . import analyze as ana
    ok = 0
    for i in ids:
        j = db.get_job(i)
        c = ana.ai_cover(j) if j else ""
        if c:
            db.update_job(i, cover_path=c, cover_by_user=1)
            _forget(i)
            ok += 1
    st.session_state[mk] = f"Đã trả {ok} video về ảnh bìa AI chọn."


def _set_frame(jid, idx):
    from . import analyze as ana
    j = db.get_job(jid)
    db.update_job(jid, cover_path=ana.set_cover(j, idx), cover_by_user=1)
    _forget(jid)


def _upload(S, wkey, nkey, ids, mk):
    from . import covers as cov
    files = st.session_state.get(wkey) or []
    files = files if isinstance(files, list) else [files]
    st.session_state[nkey] = st.session_state.get(nkey, 0) + 1
    if not _root(S):
        st.session_state[mk] = "Chưa có thư mục gốc (tab TikTok > Đăng video) nên chưa lưu được ảnh."
        return
    saved, err = [], ""
    for f in files:
        try:
            saved.append(cov.save_upload(_root(S), f.name, f.getvalue()))
        except Exception as e:
            err = f"{f.name}: không đọc được ảnh ({str(e)[:80]})"
    if ids and saved:
        _use_theme(ids, str(saved[-1]), mk)
    else:
        st.session_state[mk] = (f"Đã thêm {len(saved)} ảnh vào thư viện ảnh bìa." if saved else "") + (f" {err}" if err else "")


def _tab_duyet(S, pf, accs):
    jobs_all = [j for a in accs for j in vq.jobs(pf, a["name"], ["vq_nhap"])]
    dang_pt = sum(len(vq.jobs(pf, a["name"], ["vq_ai"])) for a in accs)
    if dang_pt:
        st.info(f"Còn {dang_pt} video đang phân tích ở nền, xong sẽ hiện ở đây (bấm F5).")
    if not jobs_all:
        st.info("Chưa có video chờ duyệt. Qua tab **Đăng video** để phân tích.")
        return
    st.markdown("**Giờ vàng:** " + " · ".join(f"<span class='gold'>{g}</span>" for g in S.get("golden_hours") or []),
                unsafe_allow_html=True)
    for a in accs:
        jobs = [j for j in jobs_all if j["channel"] == a["name"]]
        if jobs:
            _duyet_acc(S, pf, a, jobs)


def _duyet_acc(S, pf, a, jobs):
    from . import covers as cov
    from . import schedule as sch
    name, ck = a["name"], _ak(pf, a["name"])
    root = _root(S)
    themes = [str(p) for p in cov.theme_files(root)] if root else []
    st.divider()
    st.header(f"{name} · {len(jobs)} video")
    sel_ids = [j["id"] for j in jobs if st.session_state.get(_k("sel", j["id"]))]
    p = _plan(a)

    # ----- Số video từng ngày -----
    dem = {}
    for s_ in vq.taken(pf, name):
        dem[s_[:10]] = dem.get(s_[:10], 0) + 1
    if dem:
        days = sorted(dem)[:21]
        thieu = [d for d in days[1:] if dem[d] < p["per_day"]]
        with st.expander("Số video từng ngày" + (f" · {len(thieu)} ngày còn thiếu" if thieu else " · đủ"), expanded=False):
            st.markdown(" ".join(
                f'<span style="display:inline-block;margin:3px;padding:4px 10px;border-radius:10px;'
                f'background:{"rgba(190,18,60,.18)" if dem[d] < p["per_day"] else "rgba(4,120,87,.18)"}">'
                f'{datetime.strptime(d, "%Y-%m-%d"):%d/%m} <b>{dem[d]}/{p["per_day"]}</b></span>' for d in days),
                unsafe_allow_html=True)

    # ----- Xếp lịch -----
    with st.expander("Xếp lịch tự động (ưu tiên giờ vàng)", expanded=False):
        st.caption(f"Cài đặt này **lưu riêng cho {name}**: lần sau tự điền sẵn. Giờ vàng ngoài khung 'Đăng từ - Đến' không dùng.")
        a1, a2, a3, a4 = st.columns(4)
        sd = a1.date_input("Từ ngày", datetime.now().date(), key=ck + "_pld", format="DD/MM/YYYY")
        stt = a2.time_input("Ngày đầu: bắt đầu lúc", sch.round5(datetime.now() + timedelta(minutes=30)).time(),
                            key=ck + "_plt", step=300)
        per_day = a3.number_input("Số video/ngày", 1, 30, p["per_day"], key=ck + "_pln")
        gap = a4.number_input("Cách nhau ít nhất (phút)", 5, 1440, p["gap_min"], 5, key=ck + "_plg")
        b1, b2, b3, b4 = st.columns(4)
        w0 = b1.text_input("Mỗi ngày chỉ đăng từ (giờ)", p["start"], key=ck + "_plw0")
        w1 = b2.text_input("Mỗi ngày đăng đến (giờ)", p["end"], key=ck + "_plw1")
        gf = b3.checkbox("Ưu tiên giờ vàng", p["golden_first"], key=ck + "_plgf")
        gps = b4.number_input("Số video mỗi khung giờ vàng", 1, 5, p["golden_per_slot"], key=ck + "_plgp")
        scope = st.radio("Áp dụng cho", ["all", "sel"], horizontal=True, key=ck + "_plsc",
                         format_func={"all": "Tất cả video tài khoản này", "sel": f"Video đang chọn ({len(sel_ids)})"}.get)
        try:
            bad_w = (datetime.strptime(w0.strip(), "%H:%M") >= datetime.strptime(w1.strip(), "%H:%M")
                     and "giờ bắt đầu phải nhỏ hơn giờ kết thúc")
        except ValueError:
            bad_w = "giờ phải ghi dạng HH:MM, ví dụ 14:50"
        if bad_w:
            st.error(f"Khung 'Đăng từ - Đến' chưa đúng: {bad_w}.")
        else:
            st.caption(f"Ngày {sd:%d/%m} bắt đầu lúc **{stt:%H:%M}** · các ngày sau đăng từ **{w0.strip()}** đến **{w1.strip()}**.")
        if st.button("Xếp lịch", key=ck + "_plgo", disabled=bool(bad_w), type="primary"):
            np_ = dict(per_day=int(per_day), gap_min=int(gap), start=w0.strip(), end=w1.strip(), golden_first=bool(gf),
                       golden_per_slot=int(gps))
            vq.set_acc(S, pf, name, per_day=np_["per_day"], gap_min=np_["gap_min"], p_start=np_["start"], p_end=np_["end"],
                       golden_first=np_["golden_first"], golden_per_slot=np_["golden_per_slot"])
            target = jobs if scope == "all" else [j for j in jobs if j["id"] in sel_ids]
            n = _xep(S, a, target, datetime.combine(sd, stt), np_)
            st.session_state[ck + "_plmsg"] = f"Đã xếp {n} video."
            st.rerun()
        rows = {}
        for j in jobs:
            if j.get("scheduled_at"):
                d, t = j["scheduled_at"].split(" ")
                rows.setdefault(d, []).append(t)
        if rows:
            import pandas as pd
            st.dataframe(pd.DataFrame([{"Ngày": datetime.strptime(d, "%Y-%m-%d").strftime("%d/%m"), "Số video": len(v),
                                        "Giờ đăng": "  ·  ".join(sorted(v))} for d, v in sorted(rows.items())]),
                         hide_index=True, width="stretch")
    m_ = st.session_state.pop(ck + "_plmsg", None)
    if m_:
        st.success(m_)

    # ----- Thao tác hàng loạt -----
    def _sel_all(v=True):
        for j in jobs:
            st.session_state[_k("sel", j["id"])] = v

    def _redo(ids):
        for i in ids:
            db.update_job(i, status="vq_ai")
            _forget(i)
        _spawn(["--vq", f"ai:{pf}:{name}"])

    def _bo(ids, move_err=True):
        for i in ids:
            j = db.get_job(i)
            if j and move_err:
                vq.move(S, a, j["video_path"], FOLDER_ERR)
            db.delete_jobs([i])
            _forget(i)

    mk = ck + "_thmsg"
    with st.container(border=True, key=f"vqbulk_{ck}"):
        st.markdown(f"**Thao tác hàng loạt** · đang chọn **{len(sel_ids)}/{len(jobs)}** video")
        r1 = st.columns([1, 1, 1.5, 1.4])
        r1[0].button("Chọn tất cả", key=ck + "_sa", on_click=_sel_all, width="stretch",
                     type="primary" if len(sel_ids) == len(jobs) else "secondary")
        r1[1].button("Bỏ chọn", key=ck + "_sn", on_click=_sel_all, kwargs={"v": False}, width="stretch", disabled=not sel_ids)
        r1[2].button("AI viết lại tiêu đề & mô tả", key=ck + "_redo", disabled=not sel_ids, width="stretch",
                     on_click=_redo, args=(sel_ids,), help="Giữ nguyên ảnh bìa và giờ đăng")
        with r1[3].popover("Bỏ video", disabled=not sel_ids, width="stretch"):
            st.write(f"Bỏ **{len(sel_ids)}** video đang chọn?")
            st.button("Chuyển vào VIDEO LỖI", key=ck + "_delx", type="primary", on_click=_bo, args=(sel_ids,))
            st.button("Chỉ bỏ khỏi danh sách (để lại thư mục)", key=ck + "_del", on_click=_bo, args=(sel_ids, False))
        st.markdown('<div class="sx-grp" style="--c:#f59e0b">Ảnh bìa</div>', unsafe_allow_html=True)
        rcv = st.columns([2.2, 1.2, 1.2, 1.4])
        bth = rcv[0].selectbox("Ảnh bìa có sẵn (theme)", themes or [""], key=ck + "_bth", label_visibility="collapsed",
                               format_func=lambda x: Path(x).name if x else "(chưa có ảnh theme, tải lên ở Thư viện)")
        rcv[1].button("Áp dụng ảnh bìa", key=ck + "_btha", disabled=not (sel_ids and themes and bth), width="stretch",
                      type="primary", on_click=lambda ids=sel_ids, v=bth: _use_theme(ids, v, mk))
        rcv[2].button("Trả về bìa AI chọn", key=ck + "_baic", disabled=not sel_ids, width="stretch",
                      on_click=_ai_cover, args=(sel_ids, mk))
        with rcv[3].popover("Thư viện ảnh bìa", width="stretch"):
            nk = ck + "_thn"
            wk = f"{ck}_thup_{st.session_state.get(nk, 0)}"
            st.file_uploader("Thêm ảnh theme (jpg, png, webp)", type=["jpg", "jpeg", "png", "webp"], accept_multiple_files=True,
                             key=wk, on_change=_upload, args=(S, wk, nk, [], mk))
            if root:
                st.caption(f"Dùng chung thư viện ảnh bìa với TikTok: **{cov.cover_dir(root)}**")
        m2 = st.session_state.pop(mk, None)
        if m2:
            st.info(m2)

    # ----- Từng video -----
    pages = max(1, (len(jobs) + PER_PAGE - 1) // PER_PAGE)
    pg = st.selectbox("Trang", range(1, pages + 1), key=ck + "_pg") if pages > 1 else 1
    for j in jobs[(pg - 1) * PER_PAGE: pg * PER_PAGE]:
        _card_duyet(S, pf, a, j, themes)

    # ----- Xác nhận -----
    def _confirm(ids):
        vq.xep_gio(S, vq.acc(S, pf, name))  # video chưa có giờ -> xếp giờ trước
        n = 0
        for i in ids:
            if vq.xac_nhan(i):
                n += 1
            _forget(i)
            st.session_state.pop(_k("sel", i), None)
        st.session_state[ck + "_ok"] = n

    cc = st.columns(2)
    cc[0].button(f"Xác nhận đăng {len(sel_ids)} video đã chọn", key=ck + "_cfs", disabled=not sel_ids,
                 on_click=_confirm, args=(sel_ids,))
    cc[1].button(f"Xác nhận đăng TẤT CẢ {len(jobs)} video «{name}»", key=ck + "_cfa", type="primary",
                 on_click=_confirm, args=([j["id"] for j in jobs],))
    if st.session_state.get(ck + "_ok"):
        st.success(f"Đã xác nhận {st.session_state.pop(ck + '_ok')} video → tới giờ bộ đăng tự đăng. Theo dõi ở tab Hàng chờ.")


def _card_duyet(S, pf, a, j, themes):
    from .video_utils import make_preview
    from . import analyze as ana
    from . import covers as cov
    jid = j["id"]
    _init(j)
    with st.container(border=True, key=f"vqcard_{jid}"):
        c0, c1, c2, c3 = st.columns([0.3, 1.25, 2.3, 2.6])
        c0.checkbox("chọn", key=_k("sel", jid), label_visibility="collapsed")
        with c1:
            th = _thumb(j)
            if th:
                st.image(th, width=170)
                if j.get("cover_path") and cov.theme_name(j["cover_path"]):
                    st.caption("Bìa theme: " + cov.theme_name(j["cover_path"]))
            mk = f"vqthmsg_{jid}"
            m_ = st.session_state.pop(mk, None)
            if m_:
                st.info(m_)
            with st.popover("Đổi ảnh bìa"):
                _ai = ana.ai_cover(j)
                if _ai and j.get("cover_path") != _ai:
                    st.button("Trả về ảnh bìa AI chọn", key=f"vqaic_{jid}", type="primary", on_click=_ai_cover, args=([jid], mk))
                st.caption("Chọn khung hình đẹp nhất làm ảnh bìa")
                fr = j.get("frames") or []
                for r0 in range(0, len(fr), 5):
                    cc = st.columns(5)
                    for i in range(r0, min(r0 + 5, len(fr))):
                        with cc[i - r0]:
                            if Path(fr[i].get("thumb", "")).exists():
                                st.image(fr[i]["thumb"], width=90)
                            st.button("Chọn", key=f"vqcv_{jid}_{i}", on_click=_set_frame, args=(jid, i))
                st.markdown("**Hoặc dùng ảnh bìa có sẵn (theme)**")
                if themes:
                    tc = st.columns([2, 1])
                    tsel = tc[0].selectbox("Ảnh theme", themes, key=f"vqth_{jid}", format_func=lambda x: Path(x).name,
                                           label_visibility="collapsed")
                    tc[0].button("Dùng ảnh này", key=f"vqthb_{jid}", on_click=_use_theme, args=([jid], tsel, mk))
                    try:
                        tc[1].image(cov.thumb(tsel), width=80)
                    except Exception:
                        pass
                nk = f"vqthn_{jid}"
                wk = f"vqthup_{jid}_{st.session_state.get(nk, 0)}"
                st.file_uploader("Tải ảnh lên, dùng luôn cho video này", type=["jpg", "jpeg", "png", "webp"],
                                 key=wk, on_change=_upload, args=(S, wk, nk, [jid], mk))
            st.caption(Path(j["video_path"]).name)
            with st.popover("Xem video"):
                if st.session_state.get(_k("play", jid)):
                    try:
                        prv = ana.WORK_DIR / str(jid) / "xem_thu.mp4"
                        prv.parent.mkdir(parents=True, exist_ok=True)
                        st.video(make_preview(j["video_path"], str(prv)))
                    except Exception as e:
                        st.error(str(e))
                else:
                    st.button("Phát", key=f"vqpl_{jid}", on_click=lambda i=jid: st.session_state.__setitem__(_k("play", i), True))
            with st.popover("Bỏ video"):
                st.write("Chuyển video này vào thư mục **VIDEO LỖI** và bỏ khỏi danh sách duyệt?")
                if st.button("Xác nhận chuyển", key=f"vqdx_{jid}", type="primary"):
                    vq.move(S, a, j["video_path"], FOLDER_ERR)
                    db.delete_jobs([jid])
                    _forget(jid)
                    st.rerun()
        with c2:
            if j.get("ai_note"):
                st.caption(j["ai_note"])
            st.text_input("Tiêu đề" if pf == "youtube" else "Tiêu đề / dòng đầu", key=_k("ti", jid), max_chars=100,
                          on_change=_save, args=(jid, "cart_name", "ti"))
            if j.get("result"):
                st.caption("Lần soạn gần nhất: " + str(j["result"])[:200])
            if st.button("📝 Soạn sẵn", key=f"vqso_{jid}",
                         help="Mở Chrome, tải video, điền nội dung rồi chờ bác tự bấm Đăng (để thử trước)"):
                _spawn(["--vq", f"soan:{jid}"])
                st.toast("Đang mở Chrome soạn sẵn…")
        with c3:
            st.text_area("Mô tả", key=_k("ca", jid), height=105, on_change=_save, args=(jid, "caption", "ca"))
            st.text_input("Hashtag (cách nhau dấu phẩy)", key=_k("ha", jid), on_change=_save, args=(jid, "hashtags", "ha"))
            cc = st.columns([1.35, 0.9])
            cc[0].date_input("Ngày đăng", key=_k("d", jid), format="DD/MM/YYYY", on_change=_save_time, args=(jid,))
            cc[1].time_input("Giờ", key=_k("t", jid), step=300, on_change=_save_time, args=(jid,))
            if j.get("scheduled_at"):
                t = _when(j)
                if t:
                    st.markdown(f"{WD[t.weekday()]} {t:%d/%m %H:%M}" + _gold(S, j["scheduled_at"]), unsafe_allow_html=True)
            else:
                st.caption("Chưa có giờ: bấm Xếp lịch, hoặc bấm Xác nhận tool tự xếp giờ.")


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
    jobs = [j for a in accs for j in vq.jobs(pf, a["name"]) if j["status"] in ("vq_cho", "vq_dang", "vq_hen", "vq_xong", "vq_loi", "vq_lo")]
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
    ten = vq.PF[pf]["ten"]
    st.caption(f"{ten} làm như TikTok: video đã xác nhận được bộ đăng tải lên {ten} sớm và **hẹn giờ ngay trên {ten}** "
               f"(nhãn «Đã hẹn giờ trên kênh»): tới giờ {ten} tự đăng, không cần mở máy. Video hẹn xa hơn 7 ngày thì để gần tới ngày mới tải lên. "
               "Video sắp tới giờ (dưới 20 phút) thì bộ đăng đăng thẳng; lỡ giờ quá 3 tiếng thì không đăng muộn, bác chọn Đăng ngay hoặc Đăng lại.")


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
    accs = sorted(accs, key=lambda a: not a.get("logged_in"))  # tài khoản đã đăng nhập lên trên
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
    if not accs:
        return
    st.header("Cài đặt")
    st.caption("Nguồn video, thư mục, đường dẫn trang đăng và hashtag. Giờ đăng và số video mỗi ngày chỉnh ở tab «Duyệt & xác nhận».")
    a = accs[0]
    if len(accs) > 1:
        ten_tk = st.pills("Cài đặt cho tài khoản", [x["name"] for x in accs], default=accs[0]["name"], key=f"vq_cd_{pf}") or accs[0]["name"]
        a = next(x for x in accs if x["name"] == ten_tk)
    with st.container(border=True):
        _settings(S, pf, a)


def _o_hashtag(pf, cur, k):
    """Ô «Hashtag luôn gắn» + gợi ý theo nền tảng. Trả về chuỗi đã lọc (bỏ tag sai nền tảng như «reels» trên YouTube)."""
    from . import caption as cap
    pf = vq.nen_tang(pf)
    goi_y = cap.TAG_GOI_Y.get(pf, "")
    if st.session_state.pop(k + "_tag_goiy", False):
        st.session_state[k + "_tag"] = goi_y
    if k + "_tag" not in st.session_state:
        st.session_state[k + "_tag"] = goi_y if cur is None else cur
    v = st.text_input("Hashtag luôn gắn (cách nhau dấu phẩy, không cần dấu #)", key=k + "_tag",
                      help="AI viết thêm 2-3 hashtag đúng chủ đề từng video. Tool tự bỏ tag sai nền tảng (reels, fyp, tiktok...).")
    c1, c2 = st.columns([3, 1])
    c1.caption(f"💡 Gợi ý cho {_TEN_NT.get(pf, pf)}: " + " ".join("#" + t for t in cap.parse_tags(goi_y)) + " · " + cap.TAG_LUAT.get(pf, "").split(" KHÔNG")[0])
    if c2.button("Dùng gợi ý", key=k + "_tag_btn"):
        st.session_state[k + "_tag_goiy"] = True
        st.rerun()
    bo = [t for t in cap.parse_tags(v) if t not in cap.loc_tag(v, pf, 99)]
    if bo:
        st.warning("Tool sẽ bỏ hashtag không hợp nền tảng này: " + ", ".join("#" + t for t in bo))
    return ", ".join(t for t in cap.loc_tag(v, pf, 99) if not (pf == "youtube" and t == "shorts" and "shorts" not in cap.parse_tags(v)))


_TEN_NT = {"youtube": "YouTube Shorts", "shopee": "Shopee Video", "facebook": "Facebook Reels"}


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
    mf = st.text_input("Thư mục của tài khoản (tool tự tạo sẵn trong thư mục gốc, giống kênh TikTok)",
                       value=str(vq.folder(S, a).parent), key=k + "_fd",
                       help="Muốn dùng thư mục khác thì dán đường dẫn vào đây. Trỏ thẳng vào thư mục CHƯA UP cũng được.")
    _b = vq.folder(S, {**a, 'folder': mf}).parent
    st.caption(f"📥 Video chờ đăng bỏ vào: **{_b / FOLDER_TODO}**  \n📤 Đăng xong chuyển sang: {_b / FOLDER_DONE}  \n"
               f"⚠️ Video lỗi: {_b / FOLDER_ERR}")
    chung = vq._chung_thu_muc(S, a)
    if chung:
        st.caption("📂 Thư mục này dùng chung với: " + ", ".join(f"{vq.PF[o['pf']]['ten']} «{o['name']}»" for o in chung)
                   + ". Đăng xong video vẫn để nguyên chỗ cũ để bên kia còn đăng; mỗi bên tự nhớ video nào đã đăng.")
    if pf in ("fbpage", "fbnick"):
        url = a.get("url", "")
        st.caption(f"🔑 Đăng bằng Chrome của nick **{a.get('nick', '?')}**"
                   + (f" · mã Trang trong Business Suite: `{a.get('asset') or 'chưa có'}`" if pf == "fbpage" else ""))
    else:
        url = st.text_input("Đường dẫn trang đăng video", value=a.get("url", ""), key=k + "_url",
                            help="YouTube: đường dẫn kênh trong YouTube Studio. Shopee: trang đăng video của Shopee.")
    tags = _o_hashtag(pf, a.get("hashtags"), k)
    if st.button("💾 Lưu cài đặt", key=k + "_save", type="primary"):
        vq.set_acc(S, pf, name, nguon=nguon, kenh=kenh, giai_doan=gd, folder=mf.strip(),
                   url=url.strip() or vq.DEFAULT_URL[pf], hashtags=tags)
        st.success("Đã lưu.")
        st.rerun()
    if pf == "shopee":
        st.caption("🛒 Gắn giỏ hàng: chưa dùng (Shopee chưa mở giỏ cho tiếp thị liên kết).")
