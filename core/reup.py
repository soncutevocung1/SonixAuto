"""Xưởng Reup: làm lại video Douyin thành video tiếng Việt.

Các bước cho 1 video (thư mục data/reup/viec/<id>/):
  1. tải video gốc (goc.mp4)
  2. nghe giọng gốc (Whisper, tiếng Trung) -> các câu có mốc thời gian
     video không có lời nói (chỉ có phụ đề cứng): đọc chữ trên hình (RapidOCR) làm câu
  3. dò vùng phụ đề / chữ Trung trên hình (RapidOCR) -> vùng cần làm mờ hoặc che
  4. dịch sang tiếng Việt (AI; không có AI thì Google Dịch), câu ngắn vừa thời gian nói
  5. lồng tiếng từng câu (Vbee / ElevenLabs / giọng của tôi / miễn phí), đặt đúng mốc, câu dài thì đọc nhanh lên
  6. xuất MP4: làm mờ / che vùng chữ gốc, chèn phụ đề Việt, tắt tiếng gốc (tùy chọn), phóng to / lật nhẹ
Trạng thái mỗi video lưu ở viec/<id>/viec.json để giao diện hiện và cho sửa bản dịch giữa chừng.
"""
import json
import math
import re
import subprocess
import sys
import time
from pathlib import Path

from core.config import DATA_DIR
from core.video_utils import _ffmpeg, probe

REUP_DIR = DATA_DIR / "reup"
VIEC_DIR = REUP_DIR / "viec"
KQ_DIR = REUP_DIR / "ket_qua"
TIM_FILE = REUP_DIR / "ket_qua_tim.json"
_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
_CJK = re.compile(r"[\u4e00-\u9fff]")

# Cài đặt mặc định của Xưởng Reup (lưu trong settings với tiền tố reup_)
MAC_DINH = {
    "reup_che": "mo",            # mo = làm mờ vùng chữ gốc | dai = che dải màu | khong = để nguyên
    "reup_mau_dai": "#000000",
    "reup_tieng_goc": 0,         # % âm lượng tiếng gốc giữ lại (0 = tắt hẳn)
    "reup_sub_co": 4.0,          # cỡ chữ phụ đề, % chiều cao video
    "reup_sub_mau": "#FFFFFF",
    "reup_sub_vien": "#000000",
    "reup_sub_font": "Arial",
    "reup_sub_vi_tri": "tu_dong",  # tu_dong = nằm đúng chỗ phụ đề gốc | duoi | giua
    "reup_phong_to": 0,          # % phóng to video (đổi khung hình so với bản gốc)
    "reup_lat": False,           # lật gương trái/phải
    "reup_xung_ho": "em - bác",
    "reup_dung_sua": True,       # dịch xong dừng lại cho bác duyệt sub rồi mới lồng tiếng
    "reup_tu_luu": True,         # video xong tự chép vào <thư mục gốc>\REUP DOUYIN
    "reup_ten_file": "tu_dat",   # tên file tải về: "tu_dat" = ngày_tên video (app tự đặt), "so" = 1, 2, 3...
}


def cai(S: dict, k: str):
    v = S.get(k)
    return MAC_DINH.get(k) if v is None or v == "" else v


def thu_muc_luu(S: dict) -> Path:
    """Thư mục lưu video reup: <thư mục gốc Sonix Up Video>/REUP DOUYIN (vd D:/SONIX_UP_VIDEO/REUP DOUYIN)."""
    from core.channels import default_root
    return Path(S.get("root_folder") or default_root()) / "REUP DOUYIN"


def luu_ve(v: dict, S: dict) -> Path:
    """Chép video xong vào thư mục lưu. Trả về đường dẫn file đã chép."""
    import shutil
    src = Path(v["ra"])
    d = thu_muc_luu(S)
    d.mkdir(parents=True, exist_ok=True)
    cu = Path(v.get("da_tai") or "")
    if v.get("da_tai") and cu.parent == d and cu.exists() and cu.stat().st_size == src.stat().st_size:
        return cu  # đã tải về rồi, không chép thêm bản nữa
    if cai(S, "reup_ten_file") == "so":
        so = [int(f.stem) for f in d.iterdir() if f.is_file() and f.stem.isdigit()]
        dst = d / f"{max(so, default=0) + 1}{src.suffix}"
    else:
        dst = d / src.name
    if not dst.exists() or dst.stat().st_size != src.stat().st_size:
        shutil.copy2(src, dst)
    vv = doc_viec(v["id"]) or v
    vv["da_tai"] = str(dst)
    ghi_viec(vv)
    v["da_tai"] = str(dst)
    return dst


DA_LAM_FILE = REUP_DIR / "da_lam.json"


def danh_dau_ids() -> set:
    """Video bác tự đánh dấu 'đã làm' (làm ở chỗ khác / không muốn thấy nữa)."""
    try:
        return set(json.loads(DA_LAM_FILE.read_text(encoding="utf-8")))
    except Exception:
        return set()


def danh_dau(vid: str, bat: bool = True):
    ds = danh_dau_ids()
    ds = ds | {str(vid)} if bat else ds - {str(vid)}
    DA_LAM_FILE.parent.mkdir(parents=True, exist_ok=True)
    DA_LAM_FILE.write_text(json.dumps(sorted(ds)), encoding="utf-8")


