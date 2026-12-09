"""Giao diện làm tự động: tab Edit Video > Tự động (lịch DỰNG theo phong cách) và tab TikTok > Tự động (luật ĐĂNG:
chia giỏ NDTC / KTNNTC, sản phẩm cụ thể, nhạc, âm gốc, lịch đăng). Khung Trạng thái dùng chung."""
import copy
import html
import time
from datetime import date, datetime, timedelta
from datetime import time as dtime
from pathlib import Path

import streamlit as st

from . import edit_job, kich_ban, tu_dong
from . import products as prod
from .config import save_settings

VIS = {"public": "Mọi người", "friends": "Bạn bè", "private": "Chỉ mình tôi (đăng thử)"}
DISC = {"own_brand": "Thương hiệu của bạn", "branded": "Nội dung định hướng thương hiệu", "none": "Không khai báo"}
MAU_SHOP = ["#f59e0b,#ef4444", "#2563eb,#06b6d4"]


def _gio(s, mac):
    try:
        h, m = map(int, str(s).split(":"))
        return dtime(h, m)
    except Exception:
        return mac


def _the(text, mau, nho=False):
    pad = "4px 10px" if nho else "6px 12px"
    return (f"<span style='display:inline-block;padding:{pad};margin:2px 4px 2px 0;border-radius:12px;font-weight:700;"
            f"color:#fff;background:linear-gradient(135deg,{mau});font-size:{'12px' if nho else '14px'}'>"
            f"{html.escape(text)}</span>")


def _ngay_gio(s):
    """'2026-12-08 21:00' -> '21:00 · 08/12'."""
    try:
        d = datetime.strptime(s, tu_dong.FMT)
        return d.strftime("%H:%M · %d/%m")
    except Exception:
        return s or ""


# ------------------------------- trạng thái (dùng chung) -------------------------------
def trang_thai(S, kenh=""):
    ls = tu_dong.lich_su()
    dang = tu_dong.dang_dung()
    with st.container(border=True):
        st.markdown("**Trạng thái làm tự động**")
        that = [r for r in ls if not r.get("bo_qua") and (not kenh or r.get("kenh") == kenh)]
        if not that:
            st.caption("Chưa chạy lần nào. Bật lịch dựng ở tab Edit Video → Tự động (hoặc bấm Dựng ngay).")
        else:
            r = that[-1]
            buoc = [("Bắt đầu dựng", r.get("bat_dau"), ""),
                    ("Dựng xong", r.get("dung_xong"), f"{r.get('so_dung', 0)}/{r.get('so_muon', '?')} video"
                     if r.get("dung_xong") else ("đang dựng..." if dang else "")),
                    ("Đã lên TikTok hẹn giờ", r.get("dang_xong"),
                     "" if r.get("dang_xong") or not r.get("dung_xong") else
                     f"còn {tu_dong.con_chua_len(r.get('kenh', ''))} video..."),
                    ("Tắt máy", r.get("tat_may") if r.get("tat_may_bat") else "không bật", "")]
            o = []
            for i, (ten, luc, phu) in enumerate(buoc):
                xong = bool(luc) and luc != "không bật"
                mau = "linear-gradient(135deg,#16a34a,#22c55e)" if xong else (
                    "linear-gradient(135deg,#475569,#64748b)" if luc != "không bật" else "rgba(100,116,139,.25)")
                o.append(f"<div style='flex:1;min-width:170px;padding:12px 14px;border-radius:16px;background:{mau};"
                         f"color:#fff'><div style='font-size:12px;opacity:.9'>{i + 1}. {ten}</div>"
                         f"<div style='font-size:20px;font-weight:800;font-family:Montserrat,sans-serif'>"
                         f"{html.escape(_ngay_gio(luc) if xong else ('—' if not luc else luc))}</div>"
                         f"<div style='font-size:12px'>{html.escape(phu)}</div></div>")
            st.markdown(f"<div style='display:flex;gap:10px;flex-wrap:wrap'>{''.join(o)}</div>",
                        unsafe_allow_html=True)
            st.caption(f"Phong cách **{r.get('pc', '')}** · kênh **{r.get('kenh', '')}**"
                       + (f" · {r['ghi_chu']}" if r.get("ghi_chu") else ""))
        if kenh:
            tk = tu_dong.thong_ke(kenh)
            m = st.columns(3)
            m[0].metric("Đang phân tích / chờ xếp", tk["dang_phan_tich"])
            m[1].metric("Chờ tải lên TikTok", tk["cho_dang"])
            m[2].metric("Đã hẹn giờ / đã đăng", tk["da_hen"])
            if tk["shop"]:
                st.markdown("".join(_the(f"{tu_dong.ten_ngan(s)}: {n} video", MAU_SHOP[i % 2])
                                    for i, (s, n) in enumerate(sorted(tk["shop"].items()))), unsafe_allow_html=True)
        if ls:
            with st.expander("Các lần chạy trước"):
                st.dataframe([{"Ngày": r.get("ngay", ""), "Phong cách": r.get("pc", ""),
                               "Bắt đầu": _ngay_gio(r.get("bat_dau", "")), "Dựng xong": _ngay_gio(r.get("dung_xong", "")),
                               "Số video": f"{r.get('so_dung', '')}/{r.get('so_muon', '')}" if r.get("so_muon") else "",
                               "Lên TikTok xong": _ngay_gio(r.get("dang_xong", "")),
                               "Tắt máy": _ngay_gio(r.get("tat_may", "")) if r.get("tat_may_bat") else "",
                               "Ghi chú": r.get("ghi_chu", "")} for r in reversed(ls[-15:])],
                             hide_index=True, width="stretch")


