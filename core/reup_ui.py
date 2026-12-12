"""Khu Xưởng Reup: tìm video Douyin dễ lên xu hướng -> nghe, dịch, lồng tiếng Việt, che phụ đề gốc -> xuất MP4."""
import json
import os
import tempfile
import time
from datetime import datetime
from pathlib import Path

import streamlit as st

from . import douyin, edit_job, giong, reup, vbee
from .config import save_settings
from .edit_ui import _env, _flags, _job_box, _o_mau

J_DN, J_TIM, J_LINK, J_LAM = "reup_dang_nhap_x", "reup_tim_x", "reup_link_x", "reup_lam_x"

CSS = """<style>
.ru-card{border-radius:18px;overflow:hidden;border:1px solid var(--sx-line);background:var(--sx-card);margin-bottom:4px}
.ru-img{position:relative;aspect-ratio:9/12;background:#0f172a center/cover no-repeat}
.ru-img .sc{position:absolute;left:10px;top:10px;padding:4px 11px;border-radius:99px;color:#fff;
  font:800 17px Montserrat,sans-serif;box-shadow:0 6px 16px rgba(0,0,0,.35)}
.ru-img .du{position:absolute;right:10px;bottom:10px;padding:2px 8px;border-radius:8px;background:rgba(0,0,0,.6);
  color:#fff;font-size:12px;font-weight:700}
.ru-b{padding:9px 12px 4px}
.ru-t{font-weight:800;font-size:13.5px;line-height:1.3;height:2.6em;overflow:hidden}
.ru-s{font-size:12px;color:var(--sx-muted);margin-top:4px}
.ru-bar{display:flex;height:7px;border-radius:99px;overflow:hidden;background:var(--sx-line);margin:7px 0 3px}
.ru-bar i{display:block;height:100%}
.ru-l{font-size:11.5px;color:var(--sx-muted)}
.ru-pill{display:inline-block;padding:3px 12px;border-radius:99px;font-weight:800;font-size:13px}
</style>"""


def _set(S, key, wkey):
    S[key] = st.session_state[wkey]
    save_settings(S)


def _so(n) -> str:
    n = int(n or 0)
    return f"{n / 1e6:.1f}M" if n >= 1e6 else f"{n / 1e3:.1f}K" if n >= 1e3 else str(n)


def _truoc(ts) -> str:
    if not ts:
        return ""
    g = (time.time() - ts) / 3600
    return f"{int(g)} giờ trước" if g < 48 else f"{int(g / 24)} ngày trước"


def _mau_diem(d) -> str:
    return "#16a34a" if d >= 70 else "#f59e0b" if d >= 50 else "#ef4444"


def _dang_chay_douyin() -> bool:
    return any(edit_job.dang_chay(j) for j in (J_DN, J_TIM, J_LINK))


def _chay(kind, cfg: dict):
    f = edit_job.JOB_DIR / f"{kind}.json"
    edit_job.JOB_DIR.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
    edit_job.chay_ngam(kind + "_x", kind, "x", str(f), env=_env(), flags=_flags())


def _anh_uri(p: str) -> str:
    import base64
    try:
        return "data:image/jpeg;base64," + base64.b64encode(Path(p).read_bytes()).decode()
    except Exception:
        return ""


