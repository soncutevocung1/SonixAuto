"""Tab Edit video: kịch bản (AI học kênh tham khảo) -> giọng (Vbee / miễn phí) -> chọn cảnh -> dự án CapCut."""
import json
import os
import time
import tempfile
from pathlib import Path

import streamlit as st

from .chon_kenh import chon_kenh

from . import capcut_draft, desktop, edit_job, edit_video, giong, kich_ban, vbee
from .config import MODELS, NO_AI, save_settings

KB_DIR = edit_video.EDIT_DIR / "kich_ban"
GIONG_DIR = edit_video.EDIT_DIR / "giong"


def _flags():
    try:
        return desktop.no_window_flags()
    except Exception:
        return 0


def _env():
    try:
        return desktop.env()
    except Exception:
        return None


def _set(S, key, wkey):
    S[key] = st.session_state[wkey]
    save_settings(S)


def _kb_path(sp):
    return KB_DIR / f"{sp}.json"


def _load_kb(sp):
    p = _kb_path(sp)
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"tieu_de": "", "loi": "", "giong": ""}


def _save_kb(sp, kb):
    KB_DIR.mkdir(parents=True, exist_ok=True)
    _kb_path(sp).write_text(json.dumps(kb, ensure_ascii=False, indent=1), encoding="utf-8")


# ------------------------------- việc chạy ngầm -------------------------------
def _job_box(name, title):
    """Đang chạy thì tự làm mới mỗi 4 giây; xong rồi thì chỉ hiện nhật ký (không làm mới liên tục)."""
    if edit_job.dang_chay(name):
        _job_live(name, title)
    else:
        _job_show(name, title, False)


@st.fragment(run_every=4)
def _job_live(name, title):
    chay = edit_job.dang_chay(name)
    _job_show(name, title, chay)
    if not chay:
        st.rerun()  # xong -> làm mới cả trang (cập nhật số đoạn đã quét), hết tự làm mới


def _job_show(name, title, chay):
    f = edit_job.log_file(name)
    if not chay and (not f.exists() or time.time() - f.stat().st_mtime > 3600):
        return  # việc đã xong hơn 1 giờ: ẩn nhật ký cho gọn
    lines = edit_job.doc_log(name)
    if not lines and not chay:
        return
    with st.container(border=True):
        dung = chay and edit_job.dang_tam_dung(name)
        huy = chay and edit_job.dang_huy(name)
        tt = "đang hủy..." if huy else "TẠM DỪNG" if dung else "đang chạy..." if chay else "đã dừng"
        st.caption(f"{title}: {tt}")
        if chay:
            _nut_dieu_khien(name, dung, huy)
        st.code("\n".join(lines) or "...", language=None)


def _nut_dieu_khien(name, dung, huy):
    """Tạm dừng / Chạy tiếp / Hủy cho việc chạy ngầm: lỗi giữa chừng thì dừng lại sửa rồi làm lại."""
    c = st.columns([1, 1, 1, 3])
    if dung:
        if c[0].button("▶ Chạy tiếp", key=f"jb_tiep_{name}", type="primary", use_container_width=True):
            edit_job.chay_tiep(name)
            st.rerun()
    elif c[0].button("⏸ Tạm dừng", key=f"jb_dung_{name}", disabled=huy, use_container_width=True,
                     help="Dừng ở bước kế tiếp, giữ nguyên tiến độ; bấm Chạy tiếp để làm tiếp"):
        edit_job.tam_dung(name)
        st.rerun()
    if not huy:
        if c[1].button("⏹ Hủy", key=f"jb_huy_{name}", use_container_width=True,
                       help="Dừng hẳn việc này ở bước kế tiếp (video đã làm xong vẫn giữ)"):
            edit_job.huy(name)
            st.rerun()
    else:
        if c[1].button("⛔ Buộc dừng", key=f"jb_buoc_{name}", use_container_width=True,
                       help="Việc đang kẹt (vd CapCut treo) không tự dừng được: tắt hẳn ngay"):
            edit_job.buoc_dung(name)
            st.rerun()
        c[2].caption("Đang chờ bước hiện tại xong để dừng...")


# ------------------------------- ô chọn to, có màu -------------------------------
MAU_O = [("#10b981", "#06b6d4"), ("#f97316", "#facc15"), ("#1877f2", "#06b6d4"), ("#7c3aed", "#6366f1"),
         ("#ec4899", "#f97316"), ("#ef4444", "#f97316"), ("#0d9488", "#84cc16"), ("#475569", "#64748b")]


def _o_mau(key):
    """Biến st.radio (key) thành hàng ô to kiểu trang chủ (màu chuyển, bo góc, chữ đậm), mỗi lựa chọn 1 màu,
    bấm cả ô (thay vòng tròn nhỏ khó chọn)."""
    k = f".st-key-{key} [role=radiogroup]"
    css = [f"{k}{{gap:10px;flex-wrap:wrap}}",
           f"{k} label{{margin:0;padding:10px 18px;border-radius:16px;cursor:pointer;min-height:46px;display:flex;"
           "align-items:center;transition:transform .18s ease,box-shadow .18s ease;position:relative;overflow:hidden}",
           f"{k} label>div>div:not([data-testid=stMarkdownContainer]){{display:none}}",
           f"{k} label p{{font:800 15px/1.2 Montserrat,sans-serif;margin:0}}",
           f"{k} label:hover{{transform:translateY(-3px) scale(1.02)}}"]
    for i, (a, b) in enumerate(MAU_O):
        n = f"{k}>div:nth-child({len(MAU_O)}n+{i + 1}) label"
        css.append(f"{n}{{background:linear-gradient(145deg,{a}1c,{b}1c);border:2px solid {a}66}}{n} p{{color:{a}}}")
        css.append(f"{n}[data-selected=true]{{background:linear-gradient(145deg,{a},{b});border-color:transparent;"
                   f"box-shadow:0 12px 24px -10px {a}}}{n}[data-selected=true] p{{color:#fff}}"
                   f"{n}[data-selected=true]::after{{content:'';position:absolute;right:-18px;bottom:-26px;width:70px;"
                   "height:70px;border-radius:50%;background:rgba(255,255,255,.18)}")
    st.markdown("<style>" + "".join(css) + "</style>", unsafe_allow_html=True)


# ------------------------------- các phần -------------------------------
def _vbee_setup(S):
    app_id, token = vbee.keys(S)
    with st.expander("Kết nối Vbee" + (" (đã có mã)" if app_id and token else " (chưa có mã)"),
                     expanded=not (app_id and token)):
        st.markdown("Vào **studio.vbee.vn → Tích hợp API → Tạo ứng dụng**, chép **App ID** và **Token** dán vào đây. "
                    "Mã chỉ lưu trên máy này, không gửi cho ai.")
        c = st.columns(2)
        a = c[0].text_input("App ID", value=S.get("vbee_app_id", ""), type="password", key="ev_appid")
        t = c[1].text_input("Token", value=S.get("vbee_token", ""), type="password", key="ev_token")
        if st.button("Lưu mã Vbee"):
            S["vbee_app_id"], S["vbee_token"] = a.strip(), t.strip()
            save_settings(S)
            st.success("Đã lưu")
            st.rerun()


@st.cache_data(ttl=600, show_spinner=False)
def _eleven_voices(k):
    from . import elevenlabs
    return elevenlabs.danh_sach_giong(k)


def _eleven(S):
    from . import elevenlabs
    k = elevenlabs.key(S)
    c = st.columns(2)
    if k:
        try:
            voices = _eleven_voices(k)
        except Exception as e:
            voices = {}
            st.error(str(e))
        cur = S.get("eleven_voice") or (next(iter(voices)) if voices else "")
        if voices:
            keys = list(voices)
            c[0].selectbox("Giọng ElevenLabs (giọng trong tài khoản của bác)", keys,
                           index=keys.index(cur) if cur in keys else 0, format_func=lambda x: voices[x],
                           key="ev_el_voice", on_change=_set, args=(S, "eleven_voice", "ev_el_voice"))
            if cur not in keys:
                S["eleven_voice"] = keys[0]
                save_settings(S)
        ms = list(elevenlabs.MODELS)
        c[1].selectbox("Mẫu giọng", ms, index=ms.index(S.get("eleven_model") or elevenlabs.DEFAULT_MODEL),
                       format_func=elevenlabs.MODELS.get, key="ev_el_model",
                       on_change=_set, args=(S, "eleven_model", "ev_el_model"))
        c[1].number_input("Tốc độ (0.7 - 1.2)", 0.7, 1.2, float(S.get("eleven_speed") or 1.0), 0.05,
                          key="ev_el_speed", on_change=_set, args=(S, "eleven_speed", "ev_el_speed"))
        st.caption("Muốn thêm giọng: vào elevenlabs.io → Voices → Voice Library, bấm Add to my voices "
                   "(nên chọn giọng tiếng Việt), rồi tải lại trang này.")
    with st.expander("Kết nối ElevenLabs" + (" (đã có mã)" if k else " (chưa có mã)"), expanded=not k):
        st.markdown("Vào **elevenlabs.io → Developers → API Keys → Create API Key** (bật quyền **Text to Speech** và "
                    "**Voices: Read**), chép mã dán vào đây. Mã chỉ lưu trên máy này.")
        v = st.text_input("API Key", value=S.get("eleven_key", ""), type="password", key="ev_el_key")
        if st.button("Lưu mã ElevenLabs"):
            S["eleven_key"] = v.strip()
            save_settings(S)
            st.cache_data.clear()
            st.rerun()