def da_lam_ids() -> set:
    """Video không hiện trong kết quả tìm: đã đưa vào tiến trình / đã xong + bác tự đánh dấu."""
    return {v["id"] for v in ds_viec()} | danh_dau_ids()


def khung_hinh(x: dict) -> str:
    """'doc' (9:16), 'ngang' (16:9) hoặc '' nếu không rõ."""
    c, r = x.get("cao") or 0, x.get("rong") or 0
    if not c or not r:
        return ""
    return "doc" if c > r * 1.1 else "ngang" if r > c * 1.1 else "vuong"


def _run(args, **kw):
    return subprocess.run(args, capture_output=True, creationflags=_NO_WINDOW, **kw)


# =============================== chấm điểm video tìm được ===============================
def diem_tuong_tac(it: dict, now: float = None) -> dict:
    """Điểm số liệu (0-50): tăng nhanh theo giờ + tỉ lệ chia sẻ/lưu (người xem muốn giữ lại, gửi người khác)."""
    now = now or time.time()
    gio = max(1.0, (now - (it.get("dang_luc") or now - 86400 * 30)) / 3600)
    thich = it.get("thich", 0)
    tt = thich + 2 * it.get("binh_luan", 0) + 3 * it.get("chia_se", 0) + 3 * it.get("luu", 0)
    toc = tt / gio  # tương tác mỗi giờ
    d_toc = min(30.0, 30 * math.log10(1 + toc) / math.log10(1 + 3000))
    ti_le = (it.get("chia_se", 0) + it.get("luu", 0)) / max(thich, 1)
    d_ti_le = min(12.0, 12 * ti_le / 0.6)
    d_moi = 8.0 if gio <= 72 else 6.0 if gio <= 24 * 7 else 3.0 if gio <= 24 * 30 else 0.0
    return {"diem": round(d_toc + d_ti_le + d_moi, 1), "toc": round(toc, 1), "gio": round(gio)}


def diem_de_lam(it: dict) -> float:
    """Điểm dễ làm lại (phần đo được, 0-10): độ dài 15-90 giây, video dọc."""
    g = it.get("giay") or 0
    d = 6.0 if 15 <= g <= 90 else 4.0 if 8 <= g <= 150 else 1.0
    if it.get("cao", 0) >= it.get("rong", 0):
        d += 4.0
    return d


SCHEMA_DIEM = {
    "type": "object",
    "properties": {"video": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "id": {"type": "string"},
            "tieu_de_vi": {"type": "string", "description": "dịch mô tả sang tiếng Việt, ngắn"},
            "hop_ngach": {"type": "integer", "description": "0-10: hợp ngách nông nghiệp / nông dân Việt Nam"},
            "de_lam": {"type": "integer", "description": "0-10: dễ làm lại bằng lồng tiếng Việt"},
            "ly_do": {"type": "string", "description": "1 câu lý do, tiếng Việt"},
        },
        "required": ["id", "tieu_de_vi", "hop_ngach", "de_lam", "ly_do"], "additionalProperties": False}}},
    "required": ["video"], "additionalProperties": False,
}

TU_NONG = ("肥", "种", "农", "果", "树", "根", "叶", "虫", "病", "药", "苗", "土", "收", "棚", "菜", "稻", "咖啡",
           "榴莲", "胡椒", "浇", "施", "栽", "园", "芽", "花")


def _ai_json(prompt: str, schema: dict, S: dict, system: str) -> dict:
    """Gọi AI theo mức đã chọn ở Xưởng Dựng video (Claude/Gemini); Claude lỗi tài khoản thì chuyển Gemini."""
    from core import analyze, kich_ban
    from core.config import edit_model, MODELS, EDIT_CLAUDE
    content = [{"type": "text", "text": prompt}]
    ds = [edit_model(S)]
    du = kich_ban._du_phong(S)
    if du and du not in ds:
        ds.append(du)
    loi = None
    for m in ds:
        if m not in MODELS and m not in EDIT_CLAUDE:
            continue
        try:
            if m.startswith("gemini"):
                return analyze._gemini(content, schema, S, m, system=system)
            return analyze._claude(content, schema, S, m, system=system)
        except Exception as e:
            loi = e
    raise RuntimeError(f"Không gọi được AI ({loi or 'chưa có API key Claude/Gemini trong Cài đặt'})")


def co_ai(S: dict) -> bool:
    from core import kich_ban
    from core.config import edit_co_ai
    return edit_co_ai(S) or bool(kich_ban._du_phong(S))


