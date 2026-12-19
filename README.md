# Trạm mạng

Nhập danh sách proxy HTTP hoặc SOCKS5 để đo IP đầu ra, tìm các proxy trùng IP và kiểm tra kết nối từ máy chạy dashboard. Tab **Thiết bị EarnApp** điều khiển client Linux chính thức đã cài trên cùng máy bằng các lệnh `earnapp status`, `earnapp start` và `earnapp stop`.

## Chạy trên Ubuntu

Cài trên Ubuntu 22.04 trở lên có systemd. Chạy trong terminal của máy Ubuntu bằng tài khoản có quyền sudo.

```bash
sudo apt-get update && sudo apt-get install -y git && git clone https://github.com/huynhty6/proxy-desk.git && cd proxy-desk && sudo bash install.sh
```

Mở địa chỉ **https://IP-UBUNTU:5555** mà lệnh cài in ra. Chứng chỉ tự ký riêng cho từng máy. Khi trình duyệt hỏi về chứng chỉ, có thể đối chiếu vân tay SHA-256 với dòng cuối kết quả cài. Đăng nhập bằng tên **admin** và mật khẩu lấy trên Ubuntu bằng lệnh sau.

```bash
sudo cat /etc/proxy-desk/admin-password
```

Dashboard tự chạy lại sau khi Ubuntu khởi động và tiếp tục chạy khi đóng SSH. Bộ cài thêm luật TCP 5555 nếu UFW đang bật. Với VPS có firewall bên ngoài, cho phép TCP 5555 từ địa chỉ IP quản trị trong bảng điều khiển VPS. Xem trạng thái và nhật ký bằng lệnh sau.

```bash
systemctl status proxy-desk --no-pager
sudo journalctl -u proxy-desk -n 30 --no-pager
```

Để cập nhật, chạy `git pull --ff-only && sudo bash install.sh` trong thư mục đã clone. Mật khẩu và chứng chỉ nằm ở `/etc/proxy-desk/`. Dừng dashboard bằng `sudo systemctl disable --now proxy-desk`.

## Kiểm tra danh sách

1. Chọn **Nhập proxy**. Dán mỗi dòng một mục, chọn HTTP hoặc SOCKS5 cho các dòng chưa ghi giao thức. Có thể dùng `host:port`, `host:port:user:pass` hoặc URL có giao thức. Với thông tin đăng nhập chứa ký tự đặc biệt trong URL, dùng dạng percent-encoded. Dòng trùng được bỏ qua và lỗi định dạng được báo theo số dòng.
2. Chọn **Check tất cả** hoặc bấm vào địa chỉ rồi chọn **Check proxy này**. Chương trình gửi yêu cầu HTTPS đến ipify qua đúng proxy, tối đa sáu phép đo đồng thời. Thời gian đo bao gồm thiết lập kết nối, TLS và đọc phản hồi IP. Nút **Dừng** bỏ qua các mục chưa bắt đầu.
3. Chọn bộ lọc **Trùng IP** để xem các proxy cùng IP ở lần kiểm gần nhất của mỗi mục. Proxy lỗi sẽ mất kết quả IP cũ. Thời điểm bên cạnh mỗi dòng cho biết độ mới của phép đo.

Danh sách và thông tin đăng nhập proxy được lưu dạng đọc được trong `/var/lib/proxy-desk/desk.sqlite`. Systemd cấp thư mục dữ liệu riêng cho dịch vụ. Bộ cài giữ dữ liệu khi cập nhật.

## Thiết bị EarnApp

Trên máy Linux được EarnApp hỗ trợ, cài và liên kết client theo [hướng dẫn chính thức](https://help.earnapp.com/hc/en-us/articles/10199566186385). Sau đó mở **Thiết bị EarnApp** để đọc trạng thái hoặc bắt đầu/dừng client. Dashboard dùng quyền của tài khoản đang chạy. Nếu CLI yêu cầu quyền khác, nó báo kết quả để người vận hành xử lý trên máy.

Danh sách proxy dùng cho phép đo mạng độc lập. Các nút điều khiển EarnApp tác động lên một client cục bộ. Xem trạng thái thiết bị đã liên kết và doanh thu trong tài khoản EarnApp. [Tham khảo các lệnh Linux](https://help.earnapp.com/hc/en-us/articles/11987016499089).