def _omnivoice(S):
    from . import giong_cua_toi as omnivoice, omni_cai
    c = st.columns(2)
    c[0].text_input("Thư mục OmniVoice", S.get("omnivoice_dir") or omnivoice.THU_MUC_MAC_DINH, key="ev_omni_dir",
                    on_change=_set, args=(S, "omnivoice_dir", "ev_omni_dir"),
                    help="Nơi cài bộ OmniVoice + lưu giọng. Đặt ở ổ còn trống từ 30 GB.")
    c[1].number_input("Tốc độ", 0.7, 1.5, float(S.get("omni_speed") or omnivoice.TOC_DO_MAC_DINH), 0.05,
                      key="ev_omni_speed", on_change=_set, args=(S, "omni_speed", "ev_omni_speed"))
    d = omnivoice.thu_muc(S)
    ly_do = omnivoice.kiem_tra(S)
    if not ly_do:
        st.success(f"Đang dùng giọng: **{omnivoice.thu_muc_giong(S).name}** ({omnivoice.thu_muc_giong(S)})")
        st.caption("Đọc bằng giọng đã huấn luyện, chạy trên card đồ họa của máy, không tốn tiền. Mỗi 10 giây giọng "
                   "mất khoảng 8-10 giây. Lỗi thì tự chuyển sang Vbee (nếu có mã) hoặc giọng miễn phí.")
        if st.button("Nghe thử giọng của tôi", key="ev_omni_test"):
            out = Path(tempfile.gettempdir()) / "sonix_omni_thu.mp3"
            with st.spinner("Đang đọc thử (lần đầu mất khoảng nửa phút để nạp mô hình)..."):
                try:
                    omnivoice.tao_giong("Dạ em chào các bác, hôm nay em chia sẻ cho các bác cách dùng "
                                        "đạm cá amino cho cây cà phê.", out, S, log=lambda s: None)
                    st.audio(str(out))
                except Exception as e:
                    st.error(str(e))
    else:
        st.warning(ly_do + ". Máy này sẽ tự dùng Vbee / giọng miễn phí thay, làm theo 3 bước dưới để có giọng riêng.")

    with st.expander("① Yêu cầu cấu hình máy + kiểm tra máy này", expanded=bool(ly_do)):
        st.dataframe([{"Mục": k, "Cần": v} for k, v in omni_cai.YEU_CAU], hide_index=True, width="stretch")
        if st.button("Kiểm tra máy này", key="ev_omni_may") or "omni_may" not in st.session_state:
            with st.spinner("Đang đo card đồ họa, RAM, ổ đĩa..."):
                st.session_state["omni_may"] = omni_cai.kiem_tra_may(d)
        m = st.session_state["omni_may"]
        st.markdown(f"Máy này: card **{m['gpu'] or 'không có NVIDIA'}**"
                    + (f" {m['vram']:.0f} GB (CUDA {m['cuda'][0]}.{m['cuda'][1]})" if m["gpu"] else "")
                    + f" · RAM **{m['ram']:.0f} GB** · ổ {m['o']} trống **{m['o_dia']:.0f} GB**")
        if m["loi_hl"]:
            st.error("Máy này CHƯA cài / huấn luyện được:\n\n- " + "\n- ".join(m["loi_hl"]))
        else:
            st.success("Máy đủ cấu hình: cài và huấn luyện được.")

    may_ok = not st.session_state.get("omni_may", {}).get("loi_hl", ["?"])
    with st.expander("② Cài OmniVoice tự động", expanded=bool(ly_do) and not omni_cai.da_cai(d)):
        st.caption("Bộ OmniVoice nặng khoảng 8-10 GB (PyTorch + mô hình giọng) nên không gói sẵn trong bản cập nhật: "
                   "bấm nút là app tự tải và cài vào thư mục OmniVoice ở trên (30-60 phút tùy mạng). Đang cài vẫn "
                   "dùng app bình thường; tắt máy giữa chừng thì bấm lại, bước đã xong sẽ bỏ qua.")
        _omni_viec(omni_cai, "cai", "⬇ Cài OmniVoice" if not omni_cai.da_cai(d) else "Cài lại / sửa lỗi cài",
                   [str(d)], disabled=not may_ok)
        if omni_cai.da_cai(d):
            st.success("Đã cài OmniVoice trên máy này.")

    with st.expander("③ Giọng: gắn giọng có sẵn hoặc huấn luyện giọng mới", expanded=bool(ly_do)):
        cach = st.radio("Bác đang có", ["Đã có giọng huấn luyện sẵn", "Huấn luyện giọng mới"], horizontal=True,
                        key="ev_omni_cach")
        if cach.startswith("Đã có"):
            st.caption("Thư mục giọng gồm thư mục **lora** và file **giong.pt** (hoặc giong_son.pt). Chép từ máy đã "
                       "huấn luyện sang (vd D:\\OmniVoice\\giong_son) rồi dán đường dẫn vào đây.")
            g = st.text_input("Thư mục giọng", S.get("omni_giong") or str(omnivoice.thu_muc_giong(S)),
                              key="ev_omni_giong")
            if st.button("Dùng giọng này", key="ev_omni_dung"):
                if omnivoice.la_thu_muc_giong(Path(g.strip())):
                    S["omni_giong"] = g.strip()
                    save_settings(S)
                    st.rerun()
                else:
                    st.error("Thư mục này không phải thư mục giọng (thiếu lora hoặc giong.pt).")
        else:
            ga = omni_cai.ghi_am_dir(d)
            st.markdown(
                "**Chuẩn bị dữ liệu:**\n"
                "1. Ghi âm **30-60 phút** giọng của **chính bác** (hoặc người đã đồng ý cho dùng giọng): đọc kịch bản, "
                "nói như quay video, giọng tự nhiên. Dùng điện thoại / micro cài áo, phòng yên tĩnh.\n"
                "2. **1 người nói**, không nhạc nền, không tiếng quạt / xe lớn, không vọng phòng. Video cũ tự quay "
                "(chỉ có tiếng bác) cũng dùng được.\n"
                f"3. Chép file (mp3, m4a, wav, mp4...) vào thư mục **{ga}**, nhiều file cũng được.\n"
                "4. Bấm Huấn luyện: app tự cắt câu, chép lời, loại đoạn ngập ngừng, học giọng (1-2 giờ trên card 6 GB).")
            ga.mkdir(parents=True, exist_ok=True)
            k = st.columns([1, 1, 2])
            if k[0].button("Mở thư mục ghi âm", key="ev_omni_mo"):
                os.startfile(str(ga))  # noqa
            files = omni_cai.ds_ghi_am(d)
            phut = omni_cai.tong_phut(files) if files else 0
            k[1].metric("Đã có", f"{phut:.0f} phút", f"{len(files)} file")
            if files and phut < 30:
                k[2].warning("Nên có từ 30 phút trở lên (tối thiểu 15 phút) để giọng giống.")
            ten = st.text_input("Tên giọng", "giong_moi", key="ev_omni_ten")
            dong_y = st.checkbox("Tôi xác nhận đây là giọng của tôi, hoặc người nói đã đồng ý cho tôi dùng giọng "
                                 "của họ", key="ev_omni_dongy")
            _omni_viec(omni_cai, "huan_luyen", "🎙 Bắt đầu huấn luyện", [str(d), omni_cai.ten_giong(ten)],
                       disabled=not (omni_cai.da_cai(d) and files and phut >= 15 and dong_y))
            if not omni_cai.da_cai(d):
                st.caption("Cài OmniVoice ở bước ② trước.")
            kq = omni_cai.ket_qua("huan_luyen")
            if kq.get("giong") and not omni_cai.dang_chay("huan_luyen"):
                thu = Path(kq["giong"]) / "thu.wav"
                if thu.exists():
                    st.audio(str(thu))
                if st.button(f"Dùng giọng này: {Path(kq['giong']).name}", key="ev_omni_dung_moi", type="primary"):
                    S["omni_giong"] = kq["giong"]
                    save_settings(S)
                    st.rerun()


def _omni_viec(omni_cai, viec, nhan, args, disabled=False):
    """Nút chạy 1 việc nền (cài / huấn luyện) + nút dừng + log 14 dòng cuối."""
    chay = omni_cai.dang_chay(viec)
    c = st.columns([1.4, 1, 3])
    if chay:
        c[0].button("⏳ Đang chạy...", key=f"ev_omni_{viec}_dang", disabled=True)
        if c[1].button("⏹ Dừng", key=f"ev_omni_{viec}_dung"):
            omni_cai.dung(viec)
            st.rerun()
        if c[2].button("Làm mới", key=f"ev_omni_{viec}_moi"):
            st.rerun()
    elif c[0].button(nhan, key=f"ev_omni_{viec}", type="primary", disabled=disabled):
        omni_cai.bat_dau(viec, *args)
        st.rerun()
    dong = omni_cai.doc_log(viec)
    if dong:
        st.code("\n".join(dong), language=None)


