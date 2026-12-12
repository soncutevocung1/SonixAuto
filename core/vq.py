"""Shopee Video và YouTube Shorts: hàng chờ video giống TikTok (quét video → AI viết nội dung → bác duyệt, xếp giờ → tới giờ tool đăng).

Mỗi tài khoản (1 kênh YouTube, 1 shop Shopee) có 1 hồ sơ Chrome riêng; bác tự đăng nhập, tool không thấy mật khẩu.
Video lấy RIÊNG từ thư mục của tài khoản, hoặc DÙNG CHUNG: chép từ thư mục 1 kênh TikTok (không đụng file gốc của TikTok).

Trạng thái video dùng tên riêng (vq_*) để bộ đăng TikTok / Facebook không đụng vào:
  vq_ai (đang chờ AI) → vq_nhap (chờ duyệt) → vq_cho (đã duyệt, chờ tới giờ) → vq_dang → vq_xong | vq_loi | vq_lo (lỡ giờ)
Cột dùng lại trong bảng jobs: cart_name = tiêu đề YouTube; caption + hashtags = mô tả.
"""
import json
import random
import re
import shutil
import time
from datetime import datetime, timedelta
from pathlib import Path

from . import db
from .config import DATA_DIR, FOLDER_DONE, FOLDER_ERR, FOLDER_TODO, LOG_DIR, VIDEO_EXTS, load_settings, save_settings, slug

FMT = db.TIME_FMT
PF = {"youtube": {"ten": "YouTube", "ky": "yt_", "login": "https://studio.youtube.com/", "tối_đa": 3},
      "shopee": {"ten": "Shopee", "ky": "sp_", "login": "https://banhang.shopee.vn/", "tối_đa": 3},
      "fbpage": {"ten": "Facebook", "ky": "fbp_", "login": "https://business.facebook.com/", "tối_đa": 3},
      "fbnick": {"ten": "Facebook cá nhân", "ky": "fbn_", "login": "https://www.facebook.com/", "tối_đa": 2}}
DEFAULT_URL = {"youtube": "https://studio.youtube.com/",
               "shopee": "https://banhang.shopee.vn/creator-center/insight/video?is_from_login=true",
               "fbpage": "https://business.facebook.com/latest/home",
               "fbnick": "https://www.facebook.com/reels/create"}
OPEN = ["vq_ai", "vq_nhap", "vq_cho", "vq_dang"]
LABEL = {"vq_ai": "Đang chờ AI viết", "vq_nhap": "Chờ duyệt", "vq_cho": "Đã duyệt, chờ tới giờ", "vq_dang": "Đang đăng",
         "vq_xong": "Đã đăng", "vq_loi": "Lỗi", "vq_lo": "Lỡ giờ (chờ bác chọn)"}
DEBUG_DIR = LOG_DIR / "vq_debug"
QUA_HAN_PHUT = 180  # lỡ giờ quá 3 tiếng thì không đăng muộn


def key(pf, name) -> str:
    """Tên nội bộ của hồ sơ Chrome (khác kênh TikTok và nick Facebook).
    Trang Facebook: dùng Chrome của nick quản lý Trang (đã đăng nhập sẵn), không mở hồ sơ riêng."""
    if pf in ("fbpage", "fbnick"):
        from . import fb_nick
        if pf == "fbnick":
            return fb_nick.key(name)
        a = acc(load_settings(), pf, name) or {}
        if a.get("nick"):
            return fb_nick.key(a["nick"])
    return PF[pf]["ky"] + slug(name)


def nen_tang(pf) -> str:
    """Tên nền tảng cho AI viết nội dung và lọc hashtag."""
    return "facebook" if pf in ("fbpage", "fbnick") else pf


def dam_bao_nick(S, nick) -> dict:
    """Tạo tài khoản «Reels Facebook cá nhân» cho 1 nick (dùng Chrome của nick, thư mục FACEBOOK/<nick>)."""
    a = acc(S, "fbnick", nick)
    if a is None:
        S.setdefault("vq_acc", []).append({"pf": "fbnick", "name": nick, "url": DEFAULT_URL["fbnick"], "nguon": "rieng", "folder": "",
                                          "kenh": "", "giai_doan": ["ĐÃ UP"], "times": "19:30", "per_day": 1,
                                          "logged_in": True, "login_at": "", "nick": nick})
        a = S["vq_acc"][-1]
        save_settings(S)
    return a


def dam_bao_trang(S, name, nick, asset="", page_id="") -> dict:
    """Tạo/cập nhật tài khoản «Trang Facebook đăng bằng trình duyệt» (dùng Chrome của nick quản lý Trang)."""
    a = acc(S, "fbpage", name)
    if a is None:
        S.setdefault("vq_acc", []).append({"pf": "fbpage", "name": name, "url": DEFAULT_URL["fbpage"], "nguon": "rieng", "folder": "",
                                          "kenh": "", "giai_doan": ["ĐÃ UP"], "times": "11:30", "per_day": 2,
                                          "logged_in": True, "login_at": "", "nick": nick, "asset": asset, "page_id": page_id})
        a = S["vq_acc"][-1]
        save_settings(S)
    elif (nick and a.get("nick") != nick) or (asset and a.get("asset") != asset):
        a.update(nick=nick or a.get("nick", ""), asset=asset or a.get("asset", ""), logged_in=True)
        save_settings(S)
    return a


# ---------------- tài khoản ----------------
def accounts(S, pf) -> list:
    return [a for a in S.get("vq_acc", []) if a.get("pf") == pf and a.get("name")]


def acc(S, pf, name):
    return next((a for a in accounts(S, pf) if a["name"] == name), None)


def add_acc(S, pf, name, url="") -> str:
    name = " ".join((name or "").split())
    if not name:
        return "Bác nhập tên tài khoản (tự đặt) rồi bấm Thêm."
    if acc(S, pf, name) or any(key(pf, a["name"]) == key(pf, name) for a in accounts(S, pf)):
        return f"Đã có tài khoản tên «{name}»."
    S.setdefault("vq_acc", []).append({"pf": pf, "name": name, "url": url.strip() or DEFAULT_URL[pf], "nguon": "rieng", "folder": "",
                                      "kenh": "", "giai_doan": ["ĐÃ UP"], "times": "11:30, 19:30", "per_day": PF[pf]["tối_đa"],
                                      "logged_in": False, "login_at": ""})
    a = S["vq_acc"][-1]
    a["folder"] = str(goc(S, a))
    tao_thu_muc(S, a)
    save_settings(S)
    return ""


def set_acc(S, pf, name, **kw):
    a = acc(S, pf, name)
    if a is not None:
        a.update(kw)
        save_settings(S)


def remove_acc(S, pf, name, delete_profile=False):
    S["vq_acc"] = [a for a in S.get("vq_acc", []) if not (a.get("pf") == pf and a.get("name") == name)]
    save_settings(S)
    try:
        from . import chrome_kenh
        chrome_kenh.close_chrome(key(pf, name))
    except Exception:
        pass
    if delete_profile:
        from .config import PROFILES_DIR
        shutil.rmtree(PROFILES_DIR / slug(key(pf, name)), ignore_errors=True)


def goc(S, a) -> Path:
    """Thư mục mặc định của tài khoản, giống TikTok: <thư mục gốc>/SHOPEE|YOUTUBE/<tên tài khoản>."""
    nhom = "FACEBOOK" if a["pf"] in ("fbpage", "fbnick") else PF[a["pf"]]["ten"].upper()
    return Path(S.get("root_folder") or DATA_DIR) / nhom / a["name"]


def folder(S, a, sub=FOLDER_TODO) -> Path:
    """Thư mục làm việc của tài khoản (CHƯA UP / ĐÃ UP / VIDEO LỖI)."""
    if (a.get("folder") or "").strip():
        base = Path(a["folder"].strip().strip('"'))
        if base.name.upper() in ("CHƯA UP", "ĐÃ UP", "VIDEO LỖI"):  # bác trỏ thẳng vào thư mục CHƯA UP -> dùng thư mục cha
            base = base.parent
        elif base.name.upper() in (PF[a["pf"]]["ten"].upper(), "FACEBOOK"):  # trỏ vào thư mục SHOPEE/YOUTUBE/FACEBOOK -> thêm tên tài khoản
            base = base / a["name"]
    else:
        base = goc(S, a)
    return base / sub


def tao_thu_muc(S, a) -> Path:
    """Tạo sẵn CHƯA UP / ĐÃ UP / VIDEO LỖI cho tài khoản (như kênh TikTok). Trả về thư mục tài khoản."""
    base = folder(S, a).parent
    for sub in (FOLDER_TODO, FOLDER_DONE, FOLDER_ERR):
        try:
            (base / sub).mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
    return base


