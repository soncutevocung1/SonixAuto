"""Đăng bài lên tường Facebook cá nhân của 1 nick. AI viết nháp, BÁC đọc và bấm đăng (không tự đăng khi bác chưa bấm).

- Chế độ «soạn sẵn»: tool mở Chrome của nick, gõ sẵn nội dung vào khung đăng bài, bác tự bấm nút Đăng.
- Chế độ «đăng»: tool gõ như người thật rồi bấm Đăng. Chỉ chạy khi bác bấm nút và tick xác nhận.
- Mỗi nick đăng tối đa MAX_NGAY bài/ngày. Gặp trang xác minh là dừng.
"""
import json
import random
import re
import time
from datetime import datetime

from . import caption
from .config import DATA_DIR, LOG_DIR, slug

MAX_NGAY = 3
VIEC_DIR = DATA_DIR / "fb_viec"
LICH_SU = DATA_DIR / "fb_bai.json"

KIEU = {"Chia sẻ kinh nghiệm": "kể kinh nghiệm thực tế, mẹo nhỏ nông dân dùng được ngay",
        "Hỏi đáp với bà con": "đặt 1 câu hỏi gần gũi để bà con vào bình luận chia sẻ",
        "Mẹo theo mùa vụ": "nhắc việc nên làm trong giai đoạn này của vụ (chăm cây, bón phân, phòng sâu bệnh)",
        "Giới thiệu sản phẩm nhẹ nhàng": "nói về sản phẩm như người dùng chia sẻ, không ép mua, không hứa hiệu quả",
        "Giới thiệu sản phẩm chi tiết": "giới thiệu đầy đủ: tên sản phẩm, quy cách, giá (đúng như đề bài ghi), dùng cho loại cây nào, "
                                         "cách dùng chung theo hướng dẫn trên nhãn, cách đặt hàng (nhắn em)"}

SCHEMA = {"type": "object", "properties": {"bai": {"type": "string"}}, "required": ["bai"], "additionalProperties": False}
SYSTEM = ("Bạn viết bài đăng Facebook cá nhân cho một người làm nông nghiệp ở Việt Nam, giọng miền Nam thân thiện, xưng «em/mình», "
          "gọi người đọc là «bà con» hoặc «bác». Viết tự nhiên như người thật chia sẻ, 60-120 từ (bài giới thiệu sản phẩm chi tiết thì 120-200 từ, chia đoạn rõ), xuống dòng cho dễ đọc, "
          "tối đa 1-2 emoji, KHÔNG dùng hashtag. Viết ĐÚNG chính tả tiếng Việt có dấu, các từ cách nhau đúng 1 dấu cách, không dính chữ, không lặp từ. "
          "TUYỆT ĐỐI KHÔNG: hứa hiệu quả chắc chắn («100%», «cam kết», «khỏi bệnh»), "
          "nói thuốc chữa bệnh, so sánh bôi nhọ, kêu gọi nhắn tin mua gấp (riêng bài giới thiệu sản phẩm được mời bà con nhắn em để được tư vấn), đưa số điện thoại, viết hoa toàn câu, nội dung giật gân. "
          "Không bịa số liệu hay tên người.")

MAU = ["Bà con ơi, mấy hôm nay trời thay đổi liên tục, vườn mình nhớ để ý nước tưới và độ ẩm gốc nha.\\n"
       "Em hay kiểm tra gốc buổi sáng, thấy đất khô mặt thì tưới nhẹ, đừng tưới dồn một lần.\\nBác nào có cách chăm khác thì chia sẻ giúp em với."]


def fb_model(settings) -> str:
    """AI dùng cho Facebook: không phụ thuộc mức AI của phần video. Có Gemini key thì dùng Gemini miễn phí."""
    from .config import MODELS, NO_AI, ai_key
    m = settings.get("fb_ai_chon")  # chỉ có khi bác tự chọn trong ô «AI viết bằng»
    if m in MODELS and ai_key(settings, m):
        return m
    for k in ("gemini-3.8-flash", "gemini-3.5-flash-lite"):  # viết bài ưu tiên bản kỹ hơn, ít sai chính tả
        if k in MODELS and ai_key(settings, k):
            return k
    for k in MODELS:
        if ai_key(settings, k):
            return k
    return NO_AI


GOC = ["mở đầu bằng một tình huống thường gặp ngoài vườn", "mở đầu bằng một câu hỏi gần gũi", "kể ngắn một việc em vừa làm ở vườn",
       "nêu một sai lầm hay gặp rồi nói cách tránh", "chia sẻ một mẹo nhỏ làm ngay được", "nhắc việc nên làm trong vài ngày tới"]