def _voice_settings(S):
    ten = {"omnivoice": "Giọng của tôi (miễn phí)", "vbee": "Vbee (trả phí)", "eleven": "ElevenLabs (trả phí)",
           "mien_phi": "Miễn phí (Microsoft)"}
    cur_eng = S.get("edit_voice_engine", "vbee")
    _o_mau("ev_engine")
    eng = st.radio("Giọng đọc", list(ten), horizontal=True, key="ev_engine",
                   index=list(ten).index(cur_eng) if cur_eng in ten else 1, format_func=ten.get,
                   on_change=_set, args=(S, "edit_voice_engine", "ev_engine"))
    if eng == "eleven":
        _eleven(S)
        return
    if eng == "omnivoice":
        _omnivoice(S)
        return
    c = st.columns(2)
    if eng == "vbee":
        voices = dict(vbee.VOICES)
        for code, name in (S.get("vbee_voices_extra") or {}).items():
            voices.setdefault(code, name)
        if st.session_state.get("ev_all_voices"):
            for code, name in vbee.danh_sach_giong().items():
                voices.setdefault(code, name)
        cur = S.get("vbee_voice") or vbee.DEFAULT_VOICE
        voices.setdefault(cur, cur)
        keys = list(voices)
        c[0].selectbox("Giọng Vbee", keys, index=keys.index(cur), format_func=lambda k: voices[k],
                       key="ev_voice", on_change=_set, args=(S, "vbee_voice", "ev_voice"))
        c[0].checkbox("Hiện tất cả giọng tiếng Việt của Vbee", key="ev_all_voices")
        c[1].number_input("Tốc độ", 0.5, 2.0, float(S.get("vbee_speed") or vbee.DEFAULT_SPEED), 0.05,
                          key="ev_speed", on_change=_set, args=(S, "vbee_speed", "ev_speed"))
        with c[1].popover("Thêm giọng theo mã"):
            st.caption("Giọng không có trong danh sách (vd Tuấn Anh quảng cáo): dán mã giọng lấy trên studio Vbee.")
            code = st.text_input("Mã giọng", key="ev_new_code")
            nm = st.text_input("Tên hiển thị", key="ev_new_name")
            if st.button("Thêm", disabled=not code.strip()):
                ex = S.get("vbee_voices_extra") or {}
                ex[code.strip()] = nm.strip() or code.strip()
                S["vbee_voices_extra"] = ex
                save_settings(S)
                st.rerun()
        _vbee_setup(S)
    else:
        keys = list(giong.FREE_VOICES)
        cur = S.get("free_voice") or keys[0]
        c[0].selectbox("Giọng miễn phí", keys, index=keys.index(cur) if cur in keys else 0,
                       format_func=lambda k: giong.FREE_VOICES[k], key="ev_free",
                       on_change=_set, args=(S, "free_voice", "ev_free"))
        c[1].number_input("Tốc độ", 0.8, 1.6, float(S.get("free_speed") or 1.2), 0.05,
                          key="ev_fspeed", on_change=_set, args=(S, "free_speed", "ev_fspeed"))
        st.caption("Giọng miễn phí cần mạng, đôi khi máy chủ Microsoft chậm: tool tự thử lại từng câu.")


def _phong_cach(S) -> dict:
    """Chọn phong cách mẫu (thư mục con trong MẪU). Trả về phong cách đã học hoặc {} (dùng công thức mặc định)."""
    from . import mau
    ds = mau.danh_sach(S)
    goc = mau.thu_muc(S)
    opts = [""] + list(ds)
    cur = S.get("edit_phong_cach", "")
    c = st.columns([2, 1])
    ten = c[0].selectbox("Phong cách edit", opts, index=opts.index(cur) if cur in opts else 0,
                         format_func=lambda x: x or "Mặc định (công thức giảm giá kịch tính + kênh tham khảo)",
                         key="ev_pc", on_change=_set, args=(S, "edit_phong_cach", "ev_pc"),
                         help=f"Mỗi thư mục con trong {goc} là 1 phong cách. Bỏ vài video mẫu vào, đặt tên thư mục "
                              "theo phong cách (vd 'Reup Aff', 'Review nhẹ nhàng'), rồi bấm Học phong cách.")
    if c[1].button("Mở thư mục nguồn (MẪU, SOURCE THÔ, TÀI NGUYÊN)"):
        goc.parent.mkdir(parents=True, exist_ok=True)
        import os
        os.startfile(str(goc.parent))  # noqa
    if not ds:
        st.caption(f"Chưa có phong cách nào: tạo thư mục con trong `{goc}` rồi bỏ video mẫu vào.")
    if not ten:
        return {}
    pc = mau.doc(ten)
    vids = ds.get(ten, [])
    da = len([v for v in vids if v.name in pc.get("videos", {})])
    name = "hoc_mau_" + "".join(ch for ch in ten if ch.isalnum())[:30]
    chay = edit_job.dang_chay(name)
    from . import phong_cach
    tt = phong_cach.tom_tat(S, ten)
    b = tt["bo"]
    with st.container(border=True):
        a1, a2 = st.columns(2)
        # 1) Mẫu
        if pc.get("mac_dinh") and not vids and b["quy_trinh"] == "reup_aff":
            a1.markdown(f"**Mẫu** · `MẪU\\{ten}` · dùng sẵn phần đã học đi kèm app ({len(pc.get('videos', {}))} video "
                        f"mẫu) · mỗi cảnh ~{pc['nhip']:.1f} giây · video ~{pc.get('giay_tb', 0):.0f} giây")
        elif b["quy_trinh"] == "xoay_minh_hoa":
            a1.markdown(f"**Mẫu** · `MẪU\\{ten}` · phong cách này không cần học mẫu (không lồng tiếng)")
        elif pc.get("nhip"):
            a1.markdown(f"**Mẫu** · `MẪU\\{ten}` · đã học {da}/{len(vids)} video · mỗi cảnh ~{pc['nhip']:.1f} giây · "
                        f"video ~{pc.get('giay_tb', 0):.0f} giây, ~{pc.get('chu_tb', 0)} chữ")
        else:
            a1.markdown(f"**Mẫu** · `MẪU\\{ten}` · {len(vids)} video · **chưa học**")
        # 2) Source thô đi kèm
        srcs = phong_cach.ds_source(S)
        opts = [""] + srcs
        cur = b["source"] if b["source"] in srcs else ""
        src = a2.selectbox("**Source thô** đi kèm (thư mục con trong SOURCE THÔ)", opts, index=opts.index(cur),
                           format_func=lambda x: x or ("— chọn —" if srcs else "— chưa có thư mục nào —"),
                           key=f"ev_src_{ten}",
                           help="Video nguyên liệu cho phong cách này, vd SOURCE THÔ\\Video Aff. Tạo thư mục con trong "
                                "SOURCE THÔ, đặt tên tuỳ ý, bỏ video vào.")
        if src != b["source"]:
            phong_cach.luu(ten, source=src)
            st.rerun()
        if src:
            a2.caption(f"`SOURCE THÔ\\{src}` · {tt['source_so']} video · dùng ở mục **Tự lọc video theo sản phẩm**")
        # 3) Tài nguyên + khuôn
        b1, b2 = st.columns(2)
        b1.markdown(f"**Tài nguyên** · `TÀI NGUYÊN` · nhạc: {', '.join(tt['nhac']) or 'chưa có'} · "
                    f"ảnh: {', '.join(tt['anh']) or 'chưa có'} · khuôn CapCut '{tt['ten_khuon']}': "
                    + ("có" if tt["khuon"] else "**chưa có**"))
        # 4) Quy trình
        qt = list(phong_cach.QUY_TRINH)
        q = b2.selectbox("**Quy trình dựng**", qt, index=qt.index(b["quy_trinh"]) if b["quy_trinh"] in qt else 0,
                         format_func=phong_cach.QUY_TRINH.get, key=f"ev_qt_{ten}", help=phong_cach.SAP_CO)
        if q != b["quy_trinh"]:
            phong_cach.luu(ten, quy_trinh=q)
            st.rerun()
        if pc.get("mo_ta"):
            with st.expander("Phong cách AI rút ra từ video mẫu"):
                st.markdown(pc["mo_ta"])
                st.markdown("**Cách viết lời:**\n\n" + pc.get("cach_viet", ""))
        if st.button("Học phong cách này" if not pc.get("nhip") else "Học lại (có video mới)", disabled=chay or not vids,
                     key="ev_hoc"):
            f = edit_job.JOB_DIR / f"{name}.txt"
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(ten, encoding="utf-8")
            edit_job.chay_ngam(name, "hoc_mau", name[8:], str(f), env=_env(), flags=_flags())
            st.rerun()
        _job_box(name, "Học phong cách")
    return pc if pc.get("nhip") or pc.get("cach_viet") else {}


def _chon_ai(S):
    """AI viết kịch bản riêng cho tab Edit: Claude (như cũ) hoặc theo Cài đặt chung (Gemini / không AI)."""
    from .config import EDIT_CLAUDE, MODELS as _M
    chung = S.get("ai_model") or NO_AI
    ten_chung = _M.get(chung, "Không dùng AI").split(" · ")[0]
    opts = [""] + list(EDIT_CLAUDE)
    cur = S.get("edit_ai_model") or ""
    c = st.columns([2, 2])
    m = c[0].selectbox("AI viết kịch bản (riêng tab Edit)", opts, index=opts.index(cur) if cur in opts else 0,
                       format_func=lambda x: EDIT_CLAUDE.get(x) or f"Theo Cài đặt chung ({ten_chung})",
                       key="ev_ai_model",
                       help="Chỉ dùng cho viết kịch bản, làm hàng loạt, phân tích kênh tham khảo và học phong cách ở tab "
                            "Edit Video. Đăng video (Up Video) vẫn theo Cài đặt chung.")
    if m != cur:
        S["edit_ai_model"] = m
        save_settings(S)
        st.rerun()
    if m in EDIT_CLAUDE:
        co = bool((S.get("anthropic_api_key") or "").strip())
        k = c[1].text_input("Claude API key", value="", type="password", key="ev_claude_key",
                            placeholder="đã có mã (để trống = giữ nguyên)" if co else "dán mã sk-ant-...",
                            help="Lấy ở console.anthropic.com → API Keys. Lưu trên máy này, không chia sẻ.")
        if k.strip():
            S["anthropic_api_key"] = k.strip()
            save_settings(S)
            st.rerun()
        if not co:
            st.warning("Chưa có Claude API key: dán mã vào ô bên phải thì mới viết bằng Claude được.")