# =============================== tab Tìm video ===============================
def _douyin_bar():
    tt = douyin.trang_thai()
    c = st.columns([3, 2], vertical_alignment="center")
    if tt.get("dang_nhap"):
        c[0].markdown(f'<span class="ru-pill" style="background:#bbf7d0;color:#14532d">Douyin: đã đăng nhập'
                      f'{" · kiểm tra " + tt["luc"] if tt.get("luc") else ""}</span>', unsafe_allow_html=True)
    else:
        c[0].markdown('<span class="ru-pill" style="background:#fde68a;color:#78350f">Douyin: chưa đăng nhập '
                      '(tìm theo từ khóa cần đăng nhập)</span>', unsafe_allow_html=True)
    if c[1].button("Đăng nhập Douyin (quét mã QR)", icon=":material/qr_code_2:", width="stretch",
                   disabled=_dang_chay_douyin(), key="ru_dn"):
        _chay("reup_dang_nhap", {})
        st.rerun()
    with st.expander("Không có tài khoản Douyin thì làm sao?", icon=":material/help:"):
        st.markdown(
            "- **Tìm theo từ khóa** cần đăng nhập: Douyin bắt giải mã xác nhận với máy chưa đăng nhập. Tài khoản Douyin "
            "đăng ký bằng số điện thoại (nhiều người Việt dùng số Trung Quốc thuê, hoặc nhờ người quen bên đó).\n"
            "- **Không có tài khoản**: dùng ô **Dán link Douyin** bên phải. Lấy link bằng cách: xem video trên web "
            "douyin.com (không cần đăng nhập vẫn xem được trang chủ), hoặc link bạn bè / nhóm Zalo gửi "
            "(dạng `https://v.douyin.com/...`). Tool vẫn tải, dịch, lồng tiếng, che phụ đề bình thường, chỉ không tự đi tìm.\n"
            "- Khi đăng nhập: cửa sổ Chrome mở trang Douyin, bấm **登录** (Đăng nhập) góc phải trên, mở app Douyin trên "
            "điện thoại → biểu tượng quét (góc trên) → quét mã QR. Xong tool tự đóng cửa sổ, lần sau không cần đăng nhập lại.")


def _tim(S):
    c = st.columns(2, gap="large")
    with c[0].container(border=True):
        st.markdown("**Tìm theo từ khóa** (tool tự đổi sang tiếng Trung, đi tìm và chấm điểm)")
        tu = st.text_input("Nội dung cần reup", key="ru_tu", placeholder="vd: bón phân cà phê mùa mưa, trị vàng lá sầu riêng")
        cc = st.columns(2)
        n = cc[0].select_slider("Số video", [10, 20, 30, 40, 60], value=30, key="ru_n")
        gm = cc[1].selectbox("Dài tối đa", [60, 90, 180, 0], index=1, key="ru_gm",
                             format_func=lambda x: "Không giới hạn" if not x else f"{x} giây")
        if st.button("Tìm & chấm điểm", type="primary", icon=":material/travel_explore:", width="stretch",
                     disabled=not tu.strip() or _dang_chay_douyin(), key="ru_tim_b"):
            _chay("reup_tim", {"tu_khoa": tu.strip(), "n": n, "giay_max": gm})
            st.rerun()
    with c[1].container(border=True):
        st.markdown("**Dán link Douyin** (không cần tài khoản, mỗi dòng 1 link)")
        txt = st.text_area("Link", key="ru_links", height=100, label_visibility="collapsed",
                           placeholder="https://v.douyin.com/xxxx/\nhttps://www.douyin.com/video/7xxxxxxxx")
        links = douyin.tach_link(txt)
        lam_luon = st.checkbox("Lấy xong làm luôn", value=True, key="ru_lam_luon")
        if st.button(f"Lấy {len(links)} video" if links else "Lấy video", icon=":material/link:", width="stretch",
                     disabled=not links or _dang_chay_douyin(), key="ru_link_b"):
            _chay("reup_link", {"links": links, "lam_luon": lam_luon})
            st.rerun()
    _job_box(J_DN, "Đăng nhập Douyin")
    _job_box(J_TIM, "Tìm video Douyin")
    _job_box(J_LINK, "Lấy video từ link")
    _ket_qua(S)


