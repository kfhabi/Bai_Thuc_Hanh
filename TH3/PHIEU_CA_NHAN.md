# TH03 - Phiếu trả lời và tổng hợp sản phẩm cá nhân

- Họ tên: **Đào Phương Linh**
- MSSV: **23110186**
- Lớp: [Điền]
- Hình thức: **Cá nhân theo thông báo mới của giảng viên**
- Ngày thực hiện: [Điền theo lượt thử thực tế]
- Kit/mô phỏng: [Điền]

Đây là mẫu để hoàn thiện sau khi thử. Các ghi chú “gợi ý” là hướng dẫn, không phải lời khai đã thực hiện. Khi xuất PDF, sửa thành câu trả lời của bản thân, bỏ phần gợi ý không cần thiết và dẫn đúng minh chứng.

## A. Tổng hợp sản phẩm cá nhân

Phần này tập hợp nội dung sản phẩm trước đây được tổ chức theo nhóm. Một sinh viên thực hiện và nộp toàn bộ sản phẩm; không cần tạo tên nhóm/thành viên giả.

| Sản phẩm | Liên kết/tệp thực tế | Tình trạng |
|---|---|---|
| Mã nguồn GPIO/PWM/ngắt/timer/máy trạng thái/Wi-Fi | [Điền] | Chưa xác nhận chạy kit |
| Ảnh sơ đồ trạng thái | [trang-thai.png](figures/trang-thai.png) | Có PNG phương án, chưa xác nhận trên kit |
| Ảnh sơ đồ kết nối đúng mạch thực hiện | [ket-noi-kit.png](figures/ket-noi-kit.png) | Có PNG phương án, chưa xác nhận đấu kit |
| Bảng thử điều khiển/PWM/ngắt/timer | [Điền] | Chưa thử |
| Log/video chạy, dừng, hết thời gian và lỗi | [Điền] | Chưa thu |
| Sơ đồ và bảng bốn ca cấu hình Wi-Fi | [wifi-provisioning.png](figures/wifi-provisioning.png), [bảng thử](KET_QUA_THU_NGHIEM.md) | Có PNG phương án; bốn ca chưa thử |
| CONTRIBUTIONS.md ghi đóng góp cá nhân/hỗ trợ | [Điền] | Cần cập nhật sau thực hiện |

Giới hạn thời gian chạy, PWM, chu kỳ timer, ngưỡng chống dội và giữ nút thực tế: [Điền].

Đầu ra an toàn và cách ưu tiên dừng/lỗi: [Điền].

Phân biệt phần thử thật, phần mô phỏng và phần chỉ đọc sơ đồ: [Điền].

## B. Sáu câu trả lời cá nhân

### Câu 1. Chọn MOTOR1 hoặc LED đỏ trên nhà kính: nêu GPIO, linh kiện điều khiển, đầu ra và nguồn tải theo sơ đồ mạch.

Lựa chọn: [Điền].

Trả lời: [Tự hoàn thiện].

Gợi ý nếu chọn LED đỏ: đọc trang 4 của [sơ đồ nhà kính](../../farm_house_schematic_rev1.0.1.pdf). Truy vết GPIO26/LED_R qua R14 1 kohm tới Q6 MMBT3904. Đường dòng tải là +5 V → R9 1 kohm → LED D3 → Q6 → GNDD. Nêu mức kích hoạt và phân biệt mạch đó với LED rời của kit cá nhân.

### Câu 2. Mô tả điều kiện chuyển DỪNG → CHẠY → LỖI và cách trở lại DỪNG.

Trả lời: [Tự hoàn thiện].

Gợi ý: dẫn sơ đồ trạng thái; nêu điều kiện START, giới hạn chạy, STOP, dữ liệu không hợp lệ, chế độ cấu hình/kết nối Wi-Fi và xác nhận reset lỗi. Nêu rõ không tự chạy lại khi lỗi vừa hết hoặc khi vừa khởi động.

Minh chứng: [Liên kết sơ đồ/log].

### Câu 3. Ghi kết quả ba ca: bình thường, quá thời gian, dữ liệu lỗi.

| Ca | Đầu vào/thao tác đã làm | Kết quả thực tế | Minh chứng |
|---|---|---|---|
| Bình thường | [Điền] | Chưa thử | [Điền] |
| Hết giới hạn thời gian | [Điền] | Chưa thử | [Điền] |
| Dữ liệu lỗi | [Điền; ghi rõ lỗi giả lập nếu dùng FAULT ON] | Chưa thử | [Điền] |

Nhận xét: [Tự hoàn thiện dựa trên kết quả].

### Câu 4. Dẫn kết quả thử ngắt ngoài, timer phần cứng và PWM. ISR làm gì, phần nào xử lý bên ngoài?

