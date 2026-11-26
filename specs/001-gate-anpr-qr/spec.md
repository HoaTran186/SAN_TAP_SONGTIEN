# Feature Specification: Driving Center 3-Camera Sequential Gate Authentication System

**Feature Branch**: `001-gate-anpr-qr`  
**Created**: 2026-11-26  
**Status**: Ready for Implementation  
**Input**: Hệ thống quản lý cổng trung tâm đào tạo lái xe với 3 camera (Vào, Ra, Quét QR). Quy trình tuần tự: Mã Giáo Viên -> Mã Học Viên -> Biển Số Xe. Chống nhận diện nhầm decal/số điện thoại trên kính và chống nhầm số 1-7, 4-7; thời gian cooldown bắt lại biển số từ 30s-60s.

## User Scenarios & Testing

### User Story 1 - Quy trình xác thực tuần tự qua cổng (Priority: P1)
Khi xe tập lái đến cổng (vào hoặc ra), hệ thống kích hoạt phiên kiểm tra theo thứ tự bắt buộc:
1. Giáo viên đưa thẻ/mã QR cá nhân vào Camera QR (`cam_qr`). Hệ thống ghi nhận mã giáo viên hợp lệ (`GV-xxxx`) và chuyển trạng thái sang chờ mã học viên.
2. Học viên đưa thẻ/mã QR cá nhân vào Camera QR (`cam_qr`). Hệ thống ghi nhận mã học viên hợp lệ (`HV-xxxx`) và chuyển trạng thái sang chờ biển số xe.
3. Camera biển số tương ứng (`cam_in` khi vào hoặc `cam_out` khi ra) phát hiện và đọc biển số xe (`63A-xxx.xx`).
4. Hệ thống hoàn tất phiên kiểm tra: Khớp Giáo Viên + Học Viên + Xe Tập Lái + Hướng (IN/OUT) + Lưu trữ CSDL + Kích hoạt mở cổng / âm thanh thông báo.

**Why this priority**: Đây là luồng nghiệp vụ cốt lõi theo yêu cầu của trung tâm đào tạo lái xe nhằm đảm bảo mọi xe ra vào đều có đủ giáo viên và học viên hợp lệ.

**Independent Test**:
- Giả lập quét QR Giáo viên -> Đạt -> Chờ học viên.
- Giả lập quét QR Học viên -> Đạt -> Chờ biển số.
- Giả lập nhận diện biển số xe -> Khớp phiên thành công.
- Nếu quét sai thứ tự (Học viên quét trước Giáo viên) -> Hệ thống từ chối và phát âm thanh/hiển thị hướng dẫn: "Vui lòng quét mã Giáo Viên trước".

**Acceptance Scenarios**:
1. **Given** Cổng ở trạng thái Chờ, **When** Camera QR thấy mã Giáo viên `GV-00123`, **Then** Hệ thống phát âm thanh "Đã nhận Giáo Viên Nguyễn Văn A" và chuyển sang Bước 2.
2. **Given** Trạng thái chờ Học viên, **When** Camera QR thấy mã Học viên `HV-00567`, **Then** Hệ thống phát âm thanh "Đã nhận Học Viên Trần Thị B" và chuyển sang Bước 3.
3. **Given** Trạng thái chờ Biển số, **When** Camera ANPR chụp được biển số `63A-447.73`, **Then** Hệ thống tạo bản ghi phiên vào CSDL, cập nhật Dashboard, và mở cổng.
4. **Given** Quá 45 giây kể từ khi quét mã đầu tiên mà không hoàn tất chuỗi, **Then** Phiên tự động huỷ (Timeout) và trở về trạng thái Chờ ban đầu.

---

### User Story 2 - Loại bỏ nhận diện nhầm Decal/Quảng cáo trên kính xe (Priority: P1)
Camera ANPR vào/ra thường xuyên nhìn thấy chữ decal in trên kính xe hoặc sườn xe (ví dụ: "TƯ VẤN CÁC HẠNG: A, B, C, D XE - ZALO: 0853.783.912"). Hệ thống phải tuyệt đối loại bỏ các vùng này và chỉ nhận diện biển số xe thật.

**Why this priority**: Đã xảy ra lỗi thực tế hệ thống cắt nhầm vùng decal kính sau và nhận diện số điện thoại Zalo thành biển số `80B-537.83`.

**Independent Test**: Đưa ảnh xe có dán decal quảng cáo số điện thoại Zalo trên kính vào bộ lọc; hệ thống phải bỏ qua vùng decal và định vị chính xác biển số xe thật gắn trên cản sau/trước.