def _script(S, sp):
    kb = _load_kb(sp)
    ref = edit_video.kich_ban_tham_khao()
    _chon_ai(S)
    from .config import edit_co_ai
    co_ai = edit_co_ai(S)

    from . import tham_khao as _tk
    dung = edit_video.kenh_dung(S)
    td_mau = (S.get("edit_tieu_de_mau") or "").strip()
    with st.expander(f"Tham khảo content kênh khác · {len(dung)}/{len(ref)} kênh đang dùng"
                     + (f" · {len([x for x in td_mau.splitlines() if x.strip()])} dòng tiêu đề mẫu" if td_mau else "")):
        st.markdown("Dán **link kênh** (vd `https://www.tiktok.com/@tenkenh`) hoặc **link từng video**, mỗi dòng 1 link. "
                    "Với link kênh, app tự đọc lượt xem và **học các video nhiều view nhất** (tải tiếng, chép lời trên "
                    "máy, AI phân tích cách viết). Học xong, chọn kênh ở ô **Viết theo** bên dưới để AI viết lời giống "
                    "kênh đó. Bấm **Học thêm** để học thêm video mới lên top. Không chép câu, không lấy sản phẩm của họ.")
        c1, c2 = st.columns([1, 2])
        ten = c1.text_input("Tên kênh (đặt tuỳ ý)", key="ev_ref_name")
        so_hoc = c1.number_input("Số video học (nhiều view nhất)", 5, 60, 20, step=5, key="ev_ref_so")
        links = c2.text_area("Link kênh / link video", key="ev_ref_links", height=100)
        tn = edit_video.ten_an_toan(ten.strip()) if ten.strip() else "kenh"
        chay = edit_job.dang_chay("quet_kenh_" + tn)

        def _hoc(k, txt, n_):
            f = edit_job.JOB_DIR / f"links_{k}.txt"
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(txt, encoding="utf-8")
            edit_job.chay_ngam("quet_kenh_" + k, "quet_kenh", k, str(f), str(int(n_)), env=_env(), flags=_flags())
            st.rerun()

        if st.button("Học kênh này", disabled=chay or not links.strip() or not co_ai, key="ev_ref_quet",
                     help="Cần AI (ô AI viết kịch bản) để phân tích. Chạy nền, khoảng 1 phút / video."):
            _hoc(tn, links, so_hoc)
        for k in dict.fromkeys(list(ref) + [tn]):
            _job_box("quet_kenh_" + k, f"Học kênh {k}")
        if ref:
            st.markdown("**Kênh đã học** (tick = khi viết theo phong cách mẫu, AI học thêm cách giật tít của kênh này)")
        moi = []
        for k, v in ref.items():
            pt = _tk.doc_phan_tich(edit_video.THAM_KHAO_DIR / k)
            kinfo = _tk.doc_kenh(edit_video.THAM_KHAO_DIR / k)
            r = st.columns([3, 1, 1])
            if r[0].checkbox(f"{k} · {len(v)} kịch bản" + (f" · video cao nhất {pt['view_cao']:,} view".replace(",", ".")
                                                             if pt.get("view_cao") else "")
                             + (f" · phân tích {pt.get('luc', '')}" if pt else " · **chưa phân tích**"),
                             value=k in dung, key=f"ev_tk_{k}"):
                moi.append(k)
            if kinfo.get("url") and r[2].button("Học thêm", key=f"ev_tkht_{k}",
                                                disabled=edit_job.dang_chay("quet_kenh_" + k) or not co_ai,
                                                help=f"Đọc lại {kinfo['url']}, lấy thêm video nhiều view (video đã học "
                                                     "thì bỏ qua) rồi phân tích lại"):
                _hoc(k, kinfo["url"], (kinfo.get("so_hoc") or 20) + 10)
            if r[1].button("Phân tích lại" if pt else "Phân tích", key=f"ev_tkpt_{k}", disabled=not co_ai):
                with st.spinner(f"AI đang phân tích kênh {k}..."):
                    try:
                        _tk.phan_tich(edit_video.THAM_KHAO_DIR / k, S, log=lambda m: None)
                        st.rerun()
                    except Exception as e:
                        st.error(f"Phân tích lỗi: {e}")
            if pt:
                with st.popover(f"Xem dạng content {k}"):
                    st.markdown(pt.get("mo_ta", ""))
                    st.markdown("**Cách viết:**\n\n" + pt.get("cach_viet", ""))
                    st.markdown("**Kiểu tiêu đề:**\n\n" + pt.get("tieu_de", ""))
        if ref and moi != dung:
            S["edit_kenh_tk"] = moi
            save_settings(S)
        st.markdown("**Tiêu đề mẫu** · gõ vài tiêu đề bác thích (mỗi dòng 1 tiêu đề hoặc 1 dòng của tiêu đề 3 dòng), "
                    "AI đặt tiêu đề theo kiểu này")
        td = st.text_area("Tiêu đề mẫu", value=S.get("edit_tieu_de_mau", ""), height=110, key="ev_td_mau",
                          label_visibility="collapsed",
                          placeholder="vd:\nCHẤN ĐỘNG GIÁ ĐẠM CÁ\nNÔNG DÂN ĐỔ XÔ ĐI MUA\nTỤT TẬN ĐÁY HÔM NAY")
        if td != S.get("edit_tieu_de_mau", ""):
            S["edit_tieu_de_mau"] = td
            save_settings(S)

    # Viết theo: phong cách mẫu (mục 0) hoặc hẳn 1 kênh tham khảo đã học
    da_hoc = [k for k in ref if _tk.doc_phan_tich(edit_video.THAM_KHAO_DIR / k)]
    opts_v = [""] + [f"kenh:{k}" for k in da_hoc]
    cur_v = S.get("edit_viet_theo") or ""

    def _ten_v(x):
        if not x:
            return f"Phong cách mẫu: {S.get('edit_phong_cach') or 'công thức mặc định'}"
        pt = _tk.doc_phan_tich(edit_video.THAM_KHAO_DIR / x[5:])
        return (f"Cách viết kênh {x[5:]} · học {pt.get('so_video', '?')} video"
                + (f" · ~{pt['chu_tb']} chữ" if pt.get("chu_tb") else ""))

    v = st.selectbox("Viết theo", opts_v, index=opts_v.index(cur_v) if cur_v in opts_v else 0, format_func=_ten_v,
                     key="ev_viet_theo",
                     help="Chọn kênh đã học (ở ô 'Tham khảo content kênh khác' phía trên) để AI viết lời giống cách "
                          "kênh đó: mở đầu, nhịp câu, xưng hô, độ dài, cách chốt. Áp dụng cả cho Làm hàng loạt.")
    if v != cur_v:
        S["edit_viet_theo"] = v
        save_settings(S)
    y = st.text_input("Ý tưởng / ưu đãi đợt này (không bắt buộc)", key=f"ev_idea_{sp}",
                      placeholder="vd: mua 2 tặng 1, chỉ hôm nay")
    c = st.columns([1, 1, 2])
    if c[0].button("AI viết kịch bản", type="primary", disabled=not co_ai,
                   help=None if co_ai else "Chưa chọn AI viết kịch bản (ô AI viết kịch bản ở trên)"):
        with st.spinner("AI đang viết..."):
            try:
                pc, mau, them, _ = edit_video.nguon_viet(S)
                r = kich_ban.viet(sp, mau, S, y_tuong=y, phong_cach=pc or None, them=them)
                kb.update(r, giong="")
                kb.pop("nhan", None)  # kịch bản mới: bỏ nhãn riêng của video cũ
                _save_kb(sp, kb)
                for k_ in (f"ev_title_{sp}", f"ev_loi_{sp}"):
                    st.session_state.pop(k_, None)
                st.rerun()
            except Exception as e:
                st.error(f"AI lỗi: {e}")
    if c[1].button("Viết theo công thức (không AI)"):
        kb.update(kich_ban.mau_khong_ai(sp), giong="")
        kb.pop("nhan", None)
        _save_kb(sp, kb)
        for k_ in (f"ev_title_{sp}", f"ev_loi_{sp}"):
            st.session_state.pop(k_, None)
        st.rerun()

    title = st.text_area("Tiêu đề (3 dòng, dòng 1 tô vàng)", value=kb.get("tieu_de", ""), height=90,
                         key=f"ev_title_{sp}")
    loi = st.text_area("Lời đọc (sửa thoải mái trước khi lồng tiếng)", value=kb.get("loi", ""), height=200,
                       key=f"ev_loi_{sp}")
    st.caption(f"{len(loi.split())} chữ, đọc khoảng {len(loi.split()) / 4.6:.0f} giây")
    if title != kb.get("tieu_de") or loi != kb.get("loi"):
        if loi != kb.get("loi"):
            kb["giong"] = ""  # lời đổi thì phải lồng tiếng lại
        kb.update(tieu_de=title, loi=loi)
        _save_kb(sp, kb)
    _nhan(S, sp, kb)
    return kb


