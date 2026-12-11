"""Giao diện Shopee / YouTube: hàng chờ video giống TikTok (AI viết → bác duyệt, xếp giờ → tới giờ tool đăng)."""
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import streamlit as st

from . import db, vq
from .config import FOLDER_DONE, FOLDER_ERR, FOLDER_TODO

COLOR = {"youtube": ("#ef4444", "#f97316"), "shopee": ("#f97316", "#facc15")}
GHI_CHU = {
    "youtube": "Kênh YouTube đăng video nông nghiệp để kéo người đăng ký (chưa bật kiếm tiền nên chưa gắn link Shopee). "
               "Tool đăng thành Shorts, chọn «không dành cho trẻ em», công khai.",
    "shopee": "Đăng Shopee Video để xây kênh cho Shopee duyệt (chưa gắn giỏ hàng/sản phẩm vì chưa mở được giỏ cho tiếp thị liên kết).",
}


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


def _tiles(data):
    from . import fb_ui
    fb_ui._tiles_raw(data)


def _head(t, n, pf):
    from . import fb_ui
    fb_ui._head(t, n, *COLOR[pf])


def render(S, pf):
    ten = vq.PF[pf]["ten"]
    st.markdown(f"## {'▶️' if pf == 'youtube' else '🛍️'} {ten}")
    st.caption(GHI_CHU[pf])
    accs = vq.accounts(S, pf)
    kk = f"vq_{pf}_sel"
    if accs:
        names = [a["name"] for a in accs]
        if st.session_state.get(kk) not in names:
            st.session_state[kk] = names[0]
        c1, c2 = st.columns([3, 2])
        name = c1.selectbox("Tài khoản", names, key=kk) if len(names) > 1 else names[0]
        if len(names) == 1:
            c1.markdown(f"**{name}**")
        with c2.popover("➕ Thêm tài khoản " + ten):
            _them(S, pf)
        _acc_view(S, pf, vq.acc(S, pf, name))
    else:
        st.info(f"Chưa có tài khoản {ten} nào. Đặt 1 cái tên cho dễ nhớ (vd. «{'Nhật Ký Sinh Tồn' if pf == 'youtube' else 'Shop Nông Dược'}») rồi đăng nhập.")
        _them(S, pf)


def _them(S, pf):
    ten = vq.PF[pf]["ten"]
    n = st.text_input("Tên tài khoản (tự đặt)", key=f"vq_{pf}_new_n", placeholder="Nhật Ký Sinh Tồn" if pf == "youtube" else "Shop Nông Dược")
    u = st.text_input("Đường dẫn trang đăng video", key=f"vq_{pf}_new_u", value=vq.DEFAULT_URL[pf] if pf == "shopee" else "",
                      placeholder="https://studio.youtube.com/channel/UC..." if pf == "youtube" else "")
    if st.button(f"Thêm tài khoản {ten}", key=f"vq_{pf}_new_b", type="primary"):
        m = vq.add_acc(S, pf, n, u)
        if m:
            st.warning(m)
        else:
            st.session_state[f"vq_{pf}_sel"] = " ".join(n.split())
            st.rerun()


def _acc_view(S, pf, a):
    name = a["name"]
    ten = vq.PF[pf]["ten"]
    p1, p2, p3 = st.columns([3, 1, 1])
    if a.get("logged_in"):
        p1.success(f"Đã đăng nhập {ten} ({a.get('login_at', '')})")
    else:
        p1.warning(f"Chưa đăng nhập {ten} cho «{name}». Bấm «Đăng nhập» rồi tự gõ tài khoản trong cửa sổ Chrome hiện ra.")
    if p2.button("🔑 Đăng nhập" if not a.get("logged_in") else "🔑 Đăng nhập lại", key=f"vq_{pf}_login"):
        _spawn(["--vq", f"login:{pf}:{name}"])
        st.toast("Đang mở Chrome, bác đăng nhập xong bấm nút vàng trong cửa sổ đó.")
    if p3.button("🗑 Xóa tài khoản", key=f"vq_{pf}_del"):
        st.session_state[f"vq_{pf}_delask"] = True
    if st.session_state.get(f"vq_{pf}_delask"):
        st.warning(f"Xóa «{name}» khỏi tool? (Video và hàng chờ vẫn giữ, chỉ bỏ tài khoản.)")
        d1, d2 = st.columns(2)
        if d1.button("Xóa", key=f"vq_{pf}_del_ok"):
            vq.remove_acc(S, pf, name)
            st.session_state[f"vq_{pf}_delask"] = False
            st.rerun()
        if d2.button("Giữ lại", key=f"vq_{pf}_del_no"):
            st.session_state[f"vq_{pf}_delask"] = False
            st.rerun()
    t1, t2 = st.tabs(["📋 Hàng chờ", "⚙️ Cài đặt"])
    with t1:
        _queue(S, pf, a)
    with t2:
        _settings(S, pf, a)


