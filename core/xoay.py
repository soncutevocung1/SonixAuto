"""Quy trình "Xoay + minh hoạ": video tự quay xoay sản phẩm (SOURCE THÔ\\Xoay) + chèn vài đoạn cắt từ video aff
cùng sản phẩm (tua nhanh 2x, tắt tiếng) làm minh hoạ, rồi xuất thẳng mp4 1080p bằng ffmpeg (không cần CapCut).

- Âm thanh: giữ tiếng gốc video xoay (Sonix Up Video tự thêm âm thanh yêu thích khi đăng).
- Đoạn chèn: 4-5 đoạn x 2 giây (tua nhanh 2x, tắt tiếng), ~2/3 che hết khung, ~1/3 hiện khung nhỏ góc trên;
  không chèn 1,5 giây đầu (giữ cảnh sản phẩm làm mồi) và 2 giây cuối. Ưu tiên cảnh sử dụng (phun, tưới, rót, pha).
- Không chèn lẻ cảnh có người; đủ 4 video có người thì ghép 1 khung chia 4 ô (nhiều người dùng trong 1 khung).
- Cảnh chèn lấy từ chỉ mục cảnh đã quét của sản phẩm (đã bỏ cảnh có người, chữ chèn, sản phẩm khác...),
  ưu tiên cảnh cách dùng / kết quả trên cây, mỗi đoạn 1 video khác nhau, không lặp lại trong cùng đợt.
- Sản phẩm của video xoay: tên file -> chữ trên nhãn -> AI (core/loc_sp.py), nhớ trong data/edit/xoay.json.
"""
import json
import random
import subprocess
import sys
import time
from pathlib import Path

from .config import DATA_DIR, VIDEO_EXTS
from .video_utils import _ffmpeg, probe

FILE = DATA_DIR / "edit" / "xoay.json"
TOC = 2.0          # tua nhanh đoạn chèn
DAI_CHEN = 2.0     # giây mỗi đoạn chèn trên video
_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def _doc() -> dict:
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"sp": {}, "da_lam": {}}


def _ghi(d: dict):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def ds_video(thu_muc: Path) -> list:
    return sorted(p for p in Path(thu_muc).rglob("*") if p.is_file() and p.suffix.lower() in VIDEO_EXTS)


def sp_thu_muc(ten: str) -> str:
    """Thư mục con của SOURCE THÔ\\Xoay -> mã sản phẩm ('' nếu không rõ). 'ĐẠM CÁ', 'Dam_Ca', 'KÍCH RỄ 2'..."""
    from .kich_ban import SAN_PHAM
    from .san_pham import khong_dau, theo_ten_file
    k = khong_dau(ten)
    for sp, v in SAN_PHAM.items():
        t = khong_dau(v["thu_muc"])
        if k == t or k.startswith(t + " "):
            return sp
    r = theo_ten_file(ten.replace("_", " "))
    return r[0] if len(r) == 1 else ""


def tao_thu_muc_sp(goc: Path):
    """Tạo sẵn 1 thư mục cho mỗi sản phẩm trong SOURCE THÔ\\Xoay (người dùng bỏ video xoay vào đúng thư mục)."""
    from .kich_ban import SAN_PHAM
    goc = Path(goc)
    if not goc.is_dir():
        return
    co = {sp_thu_muc(d.name) for d in goc.iterdir() if d.is_dir()}
    for sp, v in SAN_PHAM.items():
        if sp not in co:
            try:
                (goc / v["thu_muc"]).mkdir(exist_ok=True)
            except OSError:
                pass


def theo_san_pham(goc: Path) -> dict:
    """{mã sản phẩm: [video...]} theo thư mục con; video để ngoài / thư mục lạ -> khoá ''."""
    goc = Path(goc)
    out = {}
    if not goc.is_dir():
        return out
    for p in goc.iterdir():
        if p.is_dir():
            out.setdefault(sp_thu_muc(p.name), []).extend(ds_video(p))
        elif p.suffix.lower() in VIDEO_EXTS:
            out.setdefault("", []).append(p)
    return out


def chua_lam(S: dict, pc: str, sp: str) -> list:
    """Video xoay gốc CHƯA làm của sản phẩm sp trong Source thô của phong cách pc (để làm tự động)."""
    from . import edit_video, phong_cach
    b = phong_cach.bo(pc)
    if not b.get("source"):
        return []
    d = edit_video.input_root(S) / phong_cach.SOURCE / b["source"]
    xong = da_lam()
    return [v for v in theo_san_pham(d).get(sp, []) if str(v) not in xong]


def san_pham_cua(f: Path, S: dict, log=print) -> str:
    """Mã sản phẩm của video xoay ('' nếu không nhận ra)."""
    from . import loc_sp
    d = _doc()
    k = str(f)
    if k not in d["sp"]:
        sp, why = loc_sp.nhan_dien(Path(f), S)
        d["sp"][k] = sp if sp != "can_xem" else ""
        _ghi(d)
        log(f"   {Path(f).name}: {sp} ({why})")
    return d["sp"][k]


