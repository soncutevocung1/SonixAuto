"""Nick Facebook cá nhân: mỗi nick 1 hồ sơ Chrome riêng (giống kênh TikTok). Giai đoạn này chỉ ĐỌC, không đăng gì.

- Đăng nhập do bác tự làm trong cửa sổ Chrome của nick (tool không bao giờ thấy hay lưu mật khẩu).
- Đọc số liệu như người thật: mở vài trang, đợi, cuộn nhẹ; gặp trang xác minh (checkpoint) thì dừng ngay.
"""
import json
import random
import time
from datetime import datetime

from .config import LOG_DIR, PROFILES_DIR, load_settings, save_settings, slug

FB_HOME = "https://www.facebook.com/"
OUT_DIR = LOG_DIR / "fb_doc"          # nơi lưu những gì đọc được (chữ + ảnh chụp) để xem lại
STATE_FILE = OUT_DIR / "trang_thai.json"


class FbError(Exception):
    pass


def key(name) -> str:
    """Tên nội bộ của nick (khác tên kênh TikTok để hồ sơ và cổng Chrome không trùng)."""
    return "fb_" + slug(name)


def nicks(S) -> list:
    return [n for n in S.get("facebook_nicks", []) if n.get("name")]


def find(S, name):
    return next((n for n in nicks(S) if n["name"] == name), None)


def add(S, name) -> str:
    """Thêm nick. Trả về thông báo lỗi (rỗng = ổn)."""
    name = " ".join((name or "").split())
    if not name:
        return "Bác nhập tên nick (tự đặt, ví dụ: Nick phụ) rồi bấm Thêm."
    if find(S, name) or any(key(n["name"]) == key(name) for n in nicks(S)):
        return f"Đã có nick tên «{name}»."
    S.setdefault("facebook_nicks", []).append({"name": name, "enabled": True, "uid": "", "logged_in": False,
                                               "added_at": datetime.now().strftime("%Y-%m-%d %H:%M")})
    save_settings(S)
    return ""


def remove(S, name, delete_profile=False):
    """Xóa nick khỏi tool. delete_profile: xóa luôn hồ sơ Chrome (mất đăng nhập của nick đó)."""
    S["facebook_nicks"] = [n for n in S.get("facebook_nicks", []) if n.get("name") != name]
    save_settings(S)
    try:
        from . import chrome_kenh
        chrome_kenh.close_chrome(key(name))
    except Exception:
        pass
    if delete_profile:
        import shutil
        shutil.rmtree(PROFILES_DIR / slug(key(name)), ignore_errors=True)


def profile_exists(name) -> bool:
    p = PROFILES_DIR / slug(key(name))
    return p.exists() and any(p.iterdir())


def _launch(p, settings, name, hidden=False):
    from . import chrome_kenh, tiktok
    k = key(name)
    chrome = tiktok.chrome_exe()
    if not chrome:
        raise FbError("Máy chưa có Google Chrome.")
    # mở bằng trang trắng: tool tự mở đúng 1 tab Facebook, không bị 2 tab giống nhau
    chrome_kenh.open_chrome(settings, k, chrome, url="about:blank", hidden=hidden)
    return tiktok.launch(p, settings, k, headless=hidden)


def _page(ctx):
    """Dùng lại tab trắng Chrome mở sẵn; chưa có thì mở tab mới."""
    try:
        for pg in ctx._c.pages:
            if not pg.is_closed() and pg.url in ("about:blank", "chrome://newtab/", "chrome://new-tab-page/"):
                ctx._own.append(pg)
                return pg
    except Exception:
        pass
    return ctx.new_page()


def _close_chrome(name):
    """Xong việc thì đóng hẳn Chrome của nick (không để cửa sổ thừa trên màn hình)."""
    try:
        from . import chrome_kenh
        chrome_kenh.close_chrome(key(name))
    except Exception:
        pass


def _uid(ctx) -> str:
    try:
        for c in ctx.cookies("https://www.facebook.com"):
            if c.get("name") == "c_user":
                return c.get("value", "")
    except Exception:
        pass
    return ""


def _human_pause(a=2.5, b=6.0):
    time.sleep(random.uniform(a, b))


def _blocked(page) -> bool:
    u = page.url.lower()
    return "checkpoint" in u or "/login" in u or "two_step" in u or "recover" in u


