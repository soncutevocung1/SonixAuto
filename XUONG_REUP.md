# Xưởng Reup: quy trình và ghi chú lỗi

Xưởng Reup lấy video Douyin, dịch sang tiếng Việt, lồng tiếng, chèn phụ đề và che chữ Trung, rồi xuất ra file MP4.
Code nằm ở: `core/douyin.py` (Douyin), `core/reup.py` (xử lý video), `core/reup_viec.py` (việc chạy nền),
`core/reup_ui.py` (giao diện).

## Quy trình

1. **Tìm video** (tab Tìm video)
   - Gõ từ khóa tiếng Việt, chọn số video, độ dài tối đa và **khung hình**: Tất cả, Dọc 9:16 hoặc Ngang 16:9.
   - Tool dịch từ khóa sang tiếng Trung, mở Douyin trong một cửa sổ Chrome đặt ngoài màn hình (chạy ẩn), gom
     video rồi chấm điểm.
   - Điểm 100 = tương tác 50 + hợp ngách nông nghiệp 30 + dễ làm lại 20.
   - Bấm nút **Chọn** dưới mỗi video (nút sáng lên "✓ Đã chọn"), rồi bấm **Làm N video đã chọn**. Video được đưa
     vào tab Tiến trình và máy bắt đầu làm luôn. Máy đang bận thì video xếp hàng, nên chọn thêm lúc nào cũng được.
   - Video đã đưa vào Tiến trình hoặc đã xong **không hiện trong kết quả nữa**, video mới lấp chỗ.
   - Video bác đã làm ở chỗ khác: bấm **Đánh dấu đã làm** dưới thẻ, video bị ẩn, các lần tìm sau cũng không hiện.
     Danh sách lưu ở `data/reup/da_lam.json`.
   - Nút **Hiện N video đã làm** (to, xanh khi bật) để xem lại các video bị ẩn. Video tự đánh dấu có nút
     **Bỏ dấu đã làm** để hiện lại. Thẻ xếp theo hàng 6 video, thẻ nào cũng cao bằng nhau.
   - Không có tài khoản Douyin: dán link `v.douyin.com/...` vào ô bên phải.
2. **Tiến trình** (tên cũ: Hàng làm)
   - Mặc định: dịch xong, mỗi video dừng ở trạng thái "Chờ bác xem & duyệt".
     - Bấm **Duyệt sub** để mở bảng sửa, có video gốc bên cạnh để đối chiếu, rồi bấm **Lồng tiếng & xuất**.
     - Bấm **Xuất luôn** nếu không cần sửa. Nút cam **Lồng tiếng & xuất N video đã dịch** xuất tất cả video đang chờ duyệt một lần.
     - Nếu chia câu sai thì bấm **Làm lại từ đầu**.
   - Nút **Không cần duyệt sub: ĐANG TẮT / ĐANG BẬT** (khung nét đứt khi tắt, xanh khi bật) chỉ cần bật 1 lần. Từ đó video nào đưa vào tiến trình, app
     làm thẳng tới xong. Lúc bật, các video đang chờ duyệt cũng được làm luôn.
   - Tắt app giữa chừng: video đang làm trở về "Chờ làm".
3. **Lồng tiếng và xuất**
   - Giọng dùng chung với Xưởng Dựng Phim: Vbee, ElevenLabs, Giọng của tôi (OmniVoice), Miễn phí.
   - Giọng đang chọn lỗi thì video đó chuyển sang giọng miễn phí. Câu nào vẫn lỗi thì bỏ giọng câu đó nhưng giữ
     phụ đề.
4. **Video xong**
   - Mỗi hàng có 6 video. Mỗi video có nút **Tải xuống**; có nút **Tải hết về** để tải tất cả.
   - Video được chép vào `<thư mục gốc>\REUP DOUYIN`; trên máy anh Sơn là `D:\SONIX_UP_VIDEO\REUP DOUYIN`.
   - Nút **Xong tự tải về: ĐANG BẬT / ĐANG TẮT** (mặc định bật): video làm xong tự chép vào thư mục đó.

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
| Chữ "Gốc: ..." lọt ra phía trên các thẻ kết quả | Mô tả gốc có dấu xuống dòng làm vỡ khung HTML | Bỏ dấu xuống dòng trong phần mô tả hiện khi đưa chuột lên thẻ |
| Đánh dấu đã làm xong các thẻ lệch hàng, lộn xộn | Mỗi cột xếp thẻ riêng, thẻ có nút đánh dấu cao hơn thẻ không có | Mỗi hàng 6 thẻ dựng chung một lần; thẻ nào cũng có đủ 3 hàng nút |
| Đang làm 3 video thì không chọn thêm được | Nút bị khóa khi máy đang chạy | Video chọn thêm được xếp hàng, máy làm tiếp sau video đang chạy |
| Nghe tiếng trên video tiếng Việt bị treo vài phút | Ép ngôn ngữ là tiếng Trung | Để bộ nghe tự nhận ngôn ngữ (khoảng 5 giây) |

**Lưu ý:** video dịch trước bản sửa này vẫn giữ bản dịch cũ. Bấm **Duyệt sub** rồi bấm **Làm lại từ đầu** để
nghe, chia câu và dịch lại theo cách mới.

## Còn phải theo dõi

- Câu kêu gọi theo dõi kênh gốc ("关注我...") được AI để trống, nên không đọc. Đây là cố ý, vì không nên đọc lời
  mời theo dõi kênh Trung Quốc.
- Bộ nghe tiếng vẫn có thể viết sai chữ đồng âm mới, ví dụ "番茄节的秘密" thành "bí mật mấu cà chua". Nên đọc
  lướt bản dịch trước khi duyệt.
- Máy Sơn đi làm chạy bằng CPU: mỗi video 1 phút mất khoảng 3-5 phút.
