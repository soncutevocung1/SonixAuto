"""Tách số liệu từ chữ đọc được ở các trang Facebook (chỉ dùng chữ hiển thị, không dùng mã nội bộ của Facebook).

Facebook hay đổi giao diện: hàm nào không tách được thì trả về rỗng/None, không báo lỗi, để màn hình vẫn dùng được.
"""
import re

_TIME = re.compile(r"^(\d+\s*(giây|phút|giờ|ngày|tuần|tháng|năm)|Hôm qua|Vừa xong)$", re.I)
_HEADS = {"Mới", "Hôm nay", "Trước đó", "Trước đó", "Lời mời kết bạn mới", "Sớm hơn"}
_BTNS = {"Xác nhận", "Xóa", "Chấp nhận", "Từ chối"}


def _lines(text):
    return [ln.strip() for ln in (text or "").replace("​", "").splitlines()]


def notifications(text) -> list:
    """[{text, when, unread}] theo thứ tự hiện trên trang Thông báo."""
    ls = _lines(text)
    start = 0
    for i, ln in enumerate(ls):  # bỏ phần tiêu đề + thẻ lọc «Tất cả / Chưa đọc»
        if ln in ("Mới", "Hôm nay", "Trước đó", "Lời mời kết bạn mới"):
            start = i
            break
    out, buf, unread = [], [], False
    for ln in ls[start:]:
        if not ln or ln in _HEADS or ln in _BTNS:
            continue
        if ln == "Chưa đọc":
            unread = True
            continue
        if _TIME.match(ln):
            if buf:
                out.append({"text": " ".join(buf)[:300], "when": ln, "unread": unread})
            buf, unread = [], False
            continue
        buf.append(ln)
    return out


def messenger_unread(text):
    m = re.search(r"Số thông báo chưa đọc\s*\n\s*(\d+)", text or "")
    return int(m.group(1)) if m else 0


def chats(text) -> list:
    """[{name, snippet, when}] các đoạn chat đang hiện ở Messenger."""
    ls = _lines(text)
    out = []
    for i, ln in enumerate(ls):
        if ln == "·" and i >= 3 and i + 1 < len(ls) and _TIME.match(ls[i + 1]):
            out.append({"name": ls[i - 3] or ls[i - 4], "snippet": ls[i - 2], "when": ls[i + 1]})
    return out


def _num(s):
    """'1,9K' -> 1900; '305' -> 305."""
    s = (s or "").strip().replace(" ", "")
    m = re.match(r"^([\d.,]+)\s*([KkMm]?)$", s)
    if not m:
        return None
    n, suf = m.groups()
    mult = {"k": 1e3, "m": 1e6}.get(suf.lower(), 1)
    if mult == 1:
        return int(re.sub(r"[.,]", "", n) or 0)
    return int(round(float(n.replace(",", ".")) * mult))


def profile(text) -> dict:
    t = text or ""
    out = {}
    m = re.search(r"([\d.,]+\s*[KkMm]?)\s*người theo dõi", t)
    if m:
        out["followers"] = _num(m.group(1))
    m = re.search(r"([\d.,]+)\s*người bạn", t)
    if m:
        out["friends"] = _num(m.group(1))
    return out


def bizsuite(text) -> dict:
    """Số liệu Trang ở Meta Business Suite (trang chủ)."""
    t = text or ""
    out = {}
    m = re.search(r"Người theo dõi trên Facebook\s*\n\s*([\d.,]+\s*[KkMm]?)", t)
    if m:
        out["followers"] = _num(m.group(1))
    out["het_viec"] = "Bạn đã hết việc cần làm" in t
    ls = _lines(t)
    for i, ln in enumerate(ls):
        if ln == "Chỉnh sửa ảnh bìa" and i + 1 < len(ls):
            out["page"] = ls[i + 1]
            break
    return out


def summary(files: dict) -> dict:
    """files: {mã trang: chữ}. Trả về số liệu gom lại cho 1 nick."""
    notes = notifications(files.get("thongbao", ""))
    ch = chats(files.get("hopthu", ""))
    return {
        "thongbao_chua_doc": sum(1 for n in notes if n["unread"]),
        "thongbao_tong": len(notes),
        "thongbao": notes[:30],
        "tin_nhan_chua_doc": messenger_unread(files.get("hopthu", "")),
        "doan_chat": ch[:20],
        "trang_ca_nhan": profile(files.get("canhan", "")),
        "trang_fanpage": bizsuite(files.get("bizsuite", "")),
    }