def _nhan(S, sp, kb):
    """Nhãn chữ nhỏ nền vàng trên khung (khuôn mẫu: 'phân bón chính hãng'): đổi chữ hoặc bỏ."""
    rieng = kb.get("nhan") is not None
    mac = S.get("edit_nhan")
    hien = kb["nhan"] if rieng else ("phân bón chính hãng" if mac is None else mac)
    c = st.columns([2, 2, 1])
    chu = c[0].text_input("Nhãn chữ nhỏ nền vàng (để trống = bỏ nhãn)", value=hien, key=f"ev_nhan_{sp}",
                          help="Khuôn mẫu đang ghi 'phân bón chính hãng'. Xoá trống để bỏ hẳn nhãn, hoặc gõ chữ khác.")
    pham_vi = c[1].radio("Áp dụng cho", ["Mọi video mới về sau", "Chỉ video này"], index=1 if rieng else 0,
                         key=f"ev_nhan_pv_{sp}", horizontal=True,
                         help="Mọi video mới: lưu làm mặc định (cả làm hàng loạt). Chỉ video này: chỉ kịch bản đang "
                              "mở, AI viết kịch bản mới thì quay về mặc định.")
    c[2].caption("Hiện tại: " + ("riêng video này" if rieng else "mặc định") + " · "
                 + (f"**{hien}**" if hien.strip() else "**không có nhãn**"))
    if pham_vi == "Chỉ video này":
        if kb.get("nhan") != chu:
            kb["nhan"] = chu
            _save_kb(sp, kb)
    else:
        doi = False
        if rieng:
            kb.pop("nhan", None)
            _save_kb(sp, kb)
            doi = True
        if chu != hien or doi:
            S["edit_nhan"] = chu
            save_settings(S)


def _voice(S, sp, kb):
    _voice_settings(S)
    g = kb.get("giong")
    if st.button("Lồng tiếng", type="primary", disabled=not kb.get("loi", "").strip()):
        out = GIONG_DIR / f"{sp}_{time.strftime('%Y%m%d_%H%M%S')}.mp3"
        with st.spinner("Đang lồng tiếng..."):
            try:
                r = edit_video.tao_giong(kb["loi"], out, S, log=lambda m: None)
                kb["giong"] = r["path"]
                _save_kb(sp, kb)
                st.rerun()
            except Exception as e:
                st.error(f"Lồng tiếng lỗi: {e}")
    if g and Path(g).exists():
        st.audio(g)
        st.caption(Path(g).name)


def _scenes(S, sp):
    from . import canh
    idx = canh.doc_index(sp)
    files = edit_video.thu_muc_clip(sp, edit_video.input_root(S))
    doan = [d for v in idx.values() for d in v["doan"]]
    ok = [d for d in doan if canh.dung_duoc(d)]
    by = {l: sum(1 for d in ok if (d.get("loai") or "") == l) for l in ("san_pham", "su_dung", "ket_qua")}
    nguoi = sum(1 for d in doan if canh.co_nguoi(d))
    da = sum(1 for f in files if str(f) in idx)
    tm = edit_video.thu_muc_sp(sp, edit_video.input_root(S))
    st.markdown(f"Thư mục: {', '.join(f'`{d.name}`' for d in tm) or 'chưa có (dùng mục Tự lọc ở trên)'}  \n"
                f"Đã quét **{da}/{len(files)}** video · dùng được **{len(ok)}** đoạn "
                f"(sản phẩm {by['san_pham']}, cách dùng {by['su_dung']}, kết quả {by['ket_qua']}) · "
                f"{nguoi} đoạn có người cho khung 4 ô")
    st.caption("Tool tự bỏ: cảnh có người, chữ/sticker chèn, outro cuối video, ảnh tĩnh / ghép ảnh giật, sản phẩm khác hãng. "
               "Video mới thêm vào thư mục: bấm quét lại, video đã quét sẽ bỏ qua.")
    cur = edit_video.nhip_phong_cach(S)
    v = st.slider("Độ dài mỗi cảnh (giây). Nhỏ hơn = ghép nhiều cảnh hơn", 0.6, 2.5, float(cur), 0.1, key="ev_nhip",
                  help="Video ~35 giây: 1,8 giây ≈ 27 cảnh, 1,2 giây ≈ 34 cảnh, 0,8 giây ≈ 49 cảnh. Áp dụng cho "
                       "chọn cảnh, làm 1 nút và làm hàng loạt.")
    if abs(v - cur) > 0.01:
        S["edit_nhip"] = round(v, 1)
        save_settings(S)
    name = "quet_canh_" + sp
    chay = edit_job.dang_chay(name)
    if st.button("Quét cảnh" if da < len(files) else "Quét lại video mới", disabled=chay):
        edit_job.chay_ngam(name, "quet_canh", sp, env=_env(), flags=_flags())
        st.rerun()
    _job_box(name, "Quét cảnh")
    return len(ok)


XEM_DIR = edit_video.EDIT_DIR / "xem"
TEN_LOAI = {"san_pham": "Sản phẩm", "su_dung": "Cách dùng", "ket_qua": "Kết quả", "khac": "Khác"}


def _anh(path, t):
    """Ảnh nhỏ 1 khung (lưu tạm để không cắt lại)."""
    import hashlib
    from . import canh
    XEM_DIR.mkdir(parents=True, exist_ok=True)
    f = XEM_DIR / (hashlib.md5(f"{path}|{t:.2f}".encode("utf-8")).hexdigest() + ".jpg")
    if not f.exists():
        im = canh.khung(path, t, 200)
        if im is None:
            return None
        import cv2
        cv2.imwrite(str(f), im, [cv2.IMWRITE_JPEG_QUALITY, 80])
    return str(f)


def _preview(S, sp, kb, luoi):
    """Xem trước cảnh theo từng câu, đổi cảnh không ưng."""
    from . import canh
    g = kb.get("giong")
    if not (g and Path(g).exists()):
        st.caption("Lồng tiếng xong mới chọn cảnh được (hoặc bấm nút làm 1 lần ở dưới).")
        return
    clips = kb.get("canh") if kb.get("canh_giong") == g else None
    c = st.columns([1, 1, 3])
    if c[0].button("Chọn cảnh" if not clips else "Chọn lại tất cả", key="ev_chon"):
        with st.spinner("Đang chọn cảnh theo từng câu..."):
            kb["canh"] = edit_video.chon_canh(sp, kb, g, S, luoi=luoi, seed=int(time.time()) % 1000)
            kb["canh_giong"] = g
            _save_kb(sp, kb)
            st.rerun()
    if not clips:
        return
    if c[1].button("Bỏ cảnh đã chọn", key="ev_bo_chon", help="Để tool tự chọn lúc tạo dự án"):
        kb["canh"] = None
        _save_kb(sp, kb)
        st.rerun()
    cau = canh.chia_cau(kb["loi"], 1)
    c[2].caption(f"{len(clips)} cảnh · bấm **Đổi** dưới cảnh không ưng (đổi sang cảnh khác cùng loại).")
    N = 10  # ô nhỏ: 10 cảnh / hàng (anh Sơn thấy 6 ô / hàng to quá)
    for r0 in range(0, len(clips), N):
        cols = st.columns(N)
        for j, cl in enumerate(clips[r0:r0 + N]):
            i = r0 + j
            with cols[j]:
                if isinstance(cl, dict):
                    sub = st.columns(2)
                    for q, (p, s, ln) in enumerate(cl["luoi"]):
                        a = _anh(p, s + ln / 2)
                        if a:
                            sub[q % 2].image(a, width=60)
                    st.caption("Khung 4 ô")
                    if st.button("Đổi 4 người", key=f"ev_doi_{i}"):
                        kb["canh"] = canh.doi_luoi(sp, clips, i, seed=time.time())
                        _save_kb(sp, kb)
                        st.rerun()
                    continue
                p, s, ln = cl[0], cl[1], cl[2]
                a = _anh(p, s + ln / 2)
                if a:
                    st.image(a, width=120)
                loai = cl[4] if len(cl) > 4 else ""
                ci = cl[5] if len(cl) > 5 else None
                st.caption(f"{i + 1}. {TEN_LOAI.get(loai, loai)}" + (f" · câu {ci + 1}" if ci is not None else ""),
                           help=(cau[ci][0] if ci is not None and ci < len(cau) else None))
                if st.button("Đổi", key=f"ev_doi_{i}"):
                    kb["canh"] = canh.doi_canh(sp, clips, i, seed=time.time())
                    _save_kb(sp, kb)
                    st.rerun()


def _khuon(S):
    """Khuôn CapCut + tài nguyên: máy thiếu thì tải từ GitHub về cài."""
    from . import khuon
    tn = edit_video.input_root(S) / edit_video.TAI_NGUYEN
    tpl = S.get("edit_template") or edit_video.TEMPLATE
    co = (capcut_draft.thu_muc_khuon(tpl) / "draft_content.json").exists()
    nhac = edit_video.nhac_nen(edit_video.input_root(S))
    if co and nhac:
        return True
    with st.container(border=True):
        st.warning(("Máy này chưa có dự án mẫu **'" + tpl + "'** trong CapCut. " if not co else "") +
                   ("Thư mục TÀI NGUYÊN chưa có nhạc nền. " if not nhac else "") +
                   "Bấm nút dưới để tải khuôn Reup Aff (khung, người dẫn, nhạc, khoảng 210 MB) từ GitHub và cài tự động.")
        name = "cai_khuon"
        chay = edit_job.dang_chay(name)
        mo = capcut_draft.capcut_dang_mo()
        if mo:
            st.caption("Tắt CapCut trước khi cài.")
        if st.button("Tải và cài khuôn Reup Aff", type="primary", disabled=chay or mo):
            edit_job.chay_ngam(name, "cai_khuon", "x", env=_env(), flags=_flags())
            st.rerun()
        _job_box(name, "Cài khuôn")
    return co


def o_nhan_kenh(S, kenh, cot, key):
    """Ô nhãn nền vàng của kênh (vd PHÂN BÓN CÀ PHÊ): gõ 1 lần, nhớ riêng từng kênh, làm tay + tự động dùng chung."""
    if not kenh:
        return
    cu = edit_video.nhan_kenh(S, kenh)
    chu = cot.text_input(f"Nhãn nền vàng cho {kenh}", value=cu, key=key, max_chars=40,
                         help="Chữ trong ô vàng trên khung (tên kênh). Nhớ riêng từng kênh, dùng chung cho làm tay và "
                              "tự động. Xoá trống = bỏ nhãn.")
    if chu != cu:
        S.setdefault("edit_nhan_kenh", {})[kenh] = chu.strip()
        save_settings(S)