def chon_chen(sp: str, n: int, dung: set, seed=None, luoi: bool = True) -> list:
    """n đoạn chèn từ cảnh đã quét của sản phẩm. Mỗi đoạn: (path, giây bắt đầu, số giây trên video) hoặc
    {'luoi': [4 x (path, giây bắt đầu, số giây)]} = 1 khung chia 4 ô, mỗi ô 1 người dùng (cảnh có người KHÔNG chèn
    lẻ, chỉ chèn kiểu nhiều người trong 1 khung). Ưu tiên cảnh sử dụng: phun, tưới, rót, pha."""
    from . import canh
    rnd = random.Random(seed)
    idx = canh.doc_index(sp)
    kho = {"ket_qua": [], "su_dung": [], "san_pham": []}
    nguoi = []
    can = 3.0  # đoạn nguồn tối thiểu (giây gốc); chèn = min(2 giây, đoạn nguồn / 2x)
    for k, v in idx.items():
        if not Path(k).exists():
            continue
        for d in v["doan"]:
            if d["e"] - d["s"] < can or (k, d["s"]) in dung:
                continue
            g = round(min(DAI_CHEN, (d["e"] - d["s"] - 0.1) / TOC), 2)
            l = d.get("loai") or ("san_pham" if d.get("sp") else "ket_qua")
            if canh.dung_duoc(d) and l in kho:
                kho[l].append((k, d["s"], g))
            elif canh.co_nguoi(d):
                nguoi.append((k, d["s"], g))
    # Chỉ lấy cảnh AI đã xem (máy dò sơ hay sót người / khung bình luận chèn chữ); ít quá mới dùng cảnh chưa xem
    ai_xem = {(k, d["s"]) for k, v in idx.items() for d in v["doan"] if "ai_nguoi" in d}
    for l in kho:
        chac = [x for x in kho[l] if (x[0], x[1]) in ai_xem]
        if len(chac) >= 3:
            kho[l] = chac
    chac = [x for x in nguoi if (x[0], x[1]) in ai_xem]
    nguoi = chac if len(chac) >= 4 else nguoi
    for l in kho:
        rnd.shuffle(kho[l])
    rnd.shuffle(nguoi)
    # Ưu tiên cảnh sử dụng (phun, tưới, rót, pha), xen kết quả trên cây và sản phẩm; mỗi đoạn 1 video khác nhau
    thu_tu = ["su_dung", "ket_qua", "su_dung", "san_pham", "su_dung", "ket_qua", "su_dung"]
    out, da_video = [], set()
    i = 0
    while len(out) < n and any(kho.values()) and i < 200:
        l = thu_tu[i % len(thu_tu)]
        i += 1
        for j, (k, s, g) in enumerate(kho[l]):
            if k not in da_video:
                out.append((k, s, g))
                da_video.add(k)
                dung.add((k, s))
                kho[l].pop(j)
                break
    # 1 khung 4 ô người dùng (4 video khác nhau) thay cho 1 đoạn ở giữa, nếu đủ cảnh có người
    if luoi and len(out) >= 3:
        o, seen = [], set()
        for k, s, g in nguoi:
            if k not in seen:
                o.append((k, s, g))
                seen.add(k)
            if len(o) == 4:
                break
        if len(o) == 4:
            g = min(x[2] for x in o)
            for k, s, _ in o:
                dung.add((k, s))
            out[len(out) // 2] = {"luoi": [(k, s, g) for k, s, _ in o]}
    return out


def vi_tri(dur: float, n: int) -> list:
    """Thời điểm bắt đầu các đoạn chèn, rải đều, chừa 1,5 giây đầu và 2 giây cuối."""
    a, b = 1.5, max(1.5 + n * (DAI_CHEN + 1), dur - 2.0 - DAI_CHEN)
    if n == 1:
        return [round((a + b) / 2, 2)]
    return [round(a + (b - a) * i / (n - 1), 2) for i in range(n)]


def _tua(i: int, g: float, a: float, w: int, h: int) -> str:
    """Đầu vào thứ i: tua nhanh TOC lần, cắt đúng g giây, dời tới giây a, phủ kín khung w x h."""
    return (f"[{i}:v]setpts=(PTS-STARTPTS)/{TOC},fps=30,trim=duration={g},setpts=PTS-STARTPTS+{a}/TB,"
            f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1")


def dung_video(src: Path, chen: list, out: Path, seed=None) -> Path:
    """Dựng 1 video: video xoay 1080x1920 + các đoạn chèn (tua nhanh 2x, tắt tiếng), giữ tiếng gốc.
    Đoạn chèn {'luoi': [...]} = khung chia 4 ô (2 x 2) người dùng, che hết khung."""
    rnd = random.Random(seed)
    dur = probe(str(src))["duration"]
    pos = vi_tri(dur, len(chen))
    # khoảng 2/3 che hết khung, 1/3 khung nhỏ; không để 2 khung nhỏ liền nhau; khung 4 ô luôn che hết
    kieu = []
    for c in chen:
        nho = not isinstance(c, dict) and rnd.random() < 0.34 and (not kieu or kieu[-1] != "nho")
        kieu.append("nho" if nho else "full")
    le = [i for i, c in enumerate(chen) if not isinstance(c, dict)]
    if "nho" not in kieu and len(chen) >= 3 and le:
        kieu[min(le, key=lambda i: abs(i - len(chen) // 2))] = "nho"
    args = [_ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-i", str(src)]
    vao = 0

    def them(p, s, g):
        nonlocal vao
        args.extend(["-ss", f"{s:.2f}", "-t", f"{g * TOC + 0.2:.2f}", "-an", "-i", str(p)])
        vao += 1
        return vao
    fl = ["[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,fps=30[b0]"]
    for i, (c, a, k) in enumerate(zip(chen, pos, kieu), 1):
        if isinstance(c, dict):
            o = c["luoi"]
            g = min(x[2] for x in o)
            nhan = []
            for q, (p, s, _) in enumerate(o):
                n_ = them(p, s, g)
                fl.append(_tua(n_, g, a, 540, 960) + f"[o{i}_{q}]")
                nhan.append(f"[o{i}_{q}]")
            fl.append("".join(nhan) + f"xstack=inputs=4:layout=0_0|w0_0|0_h0|w0_h0[c{i}]")
            xy = "x=0:y=0"
        else:
            p, s, g = c
            n_ = them(p, s, g)
            base = _tua(n_, g, a, 1080, 1920)
            if k == "nho":
                fl.append(base + ",scale=470:-2,pad=iw+12:ih+12:6:6:white" + f"[c{i}]")
                xy = "x=W-w-40:y=150"
            else:
                fl.append(base + f"[c{i}]")
                xy = "x=0:y=0"
        fl.append(f"[b{i - 1}][c{i}]overlay={xy}:eof_action=pass:enable='between(t,{a},{a + g})'[b{i}]")
    out.parent.mkdir(parents=True, exist_ok=True)
    args += ["-filter_complex", ";".join(fl), "-map", f"[b{len(chen)}]", "-map", "0:a?",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "-t", f"{dur:.2f}", str(out)]
    r = subprocess.run(args, capture_output=True, text=True, errors="ignore", creationflags=_NO_WINDOW)
    if r.returncode != 0 or not out.exists():
        raise RuntimeError("ffmpeg lỗi: " + (r.stderr or "")[-400:])
    return out


def lam(S: dict, files: list, kenh: str, so_chen: int = 0, log=print, sp_chon: str = "") -> list:
    """Dựng lần lượt các video xoay, đưa vào CHƯA UP\\<ngày>\\NN.mp4 của kênh. Trả về danh sách file đã đưa vào.
    sp_chon: sản phẩm người dùng chọn (video lấy từ thư mục của sản phẩm đó) -> không cần tự nhận sản phẩm."""
    from .xuat_capcut import dua_vao_kenh
    root = S.get("root_folder") or ""
    if not root or not kenh:
        raise ValueError("Chưa chọn kênh / thư mục Sonix Up Video")
    tmp_dir = DATA_DIR / "edit" / "xoay_tam"
    d = _doc()
    dung, out = set(), []
    for i, f in enumerate(files, 1):
        f = Path(f)
        log(f"[{i}/{len(files)}] {f.name}")
        try:
            sp = sp_chon or sp_thu_muc(f.parent.name) or san_pham_cua(f, S, log)
            if not sp:
                log("   bỏ qua: không nhận ra sản phẩm")
                continue
            n = so_chen or (5 if probe(str(f))["duration"] >= 30 else 4)
            chen = chon_chen(sp, n, dung, seed=int(time.time()) + i)
            if len(chen) < 2:
                log(f"   bỏ qua: sản phẩm {sp} chưa có đủ cảnh đã quét (bấm Quét cảnh)")
                continue
            tmp = dung_video(f, chen, tmp_dir / f"{f.stem}_{int(time.time())}.mp4", seed=i)
            dst = dua_vao_kenh(tmp, root, kenh)
            d = _doc()
            d["da_lam"][str(f)] = {"luc": time.strftime("%d/%m/%Y %H:%M"), "ra": str(dst), "sp": sp}
            _ghi(d)
            out.append(dst)
            log(f"   {sp}, chèn {len(chen)} đoạn -> {dst}")
        except Exception as e:
            log(f"   lỗi: {e}")
    log(f"Xong {len(out)}/{len(files)} video vào {kenh}")
    return out


def da_lam() -> dict:
    return _doc().get("da_lam", {})