def viet_bai(settings, chu_de, kieu, model="", gop_y=""):
    """(bài viết, ghi chú). Từ ngữ dễ vi phạm thì tự yêu cầu AI viết lại 1 lần, vẫn dính thì dùng câu mẫu."""
    from .config import NO_AI
    if not model or model == NO_AI:
        return MAU[0].replace("\\n", "\n"), "Bài mẫu: chưa có Gemini API key (vào ⚙️ Cài đặt nhập key) nên chưa viết bằng AI được"
    from . import analyze
    prompt = (f"Chủ đề: {chu_de or 'chăm sóc vườn theo mùa'}. Kiểu bài: {kieu} ({KIEU.get(kieu, '')}). "
              f"Cách mở bài: {random.choice(GOC)}. Mỗi lần viết khác nhau, không lặp lại câu chữ quen thuộc. "
              + (f"Góp ý thêm: {gop_y}. " if gop_y else "") + "Viết 1 bài đăng.")
    bad = []
    for lan in range(2):
        content = [{"type": "text", "text": prompt + (f" Bài trước dính từ dễ vi phạm: {', '.join(bad)}. Viết lại, tránh các từ đó." if bad else "")}]
        try:
            if model.startswith("gemini"):
                r = analyze._gemini(content, SCHEMA, settings, model, system=SYSTEM)
            else:
                r = analyze._claude(content, SCHEMA, settings, model, system=SYSTEM)
            txt = (r.get("bai") or "").strip()
        except Exception as e:
            return MAU[0].replace("\\n", "\n"), f"AI lỗi ({str(e)[:80]}), dùng bài mẫu"
        txt = _sach(txt)
        bad = caption.check_policy(txt)
        if not bad:
            txt = _soat(settings, txt, model)
            return txt, "AI viết nháp. Bác đọc và sửa lại cho giống giọng mình trước khi đăng."
    return MAU[0].replace("\\n", "\n"), "AI viết dính từ dễ vi phạm (" + ", ".join(bad) + "), đã thay bằng bài mẫu"


def _sach(txt) -> str:
    """Bỏ hashtag, gọn khoảng trắng."""
    txt = re.sub(r"(?m)^[ \t]*(#\S+[ \t]*)+$", "", txt)
    txt = re.sub(r"#\S+", "", txt)
    txt = re.sub(r"[ \t]+", " ", txt)
    txt = re.sub(r"[ \t]*\n[ \t]*", "\n", txt)
    return re.sub(r"\n{3,}", "\n\n", txt).strip()


def _soat(settings, txt, model) -> str:
    """Lượt 2: nhờ AI soát chính tả, tách chữ dính, giữ nguyên nội dung. Lỗi thì dùng bản cũ."""
    from . import analyze
    content = [{"type": "text", "text": "Soát lại bài đăng Facebook sau: sửa lỗi chính tả tiếng Việt, tách các từ bị dính vào nhau, bỏ từ lặp, "
                "bỏ hashtag. GIỮ NGUYÊN nội dung, ý, giá, tên sản phẩm, giọng văn. Chỉ trả về bài đã sửa.\n\n" + txt}]
    try:
        r = analyze._gemini(content, SCHEMA, settings, model, system="Bạn là biên tập viên tiếng Việt cẩn thận.")
        out = _sach((r.get("bai") or "").strip())
        if out and len(out) > len(txt) * 0.6 and not caption.check_policy(out):
            return out
    except Exception:
        pass
    return txt


def lich_su() -> list:
    try:
        return json.loads(LICH_SU.read_text(encoding="utf-8"))
    except Exception:
        return []


def _ghi(entry):
    h = lich_su()
    h.append(entry)
    LICH_SU.write_text(json.dumps(h[-300:], ensure_ascii=False, indent=1), encoding="utf-8")


def da_dang_hom_nay(nick) -> int:
    hom = datetime.now().strftime("%Y-%m-%d")
    return sum(1 for h in lich_su() if h.get("nick") == nick and h.get("ngay") == hom and h.get("trang_thai") == "đã đăng")


def tao_viec(nick, text, anh, che_do, nhom_url="", nhom_ten="") -> str:
    """Ghi file việc cho runner. Trả về mã việc. nhom_url: đăng vào nhóm thay vì tường."""
    VIEC_DIR.mkdir(parents=True, exist_ok=True)
    vid = datetime.now().strftime("%Y%m%d%H%M%S") + f"{random.randint(0, 99):02d}"
    (VIEC_DIR / f"{vid}.json").write_text(json.dumps({"nick": nick, "text": text, "anh": anh, "che_do": che_do,
                                                      "nhom_url": nhom_url, "nhom_ten": nhom_ten}, ensure_ascii=False), encoding="utf-8")
    return vid


