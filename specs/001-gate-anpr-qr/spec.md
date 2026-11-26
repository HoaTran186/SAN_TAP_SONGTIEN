# Feature Specification: Hệ Thống Bắt Biển Số Xe Ra Vào & Ghi Nhận Giờ Vào/Ra Sân Tập

**Feature Branch**: `001-gate-anpr-qr`  
**Created**: 2026-11-26  
**Status**: Ready for Implementation  
**Input**: Hệ thống tự động bắt biển số xe ô tô ra vào sân tập lái xe qua 2 camera RTSP thực tế:
- Hướng vào: `rtsp://admin:Vnpt123456@113.161.243.40:55233`
- Hướng ra: `rtsp://admin:Vnpt123456@113.161.243.40:55231`
- Chức năng chính: Tự động nhận diện biển số, ghi nhận giờ vào, giờ ra, tính thời gian lưu sân, lưu ảnh toàn cảnh và ảnh cắt biển số để đối chiếu.
- Chống nhận diện sai: Vehicle-First (chỉ tìm biển số khi có xe ô tô), loại bỏ watermark camera (`IPC`), loại bỏ decal kính và chống nhầm ký tự `1` vs `7`, `4` vs `7`.

## User Scenarios & Testing

### User Story 1 - Tự động ghi nhận giờ vào của xe (Priority: P1)
Khi xe ô tô chạy tới Cổng Vào:
1. Camera Cổng Vào (`CAM_IN`) phát hiện xe ô tô trong khung hình.
2. Hệ thống định vị biển số trên cản trước xe, chụp ảnh toàn cảnh và ảnh cắt biển số.
3. Bộ nhận diện đọc biển số (`63A-xxx.xx`), kiểm tra cú pháp biển số Việt Nam chuẩn và đối chiếu whitelist.
4. Hệ thống kiểm tra: Nếu xe chưa có phiên trong sân, tạo bản ghi mới với `in_time = NOW`, trạng thái `IN_YARD` (Đang trong sân).
5. Hiển thị thông báo trên Dashboard và kích hoạt cooldown 45s để không bắt lặp khi xe đang đi qua.

### User Story 2 - Tự động ghi nhận giờ ra và tính thời lượng lưu sân (Priority: P1)
Khi xe ô tô chạy tới Cổng Ra:
1. Camera Cổng Ra (`CAM_OUT`) phát hiện xe ô tô trong khung hình.
2. Hệ thống định vị biển số trên cản sau xe, chụp ảnh toàn cảnh và ảnh cắt biển số.
3. Bộ nhận diện đọc biển số (`63A-xxx.xx`).
4. Hệ thống tìm bản ghi gần nhất của xe đang có trạng thái `IN_YARD`:
   - Ghi nhận `out_time = NOW`.
   - Tính tổng thời gian trong sân (`duration = out_time - in_time`).
   - Cập nhật trạng thái thành `COMPLETED` (Đã rời sân).
   - Nếu không tìm thấy phiên vào (xe vào trước khi mở hệ thống), tạo bản ghi ra độc lập.
5. Hiển thị thông báo trên Dashboard và kích hoạt cooldown 45s.

### User Story 3 - Chống bắt nhầm OSD IPC, gờ giảm tốc và nền đường rỗng (Priority: P1)
Khi không có xe ô tô (sân rỗng, gờ giảm tốc, vũng nước mưa, hoặc chữ OSD `IPC` ở góc camera):
1. Hệ thống chạy bộ dò tìm xe ô tô (Vehicle-First với YOLOv8).
2. Khi không có xe ô tô (`confidence < 0.35` hoặc diện tích $< 12\%$ khung hình), hệ thống bỏ qua, không quét biển số.
3. Vùng góc camera chứa chữ watermark `IPC` (góc dưới bên trái) bị loại trừ hoàn toàn khỏi vùng tìm kiếm.
4. Các chuỗi ký tự không đúng cú pháp biển số Việt Nam (như `IPC`, `ZALO`, `XE MÁY`) bị từ chối 100%.

### User Story 4 - Giám sát trực quan trên Web Dashboard (Priority: P2)
Giao diện Web hiển thị:
- 2 luồng video trực tiếp mượt mà từ 2 camera RTSP Cổng Vào & Cổng Ra (độ trễ $< 200\text{ms}$).
- Thẻ đếm số lượng xe: `🚗 Đang trong sân: N xe`.
- Popup thông báo tức thì khi có xe vừa vào hoặc vừa ra (hiển thị to biển số, giờ và ảnh chụp).
- Bảng nhật ký chi tiết: Biển số, Giờ Vào, Giờ Ra, Thời gian trong sân, Ảnh cắt biển số & Toàn cảnh xe vào/ra.

## Success Criteria
- **SC-001**: Đọc chính xác biển số xe, không nhầm lẫn số `1` vs `7` (`63A-447.73`) và `4` vs `7` (`63A-254.37`).
- **SC-002**: $0\%$ lỗi nhận nhầm chữ watermark camera `IPC` hoặc gờ giảm tốc thành biển số.
- **SC-003**: Tính chuẩn xác thời gian xe ở trong sân theo định dạng trực quan (ví dụ: `15 phút`, `1 giờ 20 phút`).
- **SC-004**: Luồng camera hiển thị mượt mà trên trình duyệt, không giật lag.