def login(settings, name):
    """Mở Chrome của nick tới Facebook; bác tự đăng nhập, xong bấm nút vàng. Trả về (ok, uid)."""
    from playwright.sync_api import sync_playwright
    from . import tiktok
    with tiktok.ProfileLock(key(name)) as lock, sync_playwright() as p:
        ctx = _launch(p, settings, name)
        page = _page(ctx)
        try:
            page.goto(FB_HOME)
            tiktok.ask_user(page, f"Đăng nhập Facebook cho nick «{name}». Bác tự gõ tài khoản và mật khẩu trong cửa sổ này "
                                  f"(tool không thấy mật khẩu). Đăng nhập xong bấm nút vàng →",
                            "✅ ĐĂNG NHẬP XONG", timeout_min=30, lock=lock)
            time.sleep(2)
            uid = _uid(ctx)
            return bool(uid), uid
        finally:
            ctx.close()
            _close_chrome(name)


# Các trang chỉ ĐỌC. (mã trang, địa chỉ, ghi chú)
READ_PAGES = [
    ("trangchu", FB_HOME, "bảng tin"),
    ("thongbao", FB_HOME + "notifications", "thông báo"),
    ("canhan", FB_HOME + "me", "trang cá nhân"),
    ("hopthu", FB_HOME + "messages/", "tin nhắn Messenger"),
    ("bizsuite", "https://business.facebook.com/latest/home", "Meta Business Suite (số liệu Fanpage)"),
    # 3 trang dưới để em xem Facebook hiện số liệu từng bài như thế nào (chưa tách số liệu)
    ("bs_noidung", "https://business.facebook.com/latest/posts/published_posts", "Business Suite: bài viết đã đăng"),
    ("bs_thongke", "https://business.facebook.com/latest/insights/results", "Business Suite: thông tin chi tiết"),
    ("bs_hopthu", "https://business.facebook.com/latest/inbox/all", "Business Suite: hộp thư Trang"),
]


_NAV_BO = {"pages", "bookmarks", "groups", "watch", "marketplace", "gaming", "friends", "notifications", "messages", "me", "events",
           "help", "policies", "settings", "login", "home.php", "reel", "reels", "stories", "saved", "privacy", "business", "ads",
           "profile.php", "photo", "photos", "videos", "hashtag", "search", "login.php", "recover", "fundraisers", "feeds", "memories"}