def ket_qua_file(vid):
    return VIEC_DIR / f"{vid}.kq.json"


def _go(page, text):
    """Gõ như người: từng ký tự, dừng ngẫu nhiên; xuống dòng bằng Shift+Enter."""
    for i, ln in enumerate(text.split("\n")):
        if i:
            page.keyboard.press("Shift+Enter")
        j = 0
        while j < len(ln):
            n = random.randint(3, 9)
            page.keyboard.type(ln[j:j + n], delay=random.randint(35, 95))
            j += n
            if random.random() < 0.12:
                time.sleep(random.uniform(0.4, 1.4))


def chay_viec(settings, vid, log=print) -> dict:
    """Chạy 1 việc đăng bài. Luôn ghi file kết quả."""
    from playwright.sync_api import sync_playwright
    from . import fb_nick, tiktok
    job = json.loads((VIEC_DIR / f"{vid}.json").read_text(encoding="utf-8"))
    nick, text, anh, che_do = job["nick"], job["text"].strip(), job.get("anh") or [], job.get("che_do", "soan")
    nhom_url, nhom_ten = job.get("nhom_url", ""), job.get("nhom_ten", "")
    res = {"ok": False, "loi": "", "che_do": che_do, "luc": datetime.now().strftime("%Y-%m-%d %H:%M")}
    try:
        if not text:
            raise fb_nick.FbError("Bài trống.")
        bad = caption.check_policy(text)
        if bad and che_do == "dang":
            raise fb_nick.FbError("Bài có từ dễ vi phạm: " + ", ".join(bad) + ". Bác sửa lại rồi thử.")
        if che_do == "dang" and da_dang_hom_nay(nick) >= MAX_NGAY:
            raise fb_nick.FbError(f"Nick «{nick}» đã đăng {MAX_NGAY} bài hôm nay, nghỉ để an toàn.")
        if nhom_url and che_do == "dang":
            from . import fb_nhom
            tong, per = fb_nhom.hom_nay_nhom(nick)
            if tong >= fb_nhom.NHOM_NGAY:
                raise fb_nick.FbError(f"Nick «{nick}» đã đăng {fb_nhom.NHOM_NGAY} bài nhóm hôm nay, nghỉ để an toàn.")
            if per.get(nhom_ten or nhom_url, 0) >= 1:
                raise fb_nick.FbError("Hôm nay đã đăng 1 bài vào nhóm này rồi, mai đăng tiếp.")
        hidden = che_do == "dang"
        with tiktok.ProfileLock(fb_nick.key(nick)), sync_playwright() as p:
            ctx = fb_nick._launch(p, settings, nick, hidden=hidden)
            page = fb_nick._page(ctx)
            try:
                page.goto(nhom_url or fb_nick.FB_HOME, wait_until="domcontentloaded", timeout=45000)
                time.sleep(random.uniform(4, 7))
                if fb_nick._blocked(page):
                    raise fb_nick.FbError("Facebook đưa ra trang đăng nhập/xác minh, dừng để an toàn.")
                btn = page.get_by_role("button", name=re.compile(r"đang nghĩ gì|bạn viết gì|on your mind|viết gì đó|write something|tạo bài viết công khai", re.I)).first
                btn.click(timeout=15000)
                time.sleep(random.uniform(2, 4))
                dlg = page.locator('[role="dialog"]').last
                box = dlg.locator('[role="textbox"][contenteditable="true"]').first
                box.click(timeout=10000)
                time.sleep(random.uniform(0.8, 1.8))
                _go(page, text)
                time.sleep(random.uniform(1.5, 3))
                if anh:
                    try:
                        with page.expect_file_chooser(timeout=8000) as fc:
                            dlg.get_by_role("button", name=re.compile(r"Ảnh/video|Photo/video", re.I)).first.click(timeout=8000)
                        fc.value.set_files(anh)
                        time.sleep(random.uniform(4, 8))
                    except Exception as e:
                        res["canh_bao"] = f"Chưa chèn được ảnh ({str(e)[:60]}), bác thêm ảnh bằng tay."
                if che_do == "dang":
                    dlg.get_by_role("button", name=re.compile(r"^(Đăng|Post)$")).last.click(timeout=15000)
                    time.sleep(random.uniform(6, 10))
                    try:
                        still = page.locator('[role="dialog"] [role="textbox"][contenteditable="true"]').count()
                    except Exception:
                        still = 0
                    res["ok"] = still == 0
                    if still:
                        res["loi"] = "Khung đăng bài vẫn còn mở, có thể chưa đăng được. Bác kiểm tra tường của nick."
                else:
                    res["ok"] = True  # đã gõ sẵn, chờ bác tự bấm Đăng
                try:
                    d = fb_nick.OUT_DIR / slug(nick)
                    d.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(d / f"dang_{vid}.png"))
                except Exception:
                    pass
            finally:
                ctx.close()
                if hidden:
                    fb_nick._close_chrome(nick)  # chế độ soạn sẵn: để Chrome mở cho bác bấm Đăng
    except Exception as e:
        res["loi"] = str(e)[:200]
    if nhom_url and che_do == "dang" and res["ok"]:
        try:
            from . import fb_nhom
            fb_nhom.ghi_bai(nick, nhom_url)
        except Exception:
            pass
    _ghi({"nick": nick, "ngay": datetime.now().strftime("%Y-%m-%d"), "luc": res["luc"], "text": text[:300], "che_do": che_do,
          "nhom": (nhom_ten or nhom_url) if nhom_url else "",
          "trang_thai": ("đã đăng" if che_do == "dang" else "đã soạn sẵn") if res["ok"] else "lỗi", "loi": res["loi"]})
    ket_qua_file(vid).write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    return res


