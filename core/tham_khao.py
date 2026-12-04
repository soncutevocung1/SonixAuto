"""Quét kịch bản từ kênh TikTok tham khảo: lấy danh sách video, tải tiếng, chép lời (chạy trên máy)."""
import json
import subprocess
import sys
from pathlib import Path

from core.video_utils import _ffmpeg

_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
_MODEL = None


def danh_sach_video(url: str, n: int = 15) -> list:
    """URL kênh (https://www.tiktok.com/@ten) hoặc 1 video -> [{'id','url','title','views'}...] mới nhất."""
    import yt_dlp
    opts = {"quiet": True, "skip_download": True, "extract_flat": True, "playlistend": n}
    with yt_dlp.YoutubeDL(opts) as y:
        info = y.extract_info(url, download=False)
    entries = info.get("entries") or [info]
    out = []
    for e in entries[:n]:
        vid = e.get("id")
        u = e.get("url") or e.get("webpage_url") or url
        if vid and "/video/" not in u and "@" in url:
            u = url.rstrip("/").split("?")[0] + f"/video/{vid}"
        out.append({"id": vid, "url": u, "title": e.get("title") or e.get("description") or "",
                    "views": e.get("view_count")})
    return out


_JS_LINK = """() => [...document.querySelectorAll('a[href*="/video/"]')].map(a => a.href.split('?')[0])"""


def danh_sach_trinh_duyet(url: str, n: int = 150, log=print) -> list:
    """Mở trang kênh bằng Chrome chạy ẩn (hồ sơ trắng, tạo mới mỗi lần), cuộn để lấy tối đa n video kèm lượt xem.
    yt-dlp không đọc được trang kênh TikTok nữa ("Unable to extract secondary user ID")."""
    import shutil
    import tempfile
    import time
    from playwright.sync_api import sync_playwright
    from core.tiktok import chrome_exe
    ten = url.rstrip("/").split("?")[0].split("/")[-1]
    items, links = {}, []
    prof = Path(tempfile.mkdtemp(prefix="sonix_tk_"))

    def on_resp(r):
        if "/api/post/item_list" not in r.url:
            return
        try:
            for it in r.json().get("itemList") or []:
                vid = str(it.get("id"))
                items[vid] = {"id": vid, "url": f"https://www.tiktok.com/{ten}/video/{vid}",
                              "title": it.get("desc") or "", "views": (it.get("stats") or {}).get("playCount") or 0,
                              "dur": (it.get("video") or {}).get("duration") or 0}
        except Exception:
            pass

    try:
        with sync_playwright() as p:
            exe = chrome_exe()
            ctx = p.chromium.launch_persistent_context(
                str(prof), headless=True, locale="vi-VN", viewport={"width": 1280, "height": 900},
                args=["--disable-blink-features=AutomationControlled"], ignore_default_args=["--enable-automation"],
                **({"executable_path": exe} if exe else {}))
            pg = ctx.pages[0] if ctx.pages else ctx.new_page()
            pg.on("response", on_resp)
            pg.goto(url, wait_until="domcontentloaded", timeout=60000)
            dung = 0
            for _ in range(60):
                time.sleep(2)
                truoc = len(items)
                links = list(dict.fromkeys(links + pg.evaluate(_JS_LINK)))
                if len(items) >= n:
                    break
                dung = dung + 1 if len(items) == truoc else 0
                if dung >= 4:  # cuộn mãi không thêm video: hết kênh hoặc TikTok bắt đăng nhập
                    break
                pg.mouse.wheel(0, 5000)
            ctx.close()
    finally:
        shutil.rmtree(prof, ignore_errors=True)
    out = sorted(items.values(), key=lambda v: -v["views"])
    if not out:  # không bắt được lượt xem: vẫn lấy link trên trang
        out = [{"id": u.rstrip("/").split("/")[-1], "url": u, "title": "", "views": 0, "dur": 0}
               for u in links if "/video/" in u]
    cao = f"{out[0]['views']:,}".replace(",", ".") if out and out[0]["views"] else ""
    log(f"Kênh {ten}: đọc được {len(out)} video" + (f", nhiều view nhất {cao}" if cao else ""))
    return out[:n]


def video_hay(ds: list, k: int = 20) -> list:
    """Chọn k video nhiều lượt xem nhất (bỏ video quá ngắn, thường không có lời)."""
    co = [v for v in ds if not v.get("dur") or v["dur"] >= 15]
    return sorted(co or ds, key=lambda v: -(v.get("views") or 0))[:k]


