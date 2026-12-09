"""Sonix Edit Video: nối cả quy trình kịch bản -> giọng -> chọn cảnh -> dự án CapCut."""
import json
import os
import random
import re
import time
from pathlib import Path

from core import capcut_draft, giong, kich_ban, vbee
from core.config import DATA_DIR, VIDEO_EXTS
from core.video_utils import probe

EDIT_DIR = DATA_DIR / "edit"
INPUT_ROOT = Path(r"D:\SONIX_EDIT_VIDEO")
INPUT_OLD = Path(r"D:\VIDEO_INPUT")  # tên cũ trước bản 2.5.2 (core/doi_thu_muc.py tự đổi tên)
TAI_NGUYEN = "TÀI NGUYÊN"
TEMPLATE = "mẫu"
THAM_KHAO_DIR = EDIT_DIR / "tham_khao"


def input_root(S: dict = None) -> Path:
    p = (S or {}).get("edit_input_root")
    if p:
        return Path(p)
    return INPUT_ROOT if INPUT_ROOT.exists() or not INPUT_OLD.exists() else INPUT_OLD


def thu_muc_sp(sp_key: str, root: Path = None) -> list:
    """Mọi thư mục của sản phẩm: "KÍCH RỄ", "KÍCH RỄ 13-11-2026" (các đợt tự lọc)... (so không phân biệt dấu)."""
    from core.san_pham import khong_dau, theo_ten_file
    root = Path(root or input_root())
    ten = khong_dau(kich_ban.SAN_PHAM[sp_key]["thu_muc"])
    if not root.exists():
        return []
    out = [d for d in root.iterdir() if d.is_dir() and (khong_dau(d.name) == ten
                                                         or khong_dau(d.name).startswith(ten + " "))]
    # Thư mục sản phẩm bên trong source thô của phong cách đang chọn (vd SOURCE THÔ\Video Aff\Dam_Ca,
    # TC01_Kich_Re...): nhận theo tên thư mục; thư mục không rõ sản phẩm (Khong_Chac_Chan, Video_AI) bỏ qua
    for src in _source_dirs(root):
        for d in src.iterdir():
            if d.is_dir() and theo_ten_file(d.name.replace("_", " ")) == [sp_key]:
                out.append(d)
    return sorted(set(out))


def _source_dirs(root: Path) -> list:
    """Thư mục source thô gắn với phong cách đang chọn (không chọn phong cách: mọi thư mục trong SOURCE THÔ)."""
    from core import phong_cach
    from core.config import load_settings
    goc = root / phong_cach.SOURCE
    if not goc.is_dir():
        return []
    try:
        S = load_settings()
        pc = os.environ.get("SONIX_PHONG_CACH") or S.get("edit_phong_cach")  # việc tự động dựng theo phong cách riêng
        src = phong_cach.bo(pc)["source"] if pc else ""
    except Exception:
        src = ""
    if src:
        return [goc / src] if (goc / src).is_dir() else []
    return [d for d in goc.iterdir() if d.is_dir()]


def thu_muc_clip(sp_key: str, root: Path = None) -> list:
    out = []
    for folder in thu_muc_sp(sp_key, root):
        out += [p for p in folder.rglob("*") if p.suffix.lower() in VIDEO_EXTS]
    return sorted(set(out))


def nhac_nen(root: Path = None) -> list:
    folder = Path(root or INPUT_ROOT) / TAI_NGUYEN
    if not folder.exists():
        return []
    return sorted(p for p in folder.glob("*") if p.suffix.lower() in VIDEO_EXTS | {".mp3", ".m4a", ".wav"}
                  and "meme" not in p.stem.lower())


def kich_ban_tham_khao() -> dict:
    """{tên kênh: [lời...]} đã quét."""
    out = {}
    if THAM_KHAO_DIR.exists():
        for f in THAM_KHAO_DIR.glob("*/kich_ban.json"):
            try:
                out[f.parent.name] = [v["loi"] for v in json.loads(f.read_text(encoding="utf-8")).values() if v.get("loi")]
            except Exception:
                pass
    return out


