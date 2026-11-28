# Scroll Capture

App desktop Windows chụp vùng cuộn của **mọi cửa sổ** (trình duyệt, console, IDE…), tự ghép phần nội dung mới mỗi khi cuộn thành một ảnh dài, xuất PNG / PDF nhiều trang và trích văn bản (OCR).

## Cách dùng

1. **Chọn vùng** (`Ctrl+Shift+A`): màn hình mờ đi, di chuột để app tự nhận diện cửa sổ/khung dưới con trỏ (kiểu SnagIt). Nhấp để chọn, kéo để khoanh tay, lăn chuột để mở rộng/thu hẹp khung, `Esc` để hủy.
2. Chụp theo một trong hai cách:
   - **Theo dõi khi tôi cuộn** (`Ctrl+Shift+S`): bạn tự cuộn (hoặc console tự chạy), app chụp và nối phần mới. Nhấn `Ctrl+Shift+S` lần nữa để dừng.
   - **Tự cuộn chụp hết** (`Ctrl+Shift+D`): app tự lăn chuột tới cuối rồi dừng. Con trỏ đang nằm trong vùng thì app cuộn tại đúng vị trí đó, nếu không sẽ cuộn ở giữa vùng.
3. **Lưu PNG / PDF…**, **Sao chép ảnh** hoặc **Trích văn bản (OCR)**.

## Giới hạn

- Chỉ ghép theo chiều dọc. Phần đầu/chân đứng yên (header dính) được giữ lại một lần.
- Cuộn quá nhanh (ảnh mới không còn phần trùng ảnh trước) thì app nối thẳng và cảnh báo “có thể thiếu nội dung”.
- Ở chế độ tự cuộn, nếu con trỏ nằm trên một khung cuộn lồng bên trong vùng chọn thì khung đó được cuộn chứ không phải cả trang.
- OCR dùng bộ nhận dạng có sẵn của Windows 10/11, theo các ngôn ngữ đã cài trong Windows.

## Chạy từ mã nguồn

```
pip install -r requirements.txt
python main.py
```

Kiểm thử: `pip install pytest && python -m pytest -q`.

Đóng gói `.exe`: workflow `build` (GitHub Actions) tạo `ScrollCapture.exe` trong artifact `ScrollCapture-windows`; đẩy tag `v*` để tạo release.