def _ket_qua(S):
    try:
        kq = json.loads(reup.TIM_FILE.read_text(encoding="utf-8"))
    except Exception:
        return
    ds = kq.get("video") or []
    if not ds:
        return
    st.markdown(CSS, unsafe_allow_html=True)
    st.subheader(f"Kết quả «{kq.get('tu_khoa')}» · {len(ds)} video")
    st.caption(f"Từ khóa Douyin: {', '.join(kq.get('tu_trung') or [])} · tìm lúc "
               f"{datetime.fromtimestamp(kq.get('luc', 0)):%H:%M %d/%m}. Điểm 100 = tương tác (50) + hợp ngách "
               "nông nghiệp (30) + dễ làm lại (20).")
    c = st.columns([2, 2, 3], vertical_alignment="bottom")
    toi_thieu = c[0].slider("Điểm tối thiểu", 0, 100, 0, 5, key="ru_min")
    xep = c[1].selectbox("Sắp xếp", ["Điểm", "Tăng nhanh", "Mới đăng", "Nhiều thích"], key="ru_xep")
    key_xep = {"Điểm": "diem", "Tăng nhanh": "toc_do", "Mới đăng": "dang_luc", "Nhiều thích": "thich"}[xep]
    ds = sorted([x for x in ds if x.get("diem", 0) >= toi_thieu], key=lambda x: -(x.get(key_xep) or 0))
    da_co = {v["id"] for v in reup.ds_viec()}
    chon = [x for x in ds if st.session_state.get(f"ru_c_{x['id']}")]
    with c[2]:
        b = st.columns(2)
        if b[0].button(f"Đưa {len(chon)} video vào hàng làm", disabled=not chon, width="stretch", key="ru_them"):
            for x in chon:
                reup.them_viec(x)
                st.session_state[f"ru_c_{x['id']}"] = False
            st.toast(f"Đã thêm {len(chon)} video vào Hàng làm")
            st.rerun()
        if b[1].button("Thêm & làm luôn", type="primary", disabled=not chon or edit_job.dang_chay(J_LAM),
                       width="stretch", key="ru_them_lam"):
            for x in chon:
                reup.them_viec(x)
                st.session_state[f"ru_c_{x['id']}"] = False
            _chay("reup_lam", {"ids": [x["id"] for x in chon]})
            st.rerun()
    cols = st.columns(4)
    for i, x in enumerate(ds[:60]):
        d = x.get("diem", 0)
        uri = _anh_uri(x.get("anh_may", "")) if x.get("anh_may") else ""
        tt, ng, de = x.get("diem_tt", 0), x.get("diem_ngach", 0), x.get("diem_de", 0)
        tieu = x.get("tieu_de_vi") or x.get("mo_ta") or "(không có mô tả)"
        with cols[i % 4]:
            st.markdown(
                f'<div class="ru-card"><div class="ru-img" style="background-image:url({uri})">'
                f'<span class="sc" style="background:{_mau_diem(d)}">{d}</span>'
                f'<span class="du">{x.get("giay", 0):.0f}s</span></div><div class="ru-b">'
                f'<div class="ru-t">{tieu[:90]}</div>'
                f'<div class="ru-s">❤ {_so(x.get("thich"))} · 💬 {_so(x.get("binh_luan"))} · ↗ {_so(x.get("chia_se"))}'
                f' · ⭐ {_so(x.get("luu"))} · {_truoc(x.get("dang_luc"))}</div>'
                f'<div class="ru-bar"><i style="width:{tt}%;background:#ec4899"></i><i style="width:{ng}%;'
                f'background:#16a34a"></i><i style="width:{de}%;background:#0ea5e9"></i></div>'
                f'<div class="ru-l">Tương tác {tt:.0f}/50 · Ngách {ng:.0f}/30 · Dễ làm {de:.0f}/20</div>'
                + (f'<div class="ru-l" style="margin-top:3px">{x["ly_do"]}</div>' if x.get("ly_do") else "")
                + '</div></div>', unsafe_allow_html=True)
            cc = st.columns([3, 2], vertical_alignment="center")
            if x["id"] in da_co:
                cc[0].caption("Đã trong hàng làm")
            else:
                cc[0].checkbox("Chọn", key=f"ru_c_{x['id']}")
            cc[1].link_button("Xem", x["url"], width="stretch")