def kenh_dung(S: dict) -> list:
    """Các kênh tham khảo đang bật để AI học khi viết (mặc định: tất cả)."""
    co = sorted(kich_ban_tham_khao())
    chon = S.get("edit_kenh_tk")
    return co if chon is None else [k for k in chon if k in co]


def nguon_viet(S: dict) -> tuple:
    """Viết theo đâu (ô 'Viết theo' ở mục 1. Kịch bản): S['edit_viet_theo'] = '' (phong cách mẫu ở mục 0)
    hoặc 'kenh:<tên kênh tham khảo>'. Trả về (phong_cach, [lời mẫu], phần thêm vào lời nhắc, tên hiển thị)."""
    from core import mau, tham_khao
    chon = S.get("edit_viet_theo") or ""
    if chon.startswith("kenh:"):
        k = chon[5:]
        pc, loi = tham_khao.phong_cach_kenh(THAM_KHAO_DIR / k)
        if pc:
            return pc, loi, goi_y_viet(S, True, chi_tieu_de=True), f"kênh {k}"
    _p = mau.doc(S["edit_phong_cach"]) if S.get("edit_phong_cach") else {}
    pc = _p if _p.get("nhip") or _p.get("cach_viet") else {}
    if pc:
        return pc, mau.loi_mau(pc["ten"]), goi_y_viet(S, True), f"phong cách {pc['ten']}"
    ref = kich_ban_tham_khao()
    return {}, [x for k in kenh_dung(S) for x in ref.get(k, [])], goi_y_viet(S, False), "công thức mặc định"


def goi_y_viet(S: dict, co_phong_cach: bool, chi_tieu_de: bool = False) -> str:
    """Phần thêm vào lời nhắc AI khi viết: dạng content kênh tham khảo đã phân tích + tiêu đề mẫu người dùng nhập.
    co_phong_cach: đang viết theo phong cách mẫu -> thêm vài kịch bản của kênh tham khảo (không thì chúng đã là mẫu)."""
    from core import tham_khao
    ref = kich_ban_tham_khao()
    phan = []
    for k in ([] if chi_tieu_de else kenh_dung(S)):  # viết theo hẳn 1 kênh -> không trộn kênh khác
        pt = tham_khao.doc_phan_tich(THAM_KHAO_DIR / k)
        if pt:
            phan.append(f"* Kênh {k}:\n{pt.get('mo_ta', '')}\nCách viết: {pt.get('cach_viet', '')}\n"
                        f"Kiểu tiêu đề: {pt.get('tieu_de', '')}")
        if co_phong_cach and ref.get(k):
            phan.append(f"Vài kịch bản của kênh {k}:\n" + "\n---\n".join(ref[k][:2]))
    out = ""
    if phan:
        out += ("\nDẠNG CONTENT KÊNH THAM KHẢO (học cách giật tít, dẫn dắt, chốt; KHÔNG chép câu, KHÔNG lấy sản phẩm "
                "hay công dụng của họ):\n" + "\n\n".join(phan) + "\n")
    td = (S.get("edit_tieu_de_mau") or "").strip()
    if td:
        out += ("\nTIÊU ĐỀ MẪU bác chủ kênh thích (đặt tiêu đề theo kiểu này, thay đúng tên sản phẩm, vẫn giữ quy tắc "
                f"3 dòng IN HOA, mỗi dòng tối đa 32 ký tự):\n{td}\n")
    return out


