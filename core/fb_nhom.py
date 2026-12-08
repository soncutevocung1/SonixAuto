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
JOIN_NGAY = 5
NHOM_NGAY = 4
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


def nhom(nick) -> list:
    return _tai().get(nick, {}).get("groups", [])


def _gop(nick, found):
    d = _tai()
    cur = d.setdefault(nick, {"groups": [], "xin_vao": [], "da_tinh": []})
    by = {g["url"]: g for g in cur["groups"]}
    for f in found:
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


def xin_vao(settings, vid, log=print) -> dict:
    """Xin vào các nhóm trong file việc (mỗi nick tối đa JOIN_NGAY nhóm/ngày). Gặp câu hỏi của nhóm thì dừng, bác tự trả lời."""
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
                    page.goto(u, wait_until="domcontentloaded", timeout=45000)
                    fb_nick._human_pause(4, 8)
                    if fb_nick._blocked(page):
                        kq.append({"url": u, "kq": "Facebook đòi xác minh, dừng"})
                        break
                    btn = page.get_by_role("button", name=re.compile(r"^(Tham gia nhóm|Join group|Tham gia)$", re.I)).first
                    if btn.count() == 0:
                        kq.append({"url": u, "kq": "không thấy nút Tham gia (đã vào hoặc đã gửi yêu cầu)"})
                        continue
                    btn.click(timeout=10000)
                    fb_nick._human_pause(3, 6)
                    cau_hoi = page.locator('[role="dialog"]').count() > 0
                    d = _tai()
                    d.setdefault(nick, {"groups": [], "xin_vao": [], "da_tinh": []})["xin_vao"].append(
                        {"url": u, "luc": datetime.now().strftime("%Y-%m-%d %H:%M")})
                    _luu(d)
                    kq.append({"url": u, "kq": "đã bấm tham gia" + (" (nhóm có câu hỏi/nội quy, bác mở Chrome nick trả lời để được duyệt)" if cau_hoi else "")})
                    fb_nick._human_pause(25, 60)  # nghỉ giữa các nhóm
                except Exception as e:
                    kq.append({"url": u, "kq": f"lỗi: {str(e)[:80]}"})
        finally:
            ctx.close()
            fb_nick._close_chrome(nick)
    (fb_post.VIEC_DIR / f"{vid}.kq.json").write_text(json.dumps({"ok": True, "kq": kq}, ensure_ascii=False), encoding="utf-8")
    return {"kq": kq}