# =============================== tab Hàng làm ===============================
def _hang_lam(S):
    _job_box(J_LAM, "Làm video Reup")
    ds = [v for v in reup.ds_viec() if v.get("trang_thai") != "xong"]
    chay = edit_job.dang_chay(J_LAM)
    if not ds:
        st.info("Chưa có video nào. Vào **Tìm video** chọn video, hoặc dán link Douyin.")
        return
    cho = [v["id"] for v in ds if v.get("trang_thai") in ("cho", "loi") or (v.get("trang_thai") == "dang" and not chay)]
    c = st.columns([2, 2, 3])
    if c[0].button(f"Làm {len(cho)} video đang chờ", type="primary", disabled=not cho or chay, width="stretch",
                   icon=":material/play_arrow:", key="ru_lam_all"):
        _chay("reup_lam", {"ids": cho})
        st.rerun()
    sua = [v["id"] for v in ds if v.get("trang_thai") == "sua"]
    if c[1].button(f"Lồng tiếng & xuất {len(sua)} video đã dịch", disabled=not sua or chay, width="stretch",
                   icon=":material/record_voice_over:", key="ru_xuat_all"):
        _chay("reup_lam", {"ids": sua, "tu_buoc": "long_tieng"})
        st.rerun()
    c[2].caption("Mỗi video 1 phút: tải + dò chữ + nghe + dịch khoảng 1-3 phút, lồng tiếng + xuất 1-2 phút (máy chạy CPU).")
    for v in ds:
        tt = v.get("trang_thai", "cho")
        if tt == "dang" and not chay:  # việc bị tắt giữa chừng (tắt máy, buộc dừng): cho làm lại
            tt = v["trang_thai"] = "cho"
        mau = {"cho": "#64748b", "dang": "#0ea5e9", "sua": "#f59e0b", "loi": "#ef4444"}.get(tt, "#64748b")
        with st.container(border=True):
            r = st.columns([1, 6, 2, 2, 1], vertical_alignment="center")
            a = v.get("nguon", {}).get("anh_may", "")
            if a and Path(a).exists():
                r[0].image(a, width=64)
            r[1].markdown(f"**{v.get('ten', v['id'])[:80]}**  \n"
                          f'<span class="ru-pill" style="background:{mau}22;color:{mau}">{reup.TRANG_THAI.get(tt, tt)}</span>'
                          f' · {v.get("nguon", {}).get("giay", 0):.0f}s · {len(v.get("cau") or [])} câu'
                          + (f" · điểm {v['nguon'].get('diem')}" if v.get("nguon", {}).get("diem") else ""),
                          unsafe_allow_html=True)
            if v.get("loi"):
                r[1].caption("Lỗi: " + v["loi"][:200])
            if tt in ("cho", "loi") and r[2].button("Làm", key=f"ru_l_{v['id']}", disabled=chay, width="stretch"):
                _chay("reup_lam", {"ids": [v["id"]]})
                st.rerun()
            if v.get("cau") and r[3].button("Sửa bản dịch", key=f"ru_s_{v['id']}", width="stretch",
                                             type="primary" if tt == "sua" else "secondary"):
                st.session_state["ru_sua"] = v["id"]
            if r[4].button("", icon=":material/delete:", key=f"ru_x_{v['id']}", disabled=chay and tt == "dang",
                           help="Xóa video này khỏi hàng làm"):
                reup.xoa_viec(v["id"])
                st.rerun()
            if st.session_state.get("ru_sua") == v["id"]:
                _sua_dich(S, v, chay)