def times_of(a) -> list:
    out = []
    for x in re.split(r"[,;\s]+", str(a.get("times") or "")):
        try:
            out.append(datetime.strptime(x.strip(), "%H:%M").strftime("%H:%M"))
        except ValueError:
            pass
    return sorted(set(out)) or ["11:30", "19:30"]


# ---------------- quét video ----------------
def _natural(p: Path):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", p.stem)]


def _known(pf, name) -> set:
    with db.conn() as c:
        return {r[0] for r in c.execute("SELECT video_path FROM jobs WHERE platform=? AND channel=?", (pf, name))}


def _da_chep_file(pf, name) -> Path:
    return DATA_DIR / "vq" / f"{key(pf, name)}_da_chep.json"


def _doc_da_chep(pf, name) -> set:
    try:
        return set(json.loads(_da_chep_file(pf, name).read_text(encoding="utf-8")))
    except Exception:
        return set()


def chep_chung(S, a) -> int:
    """Dùng chung: chép video mới từ thư mục kênh TikTok vào CHƯA UP của tài khoản (file gốc giữ nguyên). Trả về số file chép."""
    from . import channels
    root = S.get("root_folder")
    if not (root and a.get("kenh")):
        return 0
    da = _doc_da_chep(a["pf"], a["name"])
    dst = folder(S, a)
    dst.mkdir(parents=True, exist_ok=True)
    n = 0
    for gd in a.get("giai_doan") or [FOLDER_DONE]:
        src = channels.channel_dir(root, a["kenh"]) / gd
        if not src.is_dir():
            continue
        files = []
        for p in src.rglob("*"):
            try:
                if p.is_file() and p.suffix.lower() in VIDEO_EXTS and time.time() - p.stat().st_mtime > 30:
                    files.append(p)
            except OSError:
                pass
        for p in sorted(files, key=_natural):
            k = str(p).lower()
            if k in da:
                continue
            t = dst / f"{p.parent.name}_{p.name}" if p.parent.name != gd else dst / p.name
            i = 1
            while t.exists():
                t = t.with_name(f"{t.stem}_{i}{t.suffix}")
                i += 1
            shutil.copy2(p, t)
            da.add(k)
            n += 1
    _da_chep_file(a["pf"], a["name"]).parent.mkdir(parents=True, exist_ok=True)
    _da_chep_file(a["pf"], a["name"]).write_text(json.dumps(sorted(da), ensure_ascii=False), encoding="utf-8")
    return n


def video_moi(S, a) -> list:
    """Video trong CHƯA UP chưa đưa vào hàng chờ của tài khoản này (xếp theo tên file)."""
    d = folder(S, a)
    if not d.is_dir():
        return []
    busy, now = _known(a["pf"], a["name"]), time.time()
    out = []
    for p in sorted([p for p in d.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXTS], key=_natural):
        try:
            if str(p) in busy or now - p.stat().st_mtime < 20:
                continue
        except OSError:
            continue
        out.append(p)
    return out


def them_vao(S, a, paths, model="") -> int:
    """Đưa các video đã chọn vào hàng chờ AI (trạng thái vq_ai)."""
    n = 0
    for p in paths:
        db.add_job(platform=a["pf"], channel=a["name"], video_path=str(p), status="vq_ai",
                   ai_model=model or S.get("fb_ai_chon") or S.get("ai_model") or "")
        n += 1
    return n


def quet(S, a) -> dict:
    """Đưa video mới trong CHƯA UP vào hàng chờ AI. Dùng chung thì chép trước. Trả về {chep, them}."""
    out = {"chep": 0, "them": 0}
    if a.get("nguon") == "chung":
        out["chep"] = chep_chung(S, a)
    folder(S, a).mkdir(parents=True, exist_ok=True)
    out["them"] = them_vao(S, a, video_moi(S, a))
    return out


def jobs(pf, name, statuses=None) -> list:
    return db.list_jobs(statuses, pf, name)


# ---------------- AI viết nội dung ----------------
def viet_noi_dung(S, job, log=print) -> str:
    """AI xem khung hình video và viết tiêu đề + mô tả. Trả về '' nếu ổn, hoặc nội dung lỗi."""
    from . import analyze, fb_post
    from . import caption as cap
    from .config import MODELS, NO_AI, ai_key
    pf = job["platform"]
    model = job.get("ai_model") or ""
    if model == NO_AI or model not in MODELS or not ai_key(S, model):
        model = fb_post.fb_model(S)
    a = acc(S, pf, job["channel"]) or {}
    fixed = cap.parse_tags(a["hashtags"] if a.get("hashtags") is not None else cap.TAG_GOI_Y.get(nen_tang(pf), ""))
    try:  # pg={}: không lấy cài đặt của trang Facebook trùng tên (trước bị dính hashtag «reels» của trang FB)
        r = analyze.analyze_fb(job["id"], job["video_path"], job["channel"], S, model, nen_tang=nen_tang(pf), fixed=fixed, pg={})
    except Exception as e:
        db.update_job(job["id"], status="vq_nhap", ai_note=f"Phân tích lỗi: {str(e)[:150]} → bác tự viết nội dung hoặc bấm AI viết lại")
        return f"{Path(job['video_path']).name}: {e}"
    note = r.get("ai_note", "")
    title = note.split("AI: ", 1)[1].split(" |")[0].strip() if "AI: " in note else ""
    if pf == "youtube":
        title = (title or Path(job["video_path"]).stem.replace("_", " "))[:95]
    r["cart_name"] = title
    db.update_job(job["id"], status="vq_nhap", **r)
    return ""


def phan_tich_het(S, pf, name, log=print) -> int:
    """Viết nội dung cho mọi video đang chờ AI của tài khoản, rồi xếp giờ cho video chưa có giờ."""
    n = 0
    for j in jobs(pf, name, ["vq_ai"]):
        err = viet_noi_dung(S, j, log)
        log(("✖ " + err) if err else "✔ " + Path(j["video_path"]).name)
        n += 1
    a = acc(S, pf, name)
    if a:
        xep_gio(S, a)
    return n


# ---------------- xếp giờ ----------------
def taken(pf, name, exclude=()) -> set:
    with db.conn() as c:
        rows = c.execute("SELECT id, scheduled_at FROM jobs WHERE platform=? AND channel=? AND scheduled_at!='' "
                         "AND status IN ('vq_nhap','vq_cho','vq_dang','vq_hen','vq_xong')", (pf, name)).fetchall()
    return {r[1] for r in rows if r[0] not in set(exclude)}


def next_slots(a, n, start=None, exclude=()) -> list:
    """n khung giờ trống kế tiếp, theo đúng cài đặt «Xếp lịch tự động» của tài khoản
    (khung Đăng từ - Đến, số video/ngày, cách nhau, ưu tiên giờ vàng) như TikTok.
    Khung giờ hôm nay đã qua thì lấy giờ trống còn lại trong hôm nay, không đẩy sang ngày mai."""
    from . import schedule as sch
    from .config import load_settings
    soon = datetime.now() + timedelta(minutes=30)
    start = max(start or soon, soon)
    try:
        gold = load_settings().get("golden_hours") or []
    except Exception:
        gold = []
    return sch.plan(n, start, gold, int(a.get("per_day") or PF[a["pf"]]["tối_đa"]), int(a.get("gap_min") or 120),
                    a.get("p_start") or "07:00", a.get("p_end") or "21:30", bool(a.get("golden_first", True)),
                    int(a.get("golden_per_slot") or 1), taken=taken(a["pf"], a["name"], exclude))


def xep_lai(S, a, tu_ngay=None) -> int:
    """Xếp lại giờ cho các video CHỜ DUYỆT bác chưa tự đặt giờ (video đã duyệt hoặc bác tự đặt giờ thì giữ nguyên).
    tu_ngay: bắt đầu xếp từ ngày này (date); không có thì từ lịch muộn nhất / bây giờ."""
    for j in jobs(a["pf"], a["name"], ["vq_nhap"]):
        if not int(j.get("time_by_user") or 0):
            db.update_job(j["id"], scheduled_at="")
    start = datetime.combine(tu_ngay, datetime.min.time()) if tu_ngay else None
    return xep_gio(S, a, start)


def xep_gio(S, a, start=None) -> int:
    """Xếp giờ cho video chờ duyệt chưa có giờ (nối tiếp sau video có lịch muộn nhất, hoặc từ ngày `start`)."""
    todo = [j for j in jobs(a["pf"], a["name"], ["vq_nhap"]) if not j.get("scheduled_at")]
    todo.sort(key=lambda j: _natural(Path(j["video_path"])))
    if start is None:
        last = max(taken(a["pf"], a["name"]) or [""])
        start = datetime.strptime(last, FMT) + timedelta(minutes=1) if last else None
    slots = next_slots(a, len(todo), start)
    for j, t in zip(todo, slots):
        db.update_job(j["id"], scheduled_at=t.strftime(FMT))
    return len(slots)