def _project(S, sp, kb, n_ok):
    co_khuon = _khuon(S)
    musics = edit_video.nhac_nen(edit_video.input_root(S))
    opts = [""] + [str(m) for m in musics] + ["none"]
    c = st.columns([2, 2, 1])
    ten = c[0].text_input("Tên dự án CapCut", value=f"SONIX {kich_ban.SAN_PHAM[sp]['ten'].upper()} "
                          f"{time.strftime('%d-%m %H%M')}", key=f"ev_name_{sp}")
    nhac = c[1].selectbox("Nhạc nền", opts, key="ev_music",
                          format_func=lambda x: {"": "Ngẫu nhiên", "none": "Không nhạc"}.get(x, Path(x).stem))
    luoi = c[2].checkbox("Khung 4 ô người dùng", value=True, key="ev_grid")
    kenhs = [c["name"] for c in S.get("channels", []) if c.get("enabled", True)]
    # 1 kênh chung cho mọi sản phẩm (trước đây nhớ riêng từng sản phẩm -> đổi sản phẩm là lặng lẽ đổi kênh)
    nho = (S.get("edit_kenh") or {}).get("reup", "")
    kenh = chon_kenh("Kênh nhận video", kenhs, nho, "ev_kenh_reup_p",
                     trong="Chưa chọn kênh: chỉ tạo dự án CapCut, không tự xuất.")
    _k1, k3 = st.columns([1, 1])
    if kenh != nho:
        S.setdefault("edit_kenh", {})["reup"] = kenh
        save_settings(S)
    # Khuôn CapCut (nền, khung, chữ...): mỗi kênh nhớ 1 khuôn riêng để các kênh không giống nhau
    khuons = capcut_draft.danh_sach_khuon()
    khuon_nho = edit_video.khuon_cua(S, kenh)
    ds_khuon = khuons + ([khuon_nho] if khuon_nho not in khuons else [])
    khuon = k3.selectbox(f"Khuôn CapCut cho {kenh or 'video này'}", ds_khuon, index=ds_khuon.index(khuon_nho),
                         key=f"ev_khuon_{kenh}",
                         help="Khuôn = dự án CapCut tên bắt đầu bằng 'Mẫu' (vd Mẫu 1, Mẫu 2). Muốn sửa khuôn: mở dự án đó "
                              "trong CapCut, sửa nền / chữ / vị trí video, rồi tắt CapCut. Video tạo sau dùng bản đã sửa.")
    if khuon != khuon_nho:
        S.setdefault("edit_khuon_kenh", {})[kenh or ""] = khuon
        save_settings(S)
    if kenh:
        o_nhan_kenh(S, kenh, st, f"ev_nhan_kenh_{kenh}")
        if kb.get("nhan") is not None:
            st.caption(f"Video này đang dùng nhãn riêng **{kb['nhan'] or '(bỏ nhãn)'}** (đặt ở tab 1. Kịch bản).")
    loi_khuon = capcut_draft.kiem_khuon(khuon)
    if loi_khuon:
        st.error(f"Khuôn **{khuon}**: {loi_khuon}")
    else:
        _thieu_hu = capcut_draft.tai_nguyen_thieu(khuon)
        if _thieu_hu:
            st.warning(f"Khuôn **{khuon}** làm trên máy khác, máy này chưa có: {', '.join(map(str, _thieu_hu[:4]))} "
                       "(font / sticker). Video vẫn xuất được nhưng CapCut mở chậm hơn và hỏi *Liên kết tệp* (tool tự bấm Hủy). "
                       f"Muốn nhanh: mở **{khuon}** trong CapCut, bấm vào lớp đó, chọn lại font / sticker đó cho CapCut tải về "
                       "máy này, rồi tắt CapCut.")
    if kenh:
        st.caption(f"Tạo dự án xong, tool **tự xuất 1080p** từ CapCut rồi đưa vào `{kenh}\\CHƯA UP\\"
                   f"{time.strftime('%d.%m.%Y')}\\01.mp4, 02.mp4...`. Lúc xuất tool điều khiển CapCut như người "
                   "(khoảng 1,5 phút / video): **đừng đụng chuột, bàn phím**.")
    with st.expander("Xem trước cảnh theo từng câu (đổi cảnh không ưng)", expanded=bool(kb.get("canh"))):
        _preview(S, sp, kb, luoi)
    mo = capcut_draft.capcut_dang_mo()
    if mo:
        st.info("CapCut đang mở: bấm nút vẫn được, tool sẽ chờ bác tắt CapCut rồi mới ghi dự án.")
    thieu = [m for m, ok in [("lời", kb.get("loi")), ("cảnh (bấm Quét cảnh)", n_ok), ("khuôn CapCut", co_khuon),
                             (f"khuôn {khuon} dùng được", not loi_khuon)] if not ok]
    if thieu:
        st.caption("Còn thiếu: " + ", ".join(thieu))
    name = "lam_video_" + sp
    chay = edit_job.dang_chay(name)
    g = kb.get("giong")
    nhan = "Tạo dự án CapCut" if g and Path(g).exists() else "Lồng tiếng + chọn cảnh + tạo dự án"
    if st.button(nhan, type="primary", disabled=bool(thieu) or chay,
                 help="Chạy nền: lồng tiếng (nếu chưa có), chọn cảnh (hoặc dùng cảnh đã duyệt), tạo dự án CapCut"):
        cfg = edit_job.JOB_DIR / f"{name}.json"
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text(json.dumps({"sp": sp, "kb": str(_kb_path(sp)), "ten": ten, "nhac": nhac, "luoi": luoi,
                                   "kenh": kenh, "khuon": khuon}, ensure_ascii=False), encoding="utf-8")
        edit_job.chay_ngam(name, "lam_video", sp, str(cfg), env=_env(), flags=_flags())
        st.rerun()
    _job_box(name, "Làm video")

    with st.expander("Làm hàng loạt (nhiều video, mỗi video lời khác nhau)"):
        st.caption("AI tự viết lời mới cho từng video (theo phong cách đang chọn, không trùng câu mở), lồng tiếng, chọn "
                   "cảnh, tạo dự án CapCut. Không duyệt lời từng bản: xem lại trong CapCut trước khi xuất.")
        h = st.columns([1, 3])
        n = h[0].number_input("Số video", 1, 10, 3, key="ev_hl_n")
        y = h[1].text_input("Ưu đãi / ý tưởng chung (không bắt buộc)", key="ev_hl_y")
        name2 = "hang_loat_" + sp
        chay2 = edit_job.dang_chay(name2)
        from .config import edit_co_ai
        if st.button(f"Làm {int(n)} video", disabled=chay2 or bool(thieu) or not edit_co_ai(S)):
            cfg = edit_job.JOB_DIR / f"{name2}.json"
            cfg.parent.mkdir(parents=True, exist_ok=True)
            cfg.write_text(json.dumps({"sp": sp, "n": int(n), "y_tuong": y, "nhac": nhac, "luoi": luoi, "kenh": kenh,
                                       "khuon": khuon}, ensure_ascii=False), encoding="utf-8")
            edit_job.chay_ngam(name2, "hang_loat", sp, str(cfg), env=_env(), flags=_flags())
            st.rerun()
        if not edit_co_ai(S):
            st.warning("Làm hàng loạt cần **AI viết lời mới cho từng video**. Chọn **Claude** ở ô *AI viết kịch bản* "
                       "(mục 1. Kịch bản), hoặc dán **Gemini API key** (miễn phí) ở tab Cài đặt, rồi quay lại bấm.")
        elif thieu:
            st.caption("Chưa bấm được vì còn thiếu: " + ", ".join(thieu))
        _job_box(name2, "Làm hàng loạt")

    with st.expander("Xuất dự án có sẵn vào kênh (dự án đã sửa tay trong CapCut)"):
        ds = [n for n in capcut_draft.danh_sach_du_an() if n.upper().startswith("SONIX")]
        chon = st.multiselect("Dự án", ds, key="ev_xuat_ds", help="Danh sách dự án SONIX trong CapCut, mới nhất trước")
        name3 = "xuat_tay"
        chay3 = edit_job.dang_chay(name3)
        if not kenh:
            st.caption("Chọn **Kênh nhận video** ở trên trước.")
        if st.button(f"Xuất {len(chon)} dự án vào {kenh or '...'}", disabled=chay3 or not chon or not kenh):
            cfg = edit_job.JOB_DIR / f"{name3}.json"
            cfg.parent.mkdir(parents=True, exist_ok=True)
            cfg.write_text(json.dumps({"du_an": chon, "kenh": kenh}, ensure_ascii=False), encoding="utf-8")
            edit_job.chay_ngam(name3, "xuat", "tay", str(cfg), env=_env(), flags=_flags())
            st.rerun()
        _job_box(name3, "Xuất video")

    with st.expander("Dự án mẫu & thư mục nguồn"):
        st.markdown(f"Tool chép dự án mẫu **{S.get('edit_template') or edit_video.TEMPLATE}** trong CapCut "
                    "(khung, chữ, người dẫn, màu, mũi tên) rồi thay video, giọng, nhạc, tiêu đề. "
                    "Muốn đổi khung cho mọi video: sửa trong dự án mẫu.")
        S_t = st.text_input("Tên dự án mẫu", value=S.get("edit_template") or edit_video.TEMPLATE, key="ev_tpl")
        S_r = st.text_input("Thư mục nguồn (chứa ĐẠM CÁ, KÍCH RỄ, TÀI NGUYÊN)", value=str(edit_video.input_root(S)),
                            key="ev_root")
        if st.button("Lưu", key="ev_save_paths"):
            S["edit_template"], S["edit_input_root"] = S_t.strip(), S_r.strip()
            save_settings(S)
            st.rerun()