def tao_giong(loi: str, out: Path, S: dict, log=print) -> dict:
    """Theo Cài đặt: edit_voice_engine = 'omnivoice' | 'vbee' | 'eleven' | 'mien_phi'.
    Giọng của tôi (OmniVoice) lỗi thì tự chuyển sang Vbee (nếu có mã), không thì giọng miễn phí."""
    out = Path(out)
    eng = S.get("edit_voice_engine", "vbee")
    if eng == "omnivoice":
        from core import giong_cua_toi as omnivoice
        try:
            log("Giọng của tôi (OmniVoice) đang đọc...")
            return omnivoice.tao_giong(loi, out, S, log)
        except Exception as e:
            log(f"Giọng của tôi lỗi ({str(e)[:200]}), chuyển sang giọng dự phòng...")
            eng = "vbee"
    if eng == "eleven":
        from core import elevenlabs
        k = elevenlabs.key(S)
        if k:
            log("ElevenLabs đang lồng tiếng...")
            elevenlabs.tao_giong(loi, str(out), k, S.get("eleven_voice", ""), S.get("eleven_model") or
                                 elevenlabs.DEFAULT_MODEL, float(S.get("eleven_speed") or 1.0))
            return {"path": str(out), "duration": probe(str(out))["duration"], "nguon": "elevenlabs"}
        raise elevenlabs.ElevenError("Chưa có mã ElevenLabs: dán vào mục Kết nối ElevenLabs")
    app_id, token = vbee.keys(S)
    if eng == "vbee" and app_id and token:
        log("Vbee đang lồng tiếng...")
        vbee.tao_giong(loi, str(out), app_id, token, S.get("vbee_voice") or vbee.DEFAULT_VOICE,
                       float(S.get("vbee_speed") or vbee.DEFAULT_SPEED))
        return {"path": str(out), "duration": probe(str(out))["duration"], "nguon": "vbee"}
    log("Giọng miễn phí (Microsoft) đang đọc...")
    rate = f"{round((float(S.get('free_speed') or 1.2) - 1) * 100):+d}%"
    g = giong.giong_mien_phi(loi, str(out), S.get("free_voice") or "vi-VN-HoaiMyNeural", rate=rate)
    g["nguon"] = "mien_phi"
    return g


def ten_an_toan(s: str) -> str:
    return re.sub(r'[<>:"/\\|?*]', " ", s).strip()[:80] or "SONIX"


NHIP_MAC_DINH = 1.2  # giây mỗi cảnh trên timeline (mẫu Reup Aff ~1.8 giây; anh Sơn muốn nhiều cảnh hơn)


def nhan_kenh(S: dict, kenh: str = ""):
    """Nhãn nền vàng của kênh (nhớ riêng từng kênh). Kênh chưa đặt -> tên kênh viết hoa (vd PHÂN BÓN CÀ PHÊ).
    Không có kênh -> mặc định chung (Cài đặt) > như khuôn."""
    if kenh:
        d = S.get("edit_nhan_kenh") or {}
        return d[kenh] if kenh in d else kenh.upper()
    return S.get("edit_nhan")


def nhan_cua(kb: dict, S: dict, kenh: str = ""):
    """Nhãn chữ nhỏ nền vàng của video: riêng video này (kb['nhan']) > nhãn của kênh nhận video > mặc định chung."""
    if kb.get("nhan") is not None:
        return kb["nhan"]
    return nhan_kenh(S, kenh)


def nhip_phong_cach(S: dict) -> float:
    """Giây mỗi cảnh: theo thanh 'Độ dài mỗi cảnh' ở Edit Video (mặc định 1,2 giây)."""
    try:
        return float(S.get("edit_nhip") or NHIP_MAC_DINH)
    except (TypeError, ValueError):
        return NHIP_MAC_DINH


def chon_canh(sp_key: str, kb: dict, giong_path: str, S: dict, luoi: bool = True, seed=None) -> list:
    from core import canh
    dur = probe(giong_path)["duration"]
    return canh.chon(sp_key, canh.chia_cau(kb["loi"], dur), seed=seed, luoi=luoi, nhip=nhip_phong_cach(S))


def khuon_cua(S: dict, kenh: str = "") -> str:
    """Khuôn CapCut dùng cho kênh nhận video (nhớ riêng từng kênh, mục 4); chưa chọn -> khuôn mặc định."""
    return ((S.get("edit_khuon_kenh") or {}).get(kenh or "") or S.get("edit_template") or TEMPLATE)