def _hang_doi(S):
    """Hàng đợi hôm nay: đang chạy -> chờ tới lượt -> còn hẹn -> đã xong. Ước giờ xong nối tiếp nhau."""
    now = datetime.now()
    td = tu_dong.tien_do()
    rows = []
    moc = now
    if td:
        moc = tu_dong.du_kien_xong(td, now)
        rows.append({"Kênh": td.get("kenh", ""), "Phong cách": td.get("pc", ""),
                     "Trạng thái": f"▶ ĐANG CHẠY {td.get('xong', 0)}/{td.get('tong', '?')} video",
                     "Bắt đầu": _ngay_gio(td.get("bat_dau", "")), "Dự kiến xong": moc.strftime("%H:%M")})
    cho = [x for x in tu_dong.lenh_toi_han(S, now) if not td or x[1] != td.get("kenh")]
    sap = tu_dong.lenh_sap_toi(S, now)
    for hen, kenh, c, kieu in cho + sap:
        bd = max(moc, hen)
        n = sum(int(v) for v in c["sp"].values())
        xong = bd + timedelta(minutes=n * tu_dong.phut_moi_video(c["pc"]))
        ten_hen = ("1 lần " if kieu == "1lan" else "mỗi ngày ") + hen.strftime("%H:%M")
        if hen <= now:
            tt = "⏳ CHỜ tới lượt" + (f" (sau {td.get('kenh')})" if td else "") + (
                " · giờ hẹn đã qua → làm ngay khi rảnh" if (now - hen).total_seconds() > 300 else "")
        else:
            tt = f"🕐 Hẹn {ten_hen}"
        rows.append({"Kênh": kenh, "Phong cách": c["pc"], "Trạng thái": tt + f" · {n} video",
                     "Bắt đầu": "~" + bd.strftime("%H:%M"), "Dự kiến xong": "~" + xong.strftime("%H:%M")})
        moc = xong
    hom_nay = now.strftime("%Y-%m-%d")
    for r in tu_dong.lich_su():
        if r.get("ngay") != hom_nay or (td and r.get("kenh") == td.get("kenh") and not r.get("dung_xong")):
            continue
        if r.get("bo_qua"):
            tt = "⏭ " + (r.get("ghi_chu") or "bỏ qua")
        elif r.get("dung_xong"):
            tt = f"✔ XONG {r.get('so_dung', 0)}/{r.get('so_muon', '?')} video"
        else:
            tt = "✖ dừng giữa chừng"
        rows.append({"Kênh": r.get("kenh", ""), "Phong cách": r.get("pc", ""), "Trạng thái": tt,
                     "Bắt đầu": _ngay_gio(r.get("bat_dau", "")), "Dự kiến xong": _ngay_gio(r.get("dung_xong", ""))})
    return td, moc, rows


@st.fragment(run_every=10)
def bo_dung(S):
    """Khung trên cùng: bộ dựng đang trống / đang chạy (kênh nào, tới đâu, khi nào xong) + hàng đợi hôm nay."""
    from .config import load_settings
    S = load_settings()  # đọc lại: bộ đăng chạy nền có thể vừa xoá hẹn / ghi lần chạy
    td, moc, rows = _hang_doi(S)
    with st.container(border=True):
        if td:
            tong = int(td.get("tong") or 0)
            xong = int(td.get("xong") or 0)
            st.markdown(_the("▶ ĐANG CHẠY", "#16a34a,#22c55e") + _the(f"{td.get('kenh', '')} · {td.get('pc', '')}",
                                                                       "#0d9488,#22c55e")
                        + _the(f"{xong}/{tong} video", "#7c3aed,#db2777")
                        + _the(f"dự kiến xong ~{moc.strftime('%H:%M')}", "#2563eb,#06b6d4"), unsafe_allow_html=True)
            st.progress(min(1.0, xong / tong) if tong else 0.0,
                        text=f"Đang làm: {_ten_nhom(td.get('dang_sp', ''))}" if td.get("dang_sp") else None)
        else:
            cho = tu_dong.lenh_toi_han(S)
            sap = tu_dong.lenh_sap_toi(S)
            if cho:
                st.markdown(_the("⏳ SẮP CHẠY", "#f59e0b,#ef4444") + _the(f"{cho[0][1]} (trong vòng 1 phút)",
                                                                          "#0d9488,#22c55e"), unsafe_allow_html=True)
            else:
                st.markdown(_the("⏸ ĐANG TRỐNG", "#475569,#64748b") + (
                    _the(f"lệnh tới: {sap[0][1]} lúc {sap[0][0].strftime('%H:%M')}", "#2563eb,#06b6d4") if sap
                    else _the("hôm nay không còn lệnh nào", "#475569,#6366f1")), unsafe_allow_html=True)
        if rows:
            st.dataframe(rows, hide_index=True, width="stretch")
        st.caption(f"Mỗi lần chỉ dựng 1 kênh (CapCut dùng chung): lệnh trùng giờ thì xếp hàng, kênh trước xong mới tới "
                   f"kênh sau. Giờ hẹn đã qua mà hôm nay chưa làm thì làm ngay. Tối đa {tu_dong.TOI_DA_KENH} kênh / ngày.")


def trang_thai_dung():
    """Các lần dựng trước."""
    ls = [r for r in tu_dong.lich_su() if not r.get("bo_qua")]
    if not ls:
        return
    with st.expander("Các lần dựng trước"):
        st.dataframe([{"Ngày": x.get("ngay", ""), "Kênh": x.get("kenh", ""), "Phong cách": x.get("pc", ""),
                       "Bắt đầu": _ngay_gio(x.get("bat_dau", "")), "Dựng xong": _ngay_gio(x.get("dung_xong", "")),
                       "Số video": f"{x.get('so_dung', '')}/{x.get('so_muon', '')}" if x.get("so_muon") else "",
                       "Ghi chú": x.get("ghi_chu", "")} for x in reversed(ls[-20:])],
                     hide_index=True, width="stretch")


def _ap_goi_y(S, kenh, k, moi_sp):
    c = tu_dong.cai_lenh(S, kenh)
    sp = {**c["sp"], **moi_sp}
    tu_dong.luu_lenh(S, kenh, {**c, "sp": {a: n for a, n in sp.items() if n}})
    for a in moi_sp:  # bỏ giá trị cũ của ô nhập -> ô hiện lại theo cài đặt vừa lưu
        st.session_state.pop(f"{k}_sp_{a}", None)


def _goi_y_dung(S, kenh, k):
    """Gợi ý số video cần dựng (theo lịch đăng: ngày đầu tiên còn thiếu) + nút áp dụng."""
    if not kenh:
        return
    try:
        b = tu_dong.bang_lich(S, kenh)
    except Exception:
        return
    if not b["goi_y"]:
        st.success("Lịch đăng các ngày đã xếp đều đủ video theo bảng chia: lần dựng tới chỉ cần dựng cho ngày sau đó.")
        return
    nhoms = {tu_dong.ho(a) for a, _ in b["quota"]}
    moi = {h: int(b["goi_y"].get(h, 0)) for h in nhoms if h in kich_ban.SAN_PHAM}
    d = b["ngay_goi_y"]
    ten_d = ("ngày mai " if d == date.today() + timedelta(days=1) else "") + d.strftime("%d/%m")
    with st.container(border=True):
        x = st.columns([4, 1.3], vertical_alignment="center")
        x[0].markdown(f"💡 **Gợi ý cho {kenh}** (để đủ lịch đăng **{ten_d}**, ngày đầu tiên còn thiếu): "
                      + ", ".join(f"**{n} {_ten_nhom(h)}**" for h, n in moi.items() if n)
                      + (" · " + ", ".join(f"{_ten_nhom(h)} 0 (đã đủ)" for h, n in moi.items() if not n)
                         if any(not n for n in moi.values()) else "") + ".")
        x[1].button("Áp dụng gợi ý", key=f"{k}_ap", type="primary", width="stretch", on_click=_ap_goi_y,
                    args=(S, kenh, k, moi), help="Đặt số video mỗi sản phẩm bên dưới theo gợi ý (sản phẩm đã đủ = 0)")