def _sua_dich(S, v, chay):
    import pandas as pd
    st.markdown("**Sửa bản dịch** · sửa cột *Tiếng Việt* (lời sẽ đọc + phụ đề). Để trống = bỏ câu đó.")
    df = pd.DataFrame([{"Từ giây": c["bd"], "Đến giây": c["kt"], "Tiếng Trung": c["goc"], "Tiếng Việt": c.get("viet", "")}
                       for c in v["cau"]])
    ed = st.data_editor(df, key=f"ru_ed_{v['id']}", hide_index=True, width="stretch", num_rows="fixed",
                        disabled=["Tiếng Trung"], column_config={
                            "Từ giây": st.column_config.NumberColumn(format="%.1f", width="small"),
                            "Đến giây": st.column_config.NumberColumn(format="%.1f", width="small"),
                            "Tiếng Trung": st.column_config.TextColumn(width="medium"),
                            "Tiếng Việt": st.column_config.TextColumn(width="large")})
    c = st.columns(4)

    def luu():
        vv = reup.doc_viec(v["id"])
        vv["cau"] = [{"bd": float(r["Từ giây"]), "kt": float(r["Đến giây"]), "goc": r["Tiếng Trung"],
                      "viet": str(r["Tiếng Việt"] or "").strip()} for _, r in ed.iterrows()]
        vv["cau"].sort(key=lambda x: x["bd"])
        reup.ghi_viec(vv)
        return vv
    if c[0].button("Lưu", key=f"ru_luu_{v['id']}", width="stretch"):
        luu()
        st.toast("Đã lưu bản dịch")
    if c[1].button("Lồng tiếng & xuất", type="primary", key=f"ru_lx_{v['id']}", disabled=chay, width="stretch"):
        luu()
        st.session_state.pop("ru_sua", None)
        _chay("reup_lam", {"ids": [v["id"]], "tu_buoc": "long_tieng"})
        st.rerun()
    if c[2].button("Dịch lại bằng AI", key=f"ru_dl_{v['id']}", width="stretch", disabled=not reup.co_ai(S)):
        vv = luu()
        with st.spinner("AI đang dịch lại..."):
            reup.dich(vv["cau"], S, chu_de=vv.get("nguon", {}).get("mo_ta", ""), log=st.caption)
        reup.ghi_viec(vv)
        st.session_state.pop(f"ru_ed_{v['id']}", None)
        st.rerun()
    if c[3].button("Đóng", key=f"ru_dong_{v['id']}", width="stretch"):
        st.session_state.pop("ru_sua", None)
        st.rerun()


# =============================== tab Video xong ===============================
def _video_xong(S):
    ds = [v for v in reup.ds_viec() if v.get("trang_thai") == "xong" and v.get("ra")]
    c = st.columns([3, 2])
    c[0].caption(f"{len(ds)} video đã xong · lưu ở {reup.KQ_DIR}")
    if c[1].button("Mở thư mục video", icon=":material/folder_open:", width="stretch", key="ru_mo"):
        reup.KQ_DIR.mkdir(parents=True, exist_ok=True)
        try:
            os.startfile(str(reup.KQ_DIR))  # noqa
        except Exception:
            pass
    if not ds:
        st.info("Chưa có video nào xong.")
        return
    ds.sort(key=lambda v: -v.get("xong_luc", 0))
    cols = st.columns(4)
    for i, v in enumerate(ds[:24]):
        with cols[i % 4].container(border=True):
            if Path(v["ra"]).exists():
                st.video(v["ra"])
            else:
                st.caption("(file đã bị xóa / di chuyển)")
            st.markdown(f"**{v.get('ten', '')[:60]}**")
            st.caption(f"{datetime.fromtimestamp(v.get('xong_luc', 0)):%H:%M %d/%m} · {Path(v['ra']).name}")
            b = st.columns(2)
            if b[0].button("Sửa & làm lại", key=f"ru_ll_{v['id']}", width="stretch"):
                vv = reup.doc_viec(v["id"])
                vv["trang_thai"] = "sua"
                reup.ghi_viec(vv)
                st.session_state["ru_sua"] = v["id"]
                st.toast("Đã chuyển sang Hàng làm để sửa bản dịch")
                st.rerun()
            if b[1].button("Xóa", key=f"ru_xx_{v['id']}", width="stretch"):
                try:
                    Path(v["ra"]).unlink(missing_ok=True)
                except Exception:
                    pass
                reup.xoa_viec(v["id"])
                st.rerun()


# =============================== tab Cài đặt ===============================
@st.cache_data(ttl=3600, show_spinner=False)
def _vbee_all():
    return vbee.danh_sach_giong()


def _w(S, key, wkey, widget, *a, **kw):
    """Ô cài đặt tự lưu vào settings."""
    return widget(*a, key=wkey, on_change=_set, args=(S, key, wkey), **kw)