**Acceptance Scenarios**:
1. **Given** Ảnh toàn cảnh có chữ số dán trên kính xe, **When** Thuật toán tìm kiếm biển số chạy, **Then** Vùng decal bị loại bỏ dựa trên vị trí (nằm ngoài vùng cản/khung biển xe) và tỉ lệ kích thước/đường viền biển số chuẩn.
2. **Given** Xe chưa vào vùng kiểm soát biển số, **When** Kính xe xuất hiện chữ số, **Then** Không kích hoạt sự kiện bắt biển số ảo.

---

### User Story 3 - Tinh chỉnh phân biệt chính xác các ký tự dễ nhầm (1 vs 7, 4 vs 7) (Priority: P1)
Bộ nhận diện OCR phải phân biệt chuẩn xác 100% giữa số `1` và `7`, cũng như giữa `4` và `7`:
- `63A-447.73` không bị nhầm thành `63A-441.73`.
- `63A-254.37` không bị nhầm thành `63A-257.37`.

**Why this priority**: Các ký tự `1`, `4`, `7` trên phông chữ biển số xe Việt Nam có nét gạch ngang và nét chéo gần giống nhau trong điều kiện ánh sáng ngoài trời/camera góc nghiêng.

**Independent Test**:
- Kiểm thử tự động trên bộ ảnh mẫu `63A-447.73` và `63A-254.37`.
- Bộ lọc hình thái học (Morphological inspection):
  - Phân biệt `1` vs `7`: Kiểm tra sự tồn tại và độ dày của thanh ngang trên đỉnh (`top bar`). Số 1 chỉ có nét xiên nhỏ hoặc thẳng đứng, số 7 có thanh ngang rõ rệt.
  - Phân biệt `4` vs `7`: Kiểm tra tam giác khép kín / thanh ngang giữa (`crossbar`). Số 4 có thanh ngang ở nửa dưới và khoảng hở/khép kín đặc trưng, số 7 hoàn toàn rỗng ở giữa.
- Đối chiếu Whitelist xe của trung tâm: Tự động so sánh với danh sách biển số xe tập lái đã đăng ký trong trung tâm.

**Acceptance Scenarios**:
1. **Given** Ảnh cắt biển số `63A-447.73`, **When** OCR phân tích ký tự số 5, **Then** Nhận diện chính xác là `7`, không phải `1`.
2. **Given** Ảnh cắt biển số `63A-254.37`, **When** OCR phân tích ký tự số 6, **Then** Nhận diện chính xác là `4`, không phải `7`.

---

### User Story 4 - Cơ chế Cooldown chống bắt lặp biển số (30s - 60s) (Priority: P2)
Khi một biển số xe vừa được xác thực qua cổng thành công:
- Trong khoảng thời gian từ 30 giây đến 60 giây tiếp theo, nếu xe vẫn đứng trước camera, hệ thống KHÔNG kích hoạt bắt lại biển số đó.
- Sau khi hết thời gian Cooldown (ví dụ 45 giây), nếu xe đó qua cổng lần tiếp theo, hệ thống vẫn bắt và xử lý biển số bình thường.

**Why this priority**: Đáp ứng đúng yêu cầu của người dùng: "Không phải xe đã bắt biển số rồi không bắt lại. Mà là bắt biển 1 biển số đó sau trong khoảng 30s- 1p thì không bắt biển số đó nửa. Còn nhiều hơn thì vẫn bắt lại biển số bình thường".

**Independent Test**:
- Xe `63A-447.73` kích hoạt lúc $T=0$.
- Lúc $T=15s$, camera vẫn thấy `63A-447.73` -> Không tạo phiên mới (Bị chặn bởi Cooldown).
- Lúc $T=46s$, camera thấy `63A-447.73` -> Nhận diện và cho phép xử lý phiên mới bình thường.

---

### User Story 5 - Giám sát thời gian thực trên Web Dashboard (Priority: P2)
Giao diện quản lý hiển thị đồng thời:
- 3 khung video trực tiếp từ 3 camera (`CAM_IN`, `CAM_OUT`, `CAM_QR`).
- Thanh trạng thái trực quan quy trình 3 bước:
  - `[ Bước 1: Quét Giáo Viên ]` -> `[ Bước 2: Quét Học Viên ]` -> `[ Bước 3: Đọc Biển Số ]` -> `[ THÀNH CÔNG ]`.
- Bảng lịch sử ra vào trực tiếp với ảnh chụp toàn cảnh, ảnh cắt biển số, thông tin giáo viên, học viên, thời gian và hướng đi.

**Why this priority**: Giúp nhân viên bảo vệ/quản lý tại phòng điều hành dễ dàng quan sát, can thiệp khi có sự cố.

---