def _ten_nhom(h):
    return (kich_ban.SAN_PHAM.get(h) or {}).get("ten", h)


def lich_dang(S, kenh):
    """TikTok > Tự động: lịch đăng chi tiết từng ngày, đủ / thiếu từng sản phẩm, video còn lại."""
    if not kenh:
        return
    b = tu_dong.bang_lich(S, kenh)
    ten_sp = {it["key"]: it.get("name") or it["key"] for it in S.get("items", [])}
    with st.container(border=True):
        st.markdown("**Lịch đăng tự động**")
        m = st.columns(4)
        m[0].metric("Đang hẹn giờ trên TikTok", f"{b['hen']}/{b['tran']}",
                    help="TikTok giới hạn ~50 video hẹn giờ mỗi kênh: app giữ tối đa số này, video tới giờ đăng "
                         "xong thì tải tiếp")
        mai = date.today() + timedelta(days=1)
        m[1].metric("Chờ tải lên (hôm nay + mai)", sum(r["cho"] for r in b["dong"] if not r["chi_app"]))
        m[2].metric("Lịch sẵn trong app", sum(r["cho"] for r in b["dong"] if r["chi_app"]),
                    help="Video đã xếp ngày (từ ngày kia trở đi) nhưng CHƯA đưa lên TikTok: tới ngày trước đó app "
                         "mới tải lên")
        m[3].metric("Đang phân tích", b["dang_phan_tich"])
        nhoms = []
        for (k, _sh) in b["quota"]:
            if tu_dong.ho(k) not in nhoms:
                nhoms.append(tu_dong.ho(k))
        for r in b["dong"]:
            for h in r["nhom"]:
                if h not in nhoms:
                    nhoms.append(h)
        rows = []
        for r in b["dong"]:
            d = r["ngay"]
            ten_ngay = ("Hôm nay " if d == date.today() else "Ngày mai " if d == mai else "") + d.strftime("%d/%m")
            row = {"Ngày": ten_ngay, "Số video": f"{r['tong']}/{r['can']}" + (" ✔" if r["tong"] >= r["can"] else "")}
            for h in nhoms:
                a, c = r["nhom"].get(h, (0, 0))
                row[_ten_nhom(h)] = f"{a}/{c}" + (" ✔" if c and a >= c else "")
            row["Đã lên TikTok"] = r["len"]
            row["Chờ tải lên"] = r["cho"]
            row["Thiếu"] = ", ".join(f"{ten_sp.get(k, k)} {tu_dong.ten_ngan(sh)} {n}" for (k, sh), n in r["thieu"].items())
            row["Dư"] = ", ".join(f"{ten_sp.get(k, k)} {tu_dong.ten_ngan(sh)} {n}" for (k, sh), n in r["du"].items())
            row["Ghi chú"] = "chỉ lịch trong app, chưa lên TikTok" if r["chi_app"] and r["tong"] else ""
            rows.append(row)
        st.dataframe(rows, hide_index=True, width="stretch")
        if b["goi_y"]:
            d = b["ngay_goi_y"]
            ten_d = ("ngày mai " if d == mai else "") + d.strftime("%d/%m")
            st.warning(f"Lần dựng tới nên dựng để đủ **{ten_d}** (ngày đầu tiên còn thiếu): " + ", ".join(
                f"**{n} {_ten_nhom(h)}**" for h, n in b["goi_y"].items()) + ". Sửa số video ở Edit Video → Tự động"
                " (sản phẩm còn đủ thì để 0).")
        else:
            st.success("Các ngày đã xếp đều đủ video theo bảng chia.")
        if b["duyet_tay"]:
            st.error(f"{len(b['duyet_tay'])} video tự động cần bác duyệt tay (nhận sai sản phẩm / không có giỏ): "
                     "xem ở Hàng chờ.")
            st.dataframe([{"#": j["id"], "Video": Path(j["video_path"]).name,
                           "Lý do": (j.get("ai_note") or "").split(". ")[0]} for j in b["duyet_tay"][:20]],
                         hide_index=True, width="stretch")
        if b["con_thu_muc"]:
            st.info(f"CHƯA UP còn **{len(b['con_thu_muc'])} video** chưa đưa vào đăng tự động (bấm nút ĐĂNG TỰ ĐỘNG "
                    "ở trên để app nhận sản phẩm, gắn giỏ, xếp lịch).")


# ------------------------------- tab Edit Video > Tự động -------------------------------
def _mo_ta_lich(c):
    o = []
    if c.get("bat"):
        o.append(f"mỗi ngày {c['gio_dung']}")
    if c.get("mot_lan"):
        o.append(f"1 lần {c['mot_lan'][11:]} {c['mot_lan'][8:10]}/{c['mot_lan'][5:7]}")
    return " + ".join(o) or "chưa lên lịch"