def tai_tieng(url: str, out_dir: Path) -> str:
    """Tải phần tiếng của 1 video về out_dir/<id>.m4a (đã có thì thôi)."""
    import yt_dlp
    out_dir.mkdir(parents=True, exist_ok=True)
    opts = {"quiet": True, "noprogress": True, "no_warnings": True,
            "format": "bestaudio/best", "outtmpl": str(out_dir / "%(id)s.%(ext)s"),
            "ffmpeg_location": _ffmpeg()}
    try:
        with yt_dlp.YoutubeDL(opts) as y:
            info = y.extract_info(url, download=True)
            return y.prepare_filename(info)
    except Exception as e:
        if "CERTIFICATE_VERIFY_FAILED" not in str(e):
            raise
    # Phần mềm diệt virus quét HTTPS (vd Avast) chèn chứng chỉ riêng -> Python không nhận: tải lại bỏ qua kiểm tra
    with yt_dlp.YoutubeDL({**opts, "nocheckcertificate": True}) as y:
        info = y.extract_info(url, download=True)
        return y.prepare_filename(info)


def _model():
    global _MODEL
    if _MODEL is None:
        from faster_whisper import WhisperModel
        # Chạy CPU: card NVIDIA cần thêm thư viện CUDA (cublas), thiếu thì có lúc treo thay vì báo lỗi.
        _MODEL = WhisperModel("small", device="cpu", compute_type="int8", cpu_threads=4)
    return _MODEL


