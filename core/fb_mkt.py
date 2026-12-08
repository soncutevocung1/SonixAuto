"""Marketplace Facebook: chỉ đăng PHÂN BÓN. Bác viết (hoặc nhờ AI viết) tin, tool soạn sẵn trong Chrome hoặc đăng tự động.
Quy tắc an toàn: mỗi nick tối đa MKT_NGAY tin/ngày; không nhận thuốc BVTV / hàng cấm; gặp trang xác minh là dừng.
"""
import json
import random
import re
import time
from datetime import datetime

from . import caption
from .config import DATA_DIR, slug

FILE = DATA_DIR / "fb_mkt.json"
MKT_NGAY = 3
CREATE = "https://www.facebook.com/marketplace/create/item"
OK_RX = re.compile(r"phân|đạm|kali|lân|npk|humic|amino|kích rễ|hữu cơ|vi sinh|dinh dưỡng|chế phẩm|vôi|canxi|calcium|magie|trung vi lượng", re.I)
CAM_RX = re.compile(r"thuốc (trừ|diệt|bảo vệ|sâu|cỏ|nấm|bvtv)|bvtv|trừ sâu|diệt cỏ|diệt côn trùng|thuốc cỏ|glyphosate|paraquat", re.I)


def tai() -> list:
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except Exception:
        return []


def _luu(items):
    FILE.write_text(json.dumps(items[-120:], ensure_ascii=False, indent=1), encoding="utf-8")


def kiem_tra(tieu_de, mo_ta, gia) -> list:
    """Danh sách lỗi cần sửa trước khi đăng (rỗng = ổn)."""
    loi = []
    full = f"{tieu_de}\n{mo_ta}"
    if not tieu_de.strip():
        loi.append("Chưa có tiêu đề.")
    if not str(gia).strip().isdigit() or int(str(gia).strip()) <= 0:
        loi.append("Giá phải là số (đồng), lớn hơn 0.")
    if not OK_RX.search(full):
        loi.append("Chỉ đăng PHÂN BÓN lên Marketplace. Tiêu đề hoặc mô tả chưa thấy nói đến phân bón.")
    if CAM_RX.search(full):
        loi.append("Có từ về thuốc bảo vệ thực vật. Marketplace không nhận, bác bỏ ra.")
    bad = caption.check_policy(full)
    if bad:
        loi.append("Có từ dễ vi phạm: " + ", ".join(bad))
    return loi


def da_dang_hom_nay(nick) -> int:
    hom = datetime.now().strftime("%Y-%m-%d")
    return sum(1 for x in tai() if x.get("nick") == nick and x.get("trang_thai") == "đã đăng" and x.get("luc", "")[:10] == hom)


def them(nick, tieu_de, gia, mo_ta, anh, khu_vuc, tinh_trang="Mới") -> str:
    """Tạo 1 tin nháp. Trả về mã tin."""
    items = tai()
    mid = datetime.now().strftime("%Y%m%d%H%M%S") + f"{random.randint(0, 99):02d}"
    items.append({"id": mid, "nick": nick, "tieu_de": tieu_de.strip(), "gia": str(gia).strip(), "mo_ta": mo_ta.strip(), "anh": anh,
                  "khu_vuc": khu_vuc.strip(), "tinh_trang": tinh_trang, "trang_thai": "nháp", "luc": datetime.now().strftime("%Y-%m-%d %H:%M"), "loi": ""})
    _luu(items)
    return mid


def xoa(mid):
    _luu([x for x in tai() if x["id"] != mid])


def viet_mo_ta(settings, ten_sp, gia, y="", model="") -> tuple:
    """(mô tả, ghi chú): AI viết mô tả tin phân bón, KHÔNG hứa hiệu quả, giá đúng như bác ghi."""
    from .config import NO_AI
    from . import analyze, fb_post
    if not model or model == NO_AI:
        return f"{ten_sp}\nGiá: {gia} đồng.\nNhắn em để được tư vấn cách dùng theo hướng dẫn trên nhãn.", "Chưa có AI nên dùng mẫu sẵn"
    prompt = (f"Viết mô tả tin Marketplace bán PHÂN BÓN: «{ten_sp}», giá {gia} đồng (ghi đúng giá này). {('Thông tin thêm: ' + y + '. ') if y else ''}"
              "Gồm: sản phẩm là gì, quy cách, dùng cho cây nào (theo hướng dẫn trên nhãn), cách đặt hàng (nhắn em). 80-140 từ, chia đoạn, không hashtag, "
              "không hứa hiệu quả, không số điện thoại.")
    try:
        fn = analyze._gemini if model.startswith("gemini") else analyze._claude
        txt = fb_post._sach((fn([{"type": "text", "text": prompt}], fb_post.SCHEMA, settings, model, system=fb_post.SYSTEM).get("bai") or "").strip())
    except Exception as e:
        return "", f"AI lỗi ({str(e)[:60]})"
    bad = caption.check_policy(txt)
    if bad:
        return txt, "AI viết dính từ dễ vi phạm: " + ", ".join(bad) + ". Bác sửa lại."
    return fb_post._soat(settings, txt, model), "AI viết nháp, bác đọc và sửa."


