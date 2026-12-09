"""Đăng Reels (video ngắn) lên Facebook cá nhân hoặc Fanpage bằng trình duyệt của nick.
AI viết lời mô tả, bác đọc rồi soạn sẵn (bác tự bấm Đăng) hoặc đăng tự động. Mỗi nick tối đa REELS_NGAY reels/ngày.
Gặp trang xác minh là dừng. Facebook hay đổi giao diện: bước nào không bấm được thì báo, không đoán bừa.
"""
import json
import random
import re
import time
from datetime import datetime

from . import caption
from .config import DATA_DIR, slug

FILE = DATA_DIR / "fb_reels.json"
REELS_NGAY = 3
CA_NHAN = "https://www.facebook.com/reels/create"
TRANG = "https://business.facebook.com/latest/reels_composer?asset_id={id}"
VIDEO_EXT = (".mp4", ".mov", ".m4v")


def tai() -> list:
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except Exception:
        return []


def _luu(items):
    FILE.write_text(json.dumps(items[-150:], ensure_ascii=False, indent=1), encoding="utf-8")


def them(nick, video, mo_ta, trang_id="", trang_ten="") -> str:
    """Thêm reels nháp. trang_id rỗng = đăng lên trang cá nhân. Trả về mã."""
    items = tai()
    rid = datetime.now().strftime("%Y%m%d%H%M%S") + f"{random.randint(0, 99):02d}"
    items.append({"id": rid, "nick": nick, "video": video, "mo_ta": mo_ta.strip(), "trang_id": trang_id, "trang_ten": trang_ten,
                  "trang_thai": "nháp", "luc": datetime.now().strftime("%Y-%m-%d %H:%M"), "loi": ""})
    _luu(items)
    return rid


def xoa(rid):
    _luu([x for x in tai() if x["id"] != rid])


def da_dang_hom_nay(nick) -> int:
    hom = datetime.now().strftime("%Y-%m-%d")
    return sum(1 for x in tai() if x.get("nick") == nick and x.get("trang_thai") == "đã đăng" and x.get("luc", "")[:10] == hom)


def kiem_tra(video, mo_ta) -> list:
    loi = []
    if not video or not str(video).lower().endswith(VIDEO_EXT):
        loi.append("Chưa chọn video (.mp4 hoặc .mov).")
    bad = caption.check_policy(mo_ta or "")
    if bad:
        loi.append("Lời mô tả có từ dễ vi phạm: " + ", ".join(bad))
    return loi


def viet_mo_ta(settings, chu_de, model="") -> tuple:
    """(mô tả, ghi chú): lời mô tả ngắn cho Reels, giọng miền Nam, không hashtag, không hứa hiệu quả."""
    from .config import NO_AI
    from . import analyze, fb_post
    if not model or model == NO_AI:
        return "Bà con xem thử video này nha, có gì thắc mắc nhắn em.", "Chưa có AI nên dùng câu mẫu"
    prompt = (f"Viết lời mô tả NGẮN (1-3 câu, dưới 45 từ) cho 1 video Reels Facebook về: {chu_de or 'chăm sóc vườn'}. "
              "Câu đầu gây tò mò hoặc nêu vấn đề bà con hay gặp, câu cuối mời bà con bình luận hoặc nhắn em. Không hashtag, không hứa hiệu quả.")
    try:
        fn = analyze._gemini if model.startswith("gemini") else analyze._claude
        txt = fb_post._sach((fn([{"type": "text", "text": prompt}], fb_post.SCHEMA, settings, model, system=fb_post.SYSTEM).get("bai") or "").strip())
    except Exception as e:
        return "", f"AI lỗi ({str(e)[:60]})"
    bad = caption.check_policy(txt)
    if bad:
        return txt, "AI viết dính từ dễ vi phạm: " + ", ".join(bad) + ". Bác sửa lại."
    return txt, "AI viết nháp, bác đọc và sửa."


def _bam(page, ten_rx, timeout=12000):
    page.get_by_role("button", name=re.compile(ten_rx, re.I)).last.click(timeout=timeout)


