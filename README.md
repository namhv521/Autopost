# Autopost TikTok

App Windows dùng Chrome để đăng video TikTok. Cài Python 3.10 trở lên và Google Chrome, rồi chạy trong thư mục Autopost.

```powershell
python -m pip install -r requirements.txt
python app.py
```

Lần đầu mở Chrome, Selenium Manager có thể tải ChromeDriver tương thích qua Internet.
Nếu Selenium Manager tải lỗi, đặt ChromeDriver cùng phiên bản chính với Chrome tại `%LOCALAPPDATA%\AutopostTikTok\chromedriver.exe`. Nếu Chrome tự cập nhật sang phiên bản chính mới, cập nhật driver tại đường dẫn đó hoặc bỏ tệp để Selenium Manager tự chọn lại.

1. Bấm **Đăng nhập Chrome** và đăng nhập trực tiếp vào TikTok. Hoàn tất xác minh trong Chrome nếu TikTok yêu cầu.
2. Bấm **Kiểm tra phiên** để mở trang tải video và tiếp tục hàng đợi.
3. Chọn video, nhập mô tả và hashtag nếu cần. Chọn **Đăng ngay** hoặc **Hẹn giờ** theo định dạng `DD/MM/YYYY HH:MM` (giờ Việt Nam, UTC+7).
4. Chọn bài trong hàng đợi để xem chi tiết, sửa hoặc hủy bài đang chờ. Bài lỗi trước khi gửi có thể thử lại qua **Sửa / thử lại**.

Lịch do Autopost thực thi. Giữ app chạy và máy thức để gửi đúng giờ. Bài quá hạn còn chờ sẽ được xử lý khi mở lại app. Video được đọc từ đường dẫn đã chọn lúc gửi, vì vậy hãy giữ tệp ở vị trí đó.

Nếu bài hiện **Cần đối chiếu**, mở Studio để xác minh trước khi tạo lại. App dùng một profile Chrome riêng và lưu lịch trong `%LOCALAPPDATA%\AutopostTikTok`.

## Cấu trúc thư mục

```text
app.py                      Điểm chạy
autopost/
  main.py                   Khởi tạo app và đường dẫn dữ liệu
  ui/desktop.py             Giao diện và vòng chạy hàng đợi
  scheduling/queue.py       Lịch đăng, trạng thái và lưu SQLite
  browser/chrome.py          Mở và đóng Chrome với profile được truyền vào
  platforms/tiktok.py        Đăng nhập, tải và đăng qua TikTok Studio
srcold/                     Script và dữ liệu nguồn để tham chiếu
```

Khi thêm tài khoản, gắn mỗi bài với tài khoản và nền tảng rồi truyền thư mục profile của tài khoản vào `Chrome`. Profile hiện tại có thể dùng làm profile mặc định khi chuyển dữ liệu. Luồng Facebook và YouTube có thể đặt cạnh TikTok trong `platforms/`. Khi tích hợp VPN, điều phối việc kết nối, chuyển máy chủ và kiểm tra kết nối ở bước chạy bài, trước khi mở Chrome cho tài khoản tương ứng. Nếu VPN đổi mạng toàn máy, các bài dùng VPN cần chạy tuần tự.