### Edge Cases
- **Quét sai thứ tự**: Học viên quét thẻ trước Giáo viên -> Hệ thống thông báo bằng giọng nói/giao diện: "Vui lòng để Giáo Viên quét mã trước".
- **Một giáo viên đi cùng nhiều học viên**: Cho phép hỗ trợ xe chở nhiều học viên (tùy chọn quét tiếp học viên 2 hoặc hoàn tất ngay sau học viên 1).
- **Học viên hoặc Giáo viên không hợp lệ**: Mã QR không có trong hệ thống CSDL trung tâm -> Báo từ chối truy cập.
- **Biển số xe lạ / Không thuộc trung tâm**: Cảnh báo xe ngoài trung tâm, yêu cầu bảo vệ xác nhận thủ công.
- **Rớt kết nối camera**: Hệ thống tự động thử kết nối lại (`auto-reconnect`) không làm treo server.

## Requirements

### Functional Requirements
- **FR-001**: Hệ thống PHẢI hỗ trợ 3 luồng camera đồng thời (`cam_in`, `cam_out`, `cam_qr`) qua giao thức RTSP hoặc USB/Webcam.
- **FR-002**: Hệ thống PHẢI áp dụng máy trạng thái tuần tự (`Sequential Gate State Machine`):
  - State 0: `IDLE` (Chờ quét mã GV)
  - State 1: `WAITING_TEACHER_QR` -> Nhận diện mã bắt đầu bằng tiền tố quy ước (hoặc mã JSON trong QR).
  - State 2: `WAITING_STUDENT_QR` -> Nhận diện mã học viên.
  - State 3: `WAITING_PLATE` -> Nhận diện biển số xe từ camera cổng tương ứng.
  - State 4: `VERIFIED` -> Hoàn thành phiên, ghi CSDL, kích hoạt cổng.
- **FR-003**: Hệ thống PHẢI có bộ lọc hình học biển số nhằm loại bỏ 100% chữ decal, tem dán kính, biển hiệu quảng cáo trên thân xe.
- **FR-004**: Bộ OCR PHẢI trang bị module vi chỉnh (`Disambiguation Refiner`) phân tách rõ ràng giữa `1` và `7`, `4` và `7`, kết hợp thuật toán bỏ phiếu đa khung hình (Temporal Voting).
- **FR-005**: Hệ thống PHẢI quản lý bộ nhớ đệm Cooldown cho mỗi biển số với thời gian hết hạn cấu hình được (mặc định 45s, dải 30s - 60s).
- **FR-006**: Hệ thống PHẢI cung cấp REST API và WebSocket để truyền phát sự kiện và khung hình MJPEG đến giao diện Web.

### Key Entities
- **Teacher (Giáo Viên)**: `id`, `code` (`GV-xxxx`), `full_name`, `phone`, `license_tier`, `status`.
- **Student (Học Viên)**: `id`, `code` (`HV-xxxx`), `full_name`, `phone`, `course_id`, `status`.
- **Vehicle (Xe Tập Lái)**: `id`, `plate_number` (`63A-447.73`), `car_model`, `status`.
- **GateSession (Phiên Ra/Vào)**: `id`, `session_uuid`, `teacher_id`, `student_id`, `vehicle_id`, `plate_number`, `direction` (IN/OUT), `cam_id`, `overview_image_path`, `plate_image_path`, `timestamp`, `status`.

## Success Criteria

### Measurable Outcomes
- **SC-001**: Độ chính xác phân biệt cặp số `1` vs `7` và `4` vs `7` đạt $\ge 98\%$ trên tập ảnh thực tế của trung tâm.
- **SC-002**: Tỉ lệ bắt nhầm chữ decal trên kính xe giảm về $0\%$.
- **SC-003**: Thời gian xử lý từ lúc quét QR đến khi hoàn tất nhận diện biển số $< 1.5$ giây trong điều kiện xe di chuyển bình thường.
- **SC-004**: Cơ chế Cooldown hoạt động chuẩn xác: Không kích hoạt trùng trong 30s - 60s, kích hoạt lại bình thường sau thời gian này.
- **SC-005**: Web Dashboard hiển thị mượt mà 3 khung hình cùng lúc với độ trễ $< 300ms$.

## Assumptions
- Camera QR được lắp đặt ngang tầm kính lái để giáo viên và học viên dễ dàng đưa điện thoại/thẻ QR vào quét.
- 2 camera biển số được căn góc chuẩn nhìn rõ cản trước (cổng vào) và cản sau (cổng ra) của xe.
- Danh sách giáo viên, học viên và xe tập lái của Trung tâm Sông Tiền được nạp sẵn vào CSDL SQLite của hệ thống.