def xac_nhan(job_id):
    j = db.get_job(job_id)
    if j and j["status"] == "vq_nhap" and j.get("scheduled_at"):
        db.update_job(job_id, status="vq_cho")
        return True
    return False


def _chung_thu_muc(S, a) -> list:
    """Các tài khoản khác (Shopee/YouTube) dùng chung thư mục video với tài khoản này."""
    mine = folder(S, a).resolve()
    return [o for o in S.get("vq_acc", []) if (o.get("pf"), o.get("name")) != (a.get("pf"), a.get("name"))
            and folder(S, o).resolve() == mine]


def move(S, a, video_path, sub) -> str:
    src = Path(video_path)
    if not src.exists():
        return video_path
    from . import kho
    if kho.la_cua_kho(S, video_path):  # video của Kho video chung: để nguyên cho nơi khác còn đăng
        return video_path
    if _chung_thu_muc(S, a):  # thư mục dùng chung: để nguyên video cho tài khoản kia còn đăng (mỗi bên tự nhớ video đã đăng)
        return video_path
    d = folder(S, a, sub)
    if src.parent.resolve() == d.resolve():
        return video_path
    d.mkdir(parents=True, exist_ok=True)
    dst, i = d / src.name, 1
    while dst.exists():
        dst = d / f"{src.stem}_{i}{src.suffix}"
        i += 1
    shutil.move(str(src), str(dst))
    return str(dst)


# ---------------- trình duyệt: đăng nhập và đăng ----------------
class VqError(Exception):
    pass


def _launch(p, S, k, hidden=False):
    from . import chrome_kenh, tiktok
    chrome = tiktok.chrome_exe()
    if not chrome:
        raise VqError("Máy chưa có Google Chrome.")
    chrome_kenh.open_chrome(S, k, chrome, url="about:blank", hidden=hidden)
    return tiktok.launch(p, S, k, headless=hidden)


def _page(ctx, host=""):
    """Lấy tab làm việc và tự tắt bảng «Tải lại trang web?» (Chrome hay hỏi khi đang tải video lên)."""
    pg = _page0(ctx, host)
    try:  # Chrome chạy ngầm tự xưng «HeadlessChrome» -> YouTube Studio báo trình duyệt không hỗ trợ; đổi về Chrome thường
        ua = pg.evaluate("() => navigator.userAgent")
        if "Headless" in ua:
            cdp = pg.context.new_cdp_session(pg)
            cdp.send("Network.setUserAgentOverride", {"userAgent": ua.replace("HeadlessChrome", "Chrome"), "acceptLanguage": "vi-VN,vi"})
    except Exception:
        pass
    try:
        pg.on("dialog", lambda d: d.accept())
        pg.add_init_script("window.addEventListener('beforeunload', function (e) { e.stopImmediatePropagation(); }, true);")
    except Exception:
        pass
    return pg


def _page0(ctx, host=""):
    try:
        for pg in ctx._c.pages:
            if not pg.is_closed() and (pg.url in ("about:blank", "chrome://newtab/", "chrome://new-tab-page/") or (host and host in pg.url)):
                ctx._own.append(pg)
                return pg
    except Exception:
        pass
    return ctx.new_page()


def _close(pf, name):
    try:
        from . import chrome_kenh
        chrome_kenh.close_chrome(key(pf, name))
    except Exception:
        pass


def _pause(a=2.0, b=5.0):
    time.sleep(random.uniform(a, b))


def _shot(page, pf, name, tag):
    try:
        DEBUG_DIR.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(DEBUG_DIR / f"{key(pf, name)}_{tag}.png"))
    except Exception:
        pass


def _het_dang_nhap(page, pf) -> bool:
    u = page.url.lower()
    if pf == "youtube":
        return "accounts.google" in u or "signin" in u or "servicelogin" in u
    if pf in ("fbpage", "fbnick"):
        return "/login" in u or "checkpoint" in u or "two_step" in u
    return "/login" in u or "authenticate" in u or "account/login" in u


def dang_nhap(S, pf, name):
    """Mở Chrome của tài khoản tới trang đăng nhập; bác tự đăng nhập xong bấm nút vàng. Trả về ok."""
    from playwright.sync_api import sync_playwright
    from . import tiktok
    a = acc(S, pf, name) or {}
    with tiktok.ProfileLock(key(pf, name)) as lock, sync_playwright() as p:
        ctx = _launch(p, S, key(pf, name))
        page = _page(ctx)
        try:
            page.goto(a.get("url") or DEFAULT_URL[pf])
            tiktok.ask_user(page, f"Đăng nhập {PF[pf]['ten']} cho tài khoản «{name}». Bác tự gõ tài khoản và mật khẩu trong cửa sổ này "
                                  f"(tool không thấy mật khẩu). Đăng nhập xong, vào được trang quản lý rồi bấm nút vàng →",
                            "✅ ĐĂNG NHẬP XONG", timeout_min=30, lock=lock)
            _pause(1.5, 2.5)
            ok = not _het_dang_nhap(page, pf)
        finally:
            ctx.close()
            _close(pf, name)
    S2 = load_settings()
    set_acc(S2, pf, name, logged_in=bool(ok), login_at=datetime.now().strftime("%Y-%m-%d %H:%M") if ok else "")
    if ok and acc(S2, pf, name):
        tao_thu_muc(S2, acc(S2, pf, name))
    return ok


def _go_text(page, text):
    """Gõ vào ô đang chọn như người: từng đoạn, nghỉ ngẫu nhiên; xuống dòng bằng Enter."""
    for i, ln in enumerate(text.split("\n")):
        if i:
            page.keyboard.press("Enter")
        j = 0
        while j < len(ln):
            n = random.randint(4, 10)
            page.keyboard.type(ln[j:j + n], delay=random.randint(25, 70))
            j += n
            if random.random() < 0.1:
                time.sleep(random.uniform(0.3, 1.0))


def _nhap(page, box, text, thay=True):
    """Bấm vào ô (contenteditable), xoá chữ cũ nếu thay=True (không thì chèn vào đầu), rồi chèn chữ bằng insert_text (ổn định hơn gõ từng phím)."""
    box.scroll_into_view_if_needed(timeout=8000)
    box.click(timeout=15000)
    time.sleep(0.6)
    if thay:
        page.keyboard.press("Control+A")
        page.keyboard.press("Delete")
    else:
        page.keyboard.press("Control+Home")
    time.sleep(0.3)
    for i, ln in enumerate(text.split("\n")):
        if i:
            page.keyboard.press("Enter")
        if ln:
            page.keyboard.insert_text(ln)
    time.sleep(0.8)
    got = (box.inner_text(timeout=5000) or "").strip()
    return text.strip()[:20] in got


def _noi_dung(job) -> tuple:
    """(tiêu đề, mô tả) cuối cùng gửi lên nền tảng."""
    tags = " ".join("#" + t.strip().lstrip("#") for t in (job.get("hashtags") or "").split(",") if t.strip())
    desc = (job.get("caption") or "").strip()
    if tags:
        desc = (desc + "\n\n" + tags).strip()
    return (job.get("cart_name") or "").strip(), desc


_TIM_O_FILE = """() => { const walk = (root) => { const el = root.querySelector('input[type=file]'); if (el) return el;
  for (const n of root.querySelectorAll('*')) { if (n.shadowRoot) { const r = walk(n.shadowRoot); if (r) return r; } } return null; };
  return walk(document); }"""


def _gan_file_cdp(page, path) -> bool:
    """Đưa thẳng đường dẫn file cho Chrome (Chrome chạy cùng máy) -> không phải truyền 40-100MB qua Playwright (hay quá giờ)."""
    cdp = page.context.new_cdp_session(page)
    try:
        r = cdp.send("Runtime.evaluate", {"expression": f"({_TIM_O_FILE})()"})
        oid = (r.get("result") or {}).get("objectId")
        if not oid:
            return False
        cdp.send("DOM.setFileInputFiles", {"files": [str(Path(path).resolve())], "objectId": oid})
        return True
    finally:
        try:
            cdp.detach()
        except Exception:
            pass


def _chon_tep(page, path, nut_re, loi):
    """Chèn file video vào trang. Ô file chưa có thì bấm nút «Chọn tệp» (chặn hộp chọn file của Windows) để trang tạo ô file."""
    errs = []
    try:
        if not page.locator('input[type="file"]').count():
            try:
                with page.expect_file_chooser(timeout=15000):
                    try:
                        page.get_by_role("button", name=nut_re).first.click(timeout=8000)
                    except Exception:
                        page.get_by_text(nut_re).first.click(timeout=8000)
            except Exception as e:
                errs.append("bấm chọn tệp: " + str(e)[:80])
            time.sleep(1)
        if _gan_file_cdp(page, path):
            return
        errs.append("không thấy ô file")
    except Exception as e:
        errs.append("cdp: " + str(e)[:100])
    try:  # cách cũ, chờ lâu hơn
        page.locator('input[type="file"]').first.set_input_files(path, timeout=180000)
        return
    except Exception as e:
        errs.append(str(e)[:100])
    raise VqError(loi + " (" + " | ".join(errs) + ")")


