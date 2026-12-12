"""Douyin (TikTok Trung Quốc) cho Xưởng Reup: đăng nhập, tìm video theo từ khóa, lấy video từ link, tải về.

- Tìm kiếm CẦN đăng nhập: không đăng nhập Douyin bắt giải mã xác nhận (captcha) ngay trang tìm kiếm.
  Đăng nhập 1 lần bằng quét mã QR (app Douyin trên điện thoại), hồ sơ trình duyệt lưu ở data/reup/douyin.
- Không có tài khoản: dán link video Douyin (lấy từ web, nhóm chia sẻ). Tool mở link bằng Chrome, đọc thông tin
  video Douyin trả về cho trang (/aweme/v1/web/aweme/detail/), rồi tải file video.
- Chrome thật của máy (không phải Chromium) để giống người dùng thường; không giả mạo, không giải captcha hộ.
"""
import json
import time
import urllib.parse
from pathlib import Path

from core.config import DATA_DIR

REUP_DIR = DATA_DIR / "reup"
PROFILE = REUP_DIR / "douyin"
LOGIN_FLAG = REUP_DIR / "douyin_login.json"
HOME = "https://www.douyin.com/"
UA_REFERER = {"Referer": HOME}


class CanXacNhan(Exception):
    """Douyin bắt giải mã xác nhận / đăng nhập."""


def _ctx(p, headless=False, profile=None, an=False):
    """an=True: Chrome có cửa sổ nhưng đặt ra ngoài màn hình (bác không thấy). Chế độ headless (chạy nền không cửa sổ)
    bị Douyin bắt mã xác nhận mọi lần (đã thấy 12/12/2026), cửa sổ thật thì không."""
    from core.tiktok import chrome_exe
    exe = chrome_exe()
    prof = Path(profile or PROFILE)
    prof.mkdir(parents=True, exist_ok=True)
    args = ["--disable-blink-features=AutomationControlled"]
    if an:
        args += ["--window-position=-32000,-32000", "--window-size=1280,860"]
    return p.chromium.launch_persistent_context(
        str(prof), headless=headless, locale="zh-CN", viewport={"width": 1280, "height": 860}, args=args,
        ignore_default_args=["--enable-automation"], **({"executable_path": exe} if exe else {}))


def _co_phien(ctx) -> bool:
    return any(c["name"] in ("sessionid", "sessionid_ss") and c["value"] for c in ctx.cookies(HOME))


def trang_thai() -> dict:
    """{'dang_nhap': bool, 'luc': 'dd/mm hh:mm'} theo lần kiểm tra gần nhất (không mở trình duyệt)."""
    try:
        return json.loads(LOGIN_FLAG.read_text(encoding="utf-8"))
    except Exception:
        return {"dang_nhap": False, "luc": ""}


def _ghi_trang_thai(ok: bool):
    REUP_DIR.mkdir(parents=True, exist_ok=True)
    LOGIN_FLAG.write_text(json.dumps({"dang_nhap": ok, "luc": time.strftime("%d/%m %H:%M")}), encoding="utf-8")