def _settings(S, pf, a):
    name, k = a["name"], f"vq_{pf}_{vq.slug(a['name'])}"
    _head("Nguồn video", 0, pf)
    nguon = st.radio("Video lấy từ đâu?", ["rieng", "chung"], horizontal=True, key=k + "_ng",
                     index=0 if a.get("nguon") != "chung" else 1,
                     format_func=lambda x: "Thư mục riêng của tài khoản này" if x == "rieng" else "Dùng chung video với 1 kênh TikTok (tool chép sang, không đụng file gốc)")
    kenh, gd = a.get("kenh", ""), a.get("giai_doan") or [FOLDER_DONE]
    if nguon == "chung":
        kenhs = [c["name"] for c in S.get("channels", []) if c.get("enabled", True)]
        if kenhs:
            kenh = st.selectbox("Lấy video của kênh TikTok", kenhs, index=kenhs.index(kenh) if kenh in kenhs else 0, key=k + "_kenh")
        else:
            st.caption("Chưa có kênh TikTok nào trong tool.")
        gd = st.multiselect("Lấy video ở thư mục nào của kênh đó?", [FOLDER_DONE, FOLDER_TODO], default=[g for g in gd if g in (FOLDER_DONE, FOLDER_TODO)] or [FOLDER_DONE],
                            key=k + "_gd", help="«ĐÃ UP» = video đã đăng TikTok xong (nên chọn: đăng lại sang đây). «CHƯA UP» = chép luôn cả video còn chờ đăng TikTok.")
    mf = st.text_input("Thư mục làm việc (để trống = tự tạo trong thư mục gốc)", value=a.get("folder", ""), key=k + "_fd",
                       help="Trong đó có 3 thư mục: CHƯA UP, ĐÃ UP, VIDEO LỖI. Bác thả video vào CHƯA UP là tool tự thấy.")
    st.caption(f"Tool lấy video trong: {vq.folder(S, {**a, 'folder': mf}, FOLDER_TODO)}")
    _chung = vq._chung_thu_muc(S, a)
    if _chung:
        st.caption("📂 Thư mục này dùng chung với: " + ", ".join(f"{vq.PF[o['pf']]['ten']} «{o['name']}»" for o in _chung)
                   + ". Đăng xong video vẫn để nguyên chỗ cũ để bên kia còn đăng; mỗi bên tự nhớ video nào đã đăng.")
    _head("Lịch đăng", 0, pf)
    c1, c2 = st.columns(2)
    times = c1.text_input("Giờ đăng trong ngày (cách nhau dấu phẩy)", value=a.get("times", "11:30, 19:30"), key=k + "_tm")
    per = c2.number_input("Tối đa mỗi ngày", 1, 10, int(a.get("per_day") or 3), key=k + "_pd",
                          help="Mới xây kênh thì nên 1–3 video/ngày, đừng dồn.")
    url = st.text_input("Đường dẫn trang đăng video", value=a.get("url", ""), key=k + "_url",
                        help="YouTube: dán đường dẫn kênh trong YouTube Studio. Shopee: nếu tool không tìm thấy nút đăng, dán đúng trang ĐĂNG VIDEO vào đây.")
    if st.button("💾 Lưu cài đặt", key=k + "_save", type="primary"):
        vq.set_acc(S, pf, name, nguon=nguon, kenh=kenh, giai_doan=gd, folder=mf.strip(), times=times, per_day=int(per), url=url.strip() or vq.DEFAULT_URL[pf])
        st.success("Đã lưu.")
        st.rerun()
    if pf == "shopee":
        st.caption("🛒 Gắn sản phẩm/giỏ hàng: chưa dùng (Shopee chưa mở giỏ cho tiếp thị liên kết). Khi mở được em thêm ô chọn sản phẩm.")


