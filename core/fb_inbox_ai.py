"""Gợi ý trả lời tin nhắn Facebook. AI chỉ HỎI NHU CẦU khách, tuyệt đối không nói giá, liều lượng, hiệu quả."""
from . import caption

SCHEMA = {"type": "object", "properties": {"tra_loi": {"type": "string"}}, "required": ["tra_loi"],
          "additionalProperties": False}

SYSTEM = ("Bạn là người bán phân bón, thuốc BVTV ở Việt Nam, nhắn tin Messenger giọng miền Nam, xưng «em», gọi khách «bác». "
          "Chỉ làm 1 việc: chào ngắn và HỎI NHU CẦU của khách (trồng cây gì, diện tích, đang gặp vấn đề gì). "
          "TUYỆT ĐỐI KHÔNG báo giá, không nói liều lượng, không hứa công dụng hay hiệu quả, không so sánh, không hẹn giờ. "
          "Tối đa 2 câu, tự nhiên, không emoji, không hashtag, không từ ngữ quảng cáo quá đà.")

MAU = ["Dạ em chào bác, bác đang quan tâm loại phân bón nào ạ? Bác trồng cây gì để em tư vấn cho đúng nha.",
       "Dạ chào bác, bác cần em hỗ trợ gì ạ? Bác cho em hỏi bác đang trồng cây gì và vườn đang gặp vấn đề gì không ạ?"]


def goi_y(settings, ten_khach, doan_chat, model="") -> tuple:
    """(nội dung gợi ý, ghi chú). Không có AI thì dùng câu mẫu."""
    from .config import NO_AI
    import random
    if not model or model == NO_AI:
        return random.choice(MAU), "Câu mẫu (chưa chọn AI)"
    from . import analyze
    prompt = (f"Khách tên «{ten_khach}». Nội dung cuộc trò chuyện (mới nhất ở cuối, có thể lẫn chữ giao diện Facebook): «{doan_chat[-2500:]}». "
              "Viết 1 tin trả lời để hỏi nhu cầu khách, không lặp lại câu đã hỏi.")
    content = [{"type": "text", "text": prompt}]
    try:
        if model.startswith("gemini"):
            r = analyze._gemini(content, SCHEMA, settings, model, system=SYSTEM)
        else:
            r = analyze._claude(content, SCHEMA, settings, model, system=SYSTEM)
        txt = (r.get("tra_loi") or "").strip()
    except Exception as e:
        return random.choice(MAU), f"AI lỗi ({str(e)[:80]}), dùng câu mẫu"
    bad = caption.check_policy(txt)
    if bad:
        return random.choice(MAU), "AI viết từ dễ vi phạm (" + ", ".join(bad) + "), đã thay bằng câu mẫu"
    return txt, "AI gợi ý, bác sửa lại nếu cần"
