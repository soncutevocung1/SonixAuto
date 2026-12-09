"""Nhóm Facebook của 1 nick: đọc danh sách nhóm đã tham gia, chấm điểm, cảnh báo, xin vào nhóm (có giới hạn), đăng bài vào nhóm.

Quy tắc an toàn: mỗi nick xin vào tối đa JOIN_NGAY nhóm/ngày, mỗi nhóm đăng tối đa 1 bài/ngày, tổng NHOM_NGAY bài nhóm/ngày.
3 bài liên tiếp ở 1 nhóm chưa được duyệt (từ chối hoặc chờ) thì cảnh báo và gợi ý dừng nhóm đó.
"""
import json
import random
import re
import time
from datetime import datetime

from .config import DATA_DIR, slug

FILE = DATA_DIR / "fb_nhom.json"
JOIN_NGAY = 10  # trần an toàn mỗi ngày (bác tự đặt mục tiêu thấp hơn)
NHOM_NGAY = 8
CANH_BAO_LIEN_TIEP = 3

_BO = {"feed", "discover", "joins", "create", "category", "browse", "your_groups", "requests", "notifications", "settings", "search",
       "pending", "invites", "reels"}


def _tai() -> dict:
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _luu(d):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def _chuan(ten) -> str:
    """Tên nhóm đã bỏ ký hiệu/emoji, hạ chữ thường: để nhận ra cùng 1 nhóm bị đọc nhiều lần."""
    return re.sub(r"[^\w]+", "", (ten or "").lower(), flags=re.UNICODE)


def nhom(nick) -> list:
    out, seen = [], set()
    for g in _tai().get(nick, {}).get("groups", []):
        k = _chuan(g["ten"]) or g["url"]
        if k in seen:
            continue
        seen.add(k)
        out.append(g)
    return out


def _gop(nick, found):
    d = _tai()
    cur = d.setdefault(nick, {"groups": [], "xin_vao": [], "da_tinh": []})
    by = {g["url"]: g for g in cur["groups"]}
    names = {_chuan(g["ten"]) for g in cur["groups"]}
    for f in found:
        if f["url"] not in by and _chuan(f["ten"]) in names:
            continue
        names.add(_chuan(f["ten"]))
        if f["url"] not in by:
            cur["groups"].append({"ten": f["ten"], "url": f["url"], "ok": 0, "tu_choi": 0, "cho": 0, "chuoi": [], "lan_cuoi": "", "tam_dung": False})
        else:
            by[f["url"]]["ten"] = f["ten"]
    _luu(d)


def diem(g) -> int:
    """0-100: duyệt bài cộng, từ chối trừ nặng, chờ lâu trừ nhẹ."""
    return max(0, min(100, 50 + 15 * g.get("ok", 0) - 25 * g.get("tu_choi", 0) - 5 * max(0, g.get("cho", 0) - 1)))


def nhan(g) -> str:
    n = diem(g)
    if g.get("tam_dung"):
        return "⏸ Tạm dừng"
    if not (g.get("ok") or g.get("tu_choi") or g.get("cho")):
        return "⚪ Chưa đăng"
    return "🟢 Tốt" if n >= 70 else ("🟡 Khá" if n >= 40 else "🔴 Kém")


def canh_bao(g) -> bool:
    c = g.get("chuoi", [])[-CANH_BAO_LIEN_TIEP:]
    return len(c) >= CANH_BAO_LIEN_TIEP and all(x != "ok" for x in c) and not g.get("tam_dung")


def tat_ca_canh_bao(nick) -> list:
    return [g for g in nhom(nick) if canh_bao(g)]


def dat_tam_dung(nick, url, v=True):
    d = _tai()
    for g in d.get(nick, {}).get("groups", []):
        if g["url"] == url:
            g["tam_dung"] = v
    _luu(d)


