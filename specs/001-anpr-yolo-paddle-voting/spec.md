# Feature Specification: Hệ Thống Bắt Biển Số Xe Ra Vào Sân Sông Tiền (5-Stage ANPR Pipeline)

## 1. Mục Tiêu & Phạm Vi
Hệ thống tự động phát hiện, căn chỉnh, nhận dạng biển số xe ô tô khi ra vào sân đào tạo lái xe Sông Tiền qua 2 luồng Camera IP RTSP (2K):
- **Cổng Vào**: `rtsp://admin:Vnpt123456@113.161.243.40:55233`
- **Cổng Ra**: `rtsp://admin:Vnpt123456@113.161.243.40:55231`

Tự động ghi nhận giờ vào (`in_time`), giờ ra (`out_time`), tính thời lượng lưu sân (`duration_str`), đếm số lượng xe đang trong sân và lưu trữ ảnh chụp toàn cảnh xe cùng ảnh cắt biển số.

---

## 2. Kiến Trúc Pipeline 5 Tầng (5-Stage ANPR Pipeline)

```mermaid
flowchart TD
    A["Camera RTSP (2560x1440)"] --> B["Tầng 1: YOLO Custom Plate Detection"]
    B -->|"Tọa độ biển số (BBox)"| C["Tầng 2: OpenCV Deskew & Crop"]
    C -->|"Ảnh biển số xoay thẳng & nét"| D["Tầng 3: PaddleOCR PP-OCRv6"]
    D -->|"Chuỗi ký tự từng frame"| E["Tầng 4: Multi-frame Tracking & Voting"]
    E -->|"Kết quả đồng thuận cao nhất"| F["Tầng 5: Hậu xử lý theo Quy tắc Biển số VN"]
    F --> G["Lưu CSDL SQLite & Đồng bộ WebSocket Dashboard"]
```

### Tầng 1: YOLO Custom Plate Detection
- Nhận diện trực tiếp vị trí hình chữ nhật biển số trên xe hoặc trong khung hình.
- Hỗ trợ mô hình `yolo_plate.pt` (YOLO11 / YOLO custom) với ngưỡng tin cậy linh hoạt.
- Tự động bỏ qua vùng camera watermark OSD (`IPC` góc dưới trái, ngày giờ góc trên phải).

### Tầng 2: OpenCV Căn Chỉnh & Crop (Deskew & Preprocessing)
- Cắt ảnh biển số kèm padding an toàn (5-10%).
- Căn chỉnh góc nghiêng (Deskew) bằng phân tích viền hoặc ma trận xoay affine để đưa biển số về trạng thái nằm ngang chuẩn xác.
- Tăng cường tương phản bằng CLAHE (Contrast Limited Adaptive Histogram Equalization) xử lý triệt để điều kiện trời râm, chói nắng, hoặc bóng cản xe.

### Tầng 3: PaddleOCR Engine (PP-OCRv6 / PP-OCRv4)
- Đọc ký tự từ ảnh biển số đã qua xử lý.
- Tự động phân tách và xử lý cả biển vuông 2 dòng (dòng 1: tỉnh + seri, dòng 2: dãy số) và biển dài 1 dòng.

### Tầng 4: Multi-frame Tracking + Voting (Ổn định kết quả)
- Sử dụng IOU/Centroid Tracker để theo dõi cùng 1 biển số qua 15-45 frame khi xe lướt qua cổng.
- Gom buffer kết quả nhận diện của từng track trong cửa sổ trượt (sliding window).
- Áp dụng thuật toán **Majority Voting** (bỏ phiếu đa số) và **Confidence-Weighted Aggregation**:
  + Loại bỏ các frame bị nhòe chuyển động hoặc chói đèn.
  + Chỉ chốt kết quả (Commit) khi biển số xuất hiện ổn định và có điểm tin cậy cao nhất.

### Tầng 5: Hậu xử lý theo Quy tắc Biển số Việt Nam
- Áp dụng ma trận sửa lỗi theo vị trí ký tự:
  + Vị trí 1 & 2: BẮT BUỘC là Mã tỉnh (chữ số `11`-`99`). Tự động sửa `G3`/`C3`/`b3` -> `63`.
  + Vị trí 3: BẮT BUỘC là Seri đăng ký (chữ cái `A`-`Z` hoặc `LD`). Sửa `4` -> `A`, `8` -> `B`.
  + Vị trí 4 trở đi: BẮT BUỘC là Dãy số (`0-9`). Sửa `A` -> `4`, `B` -> `8`, `O`/`D` -> `0`, `S` -> `5`.
- Chuẩn hóa định dạng: `63A-xxx.xx` hoặc `63B-xxxx`.
- So khớp với danh sách xe đã đăng ký của Trung tâm Sông Tiền (Whitelist Matcher).
