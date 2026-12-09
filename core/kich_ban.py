"""AI viết kịch bản lồng tiếng cho Sonix Edit Video.

Đầu vào: thông tin sản phẩm + vài kịch bản tham khảo (chép từ kênh TikTok cùng kiểu, khác ngành).
AI học nhịp, cách giật tít, cách kể; viết lại cho sản phẩm của mình. Không có AI -> điền theo công thức.
"""
import random

from core.config import MODELS, NO_AI

# Danh mục sản phẩm dùng chung (sửa trong app, lưu data/edit/san_pham.json)
from core.san_pham import SAN_PHAM  # noqa: E402

CONG_THUC = """Phong cách: kênh TikTok "giảm giá kịch tính" bán phân bón cho bà con nhà vườn.
Lời đọc 35-45 giây (110-140 chữ), giọng bản tin giật gân, xưng "bà con". Văn NÓI liền mạch: mỗi câu dài
vừa phải, các ý nối bằng dấu phẩy (như "Thực sự là quá rẻ, ai săn trước được trước, ai chưa săn thì đừng buồn vì
chỉ sale mở bán một ngày ưu đãi trực tiếp trên kênh"). KHÔNG viết câu cụt 3-5 chữ liên tiếp.
Cấu trúc:
1. Câu mở = tiêu đề: [từ giật: Chấn động / Rúng động / Giật mình / Hoang mang dư luận / Bê bối / Sốc...] + vụ giá
   [sản phẩm] + giảm giá cắm đầu / tụt tận đáy + miễn ship toàn quốc.
2. Vì sao rẻ (xả kho, sale lâu lâu mới có, hiệu thuốc không có giá này, rẻ hơn bữa sáng...).
3. Thành phần / nguồn gốc (CHỈ dùng thông tin sản phẩm được cho, không bịa số liệu).
4. Lợi ích cho cây.
5. Cách dùng, độ tiết kiệm.
6. Ưu đãi (miễn ship, chỉ hôm nay).
7. Câu kết CỐ ĐỊNH: "Bà con mua được giá bao nhiêu để lại bình luận cho mọi người cùng tham khảo ý kiến nhé."
Tiêu đề: 3 dòng IN HOA không dấu câu, mỗi dòng tối đa 32 ký tự. Dòng 1 = từ giật + tên sản phẩm (tô vàng).
Viết số bằng chữ khi đọc dễ nhầm (2.000 -> hai nghìn). Không dùng emoji, không hashtag.
Nên chèn 1 câu an toàn kiểu: "Nhận hàng ưng thì thanh toán, kết quả với mỗi người dùng có thể khác nhau,
giá sẽ thay đổi tùy thời điểm" (tránh bị đánh giá quảng cáo sai sự thật). Không hứa chữa khỏi / tăng năng suất bao nhiêu %."""

SCHEMA = {
    "type": "object",
    "properties": {
        "tieu_de": {"type": "array", "items": {"type": "string"}, "description": "3 dòng tiêu đề"},
        "loi": {"type": "string", "description": "toàn bộ lời đọc"},
    },
    "required": ["tieu_de", "loi"],
    "additionalProperties": False,
}


def _goi_ai(prompt: str, settings: dict, model: str) -> dict:
    from core import analyze
    content = [{"type": "text", "text": prompt}]
    system = "Bạn là người viết kịch bản video TikTok bán hàng nông nghiệp tiếng Việt."
    if model.startswith("gemini"):
        return analyze._gemini(content, SCHEMA, settings, model, system=system)
    return analyze._claude(content, SCHEMA, settings, model, system=system)


AN_TOAN = ("Công dụng, thành phần, con số: CHỈ lấy từ THÔNG TIN sản phẩm bên dưới, không lấy công dụng của sản phẩm "
           "trong video mẫu. Ưu đãi (mua X tặng Y, quà tặng, % giảm): CHỈ dùng nếu có trong Ý TƯỞNG / ƯU ĐÃI ĐỢT NÀY, "
           "không có thì chỉ nói chung chung (giá tốt hôm nay, miễn ship). Không hứa chữa khỏi / tăng năng suất bao nhiêu %. "
           "Viết số bằng chữ khi đọc dễ nhầm. Không emoji, không hashtag. Tiêu đề: 3 dòng IN HOA không dấu câu, "
           "mỗi dòng tối đa 32 ký tự, dòng 1 = câu giật + tên sản phẩm.")