def _cai_dat(S):
    c = st.columns(2, gap="large")
    with c[0].container(border=True):
        st.markdown("**Chữ Trung trên video gốc**")
        che = {"mo": "Làm mờ", "dai": "Che dải màu", "khong": "Để nguyên"}
        _o_mau("ru_che")
        cur = reup.cai(S, "reup_che")
        _w(S, "reup_che", "ru_che", st.radio, "Cách xử lý", list(che), index=list(che).index(cur),
           format_func=che.get, horizontal=True, label_visibility="collapsed")
        if reup.cai(S, "reup_che") == "dai":
            _w(S, "reup_mau_dai", "ru_mau_dai", st.color_picker, "Màu dải che", reup.cai(S, "reup_mau_dai"))
        st.caption("Tool tự dò chỗ có chữ Trung (phụ đề, tiêu đề cố định) rồi làm mờ / che đúng chỗ đó.")
        st.markdown("**Âm thanh gốc**")
        _w(S, "reup_tieng_goc", "ru_tg", st.slider, "Giữ lại tiếng gốc (%)", 0, 50, int(reup.cai(S, "reup_tieng_goc")), 5,
           help="0 = tắt hẳn tiếng gốc (chỉ còn giọng Việt). 10-20 = nghe nhỏ tiếng động / nhạc gốc phía sau.")
        st.markdown("**Video**")
        cc = st.columns(2)
        _w(S, "reup_phong_to", "ru_pt", cc[0].slider, "Phóng to (%)", 0, 15, int(reup.cai(S, "reup_phong_to")),
           help="Cắt bớt mép video, khác khung hình bản gốc (thường cắt luôn logo Douyin ở góc).")
        _w(S, "reup_lat", "ru_lat", cc[1].toggle, "Lật gương trái ↔ phải", bool(reup.cai(S, "reup_lat")),
           help="Không nên bật nếu video có chữ / nhãn sản phẩm (chữ sẽ bị ngược).")
    with c[1].container(border=True):
        st.markdown("**Phụ đề tiếng Việt**")
        cc = st.columns(2)
        fonts = ["Arial", "Tahoma", "Segoe UI", "Verdana", "Times New Roman"]
        cur = reup.cai(S, "reup_sub_font")
        _w(S, "reup_sub_font", "ru_font", cc[0].selectbox, "Font chữ", fonts, index=fonts.index(cur) if cur in fonts else 0)
        _w(S, "reup_sub_co", "ru_co", cc[1].slider, "Cỡ chữ (% chiều cao)", 2.5, 7.0, float(reup.cai(S, "reup_sub_co")), 0.5)
        vt = {"tu_dong": "Tự động (đúng chỗ phụ đề gốc)", "duoi": "Phía dưới", "giua": "Giữa màn hình"}
        cur = reup.cai(S, "reup_sub_vi_tri")
        _w(S, "reup_sub_vi_tri", "ru_vt", st.selectbox, "Vị trí", list(vt), index=list(vt).index(cur), format_func=vt.get)
        cc = st.columns(2)
        _w(S, "reup_sub_mau", "ru_smau", cc[0].color_picker, "Màu chữ", reup.cai(S, "reup_sub_mau"))
        _w(S, "reup_sub_vien", "ru_svien", cc[1].color_picker, "Màu viền", reup.cai(S, "reup_sub_vien"))
        st.markdown("**Dịch**")
        _w(S, "reup_xung_ho", "ru_xh", st.text_input, "Xưng hô khi dịch", reup.cai(S, "reup_xung_ho"))
        _w(S, "reup_dung_sua", "ru_ds", st.toggle, "Dịch xong dừng lại cho tôi sửa bản dịch", bool(reup.cai(S, "reup_dung_sua")),
           help="Tắt: tool làm thẳng tới video xong (nhanh, nhưng không kiểm tra được bản dịch).")
        if not reup.co_ai(S):
            st.warning("Chưa có API key Claude / Gemini (Ban quản lý vườn → Cài đặt): tool dịch bằng Google Dịch, "
                       "chấm điểm theo từ khóa (kém chính xác hơn).")
    _giong(S)