- Ngắt ngoài: IN01 LOAD OFF có 23−11=12 cạnh thô và 15−5=10 nhấn hợp lệ; IN02 LOAD ON có 39−23=16 cạnh thô và 25−15=10 nhấn hợp lệ. Nguồn: [STATUS IN01](data/TH03-IN01-LOAD-OFF-status.log), [STATUS IN02](data/TH03-IN02-LOAD-ON-status.log) do sinh viên cung cấp sau các lượt yêu cầu 10 lần nhấn; xác nhận số lần nhấn vật lý nếu khác hướng dẫn. Trong phạm vi hai lượt này, chương trình ghi nhận 10 nhấn hợp lệ cả khi có tác vụ phụ; các snapshot chưa đo được độ trễ hay thời gian dội.
- Timer phần cứng: log cấu hình APB 80 MHz, chia 80 thành 1 MHz, mỗi tick 1 microsecond, tự nạp sau 100000 tick (100 ms). Khoảng xử lý tại loop LOAD OFF min/mean/max = 99.994/100.000008/100.005 ms (869 khoảng); LOAD ON = 97.056/100.000639/101.228 ms (1267 khoảng). Pending lớn nhất 1. [Phương pháp loại khoảng đầu và dữ liệu](figures/TH03-20261101-221302-070107-timing-summary.md). Đây không phải phép đo timestamp ISR; lượt log này không ghi nhận sự kiện nút.
- PWM: [Kết quả 0%, 50%, 100%; cách quan sát/đo].
- Công việc trong ISR theo mã: tăng bộ đếm timer hoặc cạnh ngắt nút, bảo vệ truy cập chia sẻ bằng vùng critical; không in log hay kết nối mạng trong ISR. [Đọc lại mã và tự diễn giải].
- Công việc ngoài ISR theo mã: chống dội, đo giữ nút, nhận tick, cập nhật máy trạng thái/PWM, xử lý Wi-Fi và ghi Serial. [Đọc lại mã và tự diễn giải].
- So sánh: millis() TH3 cùng mục tiêu 100 ms có trung bình 100.000002 ms khi LOAD OFF và 100.079274 ms khi LOAD ON. TH2 có 40 mẫu/39 khoảng lấy mẫu, min/mean/max đều 3000 ms theo timestamp ms; khác chu kỳ, tác vụ và độ phân giải nên không so trực tiếp độ chính xác vật lý. [Xem bảng và nguồn](KET_QUA_THU_NGHIEM.md).

Minh chứng: [Liên kết các bảng/log].

### Câu 5. Nút nhấn yêu cầu cấu hình Wi-Fi như thế nào? Việc nào nằm ngoài ISR? Khi sai mật khẩu hoặc khởi động lại, thiết bị và đầu ra ở trạng thái nào?

Trả lời: [Tự hoàn thiện].

Gợi ý: mô tả nhấn ngắn/giữ dài và chống phát START khi nhả sau giữ dài. Nêu việc đo giữ nút, mở giao diện, nhận/lưu thông tin và kết nối đều ở ngoài ISR. Dẫn đủ bốn ca mạng đúng, sai mật khẩu, reboot và vào lại cấu hình; nêu timeout, đường thoát và mức đầu ra.

Minh chứng đã che thông tin mạng riêng: [Điền].

### Câu 6. Em trực tiếp làm phần nào của bài? Nêu kết quả, điều em giải thích được và phần còn cần hỗ trợ.

- Công việc trực tiếp thực hiện: [Điền đúng thực tế].
- Kết quả và minh chứng tương ứng: [Điền].
- Phần bản thân giải thích được: [Điền].
- Phần còn cần hỗ trợ/chưa hoàn thành: [Điền].
- Công cụ/thư viện/sự hỗ trợ đã dùng: [Điền; đối chiếu CONTRIBUTIONS.md].

## C. Kiểm tra trước khi nộp

- [ ] Cột kết quả là kết quả đã quan sát, không còn ghi kế hoạch thành kết quả.
- [ ] Sáu câu được đánh số đầy đủ và có câu trả lời của bản thân.
- [ ] Có đủ mã nguồn, sơ đồ PNG, bảng/log/video và bốn ca Wi-Fi.
- [ ] Ghi đúng mô phỏng/kit thật/lỗi giả lập, cùng hạn chế phép đo.
- [ ] Mật khẩu và thông tin mạng riêng đã được che khỏi các tệp chia sẻ.
- [ ] CONTRIBUTIONS.md phản ánh đóng góp cá nhân và hỗ trợ thực tế.
- [ ] PDF/ảnh đọc rõ; liên kết có quyền xem.
- [ ] Đã áp dụng thông báo nộp cá nhân mới nhất của giảng viên/LMS.

Nguồn yêu cầu kỹ thuật: [Đề TH03](../../TH03-de-bai_GqcLGgy.pdf). Quy định tổ chức theo nhóm trong PDF được thay bằng thông báo làm cá nhân do sinh viên cung cấp.