def cham_diem(ds: list, S: dict, log=print) -> list:
    """Chấm điểm 100: số liệu tương tác 50 + hợp ngách 30 + dễ làm lại 20. Sắp xếp điểm cao trước."""
    now = time.time()
    ai = {}
    if ds and co_ai(S):
        for i in range(0, len(ds), 25):
            lo = ds[i:i + 25]
            prompt = ("Đây là các video Douyin (id | thời lượng giây | mô tả). Chấm cho người làm kênh TikTok tiếng Việt "
                      "bán phân bón, thuốc BVTV cho nông dân Tây Nguyên (cà phê, sầu riêng, tiêu, rau màu):\n"
                      "- hop_ngach: nội dung có hợp nông dân Việt Nam không (kỹ thuật trồng, bón phân, sâu bệnh, mẹo vườn = cao; "
                      "giải trí không liên quan = thấp)\n- de_lam: lồng tiếng Việt lên có tự nhiên không (ít phải nhìn mặt "
                      "người Trung nói, không phụ thuộc chữ Trung trên hình, không quảng cáo thương hiệu Trung Quốc = cao)\n"
                      + "\n".join(f"{x['id']} | {x.get('giay')} | {x.get('mo_ta', '')[:200]}" for x in lo))
            try:
                r = _ai_json(prompt, SCHEMA_DIEM, S, "Bạn là chuyên gia nội dung TikTok nông nghiệp Việt Nam.")
                ai.update({str(v["id"]): v for v in r.get("video", [])})
            except Exception as e:
                log(f"AI chấm điểm lỗi ({str(e)[:120]}), chấm theo từ khóa.")
                break
    for it in ds:
        tt = diem_tuong_tac(it, now)
        a = ai.get(it["id"])
        if a:
            ngach = max(0, min(10, int(a["hop_ngach"]))) * 3
            de = max(0, min(10, int(a["de_lam"]))) + diem_de_lam(it)
            it["tieu_de_vi"] = a.get("tieu_de_vi", "")
            it["ly_do"] = a.get("ly_do", "")
        else:
            n = sum(1 for t in TU_NONG if t in it.get("mo_ta", ""))
            ngach = min(30, 8 * n)
            de = 5 + diem_de_lam(it)
        it["diem_tt"] = tt["diem"]
        it["toc_do"] = tt["toc"]
        it["diem_ngach"] = ngach
        it["diem_de"] = round(de, 1)
        it["diem"] = round(tt["diem"] + ngach + de)
    ds.sort(key=lambda x: -x.get("diem", 0))
    return ds


SCHEMA_TU = {"type": "object", "properties": {"tu_khoa": {"type": "array", "items": {"type": "string"}}},
             "required": ["tu_khoa"], "additionalProperties": False}


def tu_khoa_trung(tu: str, S: dict) -> list:
    """Từ khóa tiếng Việt -> 1-3 từ khóa tiếng Trung để tìm trên Douyin (có chữ Trung rồi thì giữ nguyên)."""
    tu = (tu or "").strip()
    if not tu or _CJK.search(tu):
        return [tu] if tu else []
    if co_ai(S):
        try:
            r = _ai_json(f"Đổi từ khóa tìm video sau sang 1-3 từ khóa tiếng Trung giản thể mà người dùng Douyin hay tìm, "
                         f"ngắn gọn: «{tu}»", SCHEMA_TU, S, "Bạn là người am hiểu Douyin và nông nghiệp.")
            out = [t.strip() for t in r.get("tu_khoa", []) if t.strip()]
            if out:
                return out[:3]
        except Exception:
            pass
    g = google_dich([tu], "zh-CN")
    return [g[0]] if g and g[0] else [tu]


# =============================== nghe + đọc chữ ===============================
_WHISPER = None


def _whisper():
    global _WHISPER
    if _WHISPER is None:
        import os
        from faster_whisper import WhisperModel
        _WHISPER = WhisperModel("small", device="cpu", compute_type="int8",
                                cpu_threads=max(2, min(6, (os.cpu_count() or 4) - 1)))
    return _WHISPER


def nghe(video: Path) -> tuple:
    """Giọng nói trong video -> ([{'bd','kt','goc'}] (giây, chữ gốc), mã ngôn ngữ nghe ra).
    Để Whisper tự nhận ngôn ngữ (ép tiếng Trung với video không phải tiếng Trung làm nó thử lại mãi, rất chậm)."""
    import numpy as np
    raw = _run([_ffmpeg(), "-v", "error", "-i", str(video), "-ac", "1", "-ar", "16000", "-f", "s16le", "-"]).stdout
    if not raw:
        return [], ""
    audio = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
    segs, info = _whisper().transcribe(audio, vad_filter=True, beam_size=2, condition_on_previous_text=False,
                                       temperature=[0.0, 0.4])
    out = []
    for s in segs:
        t = (s.text or "").strip()
        if t:
            out.append({"bd": round(s.start, 2), "kt": round(s.end, 2), "goc": t})
    return out, info.language or ""


_OCR = None


def _ocr():
    global _OCR
    if _OCR is None:
        from rapidocr_onnxruntime import RapidOCR
        _OCR = RapidOCR()
    return _OCR


_CO = {}


def _khung(video: Path, t: float, rong: int = 540):
    """1 khung hình (numpy BGR) tại giây t, thu nhỏ về chiều rộng `rong`."""
    import numpy as np
    info = _CO.get(str(video)) or _CO.setdefault(str(video), probe(str(video)))
    w, h = info.get("width") or 720, info.get("height") or 1280
    hh = int(round(h * rong / w / 2) * 2)
    raw = _run([_ffmpeg(), "-v", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1",
                "-vf", f"scale={rong}:{hh}", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]).stdout
    if len(raw) < rong * hh * 3:
        return None
    return np.frombuffer(raw[:rong * hh * 3], np.uint8).reshape(hh, rong, 3)