def tab_dung(S):
    """Lệnh DỰNG tự động theo kênh (tối đa 5 kênh): mỗi kênh 1 lệnh (phong cách, giờ, số video, khuôn, nhạc, tắt máy)."""
    from . import edit_video, phong_cach
    bo_dung(S)
    kenhs = [x["name"] for x in S.get("channels", []) if x.get("enabled", True)]
    lenh = tu_dong.ds_lenh(S)
    if lenh:
        st.markdown("Lệnh đã cài: " + "".join(
            _the(f"{kk} · {cc['pc']} · {_mo_ta_lich(cc)}",
                 "#16a34a,#22c55e" if (cc.get("bat") or cc.get("mot_lan")) else "#475569,#64748b", nho=True)
            for kk, cc in lenh.items()), unsafe_allow_html=True)
    nho = st.session_state.get("tdd_kenh") or (next(iter(lenh)) if lenh else "")
    kenh = st.selectbox(f"Cài lệnh cho kênh ({len(lenh)}/{tu_dong.TOI_DA_KENH} kênh có lệnh)", [""] + kenhs,
                        index=([""] + kenhs).index(nho) if nho in kenhs else 0,
                        format_func=lambda x: (x + ("  ✔ đã có lệnh" if x in lenh else "")) if x else "Chọn kênh",
                        key="tdd_kenh", help="Mỗi kênh 1 lệnh riêng, cài 1 lần là nhớ. Tối đa "
                        f"{tu_dong.TOI_DA_KENH} kênh. Tới giờ app tự dựng rồi tự đăng vào đúng kênh đó.")
    if not kenh:
        trang_thai_dung()
        return
    if kenh not in lenh and len(lenh) >= tu_dong.TOI_DA_KENH:
        st.error(f"Đã đủ {tu_dong.TOI_DA_KENH} kênh có lệnh. Xoá lệnh 1 kênh khác trước rồi mới cài cho {kenh}.")
        trang_thai_dung()
        return
    c = tu_dong.cai_lenh(S, kenh)
    ds_pc = sorted(set(phong_cach.MAC_DINH) | set(phong_cach.doc_tat_ca()) | set(phong_cach.ds_mau(S)))
    k = f"tdd_{kenh}"
    _goi_y_dung(S, kenh, k)
    with st.container(border=True):
        st.markdown(f"**Lệnh dựng cho {kenh}** (tự lưu, dùng chung cho Lên lịch, Hẹn 1 lần và Làm ngay)")
        h = st.columns([1.6, 1, 1.2], vertical_alignment="bottom")
        pc = h[0].selectbox("Phong cách dựng", ds_pc, index=ds_pc.index(c["pc"]) if c["pc"] in ds_pc else 0,
                            key=f"{k}_pc")
        quy = phong_cach.bo(pc)["quy_trinh"]
        xoay_pc = quy == "xoay_minh_hoa"
        gio = h[1].time_input("Giờ dựng mỗi ngày", _gio(c.get("gio_dung"), dtime(21, 0)), step=300, key=f"{k}_gio")
        tat = h[2].toggle("Tự tắt máy khi xong", bool(c.get("tat_may")), key=f"{k}_tat",
                          help="Khi hôm nay không còn lệnh nào (đang dựng / chờ / còn hẹn) và video đã lên TikTok "
                               "hẹn giờ hết thì tắt Windows (báo trước 2 phút; hủy: Win+R gõ  shutdown /a).")
        if quy not in ("reup_aff", "xoay_minh_hoa"):
            st.info(f"Phong cách **{pc}** chưa làm tự động được, chọn phong cách khác.")
            trang_thai_dung()
            return
        st.caption(phong_cach.QUY_TRINH.get(quy, ""))
        st.markdown("**Số video dựng mỗi sản phẩm**")
        sps = list(kich_ban.SAN_PHAM)
        cols = st.columns(len(sps))
        goc = {}
        if xoay_pc:
            from . import xoay
            goc = {sp: len(xoay.chua_lam(S, pc, sp)) for sp in sps}
        so = {sp: int(cols[i].number_input(kich_ban.SAN_PHAM[sp]["ten"] + (f" (còn {goc[sp]} gốc)" if xoay_pc else ""),
                                           0, tu_dong.GIOI_HAN_NGAY, int(c["sp"].get(sp, 0)), key=f"{k}_sp_{sp}"))
              for i, sp in enumerate(sps)}
        if xoay_pc:
            thieu_goc = [f"{kich_ban.SAN_PHAM[sp]['ten']} cần {n}, còn {goc[sp]}" for sp, n in so.items() if n > goc[sp]]
            if thieu_goc:
                st.warning("Không đủ video xoay gốc chưa làm: " + "; ".join(thieu_goc) + ". Quay thêm, bỏ vào đúng thư "
                           "mục sản phẩm trong SOURCE THÔ (app làm hết số gốc còn lại).")
            nhac = c.get("nhac", "none")
        else:
            from . import capcut_draft
            m1, m2 = st.columns([1, 2])
            # Khuôn CapCut: bác chọn tay 1 lần, nhớ riêng từng kênh (dùng chung với làm tay ở tab 4. Dựng CapCut)
            khuons = capcut_draft.danh_sach_khuon()
            khuon_nho = edit_video.khuon_cua(S, kenh)
            ds_khuon = khuons + ([khuon_nho] if khuon_nho not in khuons else [])
            khuon = m1.selectbox(f"Khuôn CapCut (mẫu) cho {kenh}", ds_khuon, index=ds_khuon.index(khuon_nho),
                                 key=f"{k}_khuon", help="Khuôn = dự án CapCut tên bắt đầu bằng 'Mẫu'. Chọn 1 lần, app "
                                 "nhớ cho kênh này (dùng chung với làm tay ở tab 4. Dựng CapCut).")
            if khuon != khuon_nho:
                S.setdefault("edit_khuon_kenh", {})[kenh] = khuon
                save_settings(S)
            from .edit_ui import o_nhan_kenh
            o_nhan_kenh(S, kenh, m1, f"{k}_nhan")
            loi_khuon = capcut_draft.kiem_khuon(khuon)
            if loi_khuon:
                st.error(f"Khuôn **{khuon}**: {loi_khuon}")
            musics = edit_video.nhac_nen(edit_video.input_root(S))
            opts = ["none", ""] + [str(m) for m in musics]
            nhac = m2.selectbox("Nhạc nền trong video (CapCut)", opts,
                                index=opts.index(c["nhac"]) if c["nhac"] in opts else 0,
                                format_func=lambda x: {"none": "Không nhạc (chỉ giọng đọc)",
                                                       "": "Ngẫu nhiên trong TÀI NGUYÊN"}.get(x, Path(x).stem),
                                key=f"{k}_nhac")
        moi = {**c, "pc": pc, "gio_dung": gio.strftime("%H:%M"), "tat_may": bool(tat),
               "sp": {s_: n for s_, n in so.items() if n}, "nhac": nhac}
        if kenh in lenh and moi != c:  # kênh mới: chỉ lưu khi bác bấm Lên lịch / Hẹn / Làm ngay
            tu_dong.luu_lenh(S, kenh, moi)
        tong = sum(so.values())
        st.markdown("".join([_the(f"{tong} video / lần", "#7c3aed,#db2777"),
                             _the(f"Vào kênh {kenh}", "#0d9488,#22c55e"),
                             ("" if xoay_pc else _the(f"Khuôn {edit_video.khuon_cua(S, kenh)}", "#0ea5e9,#6366f1")),
                             ("" if xoay_pc else _the(f"Nhãn: {edit_video.nhan_kenh(S, kenh) or 'bỏ nhãn'}",
                                                      "#eab308,#f59e0b")),
                             _the(f"~{tong * tu_dong.phut_moi_video(pc):.0f} phút", "#f59e0b,#ef4444"),
                             _the("Tắt máy khi xong" if tat else "Không tắt máy", "#475569,#6366f1")]),
                    unsafe_allow_html=True)
        if tu_dong.da_xac_nhan(S, kenh):
            st.markdown(_the(f"✅ Đăng: đã xác nhận lệnh đăng {kenh} → dựng xong tự gắn giỏ, xếp lịch, đăng",
                             "#16a34a,#22c55e", nho=True), unsafe_allow_html=True)
        else:
            st.warning(f"**{kenh}** chưa xác nhận lệnh đăng: video dựng xong sẽ nằm chờ, chưa đăng. Vào **TikTok → Tự "
                       "động**, chọn kênh này, cài chia giỏ rồi bấm **Xác nhận lệnh đăng** (chưa cần có video).")
        st.caption("Gắn giỏ NDTC / KTNNTC, sản phẩm cụ thể, nhạc TikTok, giờ đăng: cài ở **TikTok → Tự động**.")
    from .config import edit_co_ai
    co_ai = edit_co_ai(S) or xoay_pc  # Xoay + minh hoạ giữ tiếng gốc, không cần AI viết lời
    if not co_ai:
        st.warning("Cần AI viết lời: dán Gemini API key ở Cài đặt (miễn phí) hoặc chọn Claude ở tab 1. Kịch bản.")
    td = tu_dong.tien_do()
    ban = bool(td)
    dang_kenh = ban and td.get("kenh") == kenh
    thieu = "chưa có video nào" if not tong else ("" if co_ai else "chưa có AI")
    gio_s = gio.strftime("%H:%M")
    da_qua = time.strftime("%H:%M") >= gio_s
    lam_hom_nay = bool(tu_dong.lan_hom_nay(kenh))
    cho_ai = f" (đang dựng {td.get('kenh')}: xong kênh đó mới tới lượt)" if ban and not dang_kenh else ""
    trai, giua, phai = st.columns(3)
    with trai.container(border=True):
        st.markdown("### 📅 Lên lịch hằng ngày")
        if c.get("bat"):
            toi = ("ngày mai" if lam_hom_nay else ("hôm nay, đã qua giờ → làm ngay" if da_qua else "hôm nay")) + \
                f" {gio_s}"
            st.markdown(_the(f"ĐANG BẬT · MỖI NGÀY {gio_s} · lần tới: {toi}", "#16a34a,#22c55e"), unsafe_allow_html=True)
            st.caption(f"Từ giờ trở đi, ngày nào cũng {gio_s} app tự dựng {tong} video cho {kenh} rồi tự đăng, cho tới "
                       "khi bác bấm Tắt lịch.")
            if st.button("⏹ Tắt lịch hằng ngày", key=f"{k}_tat_lich", width="stretch"):
                tu_dong.luu_lenh(S, kenh, {**moi, "bat": False})
                st.rerun()
        else:
            st.markdown(_the("CHƯA LÊN LỊCH", "#475569,#64748b"), unsafe_allow_html=True)
            st.caption(f"Bấm 1 lần là từ giờ trở đi, ngày nào cũng {gio_s} app tự dựng {tong} video cho {kenh}."
                       + (f" Hôm nay đã qua {gio_s} mà chưa dựng → làm ngay{cho_ai}." if da_qua and not lam_hom_nay
                          else ""))
            if st.button(f"📅 Lên lịch MỖI NGÀY {gio_s} dựng {tong} video", type="primary", key=f"{k}_len_lich",
                         width="stretch", disabled=bool(thieu), help=thieu or None):
                tu_dong.luu_lenh(S, kenh, {**moi, "bat": True})
                st.rerun()
    with giua.container(border=True):
        st.markdown("### 🕐 Hẹn 1 lần")
        hen = c.get("mot_lan") or ""
        if hen:
            qua_hen = hen <= datetime.now().strftime(tu_dong.FMT)
            st.markdown(_the(f"ĐÃ HẸN 1 LẦN · {hen[11:]} · {hen[8:10]}/{hen[5:7]}"
                             + (" · đang chờ tới lượt" if qua_hen else ""), "#2563eb,#06b6d4"), unsafe_allow_html=True)
            st.caption(f"Tới giờ app dựng {tong} video cho {kenh} rồi tự đăng, xong tự xoá hẹn.")
            if st.button("✖ Hủy hẹn", key=f"{k}_huy_hen", width="stretch"):
                tu_dong.luu_lenh(S, kenh, {**moi, "mot_lan": ""})
                st.rerun()
        else:
            hc = st.columns(2)
            ngay = hc[0].date_input("Ngày", date.today(), min_value=date.today(),
                                    max_value=date.today() + timedelta(days=6), format="DD/MM/YYYY", key=f"{k}_hen_ngay")
            gh = hc[1].time_input("Giờ", gio, step=300, key=f"{k}_hen_gio")
            luc = datetime.combine(ngay, gh)
            qua = luc <= datetime.now()
            if qua:
                luc = datetime.now().replace(second=0, microsecond=0)
            ten_ngay = "hôm nay" if ngay == date.today() else ngay.strftime("%d/%m")
            st.caption("Chỉ chạy 1 lần, không lặp lại." + (f" Giờ này đã qua → đưa về bây giờ, làm ngay{cho_ai}."
                                                         if qua else ""))
            if st.button(f"🕐 Hẹn {luc.strftime('%H:%M')} {ten_ngay} (1 lần) dựng {tong} video", type="primary",
                         key=f"{k}_hen", width="stretch", disabled=bool(thieu) or dang_kenh,
                         help=thieu or ("Kênh này đang dựng" if dang_kenh else None)):
                tu_dong.luu_lenh(S, kenh, {**moi, "mot_lan": luc.strftime(tu_dong.FMT)})
                st.rerun()
    with phai.container(border=True):
        st.markdown("### ⚡ Làm ngay (1 lần)")
        st.caption("Dựng luôn bây giờ. Đang dựng kênh khác thì xếp hàng, kênh đó xong là tới lượt. Lúc xuất video tool "
                   "điều khiển CapCut: bác đừng đụng chuột / bàn phím.")
        hoi = st.session_state.get(f"{k}_hoi")
        if dang_kenh:
            st.info("Kênh này đang dựng: xem tiến độ ở khung Bộ dựng trên cùng.")
        elif not hoi:
            if st.button(f"⚡ Làm ngay {tong} video" + (" (xếp hàng)" if ban else ""), key=f"{k}_lam_ngay",
                         width="stretch", disabled=bool(thieu), help=thieu or None):
                st.session_state[f"{k}_hoi"] = True
                st.rerun()
        else:
            st.warning(f"Dựng **{tong} video** ({pc}) vào **{kenh}**" + (f" ngay sau khi xong {td.get('kenh')}?" if ban
                                                                         else " bây giờ?"))
            x = st.columns(2)
            if x[0].button("✔ Có", type="primary", key=f"{k}_co", width="stretch"):
                st.session_state.pop(f"{k}_hoi", None)
                if ban or not tu_dong.bat_dau_dung(S, kenh, ly_do="bấm Làm ngay"):
                    tu_dong.luu_lenh(S, kenh, {**moi, "mot_lan": datetime.now().strftime(tu_dong.FMT)})
                st.rerun()
            if x[1].button("Thôi", key=f"{k}_thoi", width="stretch"):
                st.session_state.pop(f"{k}_hoi", None)
                st.rerun()
    with st.expander(f"Xoá lệnh của {kenh}"):
        st.caption("Xoá hẳn lệnh dựng tự động của kênh này (lịch mỗi ngày + hẹn 1 lần). Khuôn CapCut vẫn nhớ.")
        if st.button(f"🗑 Xoá lệnh {kenh}", key=f"{k}_xoa"):
            tu_dong.xoa_lenh(S, kenh)
            st.session_state.pop("tdd_kenh", None)
            st.rerun()
    from .edit_ui import _job_box
    _job_box("tu_dong_x", "Làm tự động")
    trang_thai_dung()