def dang_nhap(log=print, phut: int = 6) -> bool:
    """Mở cửa sổ Chrome tới Douyin để bác bấm Đăng nhập (登录) và quét mã QR bằng app Douyin.
    Đăng nhập xong tool tự nhận ra và đóng cửa sổ."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        ctx = _ctx(p, headless=False)
        pg = ctx.pages[0] if ctx.pages else ctx.new_page()
        pg.goto(HOME, wait_until="domcontentloaded", timeout=90000)
        if _co_phien(ctx):
            _ghi_trang_thai(True)
            log("Douyin đã đăng nhập sẵn. Nếu Douyin hiện mã xác nhận thì bác giải trong cửa sổ này, xong đóng cửa sổ "
                "(tự đóng sau 3 phút).")
            han = time.time() + 180
            while time.time() < han:
                time.sleep(2)
                try:
                    pg.title()
                except Exception:
                    break
            try:
                ctx.close()
            except Exception:
                pass
            return True
        log("Cửa sổ Douyin đã mở: bấm nút 登录 (Đăng nhập) góc phải, mở app Douyin trên điện thoại quét mã QR.")
        han = time.time() + phut * 60
        while time.time() < han:
            time.sleep(3)
            try:
                if _co_phien(ctx):
                    log("Đăng nhập Douyin thành công, đang lưu...")
                    time.sleep(4)  # chờ Douyin ghi đủ cookie
                    _ghi_trang_thai(True)
                    ctx.close()
                    return True
            except Exception:  # bác tự đóng cửa sổ
                break
        log("Chưa thấy đăng nhập (hết giờ chờ hoặc cửa sổ bị đóng).")
        _ghi_trang_thai(False)
        try:
            ctx.close()
        except Exception:
            pass
        return False


# ------------------------------- đọc dữ liệu video -------------------------------
def _gom_aweme(o, out: dict):
    """Đi khắp JSON Douyin trả về, gom mọi video (dict có aweme_id + video)."""
    if isinstance(o, dict):
        if o.get("aweme_id") and isinstance(o.get("video"), dict) and o.get("aweme_type", 0) in (0, 4, 51, 55, 61):
            out.setdefault(str(o["aweme_id"]), o)
        for v in o.values():
            _gom_aweme(v, out)
    elif isinstance(o, list):
        for v in o:
            _gom_aweme(v, out)


def _url_video(v: dict) -> list:
    """Link tải video: ưu tiên bản nét nhất <= 1080p trong bit_rate, rồi play_addr."""
    urls = []
    br = [b for b in (v.get("bit_rate") or []) if isinstance(b, dict) and b.get("play_addr")]
    br.sort(key=lambda b: (min(1920, int((b["play_addr"].get("height") or 0))), int(b.get("bit_rate") or 0)),
            reverse=True)
    for b in br:
        if int(b["play_addr"].get("height") or 0) <= 1920:
            urls += b["play_addr"].get("url_list") or []
    urls += (v.get("play_addr") or {}).get("url_list") or []
    return [u for u in dict.fromkeys(urls) if u.startswith("http")]


def gon(a: dict) -> dict:
    """Thông tin gọn của 1 video Douyin (lưu json, chấm điểm, hiện thẻ)."""
    v = a.get("video") or {}
    s = a.get("statistics") or {}
    au = a.get("author") or {}
    cover = ((v.get("cover") or v.get("origin_cover") or {}).get("url_list") or [""])[0]
    dur = int(v.get("duration") or a.get("duration") or 0)
    return {
        "id": str(a.get("aweme_id")),
        "url": f"https://www.douyin.com/video/{a.get('aweme_id')}",
        "mo_ta": a.get("desc") or "",
        "tac_gia": au.get("nickname") or "",
        "fan": int(au.get("follower_count") or 0),
        "thich": int(s.get("digg_count") or 0),
        "binh_luan": int(s.get("comment_count") or 0),
        "chia_se": int(s.get("share_count") or 0),
        "luu": int(s.get("collect_count") or 0),
        "xem": int(s.get("play_count") or 0),
        "dang_luc": int(a.get("create_time") or 0),
        "giay": round(dur / 1000 if dur > 1000 else dur, 1),
        "cao": int((v.get("play_addr") or {}).get("height") or v.get("height") or 0),
        "rong": int((v.get("play_addr") or {}).get("width") or v.get("width") or 0),
        "anh": cover,
        "tai": _url_video(v),
    }


def _la_captcha(pg) -> bool:
    try:
        t = pg.title()
    except Exception:
        return False
    return "验证" in t or "captcha" in pg.url.lower() or "verify" in pg.url.lower()


def tim(tu_khoa: str, n: int = 30, log=print) -> list:
    """Tìm video Douyin theo từ khóa (tiếng Trung tìm ra nhiều hơn). Cần đã đăng nhập.
    Chạy ẩn (cửa sổ Chrome nằm ngoài màn hình). Douyin bắt mã xác nhận thì chờ chút thử lại 1 lần; vẫn bị thì báo bác
    bấm «Đăng nhập Douyin» (mở cửa sổ để tự giải mã / đăng nhập lại)."""
    from playwright.sync_api import sync_playwright
    url = "https://www.douyin.com/search/" + urllib.parse.quote(tu_khoa) + "?type=video"
    ds = {}

    def on_resp(r):
        if "douyin.com/aweme/v1/web/" not in r.url or "search" not in r.url:
            return
        try:
            _gom_aweme(r.json(), ds)
        except Exception:
            pass

    bi_chan = False
    for lan in range(2):
        if lan:
            log("Douyin hỏi mã xác nhận, chờ 20 giây rồi thử lại...")
            time.sleep(20)
        with sync_playwright() as p:
            ctx = _ctx(p, an=True)
            try:
                if not _co_phien(ctx):
                    _ghi_trang_thai(False)
                    raise CanXacNhan("Chưa đăng nhập Douyin: bấm «Đăng nhập Douyin» rồi quét mã QR trước khi tìm.")
                pg = ctx.pages[0] if ctx.pages else ctx.new_page()
                pg.on("response", on_resp)
                pg.goto(url, wait_until="domcontentloaded", timeout=90000)
                han = time.time() + 60
                dung = 0
                bi_chan = False
                while time.time() < han and len(ds) < n:
                    time.sleep(2)
                    if _la_captcha(pg):
                        bi_chan = True
                        break
                    truoc = len(ds)
                    try:
                        pg.mouse.wheel(0, 4000)
                    except Exception:
                        break
                    dung = dung + 1 if len(ds) == truoc and ds else 0
                    if dung >= 5:
                        break
            finally:
                ctx.close()
        if ds or not bi_chan:
            break
    if not ds:
        if bi_chan:
            raise CanXacNhan("Douyin bắt giải mã xác nhận: bấm «Đăng nhập Douyin», giải mã (kéo mảnh ghép) trong cửa sổ "
                             "vừa mở, đóng cửa sổ rồi tìm lại.")
        raise CanXacNhan("Douyin không trả video cho từ khóa này, thử từ khóa khác.")
    _ghi_trang_thai(True)
    out = [gon(a) for a in ds.values()]
    log(f"Tìm thấy {len(out)} video cho «{tu_khoa}».")
    return out[:max(n, 1)]


def tach_link(text: str) -> list:
    """Lấy các link Douyin trong đoạn chữ dán vào (kể cả kiểu '7.43 复制打开抖音... https://v.douyin.com/xxx/')."""
    import re
    return list(dict.fromkeys(re.findall(r"https?://(?:v\.|www\.|m\.|www\.ies)?douyin\.com/[^\s，。]+", text or "")))


def lay_link(links: list, log=print) -> list:
    """Mở từng link video, đọc thông tin video. Dùng hồ sơ Douyin (đăng nhập rồi thì ít bị chặn hơn)."""
    from playwright.sync_api import sync_playwright
    out = []
    with sync_playwright() as p:
        ctx = _ctx(p, an=True)
        for i, link in enumerate(links, 1):
            got = {}

            def on_resp(r, got=got):
                if "douyin.com/aweme/v1/web/aweme/detail" in r.url:
                    try:
                        _gom_aweme(r.json(), got)
                    except Exception:
                        pass
            pg = ctx.new_page()
            pg.on("response", on_resp)
            try:
                pg.goto(link, wait_until="domcontentloaded", timeout=90000)
                for _ in range(15):
                    if got or _la_captcha(pg):
                        break
                    time.sleep(1)
                vid = pg.url.split("/video/")[-1].split("?")[0].split("/")[0] if "/video/" in pg.url else ""
                a = got.get(vid) or next(iter(got.values()), None)
                if a:
                    out.append(gon(a))
                    log(f"[{i}/{len(links)}] lấy được: {(a.get('desc') or '')[:50]}")
                elif _la_captcha(pg):
                    log(f"[{i}/{len(links)}] Douyin bắt mã xác nhận: đăng nhập Douyin rồi thử lại ({link})")
                else:
                    log(f"[{i}/{len(links)}] không đọc được video ({link})")
            except Exception as e:
                log(f"[{i}/{len(links)}] lỗi mở link: {str(e)[:150]}")
            finally:
                pg.close()
        ctx.close()
    return out


def tai(item: dict, out: Path, log=print) -> Path:
    """Tải video về out (mp4). Thử lần lượt các link; link hết hạn thì mở lại trang video lấy link mới."""
    import requests
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists() and out.stat().st_size > 100_000:
        return out
    hd = {**UA_REFERER, "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                                      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"}
    for lan in range(2):
        for u in item.get("tai") or []:
            try:
                with requests.get(u, headers=hd, stream=True, timeout=60) as r:
                    if r.status_code != 200 or "video" not in r.headers.get("content-type", "video"):
                        continue
                    tmp = out.with_suffix(".part")
                    with open(tmp, "wb") as f:
                        for ch in r.iter_content(1 << 16):
                            f.write(ch)
                    if tmp.stat().st_size > 100_000:
                        tmp.replace(out)
                        return out
            except Exception:
                continue
        if lan == 0:
            log("   link tải hết hạn, mở lại trang video lấy link mới...")
            moi = lay_link([item["url"]], log=lambda m: None)
            if not moi:
                break
            item["tai"] = moi[0]["tai"]
    raise RuntimeError("Không tải được video Douyin (link hết hạn hoặc bị chặn).")


def tai_anh(item: dict, out: Path) -> str:
    """Ảnh bìa để hiện trên thẻ kết quả (ảnh Douyin cần Referer nên tải về máy)."""
    import requests
    out = Path(out)
    if out.exists():
        return str(out)
    try:
        r = requests.get(item.get("anh") or "", headers=UA_REFERER, timeout=20)
        if r.status_code == 200 and len(r.content) > 2000:
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(r.content)
            return str(out)
    except Exception:
        pass
    return ""