def tao_du_an(sp_key: str, kb: dict, giong_path: str, S: dict, ten: str = "", nhac: str = "", luoi: bool = True,
              seed=None, nhip: float = None, clips: list = None, khuon: str = "", kenh: str = "") -> dict:
    """Chọn cảnh theo câu thoại (hoặc dùng clips đã duyệt) rồi tạo dự án CapCut.
    nhac: đường dẫn file nhạc, '' = ngẫu nhiên, 'none' = không. nhip: giây mỗi cảnh (None = theo phong cách đang chọn)."""
    from core import canh
    if not clips:
        dur = probe(giong_path)["duration"]
        clips = canh.chon(sp_key, canh.chia_cau(kb["loi"], dur), seed=seed, luoi=luoi,
                          nhip=nhip_phong_cach(S) if nhip is None else nhip)
    clips = [c if isinstance(c, dict) else tuple(c) for c in clips]
    if not clips:
        raise capcut_draft.CapCutError("Chưa có cảnh dùng được. Bấm 'Quét cảnh' cho sản phẩm này trước.")
    if nhac == "none":
        music = ""
    else:
        musics = nhac_nen(input_root(S))
        src = nhac or (str(random.choice(musics)) if musics else "")
        music = capcut_draft.tach_nhac(src, EDIT_DIR / "nhac") if src else ""
    ten = ten_an_toan(ten or f"SONIX {kich_ban.SAN_PHAM[sp_key]['ten']} {time.strftime('%d-%m %H%M')}")
    return capcut_draft.tao_du_an(khuon or S.get("edit_template") or TEMPLATE, ten, clips, giong_path, music,
                                  kb["tieu_de"],
                                  nhan=nhan_cua(kb, S, kenh))


def cho_capcut_tat(log=print, phut: int = 30):
    """Chờ người dùng tắt CapCut (tối đa `phut` phút)."""
    if not capcut_draft.capcut_dang_mo():
        return
    log("CapCut đang mở: bác tắt CapCut để tool ghi dự án (tool chờ tối đa 30 phút)...")
    end = time.time() + phut * 60
    while capcut_draft.capcut_dang_mo():
        if time.time() > end:
            raise capcut_draft.CapCutError("Chờ quá lâu, CapCut vẫn mở")
        time.sleep(5)


def xuat(ten_du_an: list, S: dict, kenh: str, log=print) -> list:
    """Tự xuất 1080p từ CapCut rồi đưa vào CHƯA UP\\<ngày>\\NN.mp4 của kênh."""
    from core import xuat_capcut
    cho_capcut_tat(log)
    log(f"Tự xuất {len(ten_du_an)} video vào kênh {kenh} (đừng đụng chuột / bàn phím, ~1,5 phút / video)...")
    out = xuat_capcut.xuat_va_dua(ten_du_an, S, kenh, log=log)
    log(f"Đã đưa {len(out)}/{len(ten_du_an)} video vào CHƯA UP của {kenh}")
    return out


def lam_video(sp_key: str, kb: dict, S: dict, ten: str = "", nhac: str = "", luoi: bool = True, seed=None,
              log=print, kenh: str = "", khuon: str = "") -> dict:
    """1 nút: lồng tiếng (nếu chưa có / lời đã đổi) -> chọn cảnh (hoặc dùng cảnh đã duyệt) -> tạo dự án CapCut."""
    g = kb.get("giong")
    if not g or not Path(g).exists():
        g = tao_giong(kb["loi"], EDIT_DIR / "giong" / f"{sp_key}_{time.strftime('%Y%m%d_%H%M%S')}.mp3", S, log)["path"]
        kb["giong"], kb["canh"] = g, None
        log(f"Giọng xong: {probe(g)['duration']:.1f} giây")
    clips = kb.get("canh") if kb.get("canh_giong") == g else None
    if clips:
        log(f"Dùng {len(clips)} cảnh đã duyệt")
    else:
        log("Chọn cảnh theo từng câu...")
        clips = chon_canh(sp_key, kb, g, S, luoi=luoi, seed=seed)
        try:  # nhớ cảnh đã dùng -> video sau đổi cảnh mở đầu, ưu tiên cảnh chưa dùng
            from core import canh
            canh.ghi_da_dung(sp_key, clips)
        except Exception:
            pass
    cho_capcut_tat(log)
    khuon = khuon or khuon_cua(S, kenh)
    log(f"Tạo dự án CapCut từ khuôn '{khuon}'...")
    log(f"Nhãn nền vàng: {nhan_cua(kb, S, kenh) or '(bỏ nhãn)'}")
    r = tao_du_an(sp_key, kb, g, S, ten=ten, nhac=nhac, luoi=luoi, clips=clips, khuon=khuon, kenh=kenh)
    log(f"Đã tạo dự án: {r['name']} ({r['duration']:.1f} giây)")
    if kenh:
        xuat([r["name"]], S, kenh, log)
    return r


