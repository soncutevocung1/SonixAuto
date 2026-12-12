"""Giao diện Kho video chung: chọn video, tích nơi đăng (Shopee, YouTube, Trang, FB cá nhân), xem đã lên đâu."""
import time

import streamlit as st

from . import kho
from .config import save_settings

NHOM = {"cho": "⏳", "xong": "✅", "loi": "❌", "mat": "🗑"}
LOC = {"tat_ca": "Tất cả", "chua": "Chưa gửi đi đâu", "dang": "Đang đăng", "xong": "Đã đăng hết", "loi": "Có lỗi"}


def _trang_thai_video(d) -> str:
    jobs = [j for j in (d or {}).values() if j]
    if not jobs:
        return "chua"
    nh = [kho.tinh_trang(j)[0] for j in jobs]
    if "loi" in nh:
        return "loi"
    return "xong" if all(n == "xong" for n in nh) else "dang"


def _o(job) -> str:
    if job is None:
        return ""
    g, chu = kho.tinh_trang(job)
    return f"{NHOM[g]} {chu}"


def render(S):
    from .vq_ui import _open_folder, _spawn
    if not S.get("root_folder"):
        st.warning("Chưa chọn thư mục gốc video (Ban quản lý vườn → Cài đặt).")
        return
    kho.tao(S)
    try:
        n_don = kho.don(S)
        if n_don:
            st.toast(f"Đã chuyển {n_don} video đăng xong hết sang ĐÃ ĐĂNG HẾT")
    except Exception:
        pass
    items = kho.quet(S)
    dich = kho.dich_tat_ca()
    noi = kho.noi_dang(S)
    tt = {it["vid"]: _trang_thai_video(dich.get(it["vid"])) for it in items}
    c = st.columns(4)
    c[0].metric("Video trong kho", len(items))
    c[1].metric("Chưa gửi đi đâu", sum(v == "chua" for v in tt.values()))
    c[2].metric("Đang đăng", sum(v in ("dang", "loi") for v in tt.values()))
    c[3].metric("Đã đăng hết", sum(v == "xong" for v in tt.values()))
    t1, t2, t3 = st.tabs(["📦 Video trong kho", "📂 Nguồn video", "❓ Cách dùng"])
    with t1:
        _tab_video(S, items, dich, noi, tt, _spawn)
    with t2:
        _tab_nguon(S, items, _open_folder)
    with t3:
        st.markdown(f"""
- **1 file video, đăng nhiều nơi, không chép ra.** Video Xưởng Reup (thư mục REUP DOUYIN) tự có trong kho.
  Video khác bỏ vào `{kho.goc(S)}` (XƯỞNG DỰNG VIDEO, NGUỒN KHÁC) hoặc chọn kênh TikTok làm nguồn ở tab **Nguồn video**.
- Tích video → chọn nơi đăng → **Đưa vào hàng chờ**. Mỗi nơi có việc riêng trong tab của nó (Vườn Shopee, Vườn YouTube,
  Trang, Facebook cá nhân): AI viết nội dung hợp nền tảng, bác duyệt và hẹn giờ như thường.
- Đăng xong 1 nơi, video **vẫn nằm yên** cho nơi khác. Khi **mọi nơi đã chọn** đều đăng/hẹn xong, video của kho tự sang
  `ĐÃ ĐĂNG HẾT` (vẫn hiện trong kho, sau này mở giỏ hàng nền tảng mới vẫn chọn đăng thêm được).
- Video của kênh TikTok **không bị chuyển đi** (TikTok tự quản lý thư mục của nó). Kênh TikTok chuyển file sang ĐÃ UP thì
  tool tự tìm lại theo tên và dung lượng.
- Video chỉ đăng 1 nơi: cứ bỏ vào thư mục **CHƯA UP** riêng của tài khoản đó như trước, không có gì thay đổi.
""")