YT_THANG = "thg"  # YouTube Studio tiếng Việt ghi ngày dạng «12 thg 12, 2026»


def _hen_lich_youtube(page, t):
    """Bước «Chế độ hiển thị»: mở «Lên lịch», nhập ngày + giờ. Trả về t (đã kiểm tra lại trên trang).
    Không bấm Escape: Escape đóng luôn cả hộp tải lên (YouTube lưu thành bản nháp)."""
    dlg = page.locator("ytcp-uploads-dialog").first
    dlg.locator("#second-container-expand-button").first.click(timeout=15000)
    _pause(1.5, 2.5)
    ngay = f"{t.day} {YT_THANG} {t.month}, {t.year}"
    gio = f"{t:%H:%M}"
    dlg.locator("#datepicker-trigger").first.click(timeout=10000)
    _pause(1, 1.5)
    o = page.locator("ytcp-date-picker tp-yt-paper-input#textbox input, ytcp-date-picker input").first
    o.click(timeout=8000)
    o.press("Control+A")
    o.type(ngay, delay=40)
    o.press("Enter")
    _pause(1.2, 1.8)
    g = dlg.locator("ytcp-datetime-picker #time-of-day-container input, #time-of-day-container input").first
    g.click(timeout=8000)  # bấm sang ô giờ cũng đóng hộp lịch nếu còn mở
    g.press("Control+A")
    g.type(gio, delay=60)
    g.press("Enter")
    _pause(0.8, 1.2)
    try:
        g.press("Tab")  # rời ô giờ để đóng danh sách giờ gợi ý (không dùng Escape)
    except Exception:
        pass
    _pause(0.8, 1.2)
    da_ngay = page.evaluate("""() => { const e = document.querySelector('ytcp-uploads-dialog #datepicker-trigger');
        return e ? (e.innerText || '').replace(/\\s+/g, ' ').trim() : ''; }""")
    try:
        da_gio = (g.input_value(timeout=5000) or "").strip()
    except Exception:
        da_gio = ""
    chuan = lambda x: re.sub(r"\s+", " ", x).strip().lower()
    if chuan(ngay) not in chuan(da_ngay) or da_gio != gio:
        raise VqError(f"Không đặt được giờ hẹn trên YouTube (trang đang ghi «{da_ngay} {da_gio}», cần «{ngay} {gio}»).")
    return t


def _yt_tai_len(page, a, job, che_do, res):
    """Mở hộp tải lên, chèn video, điền tiêu đề / mô tả / không dành cho trẻ em."""
    base = (a.get("url") or DEFAULT_URL["youtube"]).split("?")[0].rstrip("/")
    if "/channel/" in base:
        base = base.split("/videos")[0].split("/analytics")[0].split("/content")[0]
        url = base + "/videos/upload?d=ud"
    else:
        url = "https://studio.youtube.com/"
    page.goto(url, wait_until="domcontentloaded", timeout=60000)
    _pause(5, 8)
    if _het_dang_nhap(page, "youtube"):
        raise VqError("YouTube đòi đăng nhập lại. Bác bấm «Đăng nhập» của tài khoản này rồi thử lại.")
    if "upload" not in page.url:  # Studio không tự mở hộp tải lên -> bấm nút Tạo > Tải video lên
        try:
            page.locator("#create-icon, ytcp-button#create-icon").first.click(timeout=10000)
            _pause(1, 2)
            page.locator("#text-item-0, tp-yt-paper-item:has-text('Tải video lên'), tp-yt-paper-item:has-text('Upload video')").first.click(timeout=8000)
            _pause(2, 3)
        except Exception:
            raise VqError("Không mở được hộp tải video lên của YouTube Studio. Bác kiểm tra đường dẫn kênh trong Cài đặt.")
    _chon_tep(page, job["video_path"], re.compile(r"Chọn tệp|Chọn file|Select files", re.I), "Không chèn được video vào YouTube Studio.")
    _pause(6, 10)
    _shot(page, "youtube", a["name"], "1_tai_len")
    try:  # kênh chưa xác minh số điện thoại: YouTube giới hạn số video tải lên mỗi ngày
        if page.get_by_text(re.compile(r"giới hạn tải video lên hằng ngày|daily upload limit", re.I)).first.is_visible(timeout=2000):
            raise VqError("YouTube báo kênh đã hết lượt tải video lên trong hôm nay. Bác vào YouTube Studio bấm «Xác minh» "
                          "(xác minh số điện thoại 1 lần) để được tải nhiều hơn, hoặc đợi 24 giờ, rồi bấm «Đăng lại» cho video này.")
    except VqError:
        raise
    except Exception:
        pass
    tieu_de, mo_ta = _noi_dung(job)
    try:  # đợi màn «Chi tiết» hiện ra
        page.locator("#title-textarea #textbox, ytcp-social-suggestions-textbox#title-textarea #textbox").first.wait_for(timeout=60000)
    except Exception:
        pass
    _pause(1.5, 2.5)
    try:
        t = page.locator("#title-textarea #textbox, ytcp-social-suggestions-textbox#title-textarea #textbox").first
        if tieu_de and not _nhap(page, t, tieu_de[:100], thay=True):
            res["thieu"].append("tiêu đề")
    except Exception as e:
        res["thieu"].append("tiêu đề (" + str(e)[:60] + ")")
    try:  # mô tả: chèn lên đầu, giữ nguyên mô tả mặc định của kênh bên dưới
        if mo_ta:
            d = page.locator("#description-textarea #textbox, ytcp-social-suggestions-textbox#description-textarea #textbox").first
            if not _nhap(page, d, mo_ta[:4800] + "\n", thay=False):
                res["thieu"].append("mô tả")
    except Exception as e:
        res["thieu"].append("mô tả (" + str(e)[:60] + ")")
    try:  # bắt buộc chọn: nội dung KHÔNG dành cho trẻ em
        r = page.get_by_role("radio", name=re.compile(r"Không, nội dung này không dành cho trẻ em|No, it's not made for kids", re.I)).first
        r.scroll_into_view_if_needed(timeout=8000)
        r.click(timeout=8000, force=True)
        time.sleep(0.8)
        if r.get_attribute("aria-checked") != "true":
            raise RuntimeError("chưa chọn được")
    except Exception:
        try:
            page.locator('[name="VIDEO_MADE_FOR_KIDS_NOT_MFK"]').first.click(timeout=5000, force=True)
        except Exception:
            res["thieu"].append("chọn «không dành cho trẻ em»")
    try:  # câu hỏi nội dung AI/tổng hợp (nếu YouTube hiện): chọn Không
        page.locator('[name="VIDEO_HAS_ALTERED_CONTENT_NO"]').first.click(timeout=3000, force=True)
    except Exception:
        pass
    _shot(page, "youtube", a["name"], "2_chi_tiet")


YT_XONG = re.compile(r"Đã kiểm tra xong|Không phát hiện (thấy )?vấn đề|Checks complete|No issues found", re.I)
YT_VAN_DE = re.compile(r"Đã phát hiện vấn đề|phát hiện nội dung có bản quyền|Copyright claim|Issues found", re.I)
YT_CHUA_XONG = "YouTube chưa kiểm tra xong video"
YT_CHO_KIEM_TRA = 20  # phút chờ YouTube kiểm tra xong trước khi bấm Đăng


def _mo_ban_nhap(page, a, title) -> bool:
    """Video đã có bản nháp trên kênh (lần trước tải lên mà chưa đăng xong) -> mở bản nháp đó, không tải lại."""
    base = (a.get("url") or DEFAULT_URL["youtube"]).split("?")[0].rstrip("/")
    if "/channel/" not in base or not title:
        return False
    base = base.split("/videos")[0].split("/analytics")[0].split("/content")[0]
    page.goto(base + "/videos/short", wait_until="domcontentloaded", timeout=60000)
    _pause(6, 9)
    if _het_dang_nhap(page, "youtube"):
        raise VqError("YouTube đòi đăng nhập lại. Bác bấm «Đăng nhập» của tài khoản này rồi thử lại.")
    try:
        rows = page.locator("ytcp-video-row").filter(has_text=title[:40]).filter(has_text=re.compile(r"Bản nháp|Draft"))
        if rows.count() == 0:
            return False
        rows.first.get_by_text(re.compile(r"Chỉnh sửa bản nháp|Edit draft")).first.click(timeout=10000)
        _pause(4, 6)
        page.locator("ytcp-uploads-dialog #next-button").first.wait_for(timeout=20000)
        return True
    except Exception:
        return False


