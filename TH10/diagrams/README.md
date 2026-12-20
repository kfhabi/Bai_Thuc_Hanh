# Sơ đồ UML TH10

| Sơ đồ | Nguồn PlantUML | Hình SVG |
| --- | --- | --- |
| Ca sử dụng | [01_use_case.puml](01_use_case.puml) | [Xem hình](01_use_case.svg) |
| Triển khai | [02_deployment.puml](02_deployment.puml) | [Xem hình](02_deployment.svg) |
| Luồng số đo | [03_data_sequence.puml](03_data_sequence.puml) | [Xem hình](03_data_sequence.svg) |
| Luồng lệnh điều khiển | [04_command_sequence.puml](04_command_sequence.puml) | [Xem hình](04_command_sequence.svg) |
| Máy trạng thái an toàn | [05_fsm_safety.puml](05_fsm_safety.puml) | [Xem hình](05_fsm_safety.svg) |

Các sơ đồ mô tả mã hiện tại của TH10. Phương án triển khai Raspberry Pi chưa nghiệm thu trên nhà kính thật.

Xuất lại các hình từ thư mục này bằng PlantUML 1.2026.10:

```bash
java -jar plantuml.jar -charset UTF-8 -tsvg "*.puml"
```