def _queue(S, pf, a):
    name = a["name"]
    k = f"vq_{pf}_{vq.slug(name)}"
    hom = datetime.now().strftime("%Y-%m-%d")
    allj = vq.jobs(pf, name)
    cnt = lambda *s: sum(1 for j in allj if j["status"] in s)
    xong_hom = sum(1 for j in allj if j["status"] == "vq_xong" and (j.get("updated_at") or "").startswith(hom))
    _tiles([("Chờ AI viết", cnt("vq_ai"), *COLOR[pf]), ("Chờ bác duyệt", cnt("vq_nhap"), "#6366f1", "#8b5cf6"),
            ("Đã duyệt, chờ giờ", cnt("vq_cho"), "#0ea5e9", "#22d3ee"), ("Đã đăng hôm nay", f"{xong_hom}/{a.get('per_day') or 3}", "#22c55e", "#4ade80"),
            ("Lỗi / lỡ giờ", cnt("vq_loi", "vq_lo"), "#ef4444", "#f87171")])
    b1, b2, b3 = st.columns(3)
    with st.expander("🗓 Lịch đăng theo ngày: xếp lại giờ cả hàng chờ"):
        st.caption(f"Mỗi ngày đăng tối đa {a.get('per_day') or 3} video vào các giờ: {', '.join(vq.times_of(a))} (đổi trong tab Cài đặt). "
                   "Chỉ xếp lại video «Chờ duyệt» mà bác chưa tự đặt giờ; video đã duyệt giữ nguyên.")
        d0 = st.date_input("Bắt đầu từ ngày", value=datetime.now().date(), key=k + "_d0")
        if st.button("🗓 Xếp lại giờ theo ngày", key=k + "_xl"):
            n = vq.xep_lai(S, a, d0)
            st.toast(f"Đã xếp giờ cho {n} video")
            st.rerun()
    if b1.button("🔍 Quét video mới", key=k + "_scan", help="Tìm video mới trong CHƯA UP (dùng chung thì chép từ kênh TikTok trước)."):
        r = vq.quet(S, a)
        st.toast(f"Chép {r['chep']} · thêm {r['them']} video vào hàng chờ")
        st.rerun()
    if b2.button("✨ AI viết nội dung", key=k + "_ai", disabled=not cnt("vq_ai"), help="AI xem video, viết tiêu đề + mô tả, rồi xếp giờ."):
        _spawn(["--vq", f"ai:{pf}:{name}"])
        st.toast("AI đang viết ở nền, bấm F5 sau ít phút.")
    if b3.button("✅ Xác nhận tất cả", key=k + "_okall", disabled=not cnt("vq_nhap"), help="Duyệt hết video chờ duyệt đã có giờ."):
        n = sum(1 for j in vq.jobs(pf, name, ["vq_nhap"]) if vq.xac_nhan(j["id"]))
        st.toast(f"Đã duyệt {n} video")
        st.rerun()
    if not a.get("logged_in"):
        st.caption("⚠️ Chưa đăng nhập: bác đăng nhập trước thì mới đăng được.")
    shown = [j for j in allj if j["status"] in vq.LABEL and j["status"] != "vq_xong"]
    done = [j for j in allj if j["status"] == "vq_xong"][-10:]
    if not shown:
        st.info(f"Hàng chờ trống. Thả video vào thư mục CHƯA UP rồi bấm «Quét video mới».\n\n{vq.folder(S, a)}")
    ngay = None
    for j in sorted(shown, key=lambda x: (x.get("scheduled_at") or "9999", x["id"])):
        d = (j.get("scheduled_at") or "")[:10] or "Chưa có giờ"
        if d != ngay:
            ngay = d
            n_d = sum(1 for x in shown if ((x.get("scheduled_at") or "")[:10] or "Chưa có giờ") == d)
            st.markdown(f"##### 📅 {d} · {n_d} video")
        _job(S, pf, a, j)
    if done:
        with st.expander(f"Đã đăng gần đây ({len(done)})"):
            for j in reversed(done):
                st.caption(f"{j.get('scheduled_at', '')} · {Path(j['video_path']).name} · {j.get('result', '')[:120]}")


