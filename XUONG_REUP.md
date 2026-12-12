# Xưởng Reup: quy trình và ghi chú lỗi

Xưởng Reup lấy video Douyin, dịch sang tiếng Việt, lồng tiếng, chèn phụ đề và che chữ Trung, rồi xuất ra file MP4.
Code nằm ở: `core/douyin.py` (Douyin), `core/reup.py` (xử lý video), `core/reup_viec.py` (việc chạy nền),
`core/reup_ui.py` (giao diện).

## Quy trình

1. **Tìm video** (tab Tìm video)
   - Gõ từ khóa tiếng Việt. Tool dịch sang tiếng Trung, mở Douyin trong một cửa sổ Chrome đặt ngoài màn hình
     (chạy ẩn), gom video rồi chấm điểm.
   - Điểm 100 = tương tác 50 + hợp ngách nông nghiệp 30 + dễ làm lại 20.
   - Video đã đưa vào hàng làm hoặc đã làm xong **không hiện trong kết quả nữa**. Tool tìm dư ra để video mới
     lấp chỗ trống. Muốn xem lại thì bật nút "Hiện N video đã chọn / đã làm trước đó".
   - Không có tài khoản Douyin: dán link `v.douyin.com/...` vào ô bên phải.
2. **Hàng làm**: chọn chế độ duyệt ở đầu tab.
   - **Xem & sửa bản dịch trước** (mặc định): mỗi video được tải, dò chữ, nghe, dịch xong thì dừng ở trạng thái
     "Chờ bác xem & duyệt".
     - Bấm **Duyệt & xuất** nếu bản dịch ổn.
     - Bấm **Xem & sửa** để mở bảng sửa, có video gốc bên cạnh để đối chiếu, rồi bấm "Lưu & duyệt, xuất video".
     - Bấm **Duyệt hết & xuất** để duyệt tất cả video đang chờ một lần.
   - **Tự duyệt, làm thẳng tới xong**: dịch xong tool lồng tiếng và xuất luôn, không chờ bác.
   - Máy đang bận vẫn bấm được: video chuyển sang "Đã xếp hàng" / "Đã duyệt", máy làm xong video đang chạy
     thì tự làm tiếp. Chế độ duyệt đổi giữa chừng thì áp dụng ngay cho video kế tiếp.
   - Tắt app giữa chừng: video đang làm trở về "Chờ làm", video đã duyệt trở về "Chờ duyệt".
3. **Lồng tiếng và xuất**
   - Giọng dùng chung với Xưởng Dựng Phim: Vbee, ElevenLabs, Giọng của tôi (OmniVoice), Miễn phí.
   - Giọng đang chọn lỗi thì video đó chuyển sang giọng miễn phí. Câu nào vẫn lỗi thì bỏ giọng câu đó nhưng giữ
     phụ đề.
4. **Video xong**: file MP4 nằm trong `data/reup/ket_qua`.

## Lỗi đã gặp và cách sửa

| Lỗi | Nguyên nhân | Đã sửa |
|---|---|---|
| Tìm ở chế độ chạy ngầm hoàn toàn (headless) lần nào cũng bị Douyin bắt mã xác nhận | Douyin chặn Chrome không có cửa sổ | Mở Chrome thật nhưng đặt cửa sổ ngoài màn hình. Bị chặn thì chờ 20 giây thử lại, vẫn bị thì nhờ bác bấm Đăng nhập Douyin để kéo mảnh ghép |
| Một từ khóa không ra video làm mất hết kết quả (mất 32 video) | Lỗi một từ khóa làm hỏng cả lượt | Từ khóa lỗi thì bỏ qua, giữ kết quả các từ khóa khác |
| Nút Xem không mở được | Link Douyin không mở được trong cửa sổ app | Tải video về rồi phát ngay trong app |
| Video không có lời nói (chỉ có nhạc và chữ tiêu đề) bị dịch thành 1 câu dài 48 giây từ dòng tiêu đề đứng yên | Lấy nhầm dòng chữ đứng yên làm lời thoại | Chỉ lấy dòng chữ có nội dung thay đổi (ít nhất 3 câu khác nhau). Không có thì báo rõ "video không có lời nói", không làm bừa |
| Một video 37 giây bị chia vụn 27 câu, mỗi câu chưa tới 1 giây | Bộ nghe tiếng ngắt theo từng hơi | Gộp các câu ngắn liền nhau (tối đa 5,5 giây). Không gộp qua ý mới (第一, 第二, 然后...) hay sau dấu chấm câu |
| "对水30斤" dịch thành "Pha 15 **ký** nước" | AI đổi cân Trung Quốc ra ký nhưng quên nước tính bằng lít | Thêm luật: nước đổi ra lít ("pha 15 lít nước") |
| "牙虫红蜘猪" dịch thành "Sâu, nhện đỏ, **bọ trĩ**" (tự thêm bọ trĩ) | Bộ nghe tiếng viết sai chữ đồng âm (牙虫 = 蚜虫 rệp, 红蜘猪 = 红蜘蛛 nhện đỏ); AI đoán thêm | Thêm danh sách chữ đồng âm hay sai vào lệnh dịch; cấm thêm sâu bệnh không có trong câu gốc |
| Vbee hết lượt ký tự; giọng miễn phí thỉnh thoảng không trả tiếng | Lỗi phía dịch vụ | Tự chuyển giọng; câu lỗi thì giữ phụ đề, không hỏng cả video |
| Nghe tiếng trên video tiếng Việt bị treo vài phút | Ép ngôn ngữ là tiếng Trung | Để bộ nghe tự nhận ngôn ngữ (khoảng 5 giây) |

**Lưu ý:** video dịch trước bản sửa này vẫn giữ bản dịch cũ. Mở **Xem & sửa** rồi bấm **Làm lại từ đầu** để
nghe, chia câu và dịch lại theo cách mới.

## Còn phải theo dõi

- Câu kêu gọi theo dõi kênh gốc ("关注我...") được AI để trống, nên không đọc. Đây là cố ý, vì không nên đọc lời
  mời theo dõi kênh Trung Quốc.
- Bộ nghe tiếng vẫn có thể viết sai chữ đồng âm mới, ví dụ "番茄节的秘密" thành "bí mật mấu cà chua". Nên đọc
  lướt bản dịch trước khi duyệt.
- Máy Sơn đi làm chạy bằng CPU: mỗi video 1 phút mất khoảng 3-5 phút.