def _loc(S):
    """Tự lọc video lẫn lộn thành thư mục theo sản phẩm (mỗi đợt thư mục mới)."""
    from . import loc_sp
    root = edit_video.input_root(S)
    with st.expander("Tự lọc video theo sản phẩm (đưa video mới vào)"):
        st.markdown("Chọn thư mục chứa video **lẫn lộn** (đặt tên file có tên sản phẩm thì nhận nhanh và chắc hơn). "
                    "Tool nhận ra sản phẩm theo **tên file → chữ trên nhãn → AI xem hình**, rồi đưa mỗi sản phẩm vào "
                    f"1 thư mục **mới** trong `{root}`, tên kèm tên đợt (vd `KÍCH RỄ 13-11-2026`). Thư mục có sẵn giữ "
                    "nguyên. Không nhận ra hoặc nhiều sản phẩm → thư mục `CẦN XEM`. Edit Video tự dùng cả thư mục cũ và mới.")
        from . import phong_cach
        c = st.columns([3, 2, 1])
        src = phong_cach.bo(S["edit_phong_cach"])["source"] if S.get("edit_phong_cach") else ""
        mac_dinh = str(root / phong_cach.SOURCE / src) if src else ""
        nguon = c[0].text_input("Thư mục video cần lọc (source thô của phong cách đang chọn)", value=mac_dinh,
                                key=f"ev_loc_src_{src}", placeholder=r"vd D:\SONIX_EDIT_VIDEO\SOURCE THÔ\Video Aff")
        ten_dot = c[1].text_input("Tên đợt (gắn sau tên thư mục)", value=time.strftime("%d-%m-%Y"), key="ev_loc_dot")
        chuyen = c[2].checkbox("Chuyển (không giữ bản gốc)", key="ev_loc_move")
        trung = loc_sp.trung_ten(root, ten_dot.strip()) if ten_dot.strip() else []
        if trung:
            st.error("Đã có thư mục " + ", ".join(f"`{p.name}`" for p in trung) + " trên máy. Bác đặt **tên đợt khác** "
                     "(vd thêm giờ hoặc số: `13-11-2026 lần 2`).")
        name = "loc_sp_dot"
        chay = edit_job.dang_chay(name)
        ok = nguon.strip() and Path(nguon.strip()).is_dir() and ten_dot.strip() and not trung
        if nguon.strip() and not Path(nguon.strip()).is_dir():
            st.caption("Không thấy thư mục này.")
        if st.button("Bắt đầu lọc", type="primary", disabled=chay or not ok):
            cfg = edit_job.JOB_DIR / "loc_sp.json"
            cfg.parent.mkdir(parents=True, exist_ok=True)
            cfg.write_text(json.dumps({"nguon": nguon.strip(), "ten_dot": ten_dot.strip(), "chuyen": bool(chuyen)},
                                      ensure_ascii=False), encoding="utf-8")
            edit_job.chay_ngam(name, "loc_sp", "dot", str(cfg), env=_env(), flags=_flags())
            st.rerun()
        _job_box(name, "Tự lọc video")


def _thong_tin(S, sp):
    from . import san_pham
    info = kich_ban.SAN_PHAM[sp]
    with st.expander("Thông tin sản phẩm (AI dựa vào đây để viết lời)" + ("" if info.get("thong_tin") else " · CHƯA CÓ"),
                     expanded=not info.get("thong_tin")):
        c = st.columns(2)
        ten = c[0].text_input("Tên đọc trong video", info["ten"], key=f"ev_sp_ten_{sp}")
        qc = c[1].text_input("Quy cách", info["quy_cach"], key=f"ev_sp_qc_{sp}")
        tt = st.text_area("Thành phần · công dụng · cách pha · lưu ý (chỉ ghi điều đúng, AI không bịa thêm)",
                          info.get("thong_tin", ""), height=140, key=f"ev_sp_tt_{sp}")
        nh = st.text_input("Chữ in trên nhãn (để máy nhận ra, cách nhau dấu phẩy, không dấu)",
                           ", ".join(info.get("nhan", [])), key=f"ev_sp_nh_{sp}")
        tf = st.text_input("Từ khoá trong tên file", ", ".join(info.get("ten_file", [])), key=f"ev_sp_tf_{sp}")
        if st.button("Lưu thông tin sản phẩm", key=f"ev_sp_save_{sp}"):
            san_pham.luu(sp, ten=ten.strip(), quy_cach=qc.strip(), thong_tin=tt.strip(),
                         nhan=[san_pham.khong_dau(x.strip()) for x in nh.split(",") if x.strip()],
                         ten_file=[x.strip() for x in tf.split(",") if x.strip()])
            st.success("Đã lưu")
            st.rerun()


QUY_TRINH_REUP_AFF = """
**Quy trình Reup Aff** (dùng video có sẵn, cắt ghép + lồng tiếng AI, dựng bằng khuôn CapCut):

0. **Chuẩn bị (1 lần)**: khuôn CapCut + nhạc (nút *Tải và cài khuôn* nếu máy chưa có) · chọn **phong cách** (mục 0: Mẫu `MẪU/<tên>` + Source thô `SOURCE THÔ/<tên>` + Tài nguyên + Quy trình) → **Tự lọc video theo sản phẩm** từ source thô · mỗi sản phẩm bấm **Quét cảnh** (bỏ cảnh có người, chữ chèn, sản phẩm khác, outro, ảnh tĩnh) · điền **Thông tin sản phẩm** · **Học phong cách** từ video mẫu.
1. **Kịch bản**: chọn sản phẩm → *AI viết kịch bản* (theo phong cách đã học, AI tự soát công dụng / ưu đãi / chính tả) → sửa lời nếu cần.
2. **Lồng tiếng**: Vbee (Ngọc Huyền 2.0, 1.05x) / ElevenLabs / miễn phí.
3. **Chọn cảnh**: tool chọn cảnh theo từng câu (sản phẩm / cách dùng / kết quả), mỗi cảnh tự đẩy lên tránh dải xanh, khung 4 ô người dùng; xem trước, **Đổi** cảnh không ưng.
4. **Dựng + xuất**: chọn **kênh** → bấm 1 nút: tạo dự án CapCut từ khuôn → tự xuất 1080p → `CHƯA UP\\<ngày>\\01.mp4, 02.mp4...` của kênh → Sonix Up Video đăng như video thường.
   Làm nhiều video: **Làm hàng loạt** (mỗi video lời khác nhau).
"""