def doc_chu(video: Path, moi: float = 0, log=print) -> dict:
    """Dò chữ Trung trên hình mỗi `moi` giây (0 = tự chọn theo độ dài: ~1 giây/khung, video dài thưa hơn).
    Trả {'vung': [[x,y,w,h] tỉ lệ 0-1 ...] vùng chữ hay xuất hiện, 'mau': [(t, [(text, box)...])], 'moi'}."""
    dur = probe(str(video)).get("duration") or 0
    moi = moi or (1.0 if dur <= 40 else 1.5 if dur <= 120 else 2.5)
    mau = []
    n = max(1, int(dur / moi))
    for i in range(n):
        t = min(dur - 0.05, i * moi + moi / 2)
        img = _khung(video, t)
        if img is None:
            continue
        H, W = img.shape[:2]
        res, _ = _ocr()(img)
        boxes = []
        for box, text, conf in res or []:
            if conf < 0.6 or not _CJK.search(text):
                continue
            xs = [p[0] for p in box]
            ys = [p[1] for p in box]
            boxes.append((text, (min(xs) / W, min(ys) / H, (max(xs) - min(xs)) / W, (max(ys) - min(ys)) / H)))
        mau.append((round(t, 2), boxes))
    # gom theo dải ngang: chữ nằm cùng 1 độ cao ở >= 25% số khung -> phụ đề / tiêu đề cố định
    dai = []
    for _t, boxes in mau:
        for _txt, (x, y, w, h) in boxes:
            cy = y + h / 2
            for d in dai:
                if abs(d["cy"] - cy) < 0.035:
                    d["n"].add(_t)
                    d["x0"], d["x1"] = min(d["x0"], x), max(d["x1"], x + w)
                    d["y0"], d["y1"] = min(d["y0"], y), max(d["y1"], y + h)
                    d["cao"].append(h)
                    break
            else:
                dai.append({"cy": cy, "n": {_t}, "x0": x, "x1": x + w, "y0": y, "y1": y + h, "cao": [h]})
    vung = []
    for d in dai:
        if len(d["n"]) >= max(2, 0.25 * len(mau)):
            pad = 0.012
            x0, y0 = max(0.0, d["x0"] - pad), max(0.0, d["y0"] - pad)
            x1, y1 = min(1.0, d["x1"] + pad), min(1.0, d["y1"] + pad)
            vung.append([round(x0, 4), round(y0, 4), round(x1 - x0, 4), round(y1 - y0, 4)])
    vung.sort(key=lambda v: -v[1])  # dải thấp nhất (thường là phụ đề) trước
    log(f"   dò chữ: {len(mau)} khung, {len(vung)} vùng chữ Trung cần xử lý")
    return {"vung": vung, "mau": [[t, [[tx, list(b)] for tx, b in bx]] for t, bx in mau], "moi": moi}


def _chu_trong_dai(chu: dict, dai: list) -> list:
    """[(giây, chữ)] nằm trong 1 dải ngang."""
    x, y, w, h = dai
    out = []
    for t, boxes in chu["mau"]:
        txt = "".join(tx for tx, (bx, by, bw, bh) in boxes if y - 0.01 <= by + bh / 2 <= y + h + 0.01).strip()
        if txt:
            out.append((t, txt))
    return out


def cau_tu_chu(chu: dict) -> list:
    """Video không có lời nói: lấy phụ đề cứng làm các câu có mốc thời gian.
    Phụ đề = dải chữ có nội dung THAY ĐỔI theo thời gian (>= 3 câu khác nhau). Dải chữ đứng yên cả video là tiêu đề
    (vd «30亩圣女果，一颗没死» suốt 48 giây) -> không dùng làm lời đọc (lỗi đã gặp 12/12/2026: ra 1 câu dài 48 giây)."""
    moi = chu.get("moi") or 1.0
    best, n_best = None, 0
    for dai in chu.get("vung") or []:
        ds = _chu_trong_dai(chu, dai)
        n = len({t for _, t in ds})
        if n > n_best:
            best, n_best = ds, n
    if not best or n_best < 3:
        return []
    out = []
    for t, txt in best:
        if out and out[-1]["goc"] == txt and t - out[-1]["kt"] <= moi * 1.5:
            out[-1]["kt"] = round(t + moi / 2, 2)
        else:
            out.append({"bd": round(max(0.0, t - moi / 2), 2), "kt": round(t + moi / 2, 2), "goc": txt})
    return out


def gop_cau(cau: list, toi_da: float = 5.5) -> list:
    """Gộp các mẩu câu quá ngắn liền nhau (Whisper hay cắt vụn kiểu «第一» | «30克盐» | «对水30斤») thành câu
    trọn ý <= toi_da giây: dịch đúng ý hơn, giọng đọc liền mạch, phụ đề không nhảy liên tục."""
    out = []
    for c in cau:
        c = dict(c)
        if out:
            p = out[-1]
            moi_y = re.match(r"(第[一二三四五六七八九十\d]|首先|然后|最后|其次)", c["goc"])  # ý mới: không gộp vào câu trước
            het_cau = p["goc"].rstrip()[-1:] in "。！？!?"
            if (not moi_y and not het_cau and c["bd"] - p["kt"] < 0.4 and p["kt"] - p["bd"] < 2.5
                    and c["kt"] - p["bd"] <= toi_da):
                p["goc"] = p["goc"].rstrip("，,。 ") + "，" + c["goc"]
                p["kt"] = c["kt"]
                continue
        out.append(c)
    return out