def _yt_tinh_trang(page) -> str:
    try:
        return page.evaluate("() => { const d = document.querySelector('ytcp-uploads-dialog'); return d ? d.innerText : ''; }") or ""
    except Exception:
        return ""


def _dang_youtube(page, a, job, che_do, res, hen=None):
    title = (job.get("cart_name") or "").strip()
    co_nhap = "bản nháp" in str(job.get("result") or "").lower()
    if che_do != "soan" and co_nhap and _mo_ban_nhap(page, a, title):
        res["nhap"] = True  # đã có bản nháp: mở ra đăng tiếp, không tải lại
        _shot(page, "youtube", a["name"], "2_chi_tiet")
    else:
        _yt_tai_len(page, a, job, che_do, res)
    if che_do == "soan":
        res["ok"] = True
        return
    if res["thieu"]:
        raise VqError("Chưa điền được: " + ", ".join(res["thieu"]) + ". Không tự đăng, bác dùng «Soạn sẵn» rồi điền nốt.")
    for _ in range(3):  # Chi tiết → Thành phần video → Kiểm tra → Chế độ hiển thị
        page.locator("#next-button").first.click(timeout=15000)
        _pause(2, 3.5)
    if hen:  # hẹn giờ ngay trên YouTube (tới giờ YouTube tự công khai)
        res["hen_luc"] = _hen_lich_youtube(page, hen)
    else:
        page.locator('[name="PUBLIC"]').first.click(timeout=15000)
    _pause(1.5, 2.5)
    _shot(page, "youtube", a["name"], "3_hien_thi")
    if che_do == "thu_hen":  # chỉ kiểm tra bước hẹn giờ, không bấm Lên lịch
        res["ok"] = True
        return
    done = page.locator("#done-button").first
    end = time.time() + YT_CHO_KIEM_TRA * 60
    xong = False
    while time.time() < end:  # chờ nút sáng VÀ YouTube báo «Đã kiểm tra xong, không phát hiện vấn đề» rồi mới bấm Đăng / Lên lịch
        try:
            sang = done.get_attribute("aria-disabled") in (None, "false") and not done.get_attribute("disabled")
        except Exception:
            sang = False
        tt = _yt_tinh_trang(page)
        if YT_VAN_DE.search(tt):
            raise VqError("YouTube phát hiện vấn đề với video (ví dụ bản quyền). Tool không đăng, video để ở bản nháp. "
                          "Bác mở YouTube Studio xem chi tiết rồi tự quyết.")
        if sang and YT_XONG.search(tt):
            xong = True
            break
        time.sleep(5)
    if not xong:
        raise VqError(f"{YT_CHUA_XONG} sau {YT_CHO_KIEM_TRA} phút. Video để ở bản nháp, tool tự thử lại sau ít phút (không tải lại).")
    done.click(timeout=20000)
    _pause(4, 6)
    for _ in range(3):  # bảng «Chúng tôi vẫn đang kiểm tra nội dung…» / «Đã lên lịch video»: bấm Đã hiểu / Đóng
        try:
            nut = page.get_by_role("button", name=re.compile(r"^\s*(Đã hiểu|Got it|Đóng|Close)\s*$", re.I)).first
            if not nut.is_visible():
                break
            nut.click(timeout=5000)
            _pause(2, 3)
        except Exception:
            break
    _shot(page, "youtube", a["name"], "4_xong")
    res["ok"] = True
    res["hen"] = bool(hen)
    try:
        res["link"] = page.locator('a[href*="youtu.be"], a[href*="/shorts/"], a[href*="watch?v="]').first.get_attribute("href", timeout=4000) or ""
    except Exception:
        res["link"] = ""


_NUT_TAI = re.compile(r"Đăng video|Tải video|Tải lên|Tạo video|Đăng tải|Upload|Post video|Tạo mới|Thêm video", re.I)


SHOPEE_UP = "https://banhang.shopee.vn/creator-center/video-upload/upload"
SHOPEE_MAX = 150  # Shopee: tiêu đề + hashtag tối đa 150 ký tự
SHOPEE_HEN_NGAY = 7  # hẹn lịch trước tối đa bao nhiêu ngày (xa hơn thì để tới gần mới tải lên)
YT_HEN_NGAY = 3  # YouTube: tải lên + hẹn trước 3 ngày (đủ cho Chủ nhật / ngày lễ tắt máy)
FB_HEN_NGAY = 7  # Trang Facebook: hẹn trước 7 ngày trong Business Suite
HEN_NGAY = {"shopee": SHOPEE_HEN_NGAY, "youtube": YT_HEN_NGAY, "fbpage": FB_HEN_NGAY}
SHOPEE_HEN_SOM = 20  # còn ít hơn 20 phút thì đăng ngay, không hẹn


def _shopee_text(job) -> str:
    """Shopee chỉ có 1 ô chú thích 150 ký tự: tiêu đề (hoặc dòng đầu mô tả) + hashtag."""
    ti = (job.get("cart_name") or "").strip() or (job.get("caption") or "").strip().split("\n")[0].strip()
    tags = ["#" + t.strip().lstrip("#").replace(" ", "") for t in (job.get("hashtags") or "").split(",") if t.strip()]
    text = ti[:SHOPEE_MAX]
    for t in tags:
        if len(text) + 1 + len(t) > SHOPEE_MAX:
            break
        text += " " + t
    return text.strip()


def _o_lich(page, which):
    return page.locator(f".eds-react-{which}-picker input").first


def _hen_lich_shopee(page, t):
    """Chọn ngày giờ hẹn trên Shopee như người dùng: bấm lịch tháng, bấm ô ngày, bấm giờ/phút (phút bước 5).
    Trả về giờ hẹn thật (phút làm tròn xuống bội số 5)."""
    t = t.replace(minute=t.minute - t.minute % 5, second=0, microsecond=0)
    page.get_by_text("Lên lịch đăng bài sau", exact=True).first.click(timeout=10000)
    time.sleep(1.5)
    # --- ngày ---
    page.locator(".eds-react-date-picker__input").first.click(timeout=10000)
    pop = page.locator(".eds-react-date-picker__popup").first
    pop.wait_for(state="visible", timeout=10000)
    for _ in range(14):
        thang = pop.locator(".date-box .month").first.inner_text().strip()  # "Th12"
        nam = pop.locator(".date-box .year").first.inner_text().strip()
        m = re.search(r"\d+", thang)
        cur = int(nam) * 12 + (int(m.group(0)) if m else 0)
        want = t.year * 12 + t.month
        if cur == want:
            break
        nut = ".icon-arrow-right" if cur < want else ".icon-arrow-left"
        pop.locator(nut).first.locator("xpath=..").click(timeout=5000)
        time.sleep(0.6)
    o = pop.locator(".eds-react-date-picker__table-cell:not(.out-of-range):not(.disabled)",
                    has_text=re.compile(rf"^\s*{t.day}\s*$"))
    if o.count() == 0:
        raise VqError(f"Không đặt được giờ hẹn trên Shopee: lịch không cho chọn ngày {t:%d/%m/%Y}.")
    o.first.click(timeout=5000)
    time.sleep(1)
    # --- giờ, phút (bảng giờ có nút «Xác nhận» ở chân, phải bấm mới ghi) ---
    page.evaluate("() => { const e = document.querySelector('.eds-react-time-picker'); if (e) e.scrollIntoView({block: 'start'}); }")
    time.sleep(0.6)
    page.locator(".eds-react-time-picker__input").first.click(timeout=10000)
    panel = page.locator(".eds-react-time-picker__panel").first
    panel.wait_for(state="visible", timeout=10000)
    cot = panel.locator(".eds-react-time-picker__tp-scrollbar")
    for k, v, buoc in ((0, t.hour, 1), (1, t.minute, 5)):
        c = cot.nth(k)
        b = c.locator(".time-box", has_text=re.compile(rf"^\s*{v:02d}\s*$")).first
        try:
            b.click(timeout=5000)
        except Exception:
            pass
        time.sleep(0.6)
        for _ in range(30):  # chưa nhận thì bấm mũi tên lên/xuống của cột cho tới đúng số
            sel = c.locator(".time-box.selected").first
            try:
                cur = int(sel.inner_text(timeout=2000).strip())
            except Exception:
                break
            if cur == v:
                break
            c.locator(".btn-op-time.bottom" if cur < v else ".btn-op-time.top").first.click(timeout=3000)
            time.sleep(0.35)
    ok = page.locator(".eds-react-time-picker__footer button").first
    try:
        ok.click(timeout=5000)
    except Exception:
        ok.evaluate("b => b.click()")
    time.sleep(1)
    ngay, gio = t.strftime("%d-%m-%Y"), t.strftime("%H:%M")
    got = (_o_lich(page, "date").input_value(), _o_lich(page, "time").input_value())
    if got != (ngay, gio):
        raise VqError(f"Không đặt được giờ hẹn trên Shopee (muốn {ngay} {gio}, trang đang để {got[0]} {got[1]}).")
    return t