def _giong(S):
    with st.container(border=True):
        st.markdown("**Giọng lồng tiếng**")
        ten = {"vbee": "Vbee (trả phí)", "eleven": "ElevenLabs (trả phí)", "omnivoice": "Giọng của tôi",
               "mien_phi": "Miễn phí (Microsoft)"}
        _o_mau("ru_eng")
        cur = reup.cai(S, "reup_engine")
        eng = _w(S, "reup_engine", "ru_eng", st.radio, "Giọng", list(ten), index=list(ten).index(cur) if cur in ten else 0,
                 format_func=ten.get, horizontal=True, label_visibility="collapsed")
        c = st.columns([3, 1, 2], vertical_alignment="bottom")
        if eng == "vbee":
            voices = dict(vbee.VOICES)
            voices.update(S.get("vbee_voices_extra") or {})
            voices.update(_vbee_all())
            cur = S.get("reup_vbee_voice") or S.get("vbee_voice") or vbee.DEFAULT_VOICE
            voices.setdefault(cur, cur)
            ks = sorted(voices, key=lambda k: (k not in vbee.VOICES, voices[k]))
            _w(S, "reup_vbee_voice", "ru_vv", c[0].selectbox, f"Giọng Vbee ({len(ks)} giọng)", ks, index=ks.index(cur),
               format_func=lambda k: voices[k])
            with st.popover("Không thấy giọng (vd Thu Huyền)? Thêm theo mã"):
                st.caption("Một số giọng trên studio Vbee (giọng cao cấp, giọng riêng) không có trong danh sách công "
                           "khai. Vào studio.vbee.vn, chọn giọng, chép **mã giọng** (voice code) dán vào đây.")
                code = st.text_input("Mã giọng", key="ru_new_code")
                nm = st.text_input("Tên hiển thị", key="ru_new_name", placeholder="Thu Huyền")
                if st.button("Thêm", disabled=not code.strip(), key="ru_new_b"):
                    ex = S.get("vbee_voices_extra") or {}
                    ex[code.strip()] = nm.strip() or code.strip()
                    S["vbee_voices_extra"] = ex
                    S["reup_vbee_voice"] = code.strip()
                    save_settings(S)
                    st.rerun()
        elif eng == "mien_phi":
            ks = list(giong.FREE_VOICES)
            cur = S.get("reup_free_voice") or ks[0]
            _w(S, "reup_free_voice", "ru_fv", c[0].selectbox, "Giọng miễn phí", ks, index=ks.index(cur) if cur in ks else 0,
               format_func=giong.FREE_VOICES.get)
        elif eng == "eleven":
            c[0].caption("Dùng giọng ElevenLabs đã chọn ở Xưởng Dựng Phim → Giọng đọc.")
        else:
            c[0].caption("Dùng giọng của tôi (OmniVoice) đã cài ở Xưởng Dựng Phim. Máy không chạy được thì tự chuyển Vbee.")
        _w(S, "reup_toc_do", "ru_td", c[1].number_input, "Tốc độ", 0.7, 1.6, float(reup.cai(S, "reup_toc_do")), 0.05)
        if c[2].button("Nghe thử", icon=":material/volume_up:", width="stretch", key="ru_thu"):
            from . import edit_video
            out = Path(tempfile.gettempdir()) / f"sonix_reup_thu_{int(time.time())}.mp3"
            with st.spinner("Đang đọc thử..."):
                try:
                    edit_video.tao_giong("Dạ em chào bác, mùa mưa này bác nhớ bón phân cho cà phê đúng cách nha.",
                                         out, reup._S_giong(S), log=lambda m: None)
                    st.audio(str(out))
                except Exception as e:
                    st.error(str(e)[:300])


# =============================== khu Xưởng Reup ===============================
def render(S):
    st.markdown(CSS, unsafe_allow_html=True)
    _douyin_bar()
    st.caption("Lưu ý: TikTok hạn chế video «không nguyên bản» (chỉ đăng lại của người khác). Video reup nên có giọng "
               "Việt, phụ đề Việt, và bác thêm góc nhìn / sản phẩm của mình để kênh an toàn.")
    t = st.tabs(["Tìm video", "Hàng làm", "Video xong", "Giọng & phụ đề"], key="tab_reup", on_change="rerun")
    for tab, ham in zip(t, (_tim, _hang_lam, _video_xong, _cai_dat)):
        if getattr(tab, "open", True) is not False:  # chỉ dựng tab đang mở cho nhẹ máy
            with tab:
                ham(S)