# =============================== dịch ===============================
SCHEMA_DICH = {"type": "object", "properties": {"cau": {"type": "array", "items": {"type": "string"}}},
               "required": ["cau"], "additionalProperties": False}


def google_dich(ds: list, dich_sang: str = "vi") -> list:
    """Dịch dự phòng không cần key (Google Dịch công khai), từng câu."""
    import requests
    out = []
    for t in ds:
        try:
            r = requests.get("https://translate.googleapis.com/translate_a/single",
                             params={"client": "gtx", "sl": "auto", "tl": dich_sang, "dt": "t", "q": t}, timeout=20)
            out.append("".join(p[0] for p in r.json()[0] if p and p[0]))
        except Exception:
            out.append("")
    return out


def dich(cau: list, S: dict, chu_de: str = "", log=print) -> list:
    """Thêm 'viet' cho từng câu. AI dịch giọng miền Nam, vừa thời gian nói (~4 chữ/giây)."""
    if not cau:
        return cau
    xh = cai(S, "reup_xung_ho")
    if co_ai(S):
        dong = "\n".join(f"{i + 1}. [{c['kt'] - c['bd']:.1f}s, tối đa {max(3, int((c['kt'] - c['bd']) * 4.2))} chữ] "
                         f"{c['goc']}" for i, c in enumerate(cau))
        prompt = (f"Dịch {len(cau)} câu thoại video Douyin sau sang tiếng Việt để LỒNG TIẾNG cho nông dân Việt Nam.\n"
                  f"- Giọng miền Nam, tự nhiên như người thật nói, xưng hô «{xh}».\n"
                  "- Mỗi câu dịch KHÔNG vượt số chữ cho phép (để đọc kịp thời gian), được rút gọn ý phụ.\n"
                  "- Giữ đúng ý chuyên môn (tên bệnh, phân bón, cách làm). ĐỔI ĐƠN VỊ và TÍNH LẠI SỐ: 斤 = 0,5 kg "
                  "(20斤 -> «10 ký»), 公斤 = ký, 亩 ≈ 667 m² (quy ra «1 công đất» = 1.000 m² và nhân số lượng theo, vd "
                  "20斤/亩 -> «khoảng 15 ký mỗi công»), 元 = tệ (bỏ giá tiền Trung Quốc). Nước pha thuốc thì nói LÍT "
                  "(对水30斤 -> «pha 15 lít nước»), không nói «ký nước».\n"
                  "- Lời gốc do máy nghe chép lại nên có chữ đồng âm bị sai (vd 牙虫 = 蚜虫 rệp, 红蜘猪 = 红蜘蛛 nhện đỏ, "
                  "双眉 = 霜霉 sương mai): đoán theo ngữ cảnh nông nghiệp, KHÔNG thêm sâu bệnh / thông tin không có trong câu.\n"
                  "- Bỏ tên thương hiệu, tên shop, số điện thoại, lời kêu gọi mua hàng / theo dõi kênh Trung Quốc "
                  "(câu đó dịch thành câu trống \"\" cũng được).\n- Không thêm câu mới, trả đúng " + str(len(cau)) + " câu theo thứ tự.\n"
                  + (f"Chủ đề video: {chu_de}\n" if chu_de else "") + dong)
        try:
            r = _ai_json(prompt, SCHEMA_DICH, S, "Bạn là biên dịch viên Trung - Việt làm lồng tiếng video nông nghiệp.")
            vi = r.get("cau") or []
            if len(vi) == len(cau):
                for c, v in zip(cau, vi):
                    c["viet"] = v.strip()
                return cau
            log(f"   AI trả {len(vi)}/{len(cau)} câu, dịch lại bằng Google Dịch")
        except Exception as e:
            log(f"   AI dịch lỗi ({str(e)[:120]}), dùng Google Dịch")
    for c, v in zip(cau, google_dich([c["goc"] for c in cau])):
        c["viet"] = v
    return cau


# =============================== lồng tiếng ===============================
def _S_giong(S: dict) -> dict:
    """Giọng dùng chung với Xưởng Dựng video (Vbee / ElevenLabs / Giọng của tôi OmniVoice / miễn phí).
    Trả bản sao để khi giọng lỗi chỉ đổi sang giọng miễn phí cho video đang làm, không đổi cài đặt."""
    return dict(S)


def _pcm(path, sr=24000):
    import numpy as np
    raw = _run([_ffmpeg(), "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"]).stdout
    return np.frombuffer(raw, np.int16).astype(np.float32) / 32768


def _nhanh(path_in, path_out, k: float):
    """Đọc nhanh lên k lần (không đổi cao độ)."""
    f = []
    while k > 2.0:
        f.append("atempo=2.0")
        k /= 2.0
    f.append(f"atempo={k:.3f}")
    _run([_ffmpeg(), "-y", "-v", "error", "-i", str(path_in), "-filter:a", ",".join(f), str(path_out)])