def _discover_pages(page, log, skip_ids=()):
    """Tìm các Fanpage mình quản lý (trang «Trang của bạn»). Lưu thô vào pages_links.json để kiểm lại. Trả [{name, id}]."""
    import re
    from urllib.parse import urlparse, parse_qs
    try:
        page.goto(FB_HOME + "pages/?category=your_pages&ref=bookmarks", wait_until="domcontentloaded", timeout=45000)
    except Exception as e:
        log(f"  ! Mở danh sách Trang lỗi: {str(e)[:100]}")
        return []
    _human_pause(4, 7)
    if _blocked(page):
        return []
    for _ in range(3):
        page.mouse.wheel(0, 700)
        _human_pause(1, 2)
    try:
        links = page.evaluate("""() => [...document.querySelectorAll('[role="main"] a[href], a[href]')]
            .map(a => ({h: a.href, t: (a.innerText || '').replace(/\\s+/g, ' ').trim()})).filter(x => x.t && x.h.includes('facebook.com'))""")
    except Exception:
        links = []
    found, seen = [], set()
    for l in links:
        u = urlparse(l["h"])
        parts = [x for x in u.path.split("/") if x]
        q = parse_qs(u.query)
        if not (3 <= len(l["t"]) <= 80) or l["t"] in ("Xem thêm", "Tạo Trang mới", "Thích", "Chuyển"):
            continue
        if u.path.startswith("/profile.php") and q.get("id"):
            key_ = q["id"][0]
        elif len(parts) == 1 and parts[0] not in _NAV_BO and not parts[0].startswith("pages"):
            key_ = parts[0]
        else:
            continue
        if key_ in seen:
            continue
        seen.add(key_)
        found.append({"name": l["t"], "ref": key_, "href": l["h"]})
    pages = []
    for f in found[:8]:
        pid = f["ref"] if f["ref"].isdigit() else ""
        if not pid:  # trang dùng tên ngắn: mở lên lấy mã số từ mã nguồn
            try:
                page.goto(f["href"], wait_until="domcontentloaded", timeout=45000)
                _human_pause(3, 5)
                m = re.search(r'"(?:pageID|page_id|delegate_page_id)":"(\d{6,})"', page.content())
                pid = m.group(1) if m else ""
            except Exception:
                pid = ""
        f["id"] = pid
        if pid and pid not in skip_ids:
            pages.append({"name": f["name"], "id": pid})
    try:
        _save = {"links": links[:200], "found": found}
        (OUT_DIR / "_pages_links.json").write_text(json.dumps(_save, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass
    return pages


_BS_PAGES = [("bizsuite", "https://business.facebook.com/latest/home?asset_id={id}"),
             ("bs_noidung", "https://business.facebook.com/latest/posts/published_posts?asset_id={id}"),
             ("bs_thongke", "https://business.facebook.com/latest/insights/results?asset_id={id}")]


def _read_other_page(page, pid, log) -> dict:
    texts = {}
    for code, url in _BS_PAGES:
        try:
            page.goto(url.format(id=pid), wait_until="domcontentloaded", timeout=45000)
        except Exception as e:
            log(f"  ! Mở trang lỗi: {str(e)[:100]}")
            continue
        _human_pause(4, 7)
        if _blocked(page):
            break
        for _ in range(random.randint(2, 3)):
            page.mouse.wheel(0, random.randint(500, 900))
            _human_pause(1.2, 2.4)
        try:
            texts[code] = page.evaluate("() => document.body ? document.body.innerText : ''") or ""
        except Exception:
            texts[code] = ""
        _human_pause(2, 4)
    return texts


def read_pages(settings, name, log=print, only=None) -> dict:
    _log0 = log
    """Mở lần lượt các trang, lưu chữ + ảnh chụp vào data/logs/fb_doc/<nick>/. Trả về {mã: số ký tự đọc được}."""
    from playwright.sync_api import sync_playwright
    from . import tiktok
    out = OUT_DIR / slug(name)
    out.mkdir(parents=True, exist_ok=True)
    got = {}
    prog = {"i": 0, "total": len(READ_PAGES) + 1}
    quiet = bool(only)  # cập nhật nhanh (chỉ vài trang): không hiện thanh tiến độ
    if not quiet:
        _write_progress(name, 0, prog["total"], "Đang mở trình duyệt ẩn...")

    def log(msg):
        if not quiet and msg.startswith(("Đọc «", "Tìm các", "Đọc Fanpage")):
            prog["i"] += 1
            _write_progress(name, prog["i"], prog["total"], msg.rstrip("."))
        _log0(msg)

    with tiktok.ProfileLock(key(name)), sync_playwright() as p:
        ctx = _launch(p, settings, name, hidden=True)
        page = _page(ctx)
        texts = {}
        default_id = ""
        extra = []
        try:
            for code, url, note in READ_PAGES:
                if only and code not in only:
                    continue
                log(f"Đọc «{note}»...")
                try:
                    page.goto(url, wait_until="domcontentloaded", timeout=45000)
                except Exception as e:
                    log(f"  ! Mở trang lỗi: {str(e)[:120]}")
                    continue
                _human_pause(4, 8)
                if _blocked(page):
                    log(f"  ✖ Facebook đưa ra trang đăng nhập/xác minh ({page.url[:80]}). Dừng để an toàn, "
                        f"bác mở Chrome nick «{name}» kiểm tra rồi thử lại sau.")
                    got["_dung"] = page.url
                    break
                for _ in range(random.randint(2, 4)):  # cuộn nhẹ như người đọc
                    page.mouse.wheel(0, random.randint(500, 900))
                    _human_pause(1.2, 2.6)
                try:
                    text = page.evaluate("() => document.body ? document.body.innerText : ''") or ""
                except Exception:
                    text = ""
                texts[code] = text
                if code == "bizsuite":
                    import re as _re
                    m_ = _re.search(r"asset_id=(\d+)", page.url)
                    default_id = m_.group(1) if m_ else ""
                if code == "thongbao":  # đường dẫn từng thông báo để sau bấm vào mở đúng bài
                    try:
                        links = page.evaluate("""() => [...document.querySelectorAll('a[href]')]
                            .map(a => ({href: a.href, text: (a.innerText || '').replace(/\\s+/g, ' ').trim()}))
                            .filter(x => x.text.length > 12 && x.href.includes('facebook.com'))""")
                        (out / "thongbao_links.json").write_text(json.dumps(links, ensure_ascii=False), encoding="utf-8")
                    except Exception:
                        pass
                if code == "hopthu":  # lấy luôn đường dẫn từng đoạn chat để sau mở đúng cuộc trò chuyện
                    try:
                        links = page.evaluate("""() => [...document.querySelectorAll('a[href*="/messages/t/"],a[href*="/messages/e2ee/t/"]')]
                            .map(a => ({href: a.href, text: (a.innerText || '').split('\\n')[0].trim()})).filter(x => x.text)""")
                        (out / "hopthu_links.json").write_text(json.dumps(links, ensure_ascii=False), encoding="utf-8")
                    except Exception:
                        pass
                (out / f"{code}.txt").write_text(text[:80000], encoding="utf-8")
                try:
                    page.screenshot(path=str(out / f"{code}.png"))
                except Exception:
                    pass
                got[code] = len(text)
                log(f"  ✔ {note}: {len(text)} ký tự")
                _human_pause(3, 7)
            if "_dung" not in got and (not only or "trang_khac" in only):
                log("Tìm các Fanpage khác của nick...")
                try:
                    pgs = _discover_pages(page, log, skip_ids={default_id} if default_id else ())
                    prog["total"] += len(pgs)
                    for pg in pgs:
                        log(f"Đọc Fanpage «{pg['name']}»...")
                        tx = _read_other_page(page, pg["id"], log)
                        if tx:
                            extra.append({"id": pg["id"], "name": pg["name"], "texts": tx})
                            got["trang_" + pg["id"]] = sum(len(v) for v in tx.values())
                except Exception as e:
                    log(f"  ! Đọc Fanpage khác lỗi: {str(e)[:120]}")
            uid = _uid(ctx)
            state = {"luc": datetime.now().strftime("%Y-%m-%d %H:%M"), "uid": uid, "doc": got}
            if not only:
                (out / "ket_qua.json").write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
            try:
                from . import fb_parse
                sm = fb_parse.summary(texts)
                try:  # gắn đường dẫn vào từng đoạn chat (khớp theo tên)
                    links = json.loads((out / "hopthu_links.json").read_text(encoding="utf-8"))
                    by = {l["text"]: l["href"] for l in links}
                    for c in sm["doan_chat"]:
                        c["url"] = by.get(c["name"], "")
                except Exception:
                    pass
                try:  # gắn đường dẫn vào từng thông báo (khớp theo phần đầu chữ)
                    tl = json.loads((out / "thongbao_links.json").read_text(encoding="utf-8"))
                    for n in sm["thongbao"]:
                        head = " ".join(n["text"].split())[:35]
                        n["url"] = next((l["href"] for l in tl if head and head in l["text"]), "")
                except Exception:
                    pass
                try:  # thông báo duyệt/từ chối bài trong nhóm -> cập nhật điểm nhóm
                    from . import fb_nhom
                    fb_nhom.tu_thong_bao(name, sm.get("thongbao", []))
                except Exception:
                    pass
                sm["trang_khac"] = []
                if default_id:
                    sm["trang_id"] = default_id  # mã Trang chính, để đăng Reels vào Trang
                for e_ in extra:
                    try:
                        x = fb_parse.summary(e_["texts"])
                        sm["trang_khac"].append({"id": e_["id"], "name": (x.get("trang_fanpage") or {}).get("page") or e_["name"],
                                                 "trang_fanpage": x.get("trang_fanpage", {}), "bai_viet": x.get("bai_viet", []),
                                                 "thong_ke": x.get("thong_ke", {})})
                    except Exception as ex:
                        log(f"  ! Tách số liệu Trang {e_['name']} lỗi: {ex}")
                if only:  # chỉ đọc vài trang: giữ nguyên phần cũ của các trang không đọc
                    try:
                        old = json.loads((out / "tong_quan.json").read_text(encoding="utf-8"))
                    except Exception:
                        old = {}
                    src = {"thongbao": ("thongbao_chua_doc", "thongbao_tong", "thongbao"), "hopthu": ("tin_nhan_chua_doc", "doan_chat"),
                           "canhan": ("trang_ca_nhan",), "bizsuite": ("trang_fanpage",), "bs_noidung": ("bai_viet",), "bs_thongke": ("thong_ke",)}
                    for code_, keys_ in src.items():
                        if code_ not in texts:
                            for k_ in keys_:
                                if k_ in old:
                                    sm[k_] = old[k_]
                    if "trang_khac" in old:
                        sm["trang_khac"] = old["trang_khac"]
                    if old.get("trang_id") and not sm.get("trang_id"):
                        sm["trang_id"] = old["trang_id"]
                    sm["cap_nhat_nhanh"] = datetime.now().strftime("%Y-%m-%d %H:%M")
                (out / "tong_quan.json").write_text(json.dumps(sm, ensure_ascii=False, indent=1), encoding="utf-8")
            except Exception as e:
                log(f"  ! Tách số liệu lỗi: {e}")
        finally:
            ctx.close()
            _close_chrome(name)
            if not quiet:
                _write_progress(name, prog["total"], prog["total"], "Xong", done=True)
    return got


def _write_progress(name, i, total, text, done=False):
    try:
        d = OUT_DIR / slug(name)
        d.mkdir(parents=True, exist_ok=True)
        (d / "tien_do.json").write_text(json.dumps({"i": i, "total": total, "text": text, "done": done}, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def progress(name):
    """Tiến độ «Đọc thử» đang chạy: {i, total, text} hoặc None nếu không có việc đang chạy."""
    import time
    f = OUT_DIR / slug(name) / "tien_do.json"
    try:
        if time.time() - f.stat().st_mtime > 900:
            return None
        d = json.loads(f.read_text(encoding="utf-8"))
        return None if d.get("done") else d
    except Exception:
        return None


def start_progress(name):
    _write_progress(name, 0, len(READ_PAGES) + 1, "Đang khởi động...")


def open_url(settings, name, url):
    """Mở 1 địa chỉ trong Chrome của nick (để bác tự xem / tự trả lời). Không đóng Chrome."""
    import subprocess
    import sys
    from . import chrome_kenh, tiktok
    chrome = tiktok.chrome_exe()
    if not chrome:
        raise FbError("Máy chưa có Google Chrome.")
    if not url.startswith("https://www.facebook.com/") and not url.startswith("https://business.facebook.com/"):
        raise FbError("Chỉ mở địa chỉ Facebook.")
    flags = 0x00000008 | 0x00000200 if sys.platform == "win32" else 0
    # cùng hồ sơ => Chrome đang mở sẽ mở thêm 1 tab, chưa mở thì mở cửa sổ mới
    subprocess.Popen([chrome] + chrome_kenh.args(settings, key(name), url), creationflags=flags,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)


def thread_file(name, url):
    import re
    tid = re.sub(r"\D", "", url.rstrip("/").split("/")[-1]) or "x"
    return OUT_DIR / slug(name) / f"chat_{tid}.json"


def read_thread(settings, name, url) -> dict:
    """Mở 1 cuộc trò chuyện, chỉ ĐỌC chữ hiện trên màn hình (không gõ, không gửi). Lưu chat_<mã>.json."""
    from playwright.sync_api import sync_playwright
    from . import tiktok
    if not (url.startswith("https://www.facebook.com/messages/")):
        return {"ok": False, "loi": "Địa chỉ không phải cuộc trò chuyện Messenger."}
    out = OUT_DIR / slug(name)
    out.mkdir(parents=True, exist_ok=True)
    res = {"ok": False, "url": url, "luc": datetime.now().strftime("%Y-%m-%d %H:%M"), "text": "", "loi": ""}
    with tiktok.ProfileLock(key(name)), sync_playwright() as p:
        ctx = _launch(p, settings, name, hidden=True)
        page = _page(ctx)
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=45000)
            _human_pause(5, 9)
            if _blocked(page):
                res["loi"] = "Facebook đưa ra trang đăng nhập/xác minh, dừng để an toàn."
            else:
                text = page.evaluate("() => { const m = document.querySelector('[role=\"main\"]'); return (m || document.body).innerText || ''; }") or ""
                low = text.lower()
                if "mã pin" in low or "nhập mã pin" in low or "khôi phục" in low and "mã hóa đầu cuối" in low:
                    res["loi"] = "Đoạn chat mã hóa đầu cuối đang đòi mã PIN. Bác mở Chrome nick, nhập PIN 1 lần rồi đọc lại."
                res["text"] = text[-6000:]
                res["ok"] = bool(text.strip()) and not res["loi"]
                try:
                    page.screenshot(path=str(thread_file(name, url).with_suffix(".png")))
                except Exception:
                    pass
        except Exception as e:
            res["loi"] = f"Mở trang lỗi: {str(e)[:100]}"
        finally:
            ctx.close()
            _close_chrome(name)
    thread_file(name, url).write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    return res


def mark_login(name, ok, uid=""):
    S = load_settings()
    n = find(S, name)
    if n is not None:
        n["logged_in"] = bool(ok)
        if uid:
            n["uid"] = uid
        n["login_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
        save_settings(S)


def overview(name) -> dict:
    """Số liệu tổng hợp của lần đọc gần nhất (rỗng nếu chưa đọc)."""
    try:
        return json.loads((OUT_DIR / slug(name) / "tong_quan.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def last_read(name) -> dict:
    try:
        return json.loads((OUT_DIR / slug(name) / "ket_qua.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def tb_key(n) -> str:
    return " ".join(n.get("text", "").split())[:80]


def read_state(name) -> dict:
    try:
        return json.loads((OUT_DIR / slug(name) / "da_doc.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_state(name, st_):
    d = OUT_DIR / slug(name)
    d.mkdir(parents=True, exist_ok=True)
    (d / "da_doc.json").write_text(json.dumps(st_, ensure_ascii=False), encoding="utf-8")


def mark_notifs(name, keys):
    st_ = read_state(name)
    st_["tb"] = sorted(set(st_.get("tb", [])) | set(keys))[-500:]
    _save_state(name, st_)


def mark_chat(name, chat_name):
    """Ghi nhớ đã xem đoạn chat (theo lần đọc hiện tại) để số tin chưa đọc giảm đi."""
    luc = last_read(name).get("luc", "")
    st_ = read_state(name)
    c = st_.get("chat", {})
    if c.get("luc") != luc:
        c = {"luc": luc, "ten": []}
    if chat_name not in c["ten"]:
        c["ten"].append(chat_name)
    st_["chat"] = c
    _save_state(name, st_)


def chat_da_xem(name) -> list:
    luc = last_read(name).get("luc", "")
    c = read_state(name).get("chat", {})
    return c.get("ten", []) if c.get("luc") == luc else []


# ---------------- Tự cập nhật nhanh thông báo + tin nhắn (bộ đăng tự động gọi mỗi vòng) ----------------
NHANH_FILE = OUT_DIR / "_nhanh.json"
NHANH_PAGES = ("thongbao", "hopthu")


def cap_nhat_nhanh(settings, name, log=print):
    """Đọc ẩn 2 trang (thông báo + Messenger), cập nhật số liệu. Không đọc Business Suite."""
    return read_pages(settings, name, log, only=NHANH_PAGES)


def tu_dong_nhanh(settings, log=print):
    """Mỗi lần gọi: nick nào tới hạn (≈10 phút, ban đêm ≈35 phút, lệch ngẫu nhiên) thì cập nhật nhanh. Mỗi lần 1 nick."""
    import time as _t
    try:
        st_ = json.loads(NHANH_FILE.read_text(encoding="utf-8"))
    except Exception:
        st_ = {}
    now = _t.time()
    for n in nicks(settings):
        nm = n["name"]
        if not n.get("logged_in") or not n.get("enabled", True):
            continue
        if progress(nm):  # đang đọc đầy đủ
            continue
        due = st_.get(nm, {}).get("sau", 0)
        if now < due:
            continue
        h = datetime.now().hour
        gap = random.uniform(8, 13) if 6 <= h < 24 else random.uniform(30, 45)
        st_[nm] = {"sau": now + gap * 60, "luc": datetime.now().strftime("%H:%M")}
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        NHANH_FILE.write_text(json.dumps(st_), encoding="utf-8")
        log(f"Cập nhật nhanh thông báo/tin nhắn nick «{nm}»...")
        try:
            got = cap_nhat_nhanh(settings, nm, log)
            if "_dung" in got:
                st_[nm]["sau"] = now + 6 * 3600  # Facebook bắt xác minh: nghỉ 6 tiếng, không đọc dồn
                NHANH_FILE.write_text(json.dumps(st_), encoding="utf-8")
        except Exception as e:
            log(f"! Cập nhật nhanh lỗi: {str(e)[:100]}")
        return