def hang_loat(sp_key: str, n: int, S: dict, y_tuong: str = "", nhac: str = "", luoi: bool = True, log=print,
              kenh: str = "", khuon: str = "", files: list = None) -> list:
    """Làm n video liền: mỗi video AI viết lời mới (khác các bản trước) -> lồng tiếng -> chọn cảnh -> dự án CapCut.
    files: (không bắt buộc) danh sách nhận đường dẫn các video đã xuất vào kênh."""
    pc, mau_loi, them, ten_viet = nguon_viet(S)
    log(f"Viết theo {ten_viet}")
    da, out = [], []
    stamp = time.strftime("%d-%m %H%M")
    for i in range(1, n + 1):
        log(f"=== Video {i}/{n}: AI viết lời...")
        y = y_tuong + (("\nĐÃ VIẾT CÁC BẢN SAU, bản này phải khác câu mở và cách dẫn: " + " | ".join(da[-4:]))
                       if da else "")
        try:
            kb = kich_ban.viet(sp_key, mau_loi, S, y_tuong=y, phong_cach=pc or None, them=them)
        except Exception as e:
            log(f"Viết lời lỗi: {e}")
            if kich_ban._loi_tai_khoan(e):  # hết tiền / sai key, không có AI dự phòng: video sau cũng lỗi -> dừng
                log("✖ DỪNG: tài khoản AI viết lời hết tiền / sai key, và chưa có Gemini key để dùng thay. "
                    "Nạp tiền Claude hoặc điền Gemini key ở Cài đặt rồi làm lại.")
                break
            continue
        if kich_ban._CLAUDE_HONG and not getattr(kich_ban, "_da_bao", False):
            kich_ban._da_bao = True
            log("!! Claude hết tiền / lỗi tài khoản -> tự chuyển sang Gemini (miễn phí) để viết lời")
        da.append(kb["loi"][:80])
        if kenh and kb.get("nhan") is None:  # nhãn nền vàng theo kênh nhận video (vd PHÂN BÓN CÀ PHÊ)
            kb["nhan"] = nhan_kenh(S, kenh)
        luu = EDIT_DIR / "hang_loat" / f"{sp_key}_{time.strftime('%Y%m%d_%H%M%S')}_{i}.json"
        luu.parent.mkdir(parents=True, exist_ok=True)
        luu.write_text(json.dumps(kb, ensure_ascii=False, indent=1), encoding="utf-8")  # lời từng video để xem lại
        try:
            r = lam_video(sp_key, kb, S, ten=f"SONIX {kich_ban.SAN_PHAM[sp_key]['ten'].upper()} {stamp} #{i}",
                          nhac=nhac, luoi=luoi, seed=i * 7, log=log, khuon=khuon or khuon_cua(S, kenh))
            out.append(r)
        except Exception as e:
            log(f"Video {i} lỗi: {e}")
            if "hết lượt" in str(e):  # dịch vụ lồng tiếng hết lượt: video sau cũng lỗi -> dừng, khỏi tốn tiền AI viết lời
                log(f"✖ DỪNG làm thêm: lồng tiếng hết lượt. Đã làm {len(out)} video; lời các video đã viết lưu ở "
                    f"data\\edit\\hang_loat. Nạp thêm lượt rồi bấm làm tiếp số còn thiếu ({n - len(out)} video).")
                break
    log(f"Xong {len(out)}/{n} video")
    if kenh and out:
        ra = xuat([r["name"] for r in out], S, kenh, log)
        if files is not None:
            files.extend(ra)
    return out