def _dang_shopee(page, a, job, che_do, res, hen=None):
    url = a.get("url") or ""
    page.goto(url if "video-upload" in url else SHOPEE_UP, wait_until="domcontentloaded", timeout=60000)
    _pause(6, 9)
    if _het_dang_nhap(page, "shopee"):
        raise VqError("Shopee đòi đăng nhập lại (hoặc cần xác minh). Bác bấm «Đăng nhập» của tài khoản này rồi thử lại.")
    if "video-upload" not in page.url:
        page.goto(SHOPEE_UP, wait_until="domcontentloaded", timeout=60000)
        _pause(5, 8)
    _shot(page, "shopee", a["name"], "1_vao")
    _chon_tep(page, job["video_path"], re.compile(r"Chọn Video|Chọn video|Tải lên|Upload", re.I), "Không chèn được video vào Shopee.")
    for _ in range(150):  # chờ tải xong (tối đa ~10 phút)
        time.sleep(4)
        body = page.evaluate("() => document.body.innerText")
        if "Tải thành công" in body:
            break
        if re.search(r"Tải lên thất bại|không hỗ trợ|quá dung lượng|Upload failed", body, re.I):
            raise VqError("Shopee báo tải video lỗi: " + (re.search(r"[^\n]*(thất bại|không hỗ trợ|quá dung lượng|failed)[^\n]*", body, re.I).group(0)[:150]))
    else:
        raise VqError("Tải video lên Shopee quá 10 phút chưa xong.")
    _shot(page, "shopee", a["name"], "2_tai_len")
    text = _shopee_text(job)
    try:
        if not _nhap(page, page.locator('[class*="CaptionInput---editor"], [contenteditable="true"]').first, text):
            res["thieu"].append("tiêu đề")
        page.keyboard.press("Escape")  # đóng gợi ý hashtag nếu có
    except Exception:
        res["thieu"].append("tiêu đề")
    if hen:
        res["hen_luc"] = _hen_lich_shopee(page, hen)
    _shot(page, "shopee", a["name"], "3_dien")
    if che_do == "soan":
        res["ok"] = True
        return
    if res["thieu"]:
        raise VqError("Chưa điền được: " + ", ".join(res["thieu"]) + ". Không tự đăng, bác dùng «Soạn sẵn» rồi điền nốt.")
    page.get_by_role("button", name=re.compile(r"^\s*Đăng\s*$")).last.click(timeout=20000)
    for _ in range(30):
        time.sleep(2)
        if "video-upload/upload" not in page.url:
            break
        body = page.evaluate("() => document.body.innerText")
        m = re.search(r"[^\n]*(không thể|thất bại|lỗi|vi phạm)[^\n]*", body, re.I)
        if m and "Tải thành công" not in m.group(0):
            _shot(page, "shopee", a["name"], "4_loi")
            raise VqError("Shopee báo: " + m.group(0)[:150])
    _shot(page, "shopee", a["name"], "4_xong")
    if "video-upload/upload" in page.url:
        raise VqError("Đã bấm Đăng nhưng trang Shopee chưa chuyển đi. Bác mở Shopee kiểm tra video đã lên/đã hẹn chưa.")
    res["ok"] = True
    res["hen"] = bool(hen)


_FB_HOOK = """() => { if (window.__fiHook) return; window.__fiHook = 1;
  const oc = HTMLInputElement.prototype.click;
  HTMLInputElement.prototype.click = function () { if (this.type === 'file') { window.__fi = this; return; } return oc.apply(this, arguments); };
}"""
FB_REELS_TRANG = "https://business.facebook.com/latest/reels_composer?asset_id={id}"
FB_REELS_CA_NHAN = "https://www.facebook.com/reels/create"


def _fb_gan_video(page, path, nut_re):
    """Facebook tạo ô chọn file ẩn (không nằm trong trang) -> bắt ô đó lúc bấm «Thêm video», đưa thẳng đường dẫn cho Chrome."""
    try:
        if _gan_file_cdp(page, path):
            return
    except Exception:
        pass
    page.evaluate(_FB_HOOK)
    try:
        page.get_by_role("button", name=nut_re).first.click(timeout=10000)
    except Exception:
        page.get_by_text(nut_re).first.click(timeout=8000)
    time.sleep(2.5)
    try:
        page.get_by_text(re.compile(r"Tải lên từ máy tính|Upload from computer", re.I)).first.click(timeout=2000)
        time.sleep(1.5)
    except Exception:
        pass
    cdp = page.context.new_cdp_session(page)
    try:
        r = cdp.send("Runtime.evaluate", {"expression": "window.__fi || document.querySelector('input[type=file]')"})
        oid = (r.get("result") or {}).get("objectId")
        if not oid:
            raise VqError("Không thấy ô tải video lên của Facebook.")
        cdp.send("DOM.setFileInputFiles", {"files": [str(Path(path).resolve())], "objectId": oid})
    finally:
        try:
            cdp.detach()
        except Exception:
            pass


def _fb_tiep(page):
    return page.get_by_role("button", name=re.compile(r"^(Tiếp|Next)$")).last