def ghi_bai(nick, url):
    """Vừa đăng 1 bài vào nhóm: ghi «chờ duyệt»."""
    d = _tai()
    for g in d.get(nick, {}).get("groups", []):
        if g["url"] == url:
            g["cho"] += 1
            g["chuoi"] = (g["chuoi"] + ["cho"])[-10:]
            g["lan_cuoi"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    _luu(d)


def hom_nay_nhom(nick):
    """(số bài nhóm hôm nay, {url: số bài})."""
    from . import fb_post
    hom = datetime.now().strftime("%Y-%m-%d")
    per = {}
    for h in fb_post.lich_su():
        if h.get("nick") == nick and h.get("ngay") == hom and h.get("nhom") and h.get("trang_thai") == "đã đăng":
            per[h["nhom"]] = per.get(h["nhom"], 0) + 1
    return sum(per.values()), per


_OK = re.compile(r"(đã được (duyệt|phê duyệt|đăng))|bài viết của bạn .*được phê duyệt", re.I)
_NO = re.compile(r"bị từ chối|không được (duyệt|phê duyệt)|đã bị gỡ|bị xóa", re.I)


def tu_thong_bao(nick, thongbao):
    """Đọc thông báo của nick: bài trong nhóm được duyệt / bị từ chối -> cập nhật điểm. Mỗi thông báo chỉ tính 1 lần."""
    d = _tai()
    cur = d.get(nick)
    if not cur:
        return
    da = set(cur.get("da_tinh", []))
    for n in thongbao or []:
        t = " ".join(n.get("text", "").split())
        k = t[:90]
        if k in da or not ("nhóm" in t.lower() or any(g["ten"][:15].lower() in t.lower() for g in cur["groups"])):
            continue
        kq = "tu_choi" if _NO.search(t) else ("ok" if _OK.search(t) else "")
        if not kq:
            continue
        g = next((g for g in cur["groups"] if g["ten"][:15].lower() in t.lower()), None)
        if not g:
            continue
        da.add(k)
        if g.get("cho", 0) > 0:
            g["cho"] -= 1
        g["ok" if kq == "ok" else "tu_choi"] += 1
        ch = g.get("chuoi", [])
        if "cho" in ch:  # đổi 1 «chờ» cũ nhất thành kết quả
            ch[ch.index("cho")] = kq
        else:
            ch.append(kq)
        g["chuoi"] = ch[-10:]
    cur["da_tinh"] = sorted(da)[-300:]
    _luu(d)


# ---------------- việc chạy ngầm ----------------
def doc_danh_sach(settings, nick, log=print) -> int:
    """Mở «Nhóm của bạn», lấy tên + đường dẫn. Trả về số nhóm tìm thấy."""
    from urllib.parse import urlparse
    from playwright.sync_api import sync_playwright
    from . import fb_nick, tiktok
    found = []
    with tiktok.ProfileLock(fb_nick.key(nick)), sync_playwright() as p:
        ctx = fb_nick._launch(p, settings, nick, hidden=True)
        page = fb_nick._page(ctx)
        try:
            page.goto(fb_nick.FB_HOME + "groups/joins/", wait_until="domcontentloaded", timeout=45000)
            fb_nick._human_pause(4, 7)
            if fb_nick._blocked(page):
                log("✖ Facebook đưa ra trang đăng nhập/xác minh, dừng.")
                return 0
            for _ in range(5):
                page.mouse.wheel(0, 900)
                fb_nick._human_pause(1.2, 2.4)
            links = page.evaluate("""() => [...document.querySelectorAll('a[href*="/groups/"]')]
              .map(a => ({h: a.href, t: (a.innerText || '').split('\\n')[0].replace(/\\s+/g,' ').trim()})).filter(x => x.t)""")
            (fb_nick.OUT_DIR / slug(nick)).mkdir(parents=True, exist_ok=True)
            (fb_nick.OUT_DIR / slug(nick) / "nhom_links.json").write_text(json.dumps(links[:300], ensure_ascii=False), encoding="utf-8")
            seen = set()
            for l in links:
                parts = [x for x in urlparse(l["h"]).path.split("/") if x]
                if len(parts) >= 2 and parts[0] == "groups" and parts[1] not in _BO and 3 <= len(l["t"]) <= 90:
                    url = f"https://www.facebook.com/groups/{parts[1]}/"
                    if url not in seen and not re.search(r"^(Xem nhóm|Truy cập|Tham gia|Hoạt động)", l["t"]):
                        seen.add(url)
                        found.append({"ten": l["t"], "url": url})
        finally:
            ctx.close()
            fb_nick._close_chrome(nick)
    if found:
        _gop(nick, found)
    else:
        _luu(_tai())  # chạm file để app biết việc đã xong
    log(f"Tìm thấy {len(found)} nhóm.")
    return len(found)


def da_xin_hom_nay(nick) -> int:
    hom = datetime.now().strftime("%Y-%m-%d")
    return sum(1 for x in _tai().get(nick, {}).get("xin_vao", []) if x.get("luc", "")[:10] == hom)


def _ghi_xin(nick, url, ten, tt):
    d = _tai()
    cur = d.setdefault(nick, {"groups": [], "xin_vao": [], "da_tinh": []})
    cur["xin_vao"].append({"url": url, "ten": ten, "luc": datetime.now().strftime("%Y-%m-%d %H:%M"), "tt": tt})
    cur["xin_vao"] = cur["xin_vao"][-300:]
    _luu(d)


def _xin_mot(page, url, ten, nick):
    """Mở 1 nhóm và bấm Tham gia. Trả (trạng thái, ghi chú). Trạng thái: đã tham gia | chờ duyệt | cần trả lời | không có nút | xác minh."""
    from . import fb_nick
    page.goto(url, wait_until="domcontentloaded", timeout=45000)
    fb_nick._human_pause(4, 8)
    if fb_nick._blocked(page):
        return "xác minh", "Facebook đòi xác minh"
    btn = page.get_by_role("button", name=re.compile(r"^(Tham gia nhóm|Join group|Tham gia)$", re.I)).first
    if btn.count() == 0:
        if page.get_by_role("button", name=re.compile(r"Hủy yêu cầu|Cancel request|Đã gửi yêu cầu", re.I)).count():
            return "chờ duyệt", "đã gửi yêu cầu từ trước"
        return "không có nút", "đã vào nhóm hoặc không xin vào được"
    btn.click(timeout=10000)
    fb_nick._human_pause(3, 6)
    if page.locator('[role="dialog"]').count() > 0:
        return "cần trả lời", "nhóm có câu hỏi/nội quy, bác mở Chrome nick trả lời để được duyệt"
    if page.get_by_role("button", name=re.compile(r"Hủy yêu cầu|Cancel request|Đã gửi yêu cầu", re.I)).count():
        return "chờ duyệt", "chờ quản trị viên duyệt"
    if page.get_by_role("button", name=re.compile(r"Đã tham gia|Joined", re.I)).count():
        return "đã tham gia", "vào nhóm ngay"
    return "chờ duyệt", "đã bấm tham gia"


def xin_vao(settings, vid, log=print) -> dict:
    """Xin vào các nhóm trong file việc (mỗi nick tối đa JOIN_NGAY nhóm/ngày). Gặp câu hỏi của nhóm thì ghi lại, bác tự trả lời."""
    from playwright.sync_api import sync_playwright
    from . import fb_nick, fb_post, tiktok
    job = json.loads((fb_post.VIEC_DIR / f"{vid}.json").read_text(encoding="utf-8"))
    nick, urls = job["nick"], job.get("urls", [])
    kq = []
    with tiktok.ProfileLock(fb_nick.key(nick)), sync_playwright() as p:
        ctx = fb_nick._launch(p, settings, nick, hidden=True)
        page = fb_nick._page(ctx)
        try:
            for u in urls:
                if da_xin_hom_nay(nick) >= JOIN_NGAY:
                    kq.append({"url": u, "kq": f"bỏ qua: đủ {JOIN_NGAY} nhóm hôm nay"})
                    continue
                if not u.startswith("https://www.facebook.com/groups/"):
                    kq.append({"url": u, "kq": "bỏ qua: không phải đường dẫn nhóm Facebook"})
                    continue
                try:
                    tt, gc = _xin_mot(page, u, u.rstrip("/").split("/")[-1], nick)
                    if tt == "xác minh":
                        kq.append({"url": u, "kq": gc})
                        break
                    if tt != "không có nút":
                        _ghi_xin(nick, u, u.rstrip("/").split("/")[-1], tt)
                    kq.append({"url": u, "kq": f"{tt} ({gc})"})
                    fb_nick._human_pause(25, 60)  # nghỉ giữa các nhóm
                except Exception as e:
                    kq.append({"url": u, "kq": f"lỗi: {str(e)[:80]}"})
        finally:
            ctx.close()
            fb_nick._close_chrome(nick)
    (fb_post.VIEC_DIR / f"{vid}.kq.json").write_text(json.dumps({"ok": True, "kq": kq}, ensure_ascii=False), encoding="utf-8")
    return {"kq": kq}


# ---------------- thoát nhóm ----------------
LEAVE_NGAY = 10


def da_roi_hom_nay(nick) -> int:
    hom = datetime.now().strftime("%Y-%m-%d")
    return sum(1 for x in _tai().get(nick, {}).get("roi", []) if x.get("luc", "")[:10] == hom)


def roi_nhom(settings, vid, log=print) -> dict:
    """Rời các nhóm trong file việc (mỗi nick tối đa LEAVE_NGAY nhóm/ngày, nghỉ giữa các nhóm). Rời được thì xóa khỏi danh sách."""
    from playwright.sync_api import sync_playwright
    from . import fb_nick, fb_post, tiktok
    job = json.loads((fb_post.VIEC_DIR / f"{vid}.json").read_text(encoding="utf-8"))
    nick, items = job["nick"], job.get("nhom", [])
    kq = []
    with tiktok.ProfileLock(fb_nick.key(nick)), sync_playwright() as p:
        ctx = fb_nick._launch(p, settings, nick, hidden=True)
        page = fb_nick._page(ctx)
        try:
            for it in items:
                u, ten = it["url"], it.get("ten", "")
                if da_roi_hom_nay(nick) >= LEAVE_NGAY:
                    kq.append({"ten": ten, "kq": f"bỏ qua: đủ {LEAVE_NGAY} nhóm rời hôm nay"})
                    continue
                try:
                    page.goto(u, wait_until="domcontentloaded", timeout=45000)
                    fb_nick._human_pause(4, 8)
                    if fb_nick._blocked(page):
                        kq.append({"ten": ten, "kq": "Facebook đòi xác minh, dừng"})
                        break
                    page.get_by_role("button", name=re.compile(r"^(Đã tham gia|Joined)$", re.I)).first.click(timeout=10000)
                    fb_nick._human_pause(1.5, 3)
                    page.get_by_role("menuitem", name=re.compile(r"Rời khỏi nhóm|Rời nhóm|Leave group", re.I)).first.click(timeout=8000)
                    fb_nick._human_pause(1.5, 3)
                    dlg = page.locator('[role="dialog"]').last
                    dlg.get_by_role("button", name=re.compile(r"^(Rời khỏi nhóm|Rời nhóm|Leave group)$", re.I)).last.click(timeout=8000)
                    fb_nick._human_pause(3, 6)
                    d = _tai()
                    cur = d.setdefault(nick, {"groups": [], "xin_vao": [], "da_tinh": []})
                    cur["groups"] = [g for g in cur["groups"] if g["url"] != u]
                    cur.setdefault("roi", []).append({"url": u, "ten": ten, "luc": datetime.now().strftime("%Y-%m-%d %H:%M")})
                    _luu(d)
                    kq.append({"ten": ten, "kq": "đã rời nhóm"})
                    fb_nick._human_pause(20, 50)
                except Exception as e:
                    kq.append({"ten": ten, "kq": f"không rời được ({str(e)[:70]}). Bác rời bằng tay."})
        finally:
            ctx.close()
            fb_nick._close_chrome(nick)
    (fb_post.VIEC_DIR / f"{vid}.kq.json").write_text(json.dumps({"ok": True, "kq": kq}, ensure_ascii=False), encoding="utf-8")
    return {"kq": kq}


# ---------------- tự tìm và xin vào nhóm theo mô tả ----------------
def ke_hoach(nick) -> dict:
    return _tai().get(nick, {}).get("ke_hoach", {"mo_ta": "", "tu_khoa": [], "bat": False, "moi_ngay": 3, "ung_vien": [], "sau": 0})


def luu_ke_hoach(nick, **kw):
    d = _tai()
    cur = d.setdefault(nick, {"groups": [], "xin_vao": [], "da_tinh": []})
    kh = cur.get("ke_hoach") or {"mo_ta": "", "tu_khoa": [], "bat": False, "moi_ngay": 3, "ung_vien": [], "sau": 0}
    kh.update(kw)
    cur["ke_hoach"] = kh
    _luu(d)


def tao_tu_khoa(settings, mo_ta) -> list:
    """Biến mô tả thành vài cụm từ khóa tìm nhóm. Không có AI thì tách theo dấu phẩy."""
    from . import fb_post
    base = [x.strip() for x in re.split(r"[,;\n]+", mo_ta or "") if x.strip()]
    model = fb_post.fb_model(settings)
    from .config import NO_AI
    if model == NO_AI or not base:
        return base[:8]
    from . import analyze
    schema = {"type": "object", "properties": {"tu_khoa": {"type": "array", "items": {"type": "string"}}}, "required": ["tu_khoa"],
              "additionalProperties": False}
    content = [{"type": "text", "text": f"Người bán phân bón / thuốc BVTV ở Việt Nam muốn tìm nhóm Facebook của nông dân. Mô tả: «{mo_ta}». "
                "Đưa ra 5-8 cụm từ khóa ngắn (2-5 từ, tiếng Việt có dấu) để tìm nhóm trên Facebook: nhóm nông dân, kỹ thuật trồng, chợ nông sản, "
                "theo đúng cây trồng và vùng trong mô tả. Không trùng lặp."}]
    try:
        from . import fb_post
        r = fb_post.goi(settings, content, schema, model, "Bạn giúp tìm nhóm Facebook nông nghiệp ở Việt Nam.")
        kw = [x.strip() for x in r.get("tu_khoa", []) if x.strip()]
        return (kw or base)[:8]
    except Exception:
        return base[:8]


def _so(txt):
    m = re.search(r"([\d.,]+)\s*([KkMm]?)\s*thành viên", txt or "")
    if not m:
        return 0
    n = float(m.group(1).replace(".", "").replace(",", ".") if m.group(2) == "" else m.group(1).replace(",", "."))
    return int(n * {"": 1, "k": 1e3, "m": 1e6}[m.group(2).lower()])


def tim_nhom(settings, nick, tu_khoa, log=print) -> list:
    """Tìm nhóm theo từ khóa (đọc ẩn trang tìm kiếm). Trả [{ten, url, thanh_vien}] chưa tham gia / chưa xin."""
    from urllib.parse import quote, urlparse
    from playwright.sync_api import sync_playwright
    from . import fb_nick, tiktok
    biet = {g["url"] for g in nhom(nick)} | {x["url"] for x in _tai().get(nick, {}).get("xin_vao", [])}
    names = {_chuan(g["ten"]) for g in nhom(nick)}
    out, seen = [], set()
    with tiktok.ProfileLock(fb_nick.key(nick)), sync_playwright() as p:
        ctx = fb_nick._launch(p, settings, nick, hidden=True)
        page = fb_nick._page(ctx)
        try:
            for kw in tu_khoa[:6]:
                page.goto("https://www.facebook.com/search/groups/?q=" + quote(kw), wait_until="domcontentloaded", timeout=45000)
                fb_nick._human_pause(4, 7)
                if fb_nick._blocked(page):
                    log("✖ Facebook đòi xác minh, dừng tìm nhóm.")
                    break
                for _ in range(2):
                    page.mouse.wheel(0, 900)
                    fb_nick._human_pause(1.2, 2.2)
                try:
                    cards = page.evaluate("""() => [...document.querySelectorAll('a[href*="/groups/"]')].map(a => {
                        let c = a; for (let i = 0; i < 5 && c.parentElement; i++) { c = c.parentElement; if ((c.innerText||'').includes('thành viên')) break; }
                        return {h: a.href, t: (a.innerText || '').split('\\n')[0].trim(), c: (c.innerText || '').slice(0, 300)};
                    }).filter(x => x.t)""")
                except Exception:
                    cards = []
                for c in cards:
                    parts = [x for x in urlparse(c["h"]).path.split("/") if x]
                    if len(parts) < 2 or parts[0] != "groups" or parts[1] in _BO or parts[1] == "search":
                        continue
                    url = f"https://www.facebook.com/groups/{parts[1]}/"
                    if url in seen or url in biet or _chuan(c["t"]) in names or len(c["t"]) < 3:
                        continue
                    seen.add(url)
                    out.append({"ten": c["t"][:90], "url": url, "thanh_vien": _so(c["c"]), "tu_khoa": kw})
                fb_nick._human_pause(4, 9)
        finally:
            ctx.close()
            fb_nick._close_chrome(nick)
    out.sort(key=lambda x: -x["thanh_vien"])
    return out


def tu_dong_xin_vao(settings, log=print):
    """Bộ đăng tự động gọi mỗi vòng: nick nào bật kế hoạch thì mỗi lần xin vào 1 nhóm (đủ số nhóm/ngày thì nghỉ), cách nhau 40-120 phút."""
    from playwright.sync_api import sync_playwright
    from . import fb_nick, tiktok
    now = time.time()
    h = datetime.now().hour
    if not (7 <= h < 21):
        return
    for n in fb_nick.nicks(settings):
        nm = n["name"]
        kh = ke_hoach(nm)
        if not (kh.get("bat") and n.get("logged_in") and kh.get("tu_khoa")):
            continue
        if now < kh.get("sau", 0) or da_xin_hom_nay(nm) >= min(kh.get("moi_ngay", 3), JOIN_NGAY):
            continue
        luu_ke_hoach(nm, sau=now + random.uniform(40, 120) * 60)
        uv = kh.get("ung_vien") or []
        if not uv:
            log(f"Tìm nhóm mới cho nick «{nm}»...")
            uv = tim_nhom(settings, nm, kh["tu_khoa"], log)[:30]
            luu_ke_hoach(nm, ung_vien=uv)
        if not uv:
            continue
        pick, rest = uv[0], uv[1:]
        luu_ke_hoach(nm, ung_vien=rest)
        log(f"Xin vào nhóm «{pick['ten']}» (nick «{nm}»)...")
        with tiktok.ProfileLock(fb_nick.key(nm)), sync_playwright() as p:
            ctx = fb_nick._launch(p, settings, nm, hidden=True)
            page = fb_nick._page(ctx)
            try:
                tt, gc = _xin_mot(page, pick["url"], pick["ten"], nm)
            except Exception as e:
                tt, gc = "lỗi", str(e)[:80]
            finally:
                ctx.close()
                fb_nick._close_chrome(nm)
        if tt not in ("không có nút", "lỗi", "xác minh"):
            _ghi_xin(nm, pick["url"], pick["ten"], tt)
        if tt == "xác minh":
            luu_ke_hoach(nm, sau=now + 6 * 3600)
        log(f"  → {tt}: {gc}")
        return


def tom_tat(nick) -> dict:
    """Cho trang tổng quan: số nhóm đã tham gia, nhóm đang chờ duyệt / cần trả lời, nhóm mới vào hôm nay."""
    d = _tai().get(nick, {})
    hom = datetime.now().strftime("%Y-%m-%d")
    xin = d.get("xin_vao", [])
    return {"tham_gia": len(nhom(nick)),
            "cho": [x for x in xin if x.get("tt") in ("chờ duyệt", "cần trả lời")][-30:],
            "hom_nay": [x for x in xin if x.get("luc", "")[:10] == hom],
            "da_vao": [x for x in xin if x.get("tt") == "đã tham gia"][-10:]}


def so_bai_nhom(nick) -> dict:
    """{tên nhóm hoặc url: số bài đã đăng thành công} từ lịch sử đăng."""
    from . import fb_post
    out = {}
    for h in fb_post.lich_su():
        if h.get("nick") == nick and h.get("nhom") and h.get("trang_thai") == "đã đăng":
            out[h["nhom"]] = out.get(h["nhom"], 0) + 1
    return out


def bai_cua_nhom(nick, g) -> list:
    """Các bài tool đã đăng vào 1 nhóm (mới nhất trước)."""
    from . import fb_post
    return [h for h in fb_post.lich_su()[::-1] if h.get("nick") == nick and h.get("nhom") in (g.get("ten"), g.get("url")) and h.get("trang_thai") == "đã đăng"]


def tien_trinh_7ngay(nick) -> list:
    """[(ngày, số nhóm xin vào)] 7 ngày gần nhất, để vẽ biểu đồ tiến trình."""
    from datetime import timedelta
    xin = _tai().get(nick, {}).get("xin_vao", [])
    out = []
    for i in range(6, -1, -1):
        d = (datetime.now() - timedelta(days=i)).strftime("%Y-%m-%d")
        out.append((d[5:], sum(1 for x in xin if x.get("luc", "")[:10] == d)))
    return out


def tuong_tac_file(nick, url):
    import hashlib
    return fb_dir(nick) / f"nhom_bai_{hashlib.md5(url.encode()).hexdigest()[:10]}.json"


def fb_dir(nick):
    from . import fb_nick
    d = fb_nick.OUT_DIR / slug(nick)
    d.mkdir(parents=True, exist_ok=True)
    return d


def doc_tuong_tac(settings, nick, url, log=print) -> int:
    """Mở trang bài của mình trong nhóm, đọc lượt thích / bình luận / chia sẻ từng bài. Chỉ đọc, chạy ẩn."""
    from playwright.sync_api import sync_playwright
    from . import fb_nick, tiktok
    uid = (fb_nick.find(settings, nick) or {}).get("uid", "")
    base = url.rstrip("/")
    target = f"{base}/user/{uid}/" if uid else f"{base}/my_posts/"
    rows = []
    with tiktok.ProfileLock(fb_nick.key(nick)), sync_playwright() as p:
        ctx = fb_nick._launch(p, settings, nick, hidden=True)
        page = fb_nick._page(ctx)
        try:
            page.goto(target, wait_until="domcontentloaded", timeout=45000)
            fb_nick._human_pause(4, 7)
            if fb_nick._blocked(page):
                log("✖ Facebook đưa ra trang đăng nhập/xác minh, dừng.")
                return 0
            for _ in range(4):
                page.mouse.wheel(0, 900)
                fb_nick._human_pause(1.2, 2.4)
            arts = page.evaluate("""() => [...document.querySelectorAll('[role="article"]')].map(a => (a.innerText || '').replace(/\n+/g,' | ')).filter(t => t.length > 20).slice(0, 15)""")
            try:
                page.screenshot(path=str(fb_dir(nick) / "nhom_bai.png"))
            except Exception:
                pass
            for t in arts:
                def num(rx):
                    m = re.search(rx, t, re.I)
                    return m.group(1) if m else ""
                rows.append({"noi_dung": t[:160], "binh_luan": num(r"(\d[\d.,]*\s*[KkMm]?)\s*(?:bình luận|comments?)"),
                             "chia_se": num(r"(\d[\d.,]*\s*[KkMm]?)\s*(?:lượt chia sẻ|shares?)"),
                             "tuong_tac": num(r"(\d[\d.,]*\s*[KkMm]?)\s*(?:lượt thích|likes?|cảm xúc|reactions?)")})
        finally:
            ctx.close()
            fb_nick._close_chrome(nick)
    tuong_tac_file(nick, url).write_text(json.dumps({"luc": datetime.now().strftime("%Y-%m-%d %H:%M"), "bai": rows}, ensure_ascii=False), encoding="utf-8")
    log(f"Đọc được {len(rows)} bài trong nhóm.")
    return len(rows)