def _xoay_ui(S, ten_pc):
    """Quy trình Xoay + minh hoạ: chọn SẢN PHẨM -> lấy video xoay chưa làm trong thư mục của sản phẩm đó -> dựng +
    đưa vào CHƯA UP. Video xoay chia sẵn theo thư mục sản phẩm trong SOURCE THÔ\\Xoay."""
    import os
    from . import phong_cach, xoay
    from . import canh as canh_mod
    b = phong_cach.bo(ten_pc)
    if not b["source"]:
        st.warning("Chọn **Source thô** (thư mục video xoay) ở mục 0 trước.")
        return
    d = edit_video.input_root(S) / phong_cach.SOURCE / b["source"]
    xoay.tao_thu_muc_sp(d)
    nhom = xoay.theo_san_pham(d)
    xong = xoay.da_lam()
    sps = list(kich_ban.SAN_PHAM)

    def chua_lam(sp):
        return [v for v in nhom.get(sp, []) if str(v) not in xong]

    with st.container(border=True):
        st.markdown(f"**1. Chọn sản phẩm** · video xoay chia theo thư mục trong `SOURCE THÔ\\{b['source']}`")
        nho = S.get("edit_xoay_sp") or ""
        _o_mau("ev_x_sp")
        sp = st.radio("Sản phẩm muốn làm", sps, horizontal=True, key="ev_x_sp",
                      index=sps.index(nho) if nho in sps else 0,
                      format_func=lambda k: f"{kich_ban.SAN_PHAM[k]['ten']} ({len(chua_lam(k))}/{len(nhom.get(k, []))})")
        if sp != nho:
            S["edit_xoay_sp"] = sp
            save_settings(S)
        st.caption("Số trong ngoặc = video gốc **chưa làm / tổng**. Mỗi video gốc làm 1 lần; hết thì quay thêm rồi bỏ vào "
                   "đúng thư mục sản phẩm.")
        ten_tm = next((p.name for p in d.iterdir() if p.is_dir() and xoay.sp_thu_muc(p.name) == sp),
                      kich_ban.SAN_PHAM[sp]["thu_muc"]) if d.is_dir() else kich_ban.SAN_PHAM[sp]["thu_muc"]
        tm = d / ten_tm
        vids, chua = nhom.get(sp, []), chua_lam(sp)
        c = st.columns([3, 1])
        c[0].markdown(f"Thư mục: `SOURCE THÔ\\{b['source']}\\{ten_tm}` · {len(vids)} video · đã làm "
                      f"{len(vids) - len(chua)} · còn **{len(chua)}** video gốc")
        if c[1].button("Mở thư mục này", key="ev_x_mo"):
            tm.mkdir(parents=True, exist_ok=True)
            os.startfile(str(tm))  # noqa
        if not vids:
            st.info(f"Chưa có video xoay nào của **{kich_ban.SAN_PHAM[sp]['ten']}**. Quay video tay xoay sản phẩm rồi bỏ "
                    f"vào thư mục `{ten_tm}` (bấm Mở thư mục này).")
        elif not chua:
            st.warning(f"**Hết video gốc {kich_ban.SAN_PHAM[sp]['ten']}**: cả {len(vids)} video đã làm rồi. Quay thêm "
                       f"video xoay và bỏ vào thư mục `{ten_tm}`, hoặc tick *Làm lại video đã làm* bên dưới.")
        ngoai = nhom.get("", [])
        if ngoai:
            st.warning(f"Có **{len(ngoai)} video** để ngoài / trong thư mục không rõ sản phẩm (vd "
                       f"{', '.join(v.name for v in ngoai[:3])}...). Bác kéo vào đúng thư mục sản phẩm thì mới dùng được.")
        n_canh = sum(canh_mod.dung_duoc(x) for v in canh_mod.doc_index(sp).values() for x in v["doan"])
        if n_canh < 10:
            st.warning(f"{kich_ban.SAN_PHAM[sp]['ten']} mới có {n_canh} cảnh aff đã quét để chèn minh hoạ: quét cảnh "
                       "sản phẩm này ở phong cách Reup Aff trước.")
        st.caption("Mỗi video: giữ tiếng gốc, chèn 4-5 đoạn x 2 giây cắt từ video aff **cùng sản phẩm** (tua 2x, tắt "
                   "tiếng), khoảng 2/3 che hết khung, 1/3 khung nhỏ góc trên.")
    with st.container(border=True):
        st.markdown("**2. Làm video và đưa vào kênh**")
        kenhs = [c["name"] for c in S.get("channels", []) if c.get("enabled", True)]
        nho_k = (S.get("edit_kenh") or {}).get("xoay", "")
        c = st.columns([2, 1, 1])
        kenh = chon_kenh("Kênh nhận video", kenhs, nho_k, "ev_x_kenh_p", trong="Bấm 1 kênh để nhận video.")
        if kenh != nho_k:
            S.setdefault("edit_kenh", {})["xoay"] = kenh
            save_settings(S)
        lam_lai = st.checkbox("Làm lại video đã làm (ra bản mới, cảnh chèn khác)", key="ev_x_lai")
        nguon = vids if lam_lai else chua
        n = c[1].number_input("Số video lần này", 1, max(1, len(nguon)), min(5, max(1, len(nguon))),
                              key=f"ev_x_n_{sp}")
        so = c[2].selectbox("Số đoạn chèn", [0, 3, 4, 5, 6], format_func=lambda x: "Tự động (4-5)" if x == 0 else str(x),
                            key="ev_x_so")
        ds = nguon[:int(n)]
        if kenh and ds:
            st.caption(f"Làm {len(ds)} video **{kich_ban.SAN_PHAM[sp]['ten']}** → `{kenh}\\CHƯA UP\\"
                       f"{time.strftime('%d.%m.%Y')}\\01.mp4, 02.mp4...` · khoảng 15 giây / video, không cần mở CapCut.")
        name = "xoay_lam"
        chay = edit_job.dang_chay(name)
        if st.button(f"Làm {len(ds)} video {kich_ban.SAN_PHAM[sp]['ten']}", type="primary",
                     disabled=chay or not kenh or not ds or n_canh < 2):
            cfg = edit_job.JOB_DIR / f"{name}.json"
            cfg.parent.mkdir(parents=True, exist_ok=True)
            cfg.write_text(json.dumps({"files": [str(v) for v in ds], "kenh": kenh, "so_chen": int(so), "sp": sp},
                                      ensure_ascii=False), encoding="utf-8")
            edit_job.chay_ngam(name, "xoay", "lam", str(cfg), env=_env(), flags=_flags())
            st.rerun()
        _job_box(name, "Làm video Xoay + minh hoạ")

def tu_dong_tab(S):
    """Tab TikTok > Tự động (luật đăng): xem core/tu_dong_ui.py."""
    from . import tu_dong_ui
    tu_dong_ui.tab_dang(S)


# Màu riêng từng tab của Edit Video (giống thanh tab TikTok, mỗi tab 1 màu)
TAB_EDIT_MAU = ["#2563eb,#06b6d4", "#7c3aed,#db2777", "#f59e0b,#ef4444", "#db2777,#f97316",
                "#16a34a,#84cc16", "#475569,#6366f1", "#1877f2,#38bdf8",
                "#9333ea,#6366f1", "#dc2626,#f97316"]


def _tab_css():
    css = "".join(
        f'.st-key-tab_edit [role="tablist"] [data-testid="stTab"]:nth-child({i + 1})'
        f'{{box-shadow:inset 0 -3px 0 {c.split(",")[0]}88!important}}'
        f'.st-key-tab_edit [role="tablist"] [data-testid="stTab"]:nth-child({i + 1})[aria-selected="true"]'
        f'{{background:linear-gradient(135deg,{c})!important;box-shadow:0 6px 16px {c.split(",")[0]}55!important}}'
        for i, c in enumerate(TAB_EDIT_MAU))
    return f"<style>{css}.st-key-tab_edit [role=\"tablist\"] p{{font-weight:700}}</style>"


def _nut_tu_dong(S) -> bool:
    """Nút TỰ ĐỘNG nổi bật (góc phải, trên mục Sản phẩm): bấm để vào chế độ dựng + đăng tự động / về làm tay."""
    from . import tu_dong
    auto = bool(st.session_state.get("ev_auto"))
    st.markdown("<style>.st-key-ev_auto_btn button{min-height:54px;border:0!important;border-radius:16px!important;"
                "background:linear-gradient(135deg,#16a34a,#22c55e,#06b6d4)!important;color:#fff!important;"
                "box-shadow:0 8px 22px #16a34a66!important;animation:evglow 2.4s ease-in-out infinite}"
                ".st-key-ev_auto_btn button p{font:800 16px/1.2 Montserrat,sans-serif!important;color:#fff!important}"
                ".st-key-ev_auto_btn button:hover{transform:translateY(-2px) scale(1.02)}"
                "@keyframes evglow{0%,100%{box-shadow:0 8px 22px #16a34a55}50%{box-shadow:0 8px 30px #22c55eaa}}"
                "</style>", unsafe_allow_html=True)
    if st.button("✋ Về làm tay từng bước" if auto else "🤖 TỰ ĐỘNG dựng + đăng", key="ev_auto_btn", width="stretch"):
        st.session_state["ev_auto"] = not auto
        st.rerun()
    bat = [f"{k} {c['gio_dung'] if c.get('bat') else c['mot_lan'][11:]}" for k, c in tu_dong.lich_dung(S)]
    td = tu_dong.tien_do()
    st.caption((f"▶ Đang dựng {td.get('kenh', '')} {td.get('xong', 0)}/{td.get('tong', '?')} · " if td else "")
               + (("Lịch: " + ", ".join(bat)) if bat else "Chưa có lịch dựng"))
    return auto


def render(S):
    st.markdown(_tab_css(), unsafe_allow_html=True)
    from . import phong_cach
    phong_cach.chuan_bi(S)  # MẪU / SOURCE THÔ (đổi từ CHƯA LỌC) / TÀI NGUYÊN
    ten_pc = S.get("edit_phong_cach") or ""
    from . import tg_ui, tu_dong_ui
    xoay_pc = bool(ten_pc and phong_cach.bo(ten_pc)["quy_trinh"] == "xoay_minh_hoa")
    top = st.columns([5, 1.6], vertical_alignment="top")
    with top[1]:
        auto = _nut_tu_dong(S)
    if auto:
        with top[0]:
            st.markdown("### 🤖 Làm tự động")
            st.caption("Chọn phong cách, cài 1 lần: tới giờ app tự dựng → tự gắn giỏ, xếp lịch, đăng TikTok.")
        tu_dong_ui.tab_dung(S)
        return
    if xoay_pc:
        with top[0]:
            st.markdown(f"### Phong cách: {ten_pc}")
        t = st.tabs(["Phong cách", "Xoay + minh hoạ", "Quy trình", "Báo lỗi Admin"], key="tab_edit")
        with t[0]:
            st.caption("Mỗi phong cách = Mẫu + Source thô + Tài nguyên + Quy trình dựng")
            _phong_cach(S)
        with t[1]:
            _xoay_ui(S, ten_pc)
        with t[2]:
            st.markdown(QUY_TRINH_REUP_AFF)
        with t[3]:
            tg_ui.render_bao_loi(S, "edit")
        return
    sps = list(kich_ban.SAN_PHAM)
    with top[0]:
        _o_mau("ev_sp")
        sp = st.radio("Sản phẩm", sps, horizontal=True, key="ev_sp",
                      format_func=lambda k: kich_ban.SAN_PHAM[k]["ten"])
    t = st.tabs(["Phong cách", "Thông tin SP", "1. Kịch bản", "2. Lồng tiếng", "3. Cảnh quay",
                 "4. Dựng CapCut", "Lọc video nguồn", "Quy trình", "Báo lỗi Admin"], key="tab_edit")
    with t[0]:
        st.caption("Mỗi phong cách = Mẫu + Source thô + Tài nguyên + Quy trình dựng")
        _phong_cach(S)
    with t[1]:
        _thong_tin(S, sp)
    with t[6]:
        _loc(S)
    with t[7]:
        st.markdown(QUY_TRINH_REUP_AFF)
    with t[8]:
        tg_ui.render_bao_loi(S, "edit")
    with t[2]:
        kb = _script(S, sp)
    with t[3]:
        _voice(S, sp, kb)
    with t[4]:
        n_ok = _scenes(S, sp)
    with t[5]:
        _project(S, sp, kb, n_ok)