def tu_khoa(settings: dict) -> list:
    """Các từ giật bác gõ ở ô 'Tiêu đề mẫu' (cách nhau dấu phẩy / xuống dòng) -> ['CHẤN ĐỘNG THÓT TIM', ...]."""
    import re
    import unicodedata
    raw = unicodedata.normalize("NFC", settings.get("edit_tieu_de_mau") or "")
    out = []
    for t in re.split(r"[,;\n]+", raw):
        t = re.sub(r"\s+", " ", t).strip(" .!?-–\t").upper()
        if t and len(t.split()) <= 6 and t not in out:
            out.append(t)
    return out


def _bo_dau(s: str) -> str:
    """Bỏ dấu, chữ thường, GIỮ NGUYÊN độ dài (để tìm vị trí trong chuỗi gốc)."""
    import unicodedata
    out = []
    for ch in unicodedata.normalize("NFC", s):
        b = unicodedata.normalize("NFD", ch)[0]
        out.append("d" if b in "đĐ" else b.lower())
    return "".join(out)


_TU_MO_GAN = None


def _chon_tu_mo(ds: list) -> str:
    """Chọn 1 từ giật, tránh các từ vừa dùng gần đây (nhớ trong data/edit/tu_mo_gan.json) để video không lặp."""
    import json
    from core.config import DATA_DIR
    f = DATA_DIR / "edit" / "tu_mo_gan.json"
    try:
        gan = json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        gan = []
    con = [t for t in ds if t not in gan[-max(1, len(ds) * 2 // 3):]] or ds
    kw = random.choice(con)
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps((gan + [kw])[-40:], ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass
    return kw


def _ep_tu_mo(tieu_de: list, loi: str, kw: str, ten_sp: str) -> tuple:
    """AI hay viết sai / đổi từ giật (CHIA BUỒN -> CHIỀU BUỒN, CHƯA BUỒN). Ép dòng 1 tiêu đề và câu mở dùng đúng kw."""
    k = _bo_dau(kw)
    if tieu_de:
        l1 = tieu_de[0]
        if not _bo_dau(l1).startswith(k):
            i = _bo_dau(l1).find(_bo_dau(ten_sp)[:8])
            tieu_de[0] = f"{kw} {l1[i:].strip()}" if i > 0 else f"{kw} {ten_sp.upper()}"
    else:
        tieu_de = [f"{kw} {ten_sp.upper()}"]
    s = loi.lstrip()
    cau = kw[:1] + kw[1:].lower()
    if _bo_dau(s).startswith(k):  # lời viết IN HOA cả cụm / thiếu dấu phẩy -> 'Thủ đoạn tinh vi, đạm cá...'
        sau = s[len(kw):]
        s = cau + (sau if sau[:1] in ",.!?:" else "," + (sau if sau[:1] == " " else " " + sau))
    else:
        j = min([x for x in (s.find(","), s.find(".")) if x > 0] or [0])
        dau = s[:j]
        if j and len(dau.split()) <= 4 and _bo_dau(ten_sp)[:6] not in _bo_dau(dau):
            s = cau + s[j:]  # câu giật AI tự đặt / viết sai -> thay bằng từ của bác
        else:
            s = f"{cau}, {s[:1].lower()}{s[1:]}"
    return tieu_de, s


_CLAUDE_HONG = []  # lỗi tài khoản Claude trong lần chạy này (hết tiền / sai key)


def _loi_tai_khoan(e) -> bool:
    t = str(e).lower()
    return any(k in t for k in ("credit balance", "billing", "authentication", "invalid x-api-key", "permission"))


def _du_phong(settings) -> str:
    """Mức AI dự phòng khi Claude hết tiền: Gemini (miễn phí) nếu đã có key."""
    from core.config import ai_key
    m = settings.get("ai_model") or ""
    if m in MODELS and ai_key(settings, m):
        return m
    return next((k for k in MODELS if ai_key(settings, k)), "")


def viet(sp_key: str, tham_khao: list, settings: dict, model: str = "", y_tuong: str = "",
         phong_cach: dict = None, them: str = "") -> dict:
    """Trả về {'tieu_de': '3 dòng\\n', 'loi': '...'}.
    phong_cach: phong cách mẫu đã học (core/mau.py) -> viết theo phong cách đó thay cho công thức mặc định."""
    sp = SAN_PHAM[sp_key]
    if not (sp.get("thong_tin") or "").strip():
        raise ValueError(f"Chưa có thông tin sản phẩm {sp['ten']}: điền ở mục 'Thông tin sản phẩm' trước khi viết kịch bản")
    from core.config import EDIT_CLAUDE, edit_model
    model = model or edit_model(settings)
    if model == NO_AI or (model not in MODELS and model not in EDIT_CLAUDE):
        return mau_khong_ai(sp_key)
    mau = "\n\n".join(f"--- Kịch bản tham khảo {i + 1} ---\n{t}" for i, t in enumerate(tham_khao[:6] if tham_khao else []))
    if phong_cach and (phong_cach.get("cach_viet") or tham_khao):
        n = phong_cach.get("chu_tb") or 130
        cong_thuc = (f"Viết theo PHONG CÁCH MẪU '{phong_cach.get('ten', '')}' (các kịch bản mẫu bên dưới là của "
                     f"chính phong cách này). Độ dài khoảng {int(n * 0.85)}-{int(n * 1.1)} chữ.\n"
                     f"Đặc điểm phong cách:\n{phong_cach.get('mo_ta', '')}\nQuy tắc viết lời:\n"
                     f"{phong_cach.get('cach_viet', '')}\n{AN_TOAN}")
    else:
        cong_thuc = CONG_THUC
    ds_kw = tu_khoa(settings)
    kw = _chon_tu_mo(ds_kw) if ds_kw else ""
    if kw:
        khac = [t for t in ds_kw if t != kw]
        random.shuffle(khac)
        them = (them or "") + (
            f"\n\nTỪ GIẬT BẮT BUỘC CHO BẢN NÀY: '{kw}'. Dòng 1 tiêu đề và câu đầu tiên của lời đọc phải BẮT ĐẦU ĐÚNG "
            f"NGUYÊN VĂN cụm '{kw}' (đúng từng chữ, đúng dấu, không đổi thành từ gần giống), rồi tới tên sản phẩm. "
            f"Chỉ dùng từ giật lấy từ danh sách của chủ kênh, KHÔNG tự nghĩ từ giật khác. Dòng 2-3 tiêu đề và thân bài "
            f"viết MỚI, có thể dùng thêm 1-2 cụm khác trong danh sách cho hợp ý: {', '.join(khac[:10])}. "
            "Không lặp lại y nguyên các câu quen thuộc của các bản trước (vd 'quá rẻ còn chưa bằng bữa sáng', "
            "'ai săn trước được trước'): đổi cách nói, đổi góc dẫn.")
    prompt = (f"{cong_thuc}\n\nSẢN PHẨM: {sp['ten']} ({sp['quy_cach']})\nTHÔNG TIN: {sp['thong_tin']}\n"
              + (f"\nÝ TƯỞNG / ƯU ĐÃI ĐỢT NÀY: {y_tuong}\n" if y_tuong else "")
              + ("\nCác kịch bản dưới đây của kênh khác (khác ngành, chép tự động nên có thể sai chính tả). "
                 "Học cách giật tít, nhịp câu, cách dẫn dắt, KHÔNG chép nguyên câu, KHÔNG lấy sản phẩm của họ:\n"
                 + mau if mau else "")
              + (them or "")
              + "\n\nViết 1 kịch bản mới cho sản phẩm trên.")
    if model in EDIT_CLAUDE and _CLAUDE_HONG:
        model = _du_phong(settings) or model
    try:
        r = _goi_ai(prompt, settings, model)
    except Exception as e:
        du = _du_phong(settings) if model in EDIT_CLAUDE and _loi_tai_khoan(e) else ""
        if not du:
            raise
        _CLAUDE_HONG.append(str(e)[:200])  # hết tiền / sai key Claude: các video sau dùng luôn Gemini, khỏi gọi lại
        model = du
        r = _goi_ai(prompt, settings, model)
    # Soát lại: bỏ công dụng / con số / ưu đãi không có trong thông tin (AI hay chép theo video mẫu)
    try:
        r = _goi_ai(f"THÔNG TIN SẢN PHẨM {sp['ten']} ({sp['quy_cach']}): {sp['thong_tin']}\n"
                    f"ƯU ĐÃI ĐỢT NÀY: {y_tuong or '(không có)'}\n\nKỊCH BẢN:\nTiêu đề: {' / '.join(r.get('tieu_de', []))}\n"
                    f"Lời: {r['loi']}\n\nSoát kịch bản: câu nào nêu công dụng, thành phần, con số hoặc ưu đãi KHÔNG có "
                    "trong THÔNG TIN / ƯU ĐÃI ở trên thì sửa cho đúng hoặc bỏ đi (thay bằng ý có trong thông tin). "
                    "ĐƯỢC GIỮ các câu chung về giá của kênh: giảm giá, giá tốt hôm nay, tụt tận đáy, miễn phí ship toàn "
                    "quốc, nhận hàng ưng thì thanh toán. Chỉ sửa những câu sai, còn lại giữ NGUYÊN chữ (câu mở, giọng văn, "
                    "câu chốt, độ dài). Sửa lỗi chính tả, dấu tiếng Việt (vd KÍNH HOÀNG -> KINH HOÀNG, CHẤN ĐÔNG -> "
                    "CHẤN ĐỘNG). Số đọc viết bằng chữ. Tiêu đề 3 dòng, mỗi dòng tối đa 32 ký tự. "
                    + (f"GIỮ NGUYÊN cụm từ giật '{kw}' ở đầu tiêu đề và đầu lời (đó là từ chủ kênh chọn, không phải lỗi "
                       "chính tả). " if kw else "")
                    + "Trả lại tiêu đề và lời đã sửa.",
                    settings, model)
    except Exception:
        pass
    tieu_de = [ln.strip().upper() for ln in r.get("tieu_de", []) if ln.strip()][:3]
    loi = r["loi"].strip()
    if kw:
        tieu_de, loi = _ep_tu_mo(tieu_de, loi, kw, sp["ten"])
    return {"tieu_de": "\n".join(tieu_de), "loi": loi}


def mau_khong_ai(sp_key: str) -> dict:
    """Không có AI: ghép theo công thức (đổi từ giật ngẫu nhiên)."""
    sp = SAN_PHAM[sp_key]
    giat = random.choice(["Chấn động", "Rúng động", "Giật mình", "Hoang mang dư luận", "Bê bối"])
    ten = sp["ten"]
    loi = (f"{giat} vụ giá {ten} giảm giá cắm đầu tận đáy, cộng miễn phí ship toàn quốc. "
           f"Nhiều bà con không tin nổi, ngày thường không có giá này, hôm nay đại lý xả kho lâu lâu mới có một lần. "
           f"{sp['thong_tin']} "
           f"Ai nhanh tay đặt ngay tại video này được miễn phí vận chuyển. "
           f"Bà con mua được giá bao nhiêu để lại bình luận cho mọi người cùng tham khảo ý kiến nhé.")
    tieu_de = f"{giat} vụ {ten}\nGiảm giá cắm đầu tận đáy\nCộng miễn phí ship toàn quốc".upper()
    return {"tieu_de": tieu_de, "loi": loi}
