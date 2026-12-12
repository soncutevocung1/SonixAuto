"""Hướng dẫn nhanh cho người dùng mới / máy vừa cập nhật: từng bước, có Quay lại · Tiếp · Bỏ qua.

Tự hiện 1 lần khi S["huong_dan_da_xem"] khác HD_VER (đổi HD_VER khi có khu mới để máy cũ được xem lại).
Nút "Hướng dẫn dùng app" ở Trang chủ mở lại bất cứ lúc nào.
"""
import streamlit as st

from .config import save_settings

HD_VER = "2026-12-kho"

# (biểu tượng, màu, tiêu đề, [việc cần làm], [điểm chú ý])
STEPS = [
    ("👋", "#10b981", "Chào mừng bác đến Sonix Auto",
     ["Sonix Auto giúp bác dựng video, đăng TikTok, Facebook, Shopee, YouTube theo lịch, không phải ngồi canh.",
      "Mỗi khu ở Trang chủ là một việc. Bấm vào thẻ khu để vào làm, nhấn Esc hoặc nút Trang chủ để quay ra."],
     ["Hướng dẫn này chỉ mất khoảng 2 phút. Bác có thể bấm Bỏ qua và mở lại bằng nút Hướng dẫn ở Trang chủ."]),
    ("▶️", "#16a34a", "Bật bộ đăng tự động",
     ["Bấm Bật bộ đăng ở góc trên. Bộ đăng là phần chạy ngầm, tới giờ thì tự đăng video.",
      "Bật Tự bật khi mở máy để mở máy là app tự chạy."],
     ["Bộ đăng tắt thì không có video nào được đăng.",
      "Sau mỗi lần cập nhật app, bác Tắt rồi Bật bộ đăng lại để dùng bản mới."]),
    ("📁", "#0ea5e9", "Thư mục video",
     ["App tự tạo thư mục gốc (ví dụ D:\\SONIX_UP_VIDEO) và thư mục con cho từng kênh, tài khoản.",
      "Mỗi tài khoản có: CHƯA UP (bỏ video vào đây), ĐÃ UP, VIDEO LỖI."],
     ["Đổi thư mục gốc ở Ban quản lý vườn → Cài đặt.", "Không đổi tên các thư mục app đã tạo."]),
    ("🎵", "#ec4899", "Vườn TikTok",
     ["Tab Kênh: thêm kênh và đăng nhập TikTok một lần.",
      "Bỏ video vào CHƯA UP → tab Duyệt: AI viết mô tả, hashtag → bác xem lại và Xác nhận → Hàng chờ đăng theo giờ."],
     ["Video chỉ đăng sau khi bác xác nhận ở tab Duyệt.", "Gắn giỏ hàng: chọn sản phẩm ở tab Kênh & sản phẩm."]),
    ("📘", "#1877f2", "Vườn Facebook",
     ["Thêm nick Facebook và đăng nhập một lần trong app (không dùng Chrome thường).",
      "Mỗi nick và Trang có các tab: Tổng quan, Đăng bài, Tin nhắn, Reels, Thông báo, Quản lý nhóm."],
     ["Trang có mã kết nối thì đăng bằng mã, không có thì app dùng nick quản lý Trang.",
      "Đăng nhóm có giới hạn mỗi ngày để tránh bị Facebook chặn."]),
    ("🛍️", "#f97316", "Vườn Shopee và Vườn YouTube",
     ["Tab Tài khoản & cài đặt: thêm tài khoản, đăng nhập một lần.",
      "Đăng video → Duyệt & xác nhận → app tải lên và hẹn giờ ngay trên kênh. Tới giờ kênh tự đăng, tắt máy vẫn đăng."],
     ["Shopee hẹn trước tối đa 7 ngày, YouTube 3 ngày. Mở máy mỗi ngày vài phút để app hẹn tiếp.",
      "YouTube cần xác minh số điện thoại thì mới tải được nhiều video mỗi ngày.",
      "Máy tắt lâu, app tự dời lịch để ngày nào cũng có 1 video."]),
    ("🎬", "#7c3aed", "Xưởng Dựng video",
     ["Chọn kênh, chủ đề, giọng đọc → app dựng video CapCut, lồng tiếng, xuất thẳng vào thư mục kênh.",
      "Tab Tự động: đặt giờ để app tự dựng mỗi ngày."],
     ["Cần CapCut trên máy và khóa AI (Gemini/Claude) trong Cài đặt."]),
    ("🔁", "#0891b2", "Xưởng Reup",
     ["Tìm video Douyin dễ lên xu hướng → dịch, lồng tiếng Việt, che phụ đề gốc.",
      "Video xong tải về thư mục REUP DOUYIN. Chọn đặt tên theo tên app tự đặt hoặc số thứ tự 1, 2, 3."],
     ["Xem lại bản dịch trước khi đăng.", "Video Reup dùng luôn được trong Kho video."]),
    ("📦", "#0d9488", "Kho video",
     ["Một video đăng được nhiều nơi: tích video → chọn Shopee, YouTube, Trang, nick → Đưa vào hàng chờ.",
      "Bảng hiện mỗi video đã lên những đâu: ⏳ đang chờ · ✅ đã đăng · ❌ lỗi."],
     ["Không chép file, không tốn thêm dung lượng.",
      "Đăng xong hết mọi nơi thì video tự chuyển sang ĐÃ ĐĂNG HẾT."]),
    ("🧰", "#475569", "Ban quản lý vườn",
     ["Cài đặt: khóa AI, thư mục gốc, Telegram để nhận báo cáo đăng bài về điện thoại.",
      "Nhật ký và Báo lỗi Admin: gửi lỗi kèm ảnh để được sửa nhanh."],
     ["Thiếu khóa AI thì app không tự viết mô tả, hashtag."]),
    ("✅", "#22c55e", "Xong rồi, bắt đầu thôi!",
     ["Trang chủ có biểu đồ và bảng Tiến độ từng phần: xem phần nào đang chạy tốt, phần nào có lỗi.",
      "Việc trong ngày nhắc bác những gì cần làm hôm nay."],
     ["Cần xem lại hướng dẫn: bấm nút Hướng dẫn dùng app ở Trang chủ."]),
]