def long_tieng(cau: list, thu_muc: Path, dur: float, S: dict, log=print) -> Path:
    """Tạo giọng từng câu, đặt vào đúng mốc thời gian -> long_tieng.wav dài bằng video.
    Câu đọc dài hơn chỗ trống: đọc nhanh lên tối đa 1.4 lần, vẫn dài thì lấn sang sau (câu sau lùi lại)."""
    import wave
    import numpy as np
    from core import edit_video
    sr = 24000
    S2 = _S_giong(S)
    gd = thu_muc / "giong"
    gd.mkdir(parents=True, exist_ok=True)
    tong = np.zeros(int((dur + 30) * sr), np.float32)
    con_tro = 0.0
    loi_giong = 0
    for i, c in enumerate(cau):
        txt = (c.get("viet") or "").strip()
        if not txt:
            continue
        f = gd / f"{i:03d}.mp3"
        if not f.exists() or f.stat().st_size < 500:
            try:
                edit_video.tao_giong(txt, f, S2, log=lambda m: None)
            except Exception as e:
                if S2.get("edit_voice_engine") != "mien_phi":
                    log(f"   !! Giọng đã chọn lỗi ({str(e)[:160]}). Chuyển sang giọng miễn phí cho video này.")
                    S2["edit_voice_engine"] = "mien_phi"
                try:
                    edit_video.tao_giong(txt, f, S2, log=lambda m: None)
                except Exception as e2:  # máy chủ giọng miễn phí lâu lâu không trả tiếng: bỏ giọng câu này, giữ phụ đề
                    log(f"   !! Câu {i + 1} không tạo được giọng ({str(e2)[:120]}), chỉ hiện phụ đề câu này.")
                    loi_giong += 1
                    if loi_giong > max(2, len(cau) // 3):
                        raise RuntimeError("Giọng đọc lỗi quá nhiều câu, thử lại sau hoặc đổi giọng khác.")
                    continue
        a = _pcm(f, sr)
        trong = (cau[i + 1]["bd"] if i + 1 < len(cau) else dur) - c["bd"]
        dai = len(a) / sr
        if dai > trong > 0.3:
            k = min(1.4, dai / trong)
            f2 = gd / f"{i:03d}_n.wav"
            _nhanh(f, f2, k)
            a = _pcm(f2, sr)
        bd = max(c["bd"], con_tro)
        i0 = int(bd * sr)
        if i0 + len(a) > len(tong):
            tong = np.concatenate([tong, np.zeros(i0 + len(a) - len(tong), np.float32)])
        tong[i0:i0 + len(a)] += a
        con_tro = bd + len(a) / sr + 0.05
        c["bd_doc"], c["kt_doc"] = round(bd, 2), round(con_tro, 2)
        if (i + 1) % 5 == 0:
            log(f"   lồng tiếng {i + 1}/{len(cau)} câu")
    het = max(dur, con_tro)
    tong = np.clip(tong[:int(het * sr)], -1, 1)
    out = thu_muc / "long_tieng.wav"
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((tong * 32767).astype(np.int16).tobytes())
    return out


# =============================== phụ đề + xuất ===============================
def _ass_mau(hex_: str, alpha: int = 0) -> str:
    h = (hex_ or "#FFFFFF").lstrip("#")
    if len(h) != 6:
        h = "FFFFFF"
    return f"&H{alpha:02X}{h[4:6]}{h[2:4]}{h[0:2]}"


def _ass_t(s: float) -> str:
    s = max(0.0, s)
    return f"{int(s // 3600)}:{int(s % 3600 // 60):02d}:{s % 60:05.2f}"


def vi_tri_sub(S: dict, vung: list, W: int, H: int) -> tuple:
    """(MarginV, cỡ chữ px) để phụ đề Việt nằm đúng chỗ phụ đề gốc (đã làm mờ), hoặc dưới / giữa màn hình."""
    co = max(18, int(H * float(cai(S, "reup_sub_co")) / 100))
    vt = cai(S, "reup_sub_vi_tri")
    if vt == "tu_dong" and vung and vung[0][1] > 0.45:
        x, y, w, h = vung[0]
        tam = (y + h / 2) * H
        return max(10, int(H - tam - co * 0.6)), co
    if vt == "giua":
        return int(H * 0.40), co
    return int(H * 0.16), co


def tao_ass(cau: list, out: Path, S: dict, W: int, H: int, vung: list):
    mv, co = vi_tri_sub(S, vung, W, H)
    vien = max(2, co // 12)
    font = cai(S, "reup_sub_font")
    head = ("[Script Info]\nScriptType: v4.00+\nWrapStyle: 0\nScaledBorderAndShadow: yes\n"
            f"PlayResX: {W}\nPlayResY: {H}\n\n[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
            "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
            "MarginR, MarginV, Encoding\n"
            f"Style: Sub,{font},{co},{_ass_mau(cai(S, 'reup_sub_mau'))},&H000000FF,{_ass_mau(cai(S, 'reup_sub_vien'))},"
            f"&H80000000,-1,0,0,0,100,100,0,0,1,{vien},1,2,{int(W * 0.05)},{int(W * 0.05)},{mv},1\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    dong = []
    for c in cau:
        txt = (c.get("viet") or "").strip()
        if not txt:
            continue
        bd, kt = c.get("bd_doc", c["bd"]), c.get("kt_doc", c["kt"])
        txt = txt.replace("{", "(").replace("}", ")")
        dong.append(f"Dialogue: 0,{_ass_t(bd)},{_ass_t(kt)},Sub,,0,0,0,,{txt}")  # libass tự ngắt dòng vừa khung
    out.write_text(head + "\n".join(dong) + "\n", encoding="utf-8")


def _loc_duong_dan(p: Path) -> str:
    """Đường dẫn cho bộ lọc ffmpeg (Windows: 'C\\:/...')."""
    s = str(p).replace("\\", "/")
    return s.replace(":", "\\:").replace("'", "\\'")


def xuat(viec: dict, thu_muc: Path, S: dict, log=print) -> Path:
    """Ghép video cuối: làm mờ/che chữ gốc + phụ đề Việt + giọng Việt (+ tiếng gốc nhỏ nếu chọn)."""
    goc = thu_muc / "goc.mp4"
    info = probe(str(goc))
    W, H = int(info.get("width") or 720), int(info.get("height") or 1280)
    W2, H2 = W - W % 2, H - H % 2
    vung = viec.get("vung") or []
    che = cai(S, "reup_che")
    ass = thu_muc / "phu_de.ass"
    tao_ass(viec["cau"], ass, S, W2, H2, vung)

    f = [f"[0:v]scale={W2}:{H2},setsar=1[v0]"]
    cur = "v0"
    if che != "khong":
        for i, (x, y, w, h) in enumerate(vung):
            X, Y = int(x * W2) // 2 * 2, int(y * H2) // 2 * 2
            ww, hh = max(8, int(w * W2) // 2 * 2), max(8, int(h * H2) // 2 * 2)
            ww, hh = min(ww, W2 - X), min(hh, H2 - Y)
            if che == "dai":
                mau = cai(S, "reup_mau_dai").lstrip("#")
                f.append(f"[{cur}]drawbox=x={X}:y={Y}:w={ww}:h={hh}:color=0x{mau}@1:t=fill[c{i}]")
            else:
                r = max(1, min(24, min(ww, hh) // 2 - 1))  # bán kính mờ (giới hạn theo cỡ vùng)
                rc = max(1, min(12, min(ww, hh) // 4 - 1))
                f.append(f"[{cur}]split[a{i}][b{i}];[b{i}]crop={ww}:{hh}:{X}:{Y},"
                         f"boxblur=luma_radius={r}:luma_power=3:chroma_radius={rc}:chroma_power=3[m{i}];"
                         f"[a{i}][m{i}]overlay={X}:{Y}[c{i}]")
            cur = f"c{i}"
    pt = int(cai(S, "reup_phong_to") or 0)
    if pt > 0:
        k = 1 + pt / 100
        f.append(f"[{cur}]scale=iw*{k:.3f}:-2,crop={W2}:{H2}[z]")
        cur = "z"
    if cai(S, "reup_lat"):
        f.append(f"[{cur}]hflip[l]")
        cur = "l"
    from core.config import BASE_DIR
    fonts = Path("C:/Windows/Fonts") if sys.platform == "win32" else BASE_DIR / "assets"
    f.append(f"[{cur}]ass='{_loc_duong_dan(ass)}':fontsdir='{_loc_duong_dan(fonts)}'[vo]")

    giu = int(cai(S, "reup_tieng_goc") or 0)
    co_tieng_goc = "Audio:" in _run([_ffmpeg(), "-hide_banner", "-i", str(goc)]).stderr.decode("utf-8", "ignore")
    if giu > 0 and co_tieng_goc:
        f.append(f"[0:a]volume={giu / 100:.2f}[g];[1:a]volume=1.0[l1];[g][l1]amix=inputs=2:normalize=0:duration=longest[ao]")
    else:
        f.append("[1:a]anull[ao]")
    out_dir = KQ_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    ten = re.sub(r"[^\w\- ]", "", (viec.get("ten") or viec["id"]))[:50].strip() or viec["id"]
    out = out_dir / f"{time.strftime('%Y%m%d')}_{ten}.mp4"
    lt = thu_muc / "long_tieng.wav"
    dur_lt = probe(str(lt)).get("duration") or info.get("duration") or 0
    args = [_ffmpeg(), "-y", "-v", "error", "-i", str(goc), "-i", str(lt), "-filter_complex", ";".join(f),
            "-map", "[vo]", "-map", "[ao]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart"]
    if dur_lt > (info.get("duration") or 0) + 0.3:  # giọng Việt dài hơn video: giữ khung cuối cho đọc hết
        args[args.index("-filter_complex") + 1] = ";".join(f).replace(
            f"[0:v]scale={W2}:{H2},setsar=1[v0]",
            f"[0:v]scale={W2}:{H2},setsar=1,tpad=stop_mode=clone:stop_duration={dur_lt - info['duration']:.2f}[v0]")
        args += ["-t", f"{dur_lt:.2f}"]
    else:
        args += ["-t", f"{info.get('duration') or dur_lt:.2f}"]
    p = _run(args + [str(out)])
    if p.returncode != 0 or not out.exists():
        raise RuntimeError("Xuất video lỗi: " + p.stderr.decode("utf-8", "ignore")[:900])
    return out


# =============================== quản lý việc ===============================
def viec_file(vid: str) -> Path:
    return VIEC_DIR / str(vid) / "viec.json"


def doc_viec(vid: str) -> dict:
    try:
        return json.loads(viec_file(vid).read_text(encoding="utf-8"))
    except Exception:
        return {}


def ghi_viec(v: dict):
    f = viec_file(v["id"])
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(v, ensure_ascii=False, indent=1), encoding="utf-8")


def ds_viec() -> list:
    """Mọi video trong Xưởng Reup, mới thêm trước."""
    out = []
    if VIEC_DIR.exists():
        for f in VIEC_DIR.glob("*/viec.json"):
            try:
                out.append(json.loads(f.read_text(encoding="utf-8")))
            except Exception:
                pass
    out.sort(key=lambda v: -v.get("them_luc", 0))
    return out


def them_viec(it: dict) -> dict:
    """Đưa 1 video (thông tin Douyin) vào hàng làm."""
    v = doc_viec(it["id"])
    if v:
        return v
    v = {"id": it["id"], "nguon": it, "ten": (it.get("tieu_de_vi") or it.get("mo_ta") or it["id"])[:60],
         "trang_thai": "cho", "them_luc": time.time(), "cau": [], "vung": [], "ra": ""}
    ghi_viec(v)
    return v


def xoa_viec(vid: str):
    import shutil
    shutil.rmtree(VIEC_DIR / str(vid), ignore_errors=True)


TRANG_THAI = {"cho": "Chờ làm", "xep": "Đã xếp hàng, máy làm sau video đang chạy", "dang": "Đang làm",
              "sua": "Chờ bác xem & duyệt bản dịch", "da_duyet": "Đã duyệt, chờ lồng tiếng", "xong": "Xong",
              "loi": "Lỗi"}


def lam(vid: str, S: dict, log=print, tu_buoc: str = "") -> dict:
    """Làm 1 video. tu_buoc='long_tieng': bỏ qua tải/nghe/dịch (bác đã sửa bản dịch), làm tiếp lồng tiếng + xuất."""
    from core import douyin
    v = doc_viec(vid)
    td = VIEC_DIR / str(vid)
    goc = td / "goc.mp4"
    v["trang_thai"], v["loi"] = "dang", ""
    ghi_viec(v)
    try:
        if tu_buoc != "long_tieng":
            log(f"Tải video: {v['ten'][:50]}")
            xem = REUP_DIR / "xem" / f"{vid}.mp4"
            if xem.exists() and not goc.exists():  # đã tải lúc bấm Xem: dùng luôn
                import shutil
                goc.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(xem, goc)
            douyin.tai(v["nguon"], goc, log=log)
            dur = probe(str(goc)).get("duration") or 0
            v["nguon"]["giay"] = round(dur, 1)
            log(f"   {dur:.0f} giây. Dò chữ Trung trên hình...")
            chu = doc_chu(goc, log=log)
            v["vung"] = chu["vung"]
            log("   Nghe giọng gốc...")
            cau, v["ngon_ngu"] = nghe(goc)
            log(f"   nghe ra {len(cau)} câu, ngôn ngữ: {v['ngon_ngu'] or '?'}")
            noi = sum(c["kt"] - c["bd"] for c in cau)
            cs_ = None
            if noi < 0.2 * dur:
                cs = cau_tu_chu(chu)
                if cs:
                    log(f"   ít lời nói ({noi:.0f}s): dịch theo phụ đề cứng trên hình ({len(cs)} câu)")
                    cau = cs_ = cs
            if not cau:
                raise RuntimeError("Video không có lời nói, chỉ có chữ tiêu đề / nhạc nền: không có lời để dịch và "
                                   "lồng tiếng. Nên bỏ video này, chọn video có người nói.")
            n0 = len(cau)
            cau = gop_cau(cau)
            if len(cau) < n0:
                log(f"   gộp {n0} mẩu câu ngắn thành {len(cau)} câu trọn ý")
            log(f"   {len(cau)} câu. Dịch sang tiếng Việt...")
            if v.get("ngon_ngu") == "vi" and cau is not cs_:
                for c in cau:  # video vốn tiếng Việt: giữ lời, chỉ lồng giọng mới
                    c["viet"] = c["goc"]
                v["cau"] = cau
            else:
                v["cau"] = dich(cau, S, chu_de=v["nguon"].get("mo_ta", ""), log=log)
            ghi_viec(v)
            from core.config import load_settings
            if cai(load_settings(), "reup_dung_sua"):  # đọc lại lúc này: bác đổi chế độ duyệt giữa chừng vẫn ăn
                v["trang_thai"] = "sua"
                ghi_viec(v)
                log("Dịch xong: chờ bác xem & duyệt bản dịch (tab Tiến trình).")
                return v
        dur = probe(str(goc)).get("duration") or 0
        log("   Lồng tiếng...")
        for c in v["cau"]:
            c.pop("bd_doc", None)
            c.pop("kt_doc", None)
        import shutil
        shutil.rmtree(td / "giong", ignore_errors=True)  # bản dịch có thể đã sửa: đọc lại hết
        long_tieng(v["cau"], td, dur, S, log=log)
        log("   Xuất video...")
        out = xuat(v, td, S, log=log)
        v["ra"], v["trang_thai"], v["xong_luc"] = str(out), "xong", time.time()
        ghi_viec(v)
        log(f"XONG: {out}")
        if cai(S, "reup_tu_luu"):
            try:
                log(f"   Đã lưu vào {luu_ve(v, S)}")
            except Exception as e:
                log(f"   (Không chép được vào thư mục lưu: {str(e)[:150]})")
    except BaseException as e:
        v["trang_thai"], v["loi"] = "loi", str(e)[:400] or "Đã hủy giữa chừng"
        ghi_viec(v)
        raise
    return v