# ---------------- Hẹn giờ đăng (bộ đăng tự động đang bật thì tới giờ tự đăng) ----------------
LICH_FILE = DATA_DIR / "fb_lich.json"
QUA_HAN_PHUT = 180  # lỡ giờ quá 3 tiếng (máy tắt, bộ đăng tắt) thì bỏ, không đăng muộn


def lich() -> list:
    try:
        return json.loads(LICH_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []


def _luu_lich(items):
    LICH_FILE.write_text(json.dumps(items[-200:], ensure_ascii=False, indent=1), encoding="utf-8")


def hen_gio(nick, text, anh, gio: datetime) -> str:
    """Thêm bài hẹn giờ. Trả về thông báo lỗi (rỗng = ổn). Giờ đăng thật lệch ngẫu nhiên 0-7 phút cho giống người."""
    if not text.strip():
        return "Bài trống."
    bad = caption.check_policy(text)
    if bad:
        return "Bài có từ dễ vi phạm: " + ", ".join(bad) + ". Sửa lại rồi hẹn."
    if gio <= datetime.now():
        return "Giờ hẹn phải ở tương lai."
    cung_ngay = [x for x in lich() if x.get("nick") == nick and x.get("trang_thai") == "chờ" and x["gio"][:10] == gio.strftime("%Y-%m-%d")]
    if len(cung_ngay) + da_dang_hom_nay(nick) * (gio.date() == datetime.now().date()) >= MAX_NGAY:
        return f"Ngày đó nick đã đủ {MAX_NGAY} bài (tính cả bài đã hẹn)."
    items = lich()
    from datetime import timedelta
    chay = gio + timedelta(minutes=random.randint(0, 7))
    items.append({"id": datetime.now().strftime("%Y%m%d%H%M%S") + f"{random.randint(0, 99):02d}", "nick": nick, "text": text, "anh": anh,
                  "gio": gio.strftime("%Y-%m-%d %H:%M"), "chay_luc": chay.strftime("%Y-%m-%d %H:%M"), "trang_thai": "chờ", "loi": ""})
    _luu_lich(items)
    return ""


def huy_hen(lid):
    items = lich()
    for x in items:
        if x["id"] == lid and x.get("trang_thai") == "chờ":
            x["trang_thai"] = "hủy"
    _luu_lich(items)


def xu_ly_lich(settings, log=print):
    """Gọi từ bộ đăng tự động mỗi vòng: tới giờ thì đăng (mỗi lần 1 bài)."""
    items = lich()
    now = datetime.now()
    for x in items:
        if x.get("trang_thai") != "chờ":
            continue
        chay = datetime.strptime(x["chay_luc"], "%Y-%m-%d %H:%M")
        if now < chay:
            continue
        if (now - chay).total_seconds() > QUA_HAN_PHUT * 60:
            x["trang_thai"], x["loi"] = "bỏ lỡ", "Quá giờ hẹn mà bộ đăng chưa chạy, không đăng muộn."
            continue
        x["trang_thai"] = "đang đăng"
        _luu_lich(items)
        log(f"Hẹn giờ: đăng bài lên tường nick «{x['nick']}»...")
        vid = tao_viec(x["nick"], x["text"], x.get("anh") or [], "dang")
        r = chay_viec(settings, vid, log)
        x["trang_thai"] = "đã đăng" if r.get("ok") else "lỗi"
        x["loi"] = r.get("loi", "")
        _luu_lich(items)
        return
    _luu_lich(items)