# ------------------------------- tab TikTok > Tự động -------------------------------
def _auto_music(S):
    from .tiktok import AUTO_MUSIC
    opts = {"none": "Không gắn nhạc (giữ âm thanh gốc)"}
    opts.update({f"auto::{kk}": v for kk, v in AUTO_MUSIC.items()})
    for kw in S.get("music_keywords", []):
        if kw.strip():
            opts[f"auto::search:{kw.strip()}"] = f"Tự động: tìm nhạc «{kw.strip()}»"
    return opts


def _xac_nhan(S, kenh, moi):
    """Nút xác nhận lệnh đăng (không cần có video) + nối với lệnh dựng của kênh: dựng xong là tự đăng."""
    from . import db
    ok = tu_dong.da_xac_nhan(S, kenh)
    ld = tu_dong.ds_lenh(S).get(kenh)
    td = tu_dong.tien_do()
    cho = [j for j in db.list_jobs(["draft", "analyzing"], "tiktok", kenh) if j.get("tu_dong")]
    if ok:
        st.markdown(_the(f"✅ ĐÃ XÁC NHẬN · {tu_dong.cai(S, kenh)['xac_nhan'][11:]} "
                         f"{tu_dong.cai(S, kenh)['xac_nhan'][8:10]}/{tu_dong.cai(S, kenh)['xac_nhan'][5:7]}",
                         "#16a34a,#22c55e") + _the("sửa ở trên là tự lưu", "#475569,#64748b", nho=True),
                    unsafe_allow_html=True)
    else:
        st.markdown(_the("CHƯA XÁC NHẬN", "#f59e0b,#ef4444"), unsafe_allow_html=True)
    # chuỗi liên kết: lệnh dựng -> đang dựng -> phân tích -> đăng
    buoc = []
    if ld and (ld.get("bat") or ld.get("mot_lan")):
        buoc.append(f"Lệnh dựng: **{ld['pc']} · {_mo_ta_lich(ld)} · {sum(int(v) for v in ld['sp'].values())} video**")
    elif ld:
        buoc.append("Lệnh dựng: đã cài nhưng **chưa lên lịch** (Edit Video → Tự động)")
    else:
        buoc.append("Lệnh dựng: **chưa có** (Edit Video → Tự động → chọn kênh này)")
    if td and td.get("kenh") == kenh:
        buoc.append(f"▶ **Đang dựng {td.get('xong', 0)}/{td.get('tong', '?')} video**, xong ~"
                    f"{tu_dong.du_kien_xong(td).strftime('%H:%M')}")
    if cho:
        buoc.append(f"**{len(cho)} video** đã dựng, " + ("đang phân tích → xong tự xếp lịch, đăng" if ok
                                                        else "đang CHỜ bác xác nhận"))
    st.markdown(" → ".join(buoc) + (" → **tự phân tích, gắn giỏ, xếp lịch, đăng** theo luật ở trên." if ok else ""))
    if not ok:
        st.caption("Bấm xác nhận 1 lần (chưa cần có video): từ giờ mỗi lần bộ dựng làm xong video cho kênh này, app "
                   "tự phân tích, gắn giỏ, xếp lịch rồi đăng đúng luật ở trên. Chưa xác nhận thì video dựng xong nằm "
                   "chờ, không đăng.")
        if st.button(f"✅ XÁC NHẬN LỆNH ĐĂNG cho {kenh}", type="primary", width="stretch", key=f"tda_xn_{kenh}"):
            tu_dong.luu_cai(S, kenh, {**moi, "xac_nhan": datetime.now().strftime(tu_dong.FMT)})
            st.rerun()
    else:
        with st.expander("Tạm dừng đăng tự động kênh này"):
            st.caption("Video dựng xong vẫn phân tích nhưng nằm chờ, không tự xếp lịch / đăng tới khi xác nhận lại. "
                       "Video đã lên TikTok hẹn giờ thì giữ nguyên.")
            if st.button("⏸ Tạm dừng (bỏ xác nhận)", key=f"tda_bo_xn_{kenh}"):
                tu_dong.luu_cai(S, kenh, {**moi, "xac_nhan": ""})
                st.rerun()


