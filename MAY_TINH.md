# Máy tính của anh Sơn (đọc trước khi làm việc trên máy)

Anh Sơn gọi 2 máy bằng **tên thường gọi**, không nhớ tên gốc. Khi anh nói tên thường gọi, hiểu ngay là máy nào:

| Tên thường gọi | Tên gốc (Windows / Desktop Commander) | Cấu hình | Ghi chú |
|---|---|---|---|
| **Sơn ở nhà** | `DESKTOP-D0VNNOR` | Card NVIDIA RTX 3050 6 GB, RAM 16 GB, i5-12400F | Máy chính. Có bộ giọng OmniVoice (`D:\OmniVoice`, giọng anh Sơn). App ở `D:\Sonix Auto`. |
| **Sơn đi làm** | `DESKTOP-N1VK96B` | Card AMD RX 580 (không chạy được OmniVoice, chỉ CPU) | App Sonix Auto. Giọng của tôi không chạy được ở đây → app tự dùng Vbee / giọng miễn phí. |

- Anh nói "máy ở nhà", "Sơn ở nhà" = `DESKTOP-D0VNNOR`. Nói "máy đi làm", "Sơn đi làm", "máy công ty" = `DESKTOP-N1VK96B`.
- Đổi tên máy thẳng trên Windows anh đã thử nhưng không được, nên dùng bảng này thay. Không tự đổi tên máy.
- Trả lời anh thì dùng tên thường gọi (có thể kèm tên gốc trong ngoặc khi cần rõ).
- Mã thiết bị (device ID) xem bằng `list_devices` của Desktop Commander; không ghi vào file này (kho code công khai).

## Kênh cập nhật app

- Bản thử mới nhất (gồm phần Facebook + Edit video) nằm ở nhánh `claude/compassionate-davinci-50uo92`.
  Máy **Sơn ở nhà** đang để kênh cập nhật này. Bản chính thức (`main`) chỉ lên khi anh Sơn xác nhận "phát hành".
- 2 phiên Claude chạy song song: phiên "Up Facebook" lo phần Facebook, phiên "Sonix Up Video" lo phần Edit video.
  Cả 2 cùng đẩy vào nhánh trên: **luôn `git pull --rebase` trước khi đẩy**, chỉ sửa phần của mình, chạy
  `tao_manifest.py` trên nhánh đã có đủ commit của cả 2 bên trước khi ra bản.

## Đưa bản mới nhất sang máy Sơn đi làm

Cần máy **Sơn đi làm** bật Desktop Commander (hiện Online) nếu làm từ phiên trên mây; hoặc mở Claude Code ngay trên máy đó.

1. Chuyển kênh cập nhật sang nhánh thử (chạy trong thư mục app, thường `D:\Sonix Auto`, đổi đúng ổ của máy):
   ```
   python\python.exe -X utf8 -c "from core.config import load_settings, save_settings; S=load_settings(); S['update_channel']='claude/compassionate-davinci-50uo92'; save_settings(S); print('ok')"
   ```
2. Mở app → **Cài đặt → Cập nhật → Kiểm tra cập nhật → Tải và cập nhật ngay**. App tự chờ video đang đăng xong rồi khởi động lại.
3. Kiểm tra: file `VERSION` trong thư mục app phải bằng bản mới nhất của nhánh.
