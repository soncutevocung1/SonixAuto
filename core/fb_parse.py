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
    for key_, head in (("binh_luan_moi", "Bình luận"), ("tin_nhan_moi", "Tin nhắn")):  # số «Bình luận 10», «Tin nhắn 2» ở Danh sách việc cần làm
        for i, ln in enumerate(ls[:-1]):
            if ln == head and ls[i + 1].isdigit():
                out[key_] = int(ls[i + 1])
                break
    cm = []  # bình luận gần đây: tên, nội dung, thời gian
    if "Bình luận" in ls and "Xem tất cả" in ls:
        a = ls.index("Xem tất cả", ls.index("Bình luận")) + 1
        buf = []
        for ln in ls[a:a + 80]:
            if ln in ("Tin nhắn", "Quản lý nội dung marketing"):
                break
            if _TIME.match(ln):
                if len(buf) >= 2:
                    cm.append({"name": buf[0], "text": buf[1], "when": ln})
                buf = []
            elif not re.match(r"^và \d+ người khác$", ln):
                buf.append(ln)
    out["binh_luan"] = cm[:10]
    for i, ln in enumerate(ls):
        if ln == "Chỉnh sửa ảnh bìa" and i + 1 < len(ls):
            out["page"] = ls[i + 1]
            break
    return out


_COLS = ["Tiêu đề", "Ngày đăng", "Trạng thái", "Số người tiếp cận", "Lượt xem", "Người xem", "Lượt theo dõi",
         "Lượt tương tác", "Lượt thích và cảm xúc", "Bình luận", "Lượt chia sẻ", "Lượt lưu", "Lượt click vào liên kết",
         "Thời gian xem", "Thời gian phát video trung bình", "Lượt xem trong tối thiểu 3 giây",
         "Thu nhập ước tính từ quảng cáo trong luồng"]
_DATE = re.compile(r"^\d{1,2} Tháng \d{1,2}(,? \d{4})?,? ?(\d{1,2}:\d{2})?$")
_NUMLIKE = re.compile(r"^([\d.,]+\s*[KkMm]?|[\u2011\u2010\u2013\-]{1,3})$")


def _val(s):
    return None if re.fullmatch(r"[\u2011\u2010\u2013\-]{1,3}", s or "") else _num(s)


def content_rows(text) -> list:
    """Bảng «Nội dung» của Meta Business Suite -> [{tieu_de, loai, ngay, <số liệu theo tên cột>}]."""
    ls = _lines(text)
    if "Cột" not in ls:
        return []
    j = ls.index("Cột") + 1
    heads = []
    while j < len(ls) and (ls[j] == "" or ls[j] in _COLS):
        if ls[j]:
            heads.append(ls[j])
        j += 1
    metrics = [h for h in heads if h not in ("Tiêu đề", "Ngày đăng", "Trạng thái")]
    n = len(metrics)
    rows, buf = [], []
    while j < len(ls):
        ln = ls[j]
        j += 1
        if not ln:
            continue
        if _DATE.match(ln) and buf:
            vals = []
            if j < len(ls):  # có thể có cột chữ «Trạng thái» ngay sau ngày: bỏ qua
                nxt = [x for x in ls[j:j + 3] if x]
                if nxt and not _NUMLIKE.match(nxt[0]):
                    while j < len(ls) and not ls[j]:
                        j += 1
                    j += 1
            while j < len(ls) and len(vals) < n:
                if ls[j]:
                    vals.append(ls[j])
                j += 1
            row = {"tieu_de": buf[0][:200], "loai": buf[1] if len(buf) > 1 else "", "ngay": ln}
            for h, v in zip(metrics, vals):
                row[h] = _val(v)
            rows.append(row)
            buf = []
            continue
        if ln.startswith(("Xem và quản lý", "Meta Business Suite")):
            break
        buf.append(ln)
    return rows


def insights(text) -> dict:
    """Biểu đồ theo ngày ở trang Thông tin chi tiết: {tên số liệu: {'ngay': [YYYY-MM-DD], 'so': [..]}}."""
    from datetime import datetime, timezone
    ls = _lines(text or "")
    raw = (text or "").replace("\u200b", "").splitlines()
    out = {}
    for i, ln in enumerate(ls):
        if ln != "Xuất":
            continue
        title = ls[i - 1] if i >= 1 and ls[i - 1] else (ls[i - 2] if i >= 2 else "")
        for k in range(i, min(i + 40, len(raw))):
            if raw[k].lstrip().startswith("Primary") and k >= 1:
                ts = [x for x in raw[k - 1].split("\t") if x.strip().isdigit()]
                vals = [x for x in raw[k].split("\t")[1:]]
                if ts and len(ts) == len(vals):
                    days = [datetime.fromtimestamp(int(t), timezone.utc).strftime("%Y-%m-%d") for t in ts]
                    out[title] = {"ngay": days, "so": [_num(v) or 0 for v in vals]}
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
        "bai_viet": content_rows(files.get("bs_noidung", "")),
        "thong_ke": insights(files.get("bs_thongke", "")),
    }


_TB_CO = re.compile(r"bình luận|bày tỏ cảm xúc|đã thích|chia sẻ|gắn thẻ|nhắc đến|nhắc tới|đã trả lời|được duyệt|đã duyệt|"
                    r"phê duyệt (bài|ảnh|video)|của bạn|bị từ chối|không được duyệt|bị gỡ", re.I)
_TB_BO = re.compile(r"lời mời kết bạn|đã đăng trong|bài viết mới|^Bây giờ trong|đăng nhập|thêm vào tin|sinh nhật|"
                    r"gợi ý|có thể bạn biết|đang phát trực tiếp", re.I)


def lien_quan(items) -> list:
    """Chỉ giữ thông báo về bài viết của mình: tương tác, bình luận, gắn thẻ, duyệt bài. Bỏ nhóm, kết bạn, quảng cáo."""
    return [n for n in items or [] if _TB_CO.search(n.get("text", "")) and not _TB_BO.search(n.get("text", ""))]


_CHAT_TRONG = re.compile(r"được bảo mật bằng tính năng mã hóa|đã gửi (một |1 )?(ảnh|file|tệp|sticker|video|nhãn dán|tin nhắn thoại|clip)|"
                         r"đã gửi một|^Bạn đã (gửi|thích)|đã bày tỏ cảm xúc|đã thích một tin nhắn|cuộc gọi (nhỡ|đã)", re.I)


def chat_that(chats) -> list:
    """Chỉ giữ đoạn chat có lời nhắn thật. Bỏ đoạn trống (chỉ có dòng mã hóa), Trang gửi ảnh quảng cáo, file đính kèm."""
    out = []
    for c in chats or []:
        sn = (c.get("snippet") or "").strip()
        if not sn or _CHAT_TRONG.search(sn):
            continue
        out.append(c)
    return out