def chay_viec(settings, vid, log=print) -> dict:
    """Việc Reels (file data/fb_viec/<vid>.json: {rid, che_do}). Luôn ghi file kết quả."""
    from playwright.sync_api import sync_playwright
    from pathlib import Path
    from . import fb_nick, fb_post, tiktok
    job = json.loads((fb_post.VIEC_DIR / f"{vid}.json").read_text(encoding="utf-8"))
    items = tai()
    it = next((x for x in items if x["id"] == job["rid"]), None)
    che_do = job.get("che_do", "soan")
    res = {"ok": False, "loi": "", "che_do": che_do, "luc": datetime.now().strftime("%Y-%m-%d %H:%M"), "thieu": []}
    try:
        if not it:
            raise fb_nick.FbError("Không thấy reels này nữa.")
        nick = it["nick"]
        loi = kiem_tra(it["video"], it["mo_ta"])
        if loi:
            raise fb_nick.FbError(" ".join(loi))
        if not Path(it["video"]).exists():
            raise fb_nick.FbError("Không thấy file video trên máy: " + it["video"])
        if che_do == "dang" and da_dang_hom_nay(nick) >= REELS_NGAY:
            raise fb_nick.FbError(f"Nick «{nick}» đã đăng {REELS_NGAY} reels hôm nay, nghỉ để an toàn.")
        hidden = che_do == "dang"
        with tiktok.ProfileLock(fb_nick.key(nick)), sync_playwright() as p:
            ctx = fb_nick._launch(p, settings, nick, hidden=hidden)
            page = fb_nick._page(ctx)
            try:
                page.goto(TRANG.format(id=it["trang_id"]) if it.get("trang_id") else CA_NHAN, wait_until="domcontentloaded", timeout=45000)
                time.sleep(random.uniform(4, 7))
                if fb_nick._blocked(page):
                    raise fb_nick.FbError("Facebook đưa ra trang đăng nhập/xác minh, dừng để an toàn.")
                try:
                    page.locator('input[type="file"]').first.set_input_files(it["video"], timeout=15000)
                except Exception:
                    raise fb_nick.FbError("Không chèn được video (chưa thấy ô tải lên). Bác dùng «Soạn sẵn» rồi chọn video bằng tay.")
                time.sleep(random.uniform(8, 15))  # chờ Facebook xử lý video
                for _ in range(3):  # các màn Tiếp (cắt/chỉnh video, âm thanh)
                    try:
                        _bam(page, r"^(Tiếp|Next)$", 6000)
                        time.sleep(random.uniform(2.5, 4.5))
                    except Exception:
                        break
                try:
                    box = page.locator('[role="textbox"][contenteditable="true"]').first
                    box.click(timeout=10000)
                    time.sleep(random.uniform(0.8, 1.6))
                    fb_post._go(page, it["mo_ta"])
                except Exception:
                    res["thieu"].append("lời mô tả")
                time.sleep(random.uniform(1.5, 3))
                try:
                    d = fb_nick.OUT_DIR / slug(nick)
                    d.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(d / f"reels_{vid}.png"))
                except Exception:
                    pass
                if che_do == "dang":
                    if res["thieu"]:
                        raise fb_nick.FbError("Chưa điền được: " + ", ".join(res["thieu"]) + ". Không tự đăng, bác dùng «Soạn sẵn».")
                    _bam(page, r"^(Đăng|Chia sẻ|Publish|Post|Share)$", 15000)
                    time.sleep(random.uniform(10, 18))
                    res["ok"] = not page.locator('[role="textbox"][contenteditable="true"]').count()
                    if not res["ok"]:
                        res["loi"] = "Khung đăng vẫn còn mở, có thể chưa đăng được. Bác kiểm tra trên Facebook."
                else:
                    res["ok"] = True
            finally:
                ctx.close()
                if hidden:
                    fb_nick._close_chrome(nick)
    except Exception as e:
        res["loi"] = str(e)[:240]
    if it:
        for x in items:
            if x["id"] == it["id"]:
                x["trang_thai"] = ("đã đăng" if che_do == "dang" else "đã soạn sẵn") if res["ok"] else "lỗi"
                x["loi"], x["luc"] = res["loi"], res["luc"]
        _luu(items)
    (fb_post.VIEC_DIR / f"{vid}.kq.json").write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    return res