def _tab_video(S, items, dich, noi, tt, spawn):
    import pandas as pd
    if not items:
        st.info(f"Kho chưa có video. Bỏ video vào `{kho.goc(S)}` hoặc chọn kênh TikTok làm nguồn ở tab Nguồn video.")
        return
    f = st.columns([2.2, 3, 2])
    loc = f[0].selectbox("Xem", list(LOC), format_func=lambda x: LOC[x], key="kho_loc")
    nguons = sorted({it["nguon"] for it in items})
    chon_ng = f[1].multiselect("Nguồn", nguons, key="kho_ng", placeholder="Mọi nguồn")
    tim = f[2].text_input("Tìm tên file", key="kho_tim").strip().lower()
    ds = [it for it in items if (loc == "tat_ca" or tt[it["vid"]] == loc)
          and (not chon_ng or it["nguon"] in chon_ng) and (not tim or tim in it["name"].lower())]
    st.caption(f"{len(ds)} video · mới nhất trước. Mỗi cột bên phải là 1 nơi đăng: ⏳ đang chờ · ✅ đã đăng/đã hẹn · "
               "❌ lỗi · trống = chưa gửi.")
    if not ds:
        return
    toi_da = 300
    if len(ds) > toi_da:
        st.caption(f"Hiện {toi_da} video đầu (lọc thêm để thấy video khác).")
        ds = ds[:toi_da]
    cot = [(pf, name, nhan) for pf, name, nhan in noi]
    rows = []
    for it in ds:
        d = dich.get(it["vid"], {})
        r = {"Chọn": False, "Video": it["name"], "Nguồn": it["nguon"],
             "Ngày": time.strftime("%d/%m %H:%M", time.localtime(it["mtime"])),
             "MB": round(it["size"] / 1048576, 1)}
        for pf, name, nhan in cot:
            r[nhan] = _o(d.get((pf, name))) if (pf, name) in d else ""
        rows.append(r)
    df = pd.DataFrame(rows, index=[it["vid"] for it in ds])
    tat = st.checkbox("Chọn hết video đang hiện", key="kho_tat")
    if tat:
        df["Chọn"] = True
    ed = st.data_editor(df, hide_index=True, width="stretch", height=min(560, 38 + 35 * len(df)),
                        disabled=[c_ for c_ in df.columns if c_ != "Chọn"], key=f"kho_ed_{loc}_{len(df)}_{tat}",
                        column_config={"Chọn": st.column_config.CheckboxColumn(width="small"),
                                       "MB": st.column_config.NumberColumn(format="%.1f", width="small")})
    chon = [it for it in ds if bool(ed.loc[it["vid"], "Chọn"])]
    if len(chon) == 1:
        with st.expander(f"Xem video {chon[0]['name']}"):
            st.video(chon[0]["path"])
            st.caption(chon[0]["path"])
    if not noi:
        st.warning("Chưa có nơi đăng nào: thêm tài khoản ở Vườn Shopee / Vườn YouTube, hoặc mở tab Reels của Trang / "
                   "nick Facebook một lần.")
        return
    nhan_of = {nhan: (pf, name) for pf, name, nhan in noi}
    with st.container(border=True):
        dd = st.multiselect(f"Đăng {len(chon)} video đã chọn lên", list(nhan_of), key="kho_dich",
                            placeholder="Chọn 1 hoặc nhiều nơi")
        b = st.columns([2, 2, 3])
        if b[0].button(f"📤 Đưa vào hàng chờ ({len(chon)} video × {len(dd)} nơi)", type="primary",
                       disabled=not (chon and dd), width="stretch"):
            dich_ = [nhan_of[x] for x in dd]
            n = kho.gui(S, chon, dich_)
            for pf, name in {(p, nm) for p, nm in dich_ if p != "facebook"}:
                spawn(["--vq", f"ai:{pf}:{name}"])  # AI viết nội dung riêng cho từng nền tảng
            st.success(f"Đã đưa {n} việc vào hàng chờ (nơi nào đã gửi rồi thì bỏ qua). AI đang viết nội dung, "
                       "bác vào tab Duyệt & xác nhận của từng nơi để duyệt và hẹn giờ.")
            time.sleep(1.2)
            st.rerun()
        if b[1].button("Bỏ nơi đăng đã chọn", disabled=not (chon and dd), width="stretch",
                       help="Chỉ bỏ được nơi chưa đăng/chưa hẹn. Video vẫn nằm trong kho."):
            ok = bad = 0
            for it in chon:
                for x in dd:
                    pf, name = nhan_of[x]
                    if (pf, name) in dich.get(it["vid"], {}):
                        if kho.bo(it["vid"], pf, name):
                            ok += 1
                        else:
                            bad += 1
            st.toast(f"Đã bỏ {ok} nơi" + (f" · {bad} nơi đã đăng/hẹn nên giữ nguyên" if bad else ""))
            time.sleep(1)
            st.rerun()
        b[2].caption("Mỗi nơi đăng vẫn duyệt, hẹn giờ ở tab của nó. Tab Facebook (Trang có mã) tự phân tích như cũ.")


def _tab_nguon(S, items, open_folder):
    from . import channels
    dem = {}
    for it in items:
        dem[it["nguon"]] = dem.get(it["nguon"], 0) + 1
    st.markdown("**Nguồn video của kho** · 📦 của kho: đăng xong hết thì tool chuyển sang ĐÃ ĐĂNG HẾT · "
                "🔗 nguồn ngoài: file để nguyên chỗ (Xưởng Reup, kênh TikTok tự quản lý thư mục của nó)")
    for nhan, d, cua_kho in kho.nguon(S):
        r = st.columns([3, 5, 1.2], vertical_alignment="center")
        r[0].markdown(f"{'📦' if cua_kho else '🔗'} **{nhan}** · {dem.get(nhan, 0)} video")
        r[1].caption(str(d))
        if r[2].button("Mở", key=f"kho_mo_{d}", width="stretch"):
            open_folder(d)
    st.divider()
    st.markdown("**Kênh TikTok làm nguồn** (video CHƯA UP + ĐÃ UP của kênh hiện trong kho, file để nguyên chỗ cũ)")
    kenhs = [c_["name"] for c_ in S.get("channels", []) if c_.get("enabled", True)]
    cu_chon = [k for k in (S.get("kho_tiktok") or []) if k in kenhs]
    moi = st.pills("Chọn kênh", kenhs, selection_mode="multi", default=cu_chon, key="kho_tt")
    if sorted(moi or []) != sorted(cu_chon):
        S["kho_tiktok"] = list(moi or [])
        save_settings(S)
        st.rerun()
    st.caption("Ví dụ chọn **Sơn Phân Thuốc** và **Phân Bón Cà Phê**: video Xưởng Dựng video xuất vào kênh, và video đã đăng "
               "TikTok, đều đăng thêm được lên Shopee, YouTube, Facebook từ kho.")
    if cu_chon:
        st.caption("Thư mục kênh: " + " · ".join(str(channels.channel_dir(S["root_folder"], k)) for k in cu_chon))