def tab_dang(S):
    """Luật ĐĂNG tự động: kênh, số video/ngày (≤100), khung giờ, nhạc / âm gốc, chia giỏ từng sản phẩm theo shop."""
    from . import channels as chs
    from . import db
    from .config import MODELS, NO_AI, NO_AI_LABEL, ai_key, channel_plan
    kenhs = [x["name"] for x in S.get("channels", []) if x.get("enabled", True)]
    st.header("Đăng tự động: phân tích → gắn giỏ → lên lịch → đăng")
    nho = tu_dong.cai(S)["kenh"]
    with st.container(border=True):
        st.markdown("**1. Kênh & lịch đăng** · mỗi kênh 1 luật đăng riêng, cài 1 lần là nhớ")
        h = st.columns([2, 1.2, 1.2, 1, 1], vertical_alignment="bottom")
        kenh = h[0].selectbox("Kênh đăng", [""] + kenhs, index=([""] + kenhs).index(nho) if nho in kenhs else 0,
                              format_func=lambda x: (x + ("  ✅ đã xác nhận" if tu_dong.da_xac_nhan(S, x) else ""))
                              if x else "Chọn kênh", key="tda_kenh")
        if kenh and kenh != nho:  # nhớ kênh đang xem (không đổi luật của kênh nào)
            S.setdefault("tu_dong", {})["kenh"] = kenh
            save_settings(S)
        co_luat = kenh in (S.get("tu_dong_kenh") or {})
        c = copy.deepcopy(tu_dong.cai(S, kenh))  # bản sao sâu: sửa số không đụng bản gốc -> so sánh thấy khác -> lưu
        so_ngay = h[1].number_input(f"Video / ngày (tối đa {tu_dong.GIOI_HAN_NGAY})", 1, tu_dong.GIOI_HAN_NGAY,
                                    c["so_ngay"], key=f"tda_ngay_{kenh}")
        hom_nay = date.today()
        try:
            tn0 = max(hom_nay, datetime.strptime(c.get("tu_ngay") or "", "%Y-%m-%d").date())
        except ValueError:
            tn0 = hom_nay
        tu_ngay = h[2].date_input("Bắt đầu đăng từ ngày", tn0, min_value=hom_nay,
                                  max_value=hom_nay + timedelta(days=9), format="DD/MM/YYYY", key=f"tda_tungay_{kenh}",
                                  help="Hôm nay bác đăng tay / đăng mẫu thì chọn ngày mai: video tự động xếp lịch từ "
                                       "ngày này (TikTok hẹn giờ tối đa 10 ngày)")
        p = channel_plan(S, kenh) if kenh else S.get("plan", {})
        d0 = h[3].time_input("Đăng từ", _gio(p.get("start"), dtime(5, 30)), step=900, key=f"tda_tu_{kenh}")
        d1 = h[4].time_input("Đăng tới", _gio(p.get("end"), dtime(18, 0)), step=900, key=f"tda_toi_{kenh}")
        if kenh and d1 > d0 and (p.get("start"), p.get("end")) != (d0.strftime("%H:%M"), d1.strftime("%H:%M")):
            S.setdefault("plan_by_channel", {}).setdefault(kenh, dict(S.get("plan", {})))
            S["plan_by_channel"][kenh].update(start=d0.strftime("%H:%M"), end=d1.strftime("%H:%M"))
            save_settings(S)
        phut = (d1.hour * 60 + d1.minute) - (d0.hour * 60 + d0.minute)
        gap = max(5, (max(60, phut) // int(so_ngay)) // 5 * 5)
        thu_tu = st.radio("Thứ tự đăng trong ngày", list(tu_dong.THU_TU),
                          index=list(tu_dong.THU_TU).index(c.get("thu_tu") if c.get("thu_tu") in tu_dong.THU_TU else "mix"),
                          format_func=tu_dong.THU_TU.get, horizontal=True, key=f"tda_thutu_{kenh}",
                          help="Áp dụng khi dựng xong CẢ LÔ: app xếp lịch cả lô 1 lần theo thứ tự này")
        st.caption(f"{int(so_ngay)} video trong {d0.strftime('%H:%M')}–{d1.strftime('%H:%M')} → cách nhau khoảng {gap} phút, "
                   f"{tu_dong.THU_TU[thu_tu].split('(')[0].strip().lower()}. Đang dựng thì CHỜ dựng xong cả lô rồi mới "
                   "xếp lịch, đưa lên TikTok. Video nhiều hơn số/ngày thì xếp sang ngày sau.")

    with st.container(border=True):
        st.markdown("**2. Nhạc, âm thanh, caption**")
        o = st.columns([2.2, 1.2, 1.4, 1.6, 2], vertical_alignment="bottom")
        mo = _auto_music(S)
        nhac = o[0].selectbox("Nhạc nền TikTok", list(mo), index=list(mo).index(c["nhac"]) if c["nhac"] in mo else 0,
                              format_func=mo.get, key=f"tda_nhac_{kenh}",
                              help="«Âm thanh Yêu thích đúng sản phẩm»: gắn ở tab Nhạc nền, tool tự chọn bài theo sản phẩm")
        giu = o[1].toggle("Giữ âm thanh gốc", bool(c.get("giu_am", True)) or nhac == "none", key=f"tda_giu_{kenh}",
                          disabled=nhac == "none", help="Tắt = chỉ còn nhạc TikTok (mất giọng đọc)")
        vis = o[2].selectbox("Người xem", list(VIS), index=list(VIS).index(c.get("nguoi_xem", "public")),
                             format_func=VIS.get, key=f"tda_vis_{kenh}")
        disc = o[3].selectbox("Khai báo nội dung", list(DISC), index=list(DISC).index(c.get("khai_bao", "own_brand")),
                              format_func=DISC.get, key=f"tda_disc_{kenh}")
        ais = [m for m in MODELS if ai_key(S, m)] + [NO_AI]
        ai0 = c.get("ai") if c.get("ai") in ais else ais[0]
        ai = o[4].selectbox("AI viết caption", ais, index=ais.index(ai0), key=f"tda_ai_{kenh}",
                            format_func=lambda m: MODELS.get(m, NO_AI_LABEL).split("·")[0].strip())
        mt = st.toggle("Ảnh bìa: không chọn khung dính mũi tên đỏ", bool(S.get("bia_tranh_mui_ten", True)),
                       key="tda_mui_ten", help="App tự bỏ các khung có nhãn dán mũi tên đỏ, lấy khung sạch gần nhất "
                       "làm ảnh bìa (áp dụng cho mọi video, kể cả duyệt tay).")
        if mt != bool(S.get("bia_tranh_mui_ten", True)):
            S["bia_tranh_mui_ten"] = mt
            save_settings(S)
    if not kenh:
        st.info("Chọn kênh đăng trước.")
        return
    ds_shop = tu_dong.shops(S, kenh)
    with st.container(border=True):
        st.markdown("**3. Chia giỏ hàng từng sản phẩm** · số video mỗi ngày gắn giỏ từng shop, chọn đúng sản phẩm trưng bày")
        items = S.get("items", [])
        chia, ma_sp, ten_gio = (copy.deepcopy(c.get(x) or {}) for x in ("chia", "ma_sp", "ten_gio"))
        tren = st.columns([1.6] + [1, 2.4] * len(ds_shop) + [1.6])
        tren[0].markdown("**Sản phẩm**")
        for i, sh in enumerate(ds_shop):
            tren[1 + 2 * i].markdown(f"**{tu_dong.ten_ngan(sh)}**")
            tren[2 + 2 * i].markdown(f"**Sản phẩm gắn ({tu_dong.ten_ngan(sh)})**")
        tren[-1].markdown("**Tên giỏ trên video**")
        chinh = {tu_dong.item_cua(S, x) for x in ("dam_ca", "tc01", "top_one")}
        lan_dau = not chia
        for it in items:
            key = it["key"]
            r = st.columns([1.6] + [1, 2.4] * len(ds_shop) + [1.6], vertical_alignment="center")
            r[0].markdown(f"**{it['name']}**")
            mac = 5 if lan_dau and key in chinh else 0   # lần đầu: 3 sp chủ lực, mỗi shop 5 video
            for i, sh in enumerate(ds_shop):
                n = r[1 + 2 * i].number_input(f"{key}_{sh}", 0, tu_dong.GIOI_HAN_NGAY,
                                              int((chia.get(key) or {}).get(sh, mac)),
                                              key=f"tda_n_{key}_{i}_{kenh}", label_visibility="collapsed")
                chia.setdefault(key, {})[sh] = int(n)
                ps = tu_dong.san_pham_shop(S, kenh, key, sh)
                ids = [""] + [str(x["id"]) for x in ps]
                lab = {str(x["id"]): prod.label(x) for x in ps}
                cur = str((ma_sp.get(key) or {}).get(sh, ""))
                v = r[2 + 2 * i].selectbox(f"sp_{key}_{sh}", ids, index=ids.index(cur) if cur in ids else 0,
                                           key=f"tda_p_{key}_{i}_{kenh}", label_visibility="collapsed",
                                           format_func=lambda x, lab=lab, ps=ps: lab.get(x, "") if x else
                                           ("Tự chọn: " + prod.label(ps[0]) if ps else "⚠ Shop này chưa có sản phẩm"))
                if v:
                    ma_sp.setdefault(key, {})[sh] = v
                else:
                    (ma_sp.get(key) or {}).pop(sh, None)
            gio_md = prod.resolve(S, kenh, key)[1]
            t = r[-1].text_input(f"gio_{key}", ten_gio.get(key, "") or gio_md, max_chars=30, key=f"tda_g_{key}_{kenh}",
                                 label_visibility="collapsed")
            if t.strip() and t.strip() != gio_md:
                ten_gio[key] = t.strip()
            else:
                ten_gio.pop(key, None)
        tong_shop = {sh: sum((chia.get(k_) or {}).get(sh, 0) for k_ in chia) for sh in ds_shop}
        tong = sum(tong_shop.values())
        st.markdown("".join(_the(f"{tu_dong.ten_ngan(sh)}: {n} video", MAU_SHOP[i % 2])
                            for i, (sh, n) in enumerate(tong_shop.items()))
                    + _the(f"Tổng {tong}/{int(so_ngay)} video/ngày", "#7c3aed,#db2777"), unsafe_allow_html=True)
        if tong > int(so_ngay):
            st.warning(f"Tổng chia giỏ ({tong}) nhiều hơn số video/ngày ({int(so_ngay)}): phần dư xếp sang ngày sau.")
        # so với lịch dựng (đạm cá 1L + 5L dùng chung video đạm cá -> so theo nhóm)
        ten_ho = {}
        for x in items:
            ten_ho.setdefault(tu_dong.ho(x["key"]), x["name"])
        dung, chia_ho = {}, {}
        for k_lenh, cd in tu_dong.lich_dung(S):
            if k_lenh == kenh:
                for sp, n in cd["sp"].items():
                    h_ = tu_dong.ho(tu_dong.item_cua(S, sp))
                    dung[h_] = dung.get(h_, 0) + int(n)
        for k_, v in chia.items():
            chia_ho[tu_dong.ho(k_)] = chia_ho.get(tu_dong.ho(k_), 0) + sum(v.values())
        if any(tu_dong.ho(x["key"]) != x["key"] for x in items):
            st.caption("Đạm cá can 1 lít và can 5 lít dùng **chung video đạm cá**: video đạm cá dựng ra được chia "
                       "theo đúng số bác nhập ở 2 dòng trên (vd 2+2 can 1L, 3+3 can 5L).")
        lech = [f"{ten_ho.get(h_, h_)}: dựng {dung.get(h_, 0)}, chia giỏ {chia_ho.get(h_, 0)}"
                for h_ in sorted(set(dung) | {h_ for h_, n in chia_ho.items() if n})
                if dung and dung.get(h_, 0) != chia_ho.get(h_, 0)]
        if lech:
            st.warning("Số video dựng mỗi ngày (Edit Video → Tự động) khác số chia giỏ: " + " · ".join(lech)
                       + ". Video dựng ra vẫn chia theo đúng tỉ lệ giỏ ở trên.")
    moi = {**c, "kenh": kenh, "so_ngay": int(so_ngay), "nhac": nhac, "giu_am": bool(giu) or nhac == "none",
           "nguoi_xem": vis, "khai_bao": disc, "ai": ai, "thu_tu": thu_tu,
           "tu_ngay": "" if tu_ngay <= date.today() else tu_ngay.strftime("%Y-%m-%d"),
           "chia": {k_: v for k_, v in chia.items() if sum(v.values())}, "ma_sp": ma_sp, "ten_gio": ten_gio}
    if moi != c and co_luat:  # kênh đã có luật riêng: sửa là tự lưu (kênh mới: lưu khi bấm Xác nhận)
        tu_dong.luu_cai(S, kenh, moi)

    with st.container(border=True):
        st.markdown(f"**4. Xác nhận lệnh đăng cho {kenh}**")
        _xac_nhan(S, kenh, moi)
    with st.container(border=True):
        st.markdown("**5. Đăng video có sẵn**")
        cm = tu_dong.cai(S, kenh)
        am = ("Giữ âm thanh gốc, KHÔNG gắn nhạc TikTok" if cm["nhac"] == "none" else
              f"{_auto_music(S).get(cm['nhac'], cm['nhac'])} · " + ("giữ âm gốc" if cm.get("giu_am") else "TẮT âm gốc"))
        dong, thieu = [], 0
        for k_, v in (cm.get("chia") or {}).items():
            for sh, n in v.items():
                if not n:
                    continue
                ps, dung_shop = tu_dong._sp_cho(S, kenh, k_, sh, cm)
                thieu += not ps
                dong.append({"Sản phẩm": next((x["name"] for x in items if x["key"] == k_), k_),
                             "Giỏ shop": tu_dong.ten_ngan(sh), "Video/ngày": n,
                             "Mã sản phẩm gắn": (("" if dung_shop else "⚠ khác shop · ") + f"…{str(ps[0]['id'])[-6:]} "
                                                 f"{ps[0].get('name', '')[:40]}") if ps else "⚠ KHÔNG CÓ → video không đăng",
                             "Tên giỏ trên video": tu_dong.ten_gio(S, kenh, k_, cm)})
        st.markdown(f"**Kiểm tra trước khi đăng** · Âm thanh: **{am}** · Người xem: **{VIS.get(cm['nguoi_xem'])}** · "
                    f"Ảnh bìa: **{'bỏ khung có mũi tên đỏ' if S.get('bia_tranh_mui_ten', True) else 'AI tự chọn'}** · "
                    f"Bắt đầu: **{datetime.strptime(cm['tu_ngay'], '%Y-%m-%d').strftime('%d/%m') if cm.get('tu_ngay') else 'hôm nay'}**")
        if dong:
            st.dataframe(dong, hide_index=True, width="stretch")
        if thieu:
            st.error(f"{thieu} dòng chưa tìm thấy sản phẩm trưng bày: video của dòng đó sẽ KHÔNG đăng (để duyệt tay). "
                     "Vào Kênh & sản phẩm → Tải lại sản phẩm trưng bày.")
        st.caption("Lúc đăng, tool gắn giỏ xong sẽ soát lại tên giỏ trên trang TikTok; gắn giỏ lỗi thì video "
                   "KHÔNG được đăng (báo lỗi ở Hàng chờ), video tự động không có giỏ cũng không đăng.")
        root = S.get("root_folder") or ""
        san = []
        if root:
            dang = db.active_paths()
            san = [v for v in chs.todo_videos(root, kenh) if str(v) not in dang]
        if st.button(f"🚀 ĐĂNG TỰ ĐỘNG {len(san)} video có sẵn trong CHƯA UP ({kenh})", type="primary",
                     disabled=not san, width="stretch",
                     help="AI nhận sản phẩm + viết caption, rồi chia giỏ NDTC/KTNNTC theo bảng trên, xếp lịch, "
                          "xác nhận đăng. Theo dõi ở Hàng chờ / Trạng thái bên dưới."):
            n = tu_dong.dua_vao_hang(S, kenh, [(v, "") for v in san])
            from . import worker
            worker.start()
            st.session_state["_tda_msg"] = f"Đã đưa {n} video vào đăng tự động: đang phân tích, xong tự xếp lịch."
            st.rerun()
        if st.session_state.get("_tda_msg"):
            st.success(st.session_state.pop("_tda_msg"))
        if not san:
            st.caption("CHƯA UP của kênh này không còn video mới (video đã đưa vào hàng chờ không tính lại).")
    trang_thai(S, kenh)
    lich_dang(S, kenh)
