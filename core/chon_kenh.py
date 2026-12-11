"""Ô chọn kênh dạng nút màu (pills), dùng chung mọi nơi chọn kênh: Edit Video, Tự động dựng, Tự động đăng."""
import streamlit as st


def chon_kenh(label: str, kenhs: list, nho: str, key: str, them=None, trong: str = "", help=None, cot=None) -> str:
    """Hàng nút kênh, bấm 1 kênh để chọn (bấm lại để bỏ chọn). nho: kênh đang nhớ, chọn sẵn lần đầu.
    them(kênh) -> chữ thêm sau tên (vd '✔ đã có lệnh'). trong: nhắc khi chưa chọn kênh nào. Trả về '' nếu chưa chọn."""
    cot = cot or st
    if key in st.session_state and st.session_state[key] not in kenhs:
        del st.session_state[key]  # kênh đã xoá / đổi tên
    if key not in st.session_state and nho in kenhs:
        st.session_state[key] = nho
    if not kenhs:
        cot.info("Chưa có kênh nào: thêm kênh ở tab Kênh & sản phẩm.")
        return ""
    v = cot.pills(label, kenhs, key=key, help=help,
                  format_func=lambda x: f"{x}  {them(x)}".rstrip() if them else x)
    if not v and trong:
        cot.caption(trong)
    return v or ""