def _job(S, pf, a, j):
    jid, stt = j["id"], j["status"]
    nm = Path(j["video_path"]).name
    ico = {"vq_ai": "⏳", "vq_nhap": "📝", "vq_cho": "🕒", "vq_dang": "⬆️", "vq_loi": "❌", "vq_lo": "⌛"}.get(stt, "•")
    with st.expander(f"{ico} {j.get('scheduled_at') or 'chưa có giờ'} · {nm} · {vq.LABEL.get(stt, stt)}", expanded=stt in ("vq_loi", "vq_lo")):
        if j.get("result"):
            (st.error if stt in ("vq_loi", "vq_lo") else st.caption)(j["result"])
        if j.get("ai_note"):
            st.caption(j["ai_note"])
        if stt == "vq_ai":
            st.caption("Đang chờ AI. Bấm «✨ AI viết nội dung» ở trên (hoặc tự viết bên dưới).")
        edit = stt in ("vq_nhap", "vq_cho", "vq_ai")
        ti = st.text_input("Tiêu đề" if pf == "youtube" else "Tên ngắn (ghi chú)", value=j.get("cart_name", ""), key=f"vq_t{jid}", disabled=not edit,
                           max_chars=100)
        ca = st.text_area("Mô tả", value=j.get("caption", ""), height=140, key=f"vq_c{jid}", disabled=not edit)
        ha = st.text_input("Hashtag (cách nhau dấu phẩy, không cần #)", value=j.get("hashtags", ""), key=f"vq_h{jid}", disabled=not edit)
        gi = st.text_input("Giờ đăng (năm-tháng-ngày giờ:phút)", value=j.get("scheduled_at", ""), key=f"vq_g{jid}", disabled=not edit)
        c = st.columns(5)
        if edit and c[0].button("💾 Lưu", key=f"vq_s{jid}"):
            if gi.strip():
                try:
                    datetime.strptime(gi.strip(), db.TIME_FMT)
                except ValueError:
                    st.warning("Giờ phải dạng 2026-12-11 19:30")
                    return
            db.update_job(jid, cart_name=ti.strip(), caption=ca.strip(), hashtags=ha.strip(), scheduled_at=gi.strip(), time_by_user=1)
            st.rerun()
        if stt in ("vq_nhap", "vq_ai") and c[1].button("✅ Duyệt", key=f"vq_o{jid}", type="primary"):
            db.update_job(jid, cart_name=ti.strip(), caption=ca.strip(), hashtags=ha.strip(), scheduled_at=gi.strip(), status="vq_nhap")
            if not vq.xac_nhan(jid):
                st.warning("Cần có giờ đăng (điền ô giờ rồi bấm Duyệt).")
            else:
                st.rerun()
        if stt == "vq_cho" and c[1].button("↩️ Bỏ duyệt", key=f"vq_u{jid}"):
            db.update_job(jid, status="vq_nhap")
            st.rerun()
        if stt in ("vq_nhap", "vq_cho", "vq_loi", "vq_lo") and c[2].button("📝 Soạn sẵn", key=f"vq_p{jid}", help="Mở Chrome, tải video và điền nội dung, dừng ở nút Đăng để bác tự bấm."):
            _spawn(["--vq", f"soan:{jid}"])
            st.toast("Đang mở Chrome soạn sẵn…")
        if stt in ("vq_loi", "vq_lo") and c[3].button("🔁 Đăng lại", key=f"vq_r{jid}", help="Xếp giờ mới và cho vào hàng chờ."):
            t = vq.next_slots(a, 1, exclude=[jid])
            db.update_job(jid, status="vq_nhap", result="", scheduled_at=t[0].strftime(db.TIME_FMT) if t else "")
            st.rerun()
        if stt != "vq_dang" and c[4].button("🗑 Bỏ", key=f"vq_x{jid}", help="Bỏ khỏi hàng chờ, video chuyển sang thư mục VIDEO LỖI (không mất)."):
            vq.move(S, a, j["video_path"], FOLDER_ERR)
            db.delete_jobs([jid])
            st.rerun()