def mo():
    st.session_state["hd_open"], st.session_state["hd_buoc"] = True, 0


def _xong(S):
    S["huong_dan_da_xem"] = HD_VER
    save_settings(S)
    st.session_state["hd_open"] = False
    st.rerun()


@st.dialog("HƯỚNG DẪN DÙNG SONIX AUTO", width="large", dismissible=False)
def _hop(S):
    i = max(0, min(st.session_state.get("hd_buoc", 0), len(STEPS) - 1))
    ic, mau, ten, lam, chu_y = STEPS[i]
    cham = "".join(f'<i style="background:{mau if k <= i else "var(--sx-line,#cbd5e1)"}"></i>' for k in range(len(STEPS)))
    li = lambda xs: "".join(f"<li>{x}</li>" for x in xs)  # noqa: E731
    st.markdown(f"""<style>.hd-b{{border-radius:18px;padding:16px 18px;color:#fff;background:linear-gradient(135deg,{mau},{mau}cc);
display:flex;gap:14px;align-items:center}}.hd-b .ic{{font-size:34px;width:56px;height:56px;border-radius:16px;
background:rgba(255,255,255,.25);display:grid;place-items:center;flex:0 0 56px}}.hd-b .s{{font-size:12px;font-weight:700;opacity:.9}}
.hd-b .t{{font:800 20px Montserrat,sans-serif;text-transform:uppercase}}.hd-dots{{display:flex;gap:5px;margin:10px 0 4px}}
.hd-dots i{{flex:1;height:6px;border-radius:99px}}.hd-k{{font-weight:800;margin:12px 0 4px}}.hd-l{{margin:0;padding-left:20px;line-height:1.55}}
.hd-cy{{border-left:4px solid #f59e0b;background:rgba(245,158,11,.10);border-radius:10px;padding:8px 12px;margin-top:8px}}</style>
<div class="hd-b"><div class="ic">{ic}</div><div><div class="s">BƯỚC {i + 1}/{len(STEPS)}</div><div class="t">{ten}</div></div></div>
<div class="hd-dots">{cham}</div>
<div class="hd-k">Làm thế nào</div><ul class="hd-l">{li(lam)}</ul>
<div class="hd-cy"><div class="hd-k" style="margin-top:0">⚠️ Chú ý</div><ul class="hd-l">{li(chu_y)}</ul></div>""",
                unsafe_allow_html=True)
    st.write("")
    c = st.columns([1.2, 1.2, 1, 1.4])
    if c[0].button("Quay lại", icon=":material/arrow_back:", disabled=i == 0, width="stretch", key="hd_lui"):
        st.session_state["hd_buoc"] = i - 1
        st.rerun(scope="fragment")
    if c[1].button("Bỏ qua", icon=":material/close:", width="stretch", key="hd_bo"):
        _xong(S)
    if i < len(STEPS) - 1:
        if c[3].button("Tiếp", icon=":material/arrow_forward:", type="primary", width="stretch", key="hd_tiep"):
            st.session_state["hd_buoc"] = i + 1
            st.rerun(scope="fragment")
    elif c[3].button("Bắt đầu dùng", icon=":material/check:", type="primary", width="stretch", key="hd_het"):
        _xong(S)


def hien(S):
    """Gọi ở Trang chủ: tự mở cho người dùng mới / máy vừa cập nhật, hoặc khi bấm nút Hướng dẫn."""
    if "hd_open" not in st.session_state:
        st.session_state["hd_open"] = S.get("huong_dan_da_xem") != HD_VER
        st.session_state["hd_buoc"] = 0
    if st.session_state.get("hd_open"):
        _hop(S)