def _fb_cho_tiep(page, giay=300) -> bool:
    for _ in range(giay // 3):
        try:
            b = _fb_tiep(page)
            if b.count() and b.get_attribute("aria-disabled") != "true":
                return True
        except Exception:
            pass
        time.sleep(3)
    return False


def _hen_lich_fb(page, t):
    """Bước Chia sẻ của Business Suite: chọn «Lên lịch», điền ngày (dd/mm/yyyy) + giờ + phút, kiểm tra lại."""
    page.get_by_role("button", name=re.compile(r"^Lên lịch$")).first.click(timeout=10000)
    time.sleep(2.5)
    o_ngay = page.locator("input[placeholder='dd/mm/yyyy']").first
    o_gio = page.get_by_role("spinbutton", name=re.compile(r"^giờ$", re.I)).first
    o_phut = page.get_by_role("spinbutton", name=re.compile(r"^phút$", re.I)).first
    if not (o_ngay.count() and o_gio.count() and o_phut.count()):
        raise VqError("Không thấy ô ngày/giờ hẹn của Facebook (giờ hẹn).")
    o_ngay.click(timeout=5000)
    page.keyboard.press("Control+A")
    page.keyboard.type(t.strftime("%d/%m/%Y"), delay=70)
    page.keyboard.press("Enter")
    time.sleep(1)
    for o, v in ((o_gio, t.strftime("%H")), (o_phut, t.strftime("%M"))):
        o.click(timeout=5000)
        page.keyboard.press("Control+A")
        page.keyboard.type(v, delay=90)
        time.sleep(0.6)
    page.keyboard.press("Tab")
    time.sleep(1)
    ngay = o_ngay.input_value() or ""
    doc = "e => (e.value || e.getAttribute('aria-valuenow') || e.getAttribute('aria-valuetext') || e.innerText || '').trim()"
    gio, phut = str(o_gio.evaluate(doc)).strip(), str(o_phut.evaluate(doc)).strip()
    _shot(page, "facebook", "hen", "gio_hen")
    if f"{t.day} Tháng {t.month}," not in ngay and t.strftime("%d/%m/%Y") not in ngay:
        raise VqError(f"Facebook chưa nhận ngày hẹn (ô ngày đang là «{ngay}»), giờ hẹn chưa đặt được.")
    if gio.lstrip("0") != t.strftime("%H").lstrip("0") or phut.lstrip("0") != t.strftime("%M").lstrip("0"):
        raise VqError(f"Facebook chưa nhận giờ hẹn (đang là {gio}:{phut}), giờ hẹn chưa đặt được.")


def _dang_fb(page, a, job, che_do, res, hen=None):
    """Reels Facebook bằng trình duyệt: Trang (Business Suite, hẹn giờ được) hoặc trang cá nhân (tới giờ mới đăng)."""
    pf = a["pf"]
    tieu_de, mo_ta = _noi_dung(job)
    text = (mo_ta if mo_ta.startswith(tieu_de) else (tieu_de + "\n" + mo_ta).strip()) if tieu_de else mo_ta
    if pf == "fbpage":
        if not a.get("asset"):
            raise VqError("Chưa có mã Trang trong Business Suite. Bấm «Đọc thử» ở nick quản lý Trang.")
        page.goto(FB_REELS_TRANG.format(id=a["asset"]), wait_until="domcontentloaded", timeout=60000)
    else:
        page.goto(FB_REELS_CA_NHAN, wait_until="domcontentloaded", timeout=60000)
    _pause(8, 11)
    if _het_dang_nhap(page, pf):
        raise VqError("Facebook đưa ra trang đăng nhập/xác minh, dừng để an toàn. Bác mở Chrome của nick kiểm tra.")
    _shot(page, pf, a["name"], "1_vao")
    _fb_gan_video(page, job["video_path"], re.compile(r"^(Thêm video|Add video)|Tải lên|Upload", re.I))
    if not _fb_cho_tiep(page):
        _shot(page, pf, a["name"], "2_loi")
        raise VqError("Facebook xử lý video quá lâu (nút Tiếp chưa mở).")
    _shot(page, pf, a["name"], "2_tai_len")
    if text:
        try:
            box = page.locator('[role="textbox"][contenteditable="true"]').first
            _nhap(page, box, text)
        except Exception:
            res["thieu"].append("mô tả")
    for _ in range(3):  # Tạo -> Chỉnh sửa -> Chia sẻ
        if page.get_by_role("button", name=re.compile(r"^(Chia sẻ ngay|Share now)$")).count():  # đã tới bước Chia sẻ
            break
        try:
            b = _fb_tiep(page)
            if not b.count() or b.get_attribute("aria-disabled") == "true":
                break
            b.click(timeout=8000)
            _pause(4, 6)
        except Exception:
            break
    _shot(page, pf, a["name"], "3_chia_se")
    if che_do == "soan":
        res["ok"] = True
        return
    if res["thieu"]:
        raise VqError("Chưa điền được: " + ", ".join(res["thieu"]) + ". Không tự đăng.")
    if hen and pf == "fbpage":
        _hen_lich_fb(page, hen)
        _shot(page, pf, a["name"], "4_hen")
        if che_do == "thu_hen":
            res["ok"] = True
            return
        nut = page.get_by_role("button", name=re.compile(r"^(Lên lịch|Schedule)$")).last
        nut.click(timeout=15000)
        res["hen"], res["hen_luc"] = True, hen
    else:
        try:
            page.get_by_role("button", name=re.compile(r"^(Chia sẻ ngay|Share now)$")).first.click(timeout=5000)
            time.sleep(1.5)
        except Exception:
            pass
        page.get_by_role("button", name=re.compile(r"^(Chia sẻ|Đăng|Share|Publish|Post)$")).last.click(timeout=15000)
    for _ in range(40):  # chờ Facebook tải xong và đóng ô soạn
        time.sleep(3)
        try:
            if "reels_composer" not in page.url and "reels/create" not in page.url:
                break
            if page.get_by_text(re.compile(r"Đã lên lịch|đã được lên lịch|Đã chia sẻ|đã đăng|Thước phim của bạn", re.I)).count():
                break
        except Exception:
            pass
    else:
        _shot(page, pf, a["name"], "4_loi")
        raise VqError("Bấm " + ("Lên lịch" if hen else "Chia sẻ") + " rồi nhưng Facebook chưa xác nhận. Bác kiểm tra trên Trang (Business Suite → Nội dung).")
    _shot(page, pf, a["name"], "4_xong")
    res["ok"] = True


def dang(S, job, che_do="dang", log=print, hen=None) -> dict:
    """Đăng (hoặc soạn sẵn) 1 video. Trả về {ok, loi, thieu, link}. Đăng xong chuyển file sang ĐÃ UP."""
    from playwright.sync_api import sync_playwright
    from . import tiktok
    pf, name = job["platform"], job["channel"]
    a = acc(S, pf, name)
    res = {"ok": False, "loi": "", "thieu": [], "che_do": che_do, "link": ""}
    try:
        if not a:
            raise VqError(f"Không thấy tài khoản «{name}» trong tool.")
        if not Path(job["video_path"]).exists():
            from . import kho
            moi = kho.tim_lai(S, job["video_path"])  # video kho bị chuyển chỗ (kênh TikTok sang ĐÃ UP...)
            if not moi:
                raise VqError("Không thấy file video: " + job["video_path"])
            job = dict(job, video_path=moi)
        hidden = che_do in ("dang", "thu_hen")
        with tiktok.ProfileLock(key(pf, name)) as lock, sync_playwright() as p:
            ctx = _launch(p, S, key(pf, name), hidden=hidden)
            page = _page(ctx, {"youtube": "studio.youtube.com", "fbpage": "business.facebook.com", "fbnick": "facebook.com"}.get(pf, "shopee.vn"))
            try:
                if pf == "youtube":
                    _dang_youtube(page, a, job, che_do, res, hen)
                elif pf in ("fbpage", "fbnick"):
                    _dang_fb(page, a, job, che_do, res, hen)
                else:
                    _dang_shopee(page, a, job, che_do, res, hen)
                if not hidden and res["ok"]:  # soạn sẵn: giữ tab mở, chờ bác tự bấm Đăng (ngắt sớm thì Chrome đóng mất tab)
                    db.update_job(job["id"], result="Đã soạn sẵn, đang chờ bác bấm Đăng trong Chrome...")
                    try:
                        tiktok.ask_user(page, "Tool đã soạn sẵn. Bác xem lại rồi tự bấm Tiếp / Đăng trên trang. "
                                              "Đăng xong (hoặc không đăng nữa) thì bấm nút vàng →", "✅ XONG, ĐÓNG TOOL", timeout_min=40, lock=lock)
                    except Exception:
                        pass
            finally:
                if hidden:
                    ctx.close()
                    _close(pf, name)
                else:  # soạn sẵn: chỉ ngắt kết nối, giữ nguyên cửa sổ Chrome để bác bấm Đăng
                    try:
                        ctx._b.close()
                    except Exception:
                        pass
    except Exception as e:
        res["loi"] = str(e)[:300]
    if che_do == "dang":
        if res["ok"]:
            new = move(S, a, job["video_path"], FOLDER_DONE)
            if res.get("hen"):
                db.update_job(job["id"], status="vq_hen", video_path=new,
                              result=f"Đã tải lên {PF[pf]['ten']}, hẹn đăng {res.get('hen_luc') or hen:%H:%M %d/%m} ({PF[pf]['ten']} tự đăng, không cần mở máy).")
            else:
                db.update_job(job["id"], status="vq_xong", video_path=new, result=("Đã đăng " + res.get("link", "")).strip())
        else:
            db.update_job(job["id"], status="vq_loi", result=res["loi"])
        try:
            from . import kho
            kho.don(S)  # mọi nơi đã đăng xong -> chuyển video kho sang ĐÃ ĐĂNG HẾT
        except Exception:
            pass
    else:
        thieu = (" CHƯA ĐIỀN ĐƯỢC: " + ", ".join(res["thieu"]) + " (bác điền tay).") if res["thieu"] else ""
        db.update_job(job["id"], result=("Đã soạn sẵn trong Chrome, bác bấm Đăng. " if res["ok"] else "") + thieu + res["loi"])
    return res


def claim(job_id) -> bool:
    """Giành việc: chỉ 1 tiến trình được chuyển vq_cho → vq_dang."""
    with db.conn() as c:
        cur = c.execute("UPDATE jobs SET status='vq_dang', attempts=attempts+1, updated_at=? WHERE id=? AND status='vq_cho'",
                        (db.now_str(), job_id))
        return cur.rowcount == 1


def reset_stuck():
    """Bộ đăng khởi động lại: video đang đăng dở → vq_loi để bác kiểm tra (tránh đăng trùng)."""
    with db.conn() as c:
        c.execute("UPDATE jobs SET status='vq_loi', result='Tool bị tắt giữa chừng. Bác mở kênh xem video đã lên chưa; chưa lên thì bấm Đăng lại.' "
                  "WHERE status='vq_dang'")


HET_LUOT = "Chờ kênh mở lại lượt tải lên"
HET_LUOT_GIO = 3


def _cho_luot(j):
    """Kênh hết lượt tải lên trong ngày: không tính là lỗi, trả video về hàng chờ; bộ đăng nghỉ kênh này 3 tiếng rồi thử lại."""
    db.update_job(j["id"], status="vq_cho", video_path=j["video_path"],
                  result=f"{HET_LUOT}: {PF[j['platform']]['ten']} báo đã hết lượt tải video trong ngày. Tool tự thử lại sau {HET_LUOT_GIO} tiếng.")


def doi_lich_lo(now=None, log=print) -> int:
    """Máy tắt / mở muộn làm lỡ giờ đăng: dời cả hàng chờ của kênh đó lùi lại, giữ thứ tự, để ngày nào cũng có video.
    - Hôm nay kênh chưa có video nào -> video lỡ giờ đăng bù ngay (khung giờ sau trong ngày).
    - Hôm nay đã có video -> qua ngày mai. Các video sau lùi theo cùng số ngày."""
    now = now or datetime.now()
    hom = now.date()
    nhom = {}
    for j in db.list_jobs(["vq_cho", "vq_lo"]):
        if j.get("platform") in PF and j.get("scheduled_at"):
            nhom.setdefault((j["platform"], j["channel"]), []).append(j)
    n = 0
    for (pf, ch), js in nhom.items():
        js.sort(key=lambda x: x["scheduled_at"])
        dau = js[0]
        t0 = datetime.strptime(dau["scheduled_at"], FMT)
        if dau["status"] == "vq_cho":
            if t0 > now - timedelta(minutes=QUA_HAN_PHUT if pf != "youtube" else 30):
                continue
            if str(dau.get("result") or "").startswith(YT_CHUA_XONG) and str(dau.get("updated_at") or "") >= (now - timedelta(hours=1)).strftime(FMT):
                continue  # đang chờ YouTube kiểm tra, không phải lỡ giờ
        with db.conn() as c:  # ngày đã có video của kênh: đã đăng hôm nay hoặc đã hẹn sẵn trên kênh
            co = {r[0][:10] for r in c.execute("SELECT updated_at FROM jobs WHERE platform=? AND channel=? AND status='vq_xong' AND updated_at LIKE ?",
                                               (pf, ch, hom.strftime("%Y-%m-%d") + "%"))}
            co |= {r[0][:10] for r in c.execute("SELECT scheduled_at FROM jobs WHERE platform=? AND channel=? AND status='vq_hen' AND scheduled_at>=?",
                                                (pf, ch, hom.strftime("%Y-%m-%d")))}
        truoc_cu = truoc_moi = None
        n0 = n
        for j in js:
            t = datetime.strptime(j["scheduled_at"], FMT)
            if truoc_moi is None:
                ngay = max(t.date(), hom)
            else:  # giữ nhịp: cùng ngày cũ -> cùng ngày mới, khác ngày -> ngày trống kế tiếp (không bỏ trống ngày nào)
                ngay = max(t.date(), truoc_moi + timedelta(days=0 if t.date() == truoc_cu else 1))
            while True:
                moi = datetime.combine(ngay, t.time())
                if ngay.strftime("%Y-%m-%d") in co and (truoc_moi is None or ngay != truoc_moi or t.date() != truoc_cu):
                    ngay += timedelta(days=1)
                    continue
                if moi < now:
                    if ngay == hom and hom.strftime("%Y-%m-%d") not in co:
                        moi = max(moi, now + timedelta(minutes=3))
                    else:
                        ngay += timedelta(days=1)
                        continue
                break
            truoc_cu, truoc_moi = t.date(), ngay
            if moi.strftime(FMT) != j["scheduled_at"] or j["status"] != "vq_cho":
                ghi = j.get("result") or ""
                if j is dau:
                    ghi = f"Lỡ giờ {t:%H:%M %d/%m} (máy tắt hoặc mở muộn) → tool tự dời sang {moi:%H:%M %d/%m}."
                    if "bản nháp" in str(j.get("result") or "").lower():
                        ghi += " Đã có bản nháp trên YouTube."
                db.update_job(j["id"], status="vq_cho", scheduled_at=moi.strftime(FMT), result=ghi)
                n += 1
        if n > n0:
            log(f"↻ {PF[pf]['ten']} · {ch}: lỡ giờ, đã dời {len(js)} video lùi lại (video đầu sang {datetime.strptime(db.get_job(dau['id'])['scheduled_at'], FMT):%H:%M %d/%m}).")
    return n


def chay_den_gio(S, log=print):
    """Bộ đăng tự động gọi mỗi vòng (mỗi lần làm 1 video).
    Shopee và YouTube: như TikTok, video đã duyệt được tải lên sớm và HẸN GIỜ ngay trên kênh (tới giờ kênh tự đăng)."""
    now = datetime.now()
    hom = now.strftime("%Y-%m-%d")
    with db.conn() as c:  # video đã hẹn trên kênh, qua giờ hẹn -> coi như đã đăng
        c.execute("UPDATE jobs SET status='vq_xong', updated_at=? WHERE status='vq_hen' AND scheduled_at!='' AND scheduled_at<=?",
                  (db.now_str(), now.strftime(FMT)))
    moc = (now - timedelta(minutes=30)).strftime(FMT)
    with db.conn() as c:  # kênh vừa lỗi trong 30 phút -> tạm ngưng tải hẹn lịch (tránh lỗi dây chuyền cả loạt video)
        hen_loi = {(r[0], r[1]) for r in c.execute("SELECT DISTINCT platform, channel FROM jobs WHERE status='vq_loi' AND updated_at>=?", (moc,))}
        moc_luot = (now - timedelta(hours=HET_LUOT_GIO)).strftime(FMT)  # kênh hết lượt tải lên trong ngày -> nghỉ vài tiếng rồi thử lại
        het_luot = {(r[0], r[1]) for r in c.execute("SELECT DISTINCT platform, channel FROM jobs WHERE status='vq_cho' AND result LIKE ? AND updated_at>=?",
                                                       (HET_LUOT + "%", moc_luot))}
    doi_lich_lo(now, log)
    for j in sorted(db.list_jobs(["vq_cho"]), key=lambda x: x.get("scheduled_at") or ""):
        if j.get("platform") not in PF or not j.get("scheduled_at"):
            continue
        t = datetime.strptime(j["scheduled_at"], FMT)
        a = acc(S, j["platform"], j["channel"])
        if not a or (j["platform"], j["channel"]) in het_luot:
            continue
        if str(j.get("result") or "").startswith(YT_CHUA_XONG) and str(j.get("updated_at") or "") >= (now - timedelta(minutes=10)).strftime(FMT):
            continue
        sp_hen = (j["platform"] in HEN_NGAY and t > now + timedelta(minutes=SHOPEE_HEN_SOM)
                  and t <= now + timedelta(days=HEN_NGAY[j["platform"]]) and not str(j.get("result") or "").startswith("Không hẹn được"))
        if sp_hen:
            if (j["platform"], j["channel"]) in hen_loi:
                continue
            if not claim(j["id"]):
                continue
            log(f"▶ #{j['id']} {PF[j['platform']]['ten'].upper()} · {j['channel']} · {Path(j['video_path']).name} · hẹn {t:%H:%M %d/%m}")
            r = dang(S, db.get_job(j["id"]), "dang", log, hen=t)
            ten = PF[j["platform"]]["ten"]
            if not r["ok"] and "hết lượt tải" in r["loi"]:
                _cho_luot(j)
            elif not r["ok"] and YT_CHUA_XONG in r["loi"]:
                db.update_job(j["id"], status="vq_cho", result=r["loi"])
            elif not r["ok"] and "giờ hẹn" in r["loi"]:  # kênh không nhận giờ hẹn -> để tới giờ đăng thẳng
                db.update_job(j["id"], status="vq_cho", result=f"Không hẹn được trên {ten}: " + r["loi"] + " → tới giờ tool đăng thẳng.")
            log("  " + (f"✔ đã hẹn trên {ten}" if r["ok"] else "✖ " + r["loi"]))
            return j, r
        if now < t:
            continue
        with db.conn() as c:
            dem = c.execute("SELECT COUNT(*) FROM jobs WHERE platform=? AND channel=? AND status='vq_xong' AND updated_at LIKE ?",
                            (j["platform"], j["channel"], hom + "%")).fetchone()[0]
        if dem >= int(a.get("per_day") or PF[j["platform"]]["tối_đa"]):
            continue
        if not claim(j["id"]):
            continue
        log(f"▶ #{j['id']} {PF[j['platform']]['ten'].upper()} · {j['channel']} · {Path(j['video_path']).name}")
        r = dang(S, db.get_job(j["id"]), "dang", log)
        if not r["ok"] and "hết lượt tải" in r["loi"]:
            _cho_luot(j)
        elif not r["ok"] and YT_CHUA_XONG in r["loi"]:
            db.update_job(j["id"], status="vq_cho", result=r["loi"])
        log("  " + ("✔ đã đăng" if r["ok"] else "✖ " + r["loi"]))
        return j, r
    return None


def nhan_trang_thai(j) -> str:
    """Trạng thái dễ hiểu cho thông báo Telegram."""
    ten = PF.get(j.get("platform"), {}).get("ten", "")
    st_ = j.get("status")
    if st_ == "vq_hen":
        return f"Đã tải lên và hẹn giờ trên {ten} ({ten} tự đăng)"
    if st_ == "vq_xong":
        return f"Đã đăng lên {ten}"
    return str(j.get("result") or st_ or "")[:120]