def chep_loi(path: str) -> str:
    """Nghe file âm thanh/video -> lời tiếng Việt."""
    import numpy as np
    raw = subprocess.run([_ffmpeg(), "-v", "error", "-i", str(path), "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                         capture_output=True, creationflags=_NO_WINDOW).stdout
    audio = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
    segs, _ = _model().transcribe(audio, language="vi", vad_filter=False)
    return " ".join(s.text.strip() for s in segs).strip()


def luot_xem(s) -> float:
    """'101.6K' -> 101600."""
    s = str(s or "").strip().upper().replace(",", ".")
    mul = 1e6 if s.endswith("M") else 1e3 if s.endswith("K") else 1
    try:
        return float(s.rstrip("MK")) * mul
    except ValueError:
        return 0


def quet_kenh(url, work: Path, n: int = 10, log=print) -> list:
    """Quét video của kênh -> [{'url','title','loi'}]; lưu cache work/kich_ban.json.
    url: link kênh (yt-dlp tự lấy danh sách) HOẶC list link video (lấy từ trình duyệt khi TikTok chặn)."""
    cache = work / "kich_ban.json"
    data = json.loads(cache.read_text(encoding="utf-8")) if cache.exists() else {}
    if isinstance(url, (list, tuple)):
        vids = [u if isinstance(u, dict) else {"id": u.rstrip("/").split("/")[-1], "url": u, "title": ""}
                for u in url[:n]]
    else:
        vids = danh_sach_video(url, n)
    out = []
    for i, v in enumerate(vids, 1):
        if v["id"] in data:
            if v.get("views"):  # cập nhật lượt xem mới nhất
                data[v["id"]]["views"] = v["views"]
                cache.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
            out.append(data[v["id"]])
            continue
        log(f"[{i}/{len(vids)}] tải {v['url']}")
        try:
            f = tai_tieng(v["url"], work / "tieng")
            log("   nghe + chép lời...")
            item = {"url": v["url"], "title": v.get("title", ""), "loi": chep_loi(f), "views": v.get("views") or 0}
            log(f"   xong: {item['loi'][:60]}")
        except Exception as e:
            log(f"   lỗi: {e}")
            continue
        data[v["id"]] = item
        cache.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        out.append(item)
    return out


SCHEMA_PT = {
    "type": "object",
    "properties": {
        "mo_ta": {"type": "string", "description": "dạng content của kênh, 4-8 gạch đầu dòng: kiểu video, góc kể, "
                                                     "cách mở 3 giây, nhịp, cách dẫn, cách chốt"},
        "cach_viet": {"type": "string", "description": "quy tắc viết lời rút ra để viết lại cho sản phẩm khác"},
        "tieu_de": {"type": "string", "description": "các kiểu đặt tiêu đề / câu giật hay dùng của kênh, kèm ví dụ"},
    },
    "required": ["mo_ta", "cach_viet", "tieu_de"], "additionalProperties": False,
}


def phan_tich(work: Path, S: dict, log=print) -> dict:
    """AI đọc các kịch bản đã quét của 1 kênh -> dạng content + cách viết + kiểu tiêu đề. Lưu work/phan_tich.json."""
    import time
    from core import analyze
    from core.config import MODELS, NO_AI
    cache = work / "kich_ban.json"
    data = json.loads(cache.read_text(encoding="utf-8")) if cache.exists() else {}
    vids = sorted((v for v in data.values() if len((v.get("loi") or "").split()) >= 25),  # bỏ video gần như không lời
                  key=lambda v: -(v.get("views") or 0))
    if not vids:
        raise ValueError("Kênh này chưa có kịch bản nào quét được")
    from core.config import EDIT_CLAUDE, edit_model
    model = edit_model(S)
    if model == NO_AI or (model not in MODELS and model not in EDIT_CLAUDE):
        raise ValueError("Chưa chọn AI trong Cài đặt")
    vids = vids[:15]
    loi = "\n\n".join(f"--- Video {i + 1}" + (f" ({v['views']:,} lượt xem)".replace(",", ".") if v.get("views") else "")
                      + " ---\n" + (f"Mô tả đăng kèm: {v['title'][:150]}\n" if v.get("title") else "")
                      + v["loi"] for i, v in enumerate(vids))
    content = [{"type": "text", "text":
                f"Đây là lời đọc (chép tự động, có thể sai chính tả) của {len(vids)} video TikTok NHIỀU LƯỢT XEM NHẤT "
                f"của 1 kênh tham khảo ({work.name}), xếp từ nhiều view xuống. Chú ý điểm chung của các video nhiều "
                f"view (vì sao người xem ở lại). Phân tích DẠNG CONTENT của kênh để áp dụng cho kênh bán phân bón / thuốc "
                f"nông nghiệp của mình: kiểu video, góc kể chuyện, cách giật tít mở đầu 3 giây, nhịp câu, xưng hô, "
                f"cách dẫn tới sản phẩm, cách chốt đơn, kiểu tiêu đề hay dùng. Không cần nêu sản phẩm của họ.\n\n{loi}"}]
    log("AI phân tích dạng content của kênh...")
    sys_ = "Bạn là biên tập viên content TikTok bán hàng, phân tích cách làm content của kênh khác để học theo."
    r = (analyze._gemini if model.startswith("gemini") else analyze._claude)(content, SCHEMA_PT, S, model, system=sys_)
    so_chu = sorted(len(v["loi"].split()) for v in vids)
    r.update(so_video=len(vids), luc=time.strftime("%d/%m/%Y %H:%M"), chu_tb=so_chu[len(so_chu) // 2],
             view_cao=max((v.get("views") or 0) for v in vids))
    (work / "phan_tich.json").write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    log("Đã phân tích xong dạng content")
    return r


def doc_kenh(work: Path) -> dict:
    """Thông tin kênh tham khảo: {'url': link kênh, 'so_hoc': số video nhiều view học mỗi lần}."""
    try:
        return json.loads((work / "kenh.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def hoc_kenh(work: Path, links: list, S: dict, so_hoc: int = 20, log=print) -> dict:
    """Học 1 kênh: link kênh -> đọc danh sách video kèm lượt xem -> lấy `so_hoc` video nhiều view nhất -> tải tiếng,
    chép lời (video đã chép thì bỏ qua) -> AI phân tích. Bấm lại = học thêm (video mới lên top được thêm vào)."""
    work.mkdir(parents=True, exist_ok=True)
    info = doc_kenh(work)
    vids = []
    for ln in links:
        if "/video/" not in ln and "@" in ln:
            info["url"] = ln.strip()
            try:
                ds = danh_sach_trinh_duyet(info["url"], n=max(150, so_hoc * 4), log=log)
            except Exception as e:
                log(f"Không đọc được trang kênh {ln} ({e}). Dán link từng video thay thế.")
                continue
            hay = video_hay(ds, so_hoc)
            if hay and hay[0].get("views"):
                log(f"Học {len(hay)} video nhiều view nhất (từ {hay[-1]['views']:,} đến {hay[0]['views']:,} lượt xem)"
                    .replace(",", "."))
            vids += hay
        elif ln.strip():
            vids.append({"id": ln.strip().rstrip("/").split("?")[0].split("/")[-1], "url": ln.strip(), "title": ""})
    info["so_hoc"] = so_hoc
    (work / "kenh.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    vids = list({v["id"]: v for v in vids}.values())
    quet_kenh(vids, work, n=len(vids), log=log)
    return phan_tich(work, S, log=log)


def phong_cach_kenh(work: Path) -> tuple:
    """Dùng 1 kênh tham khảo làm phong cách viết: (phong_cach cho kich_ban.viet, [lời mẫu nhiều view nhất])."""
    pt = doc_phan_tich(work)
    try:
        data = json.loads((work / "kich_ban.json").read_text(encoding="utf-8"))
    except Exception:
        data = {}
    vids = sorted((v for v in data.values() if len((v.get("loi") or "").split()) >= 25),
                  key=lambda v: -(v.get("views") or 0))
    if not pt and not vids:
        return {}, []
    pc = {"ten": f"kênh {work.name}",
          "mo_ta": (pt.get("mo_ta", "") + ("\nKiểu tiêu đề / câu giật: " + pt["tieu_de"] if pt.get("tieu_de") else "")),
          "cach_viet": pt.get("cach_viet", ""), "chu_tb": pt.get("chu_tb") or 0}
    if not pc["chu_tb"] and vids:
        pc["chu_tb"] = sorted(len(v["loi"].split()) for v in vids)[len(vids) // 2]
    return pc, [v["loi"] for v in vids]


def doc_phan_tich(work: Path) -> dict:
    try:
        return json.loads((work / "phan_tich.json").read_text(encoding="utf-8"))
    except Exception:
        return {}