def _dien(page, label_rx, value, tim_ten):
    """Điền 1 ô theo nhãn (tiếng Việt / Anh). Không thấy ô thì bỏ qua và báo."""
    try:
        box = page.get_by_label(label_rx).first
        box.click(timeout=6000)
        time.sleep(random.uniform(0.4, 1))
        box.fill("")
        page.keyboard.type(str(value), delay=random.randint(30, 80))
        return ""
    except Exception:
        return tim_ten


def chay_viec(settings, vid, log=print) -> dict:
    """Chạy 1 việc Marketplace (file data/fb_viec/<vid>.json: {mid, che_do}). Luôn ghi file kết quả."""
    from playwright.sync_api import sync_playwright
    from . import fb_nick, fb_post, tiktok
    job = json.loads((fb_post.VIEC_DIR / f"{vid}.json").read_text(encoding="utf-8"))
    items = tai()
    it = next((x for x in items if x["id"] == job["mid"]), None)
    che_do = job.get("che_do", "soan")
    res = {"ok": False, "loi": "", "che_do": che_do, "luc": datetime.now().strftime("%Y-%m-%d %H:%M"), "thieu": []}
    try:
        if not it:
            raise fb_nick.FbError("Không thấy tin này nữa.")
        nick = it["nick"]
        loi = kiem_tra(it["tieu_de"], it["mo_ta"], it["gia"])
        if loi:
            raise fb_nick.FbError(" ".join(loi))
        if che_do == "dang" and da_dang_hom_nay(nick) >= MKT_NGAY:
            raise fb_nick.FbError(f"Nick «{nick}» đã đăng {MKT_NGAY} tin Marketplace hôm nay, nghỉ để an toàn.")
        hidden = che_do == "dang"
        with tiktok.ProfileLock(fb_nick.key(nick)), sync_playwright() as p:
            ctx = fb_nick._launch(p, settings, nick, hidden=hidden)
            page = fb_nick._page(ctx)
            try:
                page.goto(CREATE, wait_until="domcontentloaded", timeout=45000)
                time.sleep(random.uniform(4, 7))
                if fb_nick._blocked(page):
                    raise fb_nick.FbError("Facebook đưa ra trang đăng nhập/xác minh, dừng để an toàn.")
                if it.get("anh"):
                    try:
                        page.locator('input[type="file"]').first.set_input_files(it["anh"], timeout=10000)
                        time.sleep(random.uniform(4, 8))
                    except Exception:
                        res["thieu"].append("ảnh")
                for rx, val, ten in ((r"Tiêu đề|Title", it["tieu_de"], "tiêu đề"), (r"^Giá|Price", it["gia"], "giá")):
                    t = _dien(page, re.compile(rx, re.I), val, ten)
                    if t:
                        res["thieu"].append(t)
                    time.sleep(random.uniform(0.8, 1.6))
                try:  # danh mục: chọn mục liên quan vườn / cây trồng nếu có
                    page.get_by_label(re.compile(r"Danh mục|Category", re.I)).first.click(timeout=5000)
                    time.sleep(1.2)
                    page.get_by_role("option", name=re.compile(r"Vườn|Cây|Garden|Plant|Khác|Other", re.I)).first.click(timeout=5000)
                except Exception:
                    res["thieu"].append("danh mục")
                try:
                    page.get_by_label(re.compile(r"Tình trạng|Condition", re.I)).first.click(timeout=5000)
                    time.sleep(1)
                    page.get_by_role("option", name=re.compile(r"^(Mới|New)$", re.I)).first.click(timeout=5000)
                except Exception:
                    res["thieu"].append("tình trạng")
                t = _dien(page, re.compile(r"Mô tả|Description", re.I), it["mo_ta"][:900], "mô tả")
                if t:
                    res["thieu"].append(t)
                if it.get("khu_vuc"):
                    t = _dien(page, re.compile(r"Vị trí|Location", re.I), it["khu_vuc"], "vị trí")
                    if t:
                        res["thieu"].append(t)
                    else:
                        try:
                            time.sleep(1.5)
                            page.get_by_role("option").first.click(timeout=4000)
                        except Exception:
                            pass
                time.sleep(random.uniform(1.5, 3))
                try:
                    d = fb_nick.OUT_DIR / slug(nick)
                    d.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(d / f"mkt_{vid}.png"))
                except Exception:
                    pass
                if che_do == "dang":
                    if res["thieu"]:
                        raise fb_nick.FbError("Chưa điền được: " + ", ".join(res["thieu"]) + ". Không tự đăng, bác dùng «Soạn sẵn» rồi điền nốt.")
                    for ten in (r"^(Tiếp|Next)$", r"^(Đăng|Publish|Post)$"):
                        page.get_by_role("button", name=re.compile(ten, re.I)).last.click(timeout=12000)
                        time.sleep(random.uniform(3, 6))
                    time.sleep(random.uniform(4, 8))
                    res["ok"] = "marketplace/create" not in page.url
                    if not res["ok"]:
                        res["loi"] = "Trang đăng vẫn còn mở, có thể chưa đăng được. Bác kiểm tra Marketplace của nick."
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
                x["loi"] = res["loi"]
                x["luc"] = res["luc"]
        _luu(items)
    (fb_post.VIEC_DIR / f"{vid}.kq.json").write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    return res
