# Autopost TikTok

App Windows dùng Chrome để đăng video TikTok. Cài Python 3.10 trở lên và Google Chrome, rồi chạy trong thư mục Autopost.

```powershell
python -m pip install -r requirements.txt
python app.py
```

Lần đầu mở Chrome, Selenium Manager có thể tải ChromeDriver tương thích qua Internet.
Nếu Selenium Manager tải lỗi, đặt ChromeDriver cùng phiên bản chính với Chrome tại `%LOCALAPPDATA%\AutopostTikTok\chromedriver.exe`. Nếu Chrome tự cập nhật sang phiên bản chính mới, cập nhật driver tại đường dẫn đó hoặc bỏ tệp để Selenium Manager tự chọn lại.

1. Chọn **TikTok** ở thanh bên. Chọn tài khoản trong bảng hoặc bấm **Thêm tài khoản**.
2. Bấm **Start**. App mở profile Chrome riêng và dùng phiên TikTok đã lưu. Nếu chưa có phiên, đăng nhập hoặc xác minh trong Chrome rồi bấm **Start** lần nữa. Bạn có thể dùng **Thông tin tự đăng nhập…** để lưu email hoặc tên đăng nhập và mật khẩu trong Windows Credential Manager.
3. Bấm **Tạo bài** để chọn video và nhập mô tả hoặc hashtag nếu cần. Chọn **Đăng ngay** hoặc **Hẹn giờ** theo định dạng `DD/MM/YYYY HH:MM` (giờ Việt Nam, UTC+7).
4. Trong **Hàng đợi**, chọn bài để xem chi tiết, sửa hoặc hủy bài đang chờ. Bài lỗi trước khi gửi có thể thử lại qua **Sửa / thử lại**.

Mỗi tài khoản có hàng đợi riêng. Có thể bấm **Start** cho nhiều tài khoản. App xử lý từng bài lần lượt bằng profile tương ứng và tự đóng Chrome khi rảnh. Dùng **Dừng** để tạm dừng lịch của tài khoản đang chọn. Lịch và profile từ bản cũ thuộc **TikTok mặc định**. Bấm **Start** cho tài khoản đó để tiếp tục lịch sau khi nâng cấp.

**Xóa tài khoản** dừng lịch và ẩn tài khoản khỏi danh sách. Để lấy lại lịch và profile, bật **Hiện tài khoản đã xóa**, chọn tài khoản rồi bấm **Khôi phục**. Thanh bên có mục Fanpage, YouTube, Instagram và Threads dành cho các tích hợp tiếp theo.

Lịch do Autopost thực thi. Giữ app chạy và máy thức để gửi đúng giờ. Bài quá hạn còn chờ sẽ được xử lý khi mở lại app. Video được đọc từ đường dẫn đã chọn lúc gửi, vì vậy hãy giữ tệp ở vị trí đó.

Trong **Lên lịch thư mục**, chọn thư mục, nhập ngày giờ bài đầu tiên và khoảng cách ngẫu nhiên giữa các bài tính bằng giờ. Mặc định là 10–15 giờ. App đọc video trong thư mục đã chọn, xếp theo tên dạng `1, 2, 10` và tự cộng sang ngày mới khi qua nửa đêm.

Với mỗi video nhập thành công, app lưu một bản vào `%LOCALAPPDATA%\AutopostTikTok\queued-videos`, ghi lịch vào SQLite rồi xóa tệp gốc. App dọn bản lưu sau khi TikTok xác nhận đã nhận bài. Bài hủy, lỗi hoặc cần đối chiếu vẫn giữ bản lưu. Nếu nhập dừng giữa chừng, xem kết quả trong tab **Lên lịch thư mục**.

Nếu bài hiện **Cần đối chiếu**, mở Studio để xác minh trước khi tạo lại. App dùng một profile Chrome riêng và lưu lịch trong `%LOCALAPPDATA%\AutopostTikTok`.

Trong tab **Lượt xem**, bấm **Quét số liệu** để mở TikTok Analytics trong profile Chrome của tài khoản đang chọn rồi tự đọc số liệu: tổng lượt xem kênh, lượt xem theo ngày và lượt xem từng video. App lưu lịch sửa các lần quét vào SQLite để xem phần tăng lên theo thời gian, và **Xuất CSV…** để xuất báo cáo. Cần đăng nhập tài khoản bằng **Start** trước khi quét; nếu trang chưa hiển thị, bấm **Mở TikTok Analytics** và kiểm tra trong Chrome rồi quét lại.

## Cấu trúc thư mục

```text
app.py                      Điểm chạy
autopost/
  main.py                   Khởi tạo app và đường dẫn dữ liệu
  ui/desktop.py             Giao diện và vòng chạy hàng đợi
ui/accounts_page.py       Quản lý tài khoản TikTok
  scheduling/queue.py       Lịch đăng, trạng thái và lưu SQLite
  browser/chrome.py          Mở và đóng Chrome với profile được truyền vào
platforms/analytics.py     Đọc và chuẩn hóa số liệu lượt xem từ TikTok Studio
  platforms/tiktok.py        Đăng nhập, tải và đăng qua TikTok Studio
srcold/                     Script và dữ liệu nguồn để tham chiếu
```

Khi thêm tài khoản, gắn mỗi bài với tài khoản và nền tảng rồi truyền thư mục profile của tài khoản vào `Chrome`. Profile hiện tại có thể dùng làm profile mặc định khi chuyển dữ liệu. Luồng Facebook và YouTube có thể đặt cạnh TikTok trong `platforms/`. Khi tích hợp VPN, điều phối việc kết nối, chuyển máy chủ và kiểm tra kết nối ở bước chạy bài, trước khi mở Chrome cho tài khoản tương ứng. Nếu VPN đổi mạng toàn máy, các bài dùng VPN cần chạy tuần tự.
