# Hanoi Air Quality & Weather Reference Data

Kho lưu trữ tự động thu thập, làm sạch và chuẩn hóa chuỗi dữ liệu **quan trắc chất lượng không khí chuẩn** cùng **dữ liệu khí tượng độ phân giải cao** tại Hà Nội thông qua GitHub Actions. Dữ liệu được lưu dạng CSV chia theo tháng nhằm phục vụ đối chiếu, đánh giá sai số và hiệu chuẩn cảm biến không khí (hiệu chỉnh độ ẩm, nhiệt độ, nghịch nhiệt) cũng như nghiên cứu khoa học.

---

## 1. Nguồn dữ liệu & Lịch chạy tự động

Hệ thống vận hành hoàn toàn tự động trên GitHub Actions với hai luồng chạy lệch giờ để tránh xung đột khi ghi dữ liệu vào nhánh `main`:

| Workflow | Script | Lịch chạy (Giờ VN, UTC+7) | Nguồn dữ liệu | Tệp đầu ra (`data/`) |
| :--- | :--- | :--- | :--- | :--- |
| **Crawl Hanoi Air Quality Reference** (`.github/workflows/crawl_aq.yml`) | `scripts/crawl_hanoi_aq.py` | 08:20 & 20:20 hằng ngày | `moitruongthudo.vn`, `tedp.vn` | `mttd_5min_YYYY-MM.csv`<br>`tedp_hourly_YYYY-MM.csv` |
| **Crawl Hanoi Weather Reference** (`.github/workflows/crawl_weather.yml`) | `scripts/crawl_hanoi_weather.py` | 08:45 & 22:45 hằng ngày | Open-Meteo (Forecast, ECMWF IFS 9 km & ERA5 Archive) | `weather_hourly_YYYY-MM.csv`<br>`weather_era5_YYYY-MM.csv` |

---

## 2. Danh sách trạm và tọa độ thu thập

| Mã trạm (`station_id`) | Tên trạm / Vị trí | Tọa độ (`lat, lon`) | Nguồn chất lượng không khí | Nguồn khí tượng |
| :---: | :--- | :---: | :--- | :--- |
| `48` | Công viên Nhân Chính – Khuất Duy Tiến | `21.0031, 105.7947` | `moitruongthudo.vn`, `tedp.vn` | Open-Meteo & ERA5 |
| `14` | Số 46, phố Lưu Quang Vũ | `21.0127, 105.8035` | `moitruongthudo.vn` | Open-Meteo & ERA5 |
| `15` | Minh Khai – Bắc Từ Liêm (UBND phường Minh Khai) | `21.0490, 105.7420` | `moitruongthudo.vn` | Open-Meteo & ERA5 |
| `HN_BKHN` | Số 1 đường Giải Phóng – ĐH Bách Khoa Hà Nội | `21.0052, 105.8418` | `tedp.vn` (tự động lọc theo `provinceId` Hà Nội) | Open-Meteo & ERA5 |

---

## 3. Cấu trúc thư mục

```text
hanoi-air-quality-data/
├── .github/
│   └── workflows/
│       ├── crawl_aq.yml             # Action thu thập dữ liệu không khí (2 lần/ngày)
│       └── crawl_weather.yml        # Action thu thập dữ liệu khí tượng (2 lần/ngày)
├── scripts/
│   ├── crawl_hanoi_aq.py            # Kéo & làm sạch dữ liệu moitruongthudo.vn + tedp.vn
│   └── crawl_hanoi_weather.py       # Kéo khí tượng theo giờ + BLH (ECMWF) + ERA5
├── data/
│   ├── mttd_5min_YYYY-MM.csv        # Nồng độ gốc 5 phút (µg/m³) từ moitruongthudo.vn
│   ├── tedp_hourly_YYYY-MM.csv      # VN_AQI & nồng độ quy đổi theo giờ từ tedp.vn
│   ├── weather_hourly_YYYY-MM.csv   # Khí tượng theo giờ + chiều cao lớp biên (BLH)
│   └── weather_era5_YYYY-MM.csv     # Khí tượng tái phân tích ERA5/ERA5-Land (trễ 5 ngày)
└── README.md
```

---

## 4. Mô tả các bảng dữ liệu (Schema)

Tất cả mốc thời gian đều được chuẩn hóa về định dạng **ISO-8601 theo múi giờ Việt Nam (`+07:00`)** và chống trùng lặp theo khóa chính trước khi lưu.

### 4.1. `mttd_5min_YYYY-MM.csv` (Nồng độ gốc 5 phút – `moitruongthudo.vn`)
* **Khóa chính:** `(station_id, parameter, measured_at)`
* **Thông số:** `PM2.5`, `PM10`, `NO2`, `O3`, `SO2`, `CO` *(tùy kênh đang hoạt động tại từng trạm)*, đơn vị `µg/m³`.
* **Các cột:**
  * `station_id`, `station_name`: Mã và tên trạm.
  * `parameter`: Tên thông số ô nhiễm.
  * `measured_at`: Thời điểm đo thực tế (chu kỳ ~5 phút).
  * `hour_end`: Mốc làm tròn lên đầu giờ (`H:00`, gom từ `(H-1):05` đến `H:00`) để khớp chính xác khung trung bình giờ của `tedp.vn` và Open-Meteo.
  * `value_ugm3`: Giá trị nồng độ gốc (`µg/m³`).
  * `is_hold_window`: Cờ đánh dấu `1` nếu nằm trong khung `00:45–00:55` hoặc `12:45–12:55` (khung máy đo bụi định kỳ giữ nguyên số đo trong 15 phút để tự kiểm tra/chuyển băng lọc); `0` với các mốc bình thường.

### 4.2. `tedp_hourly_YYYY-MM.csv` (VN_AQI & nồng độ quy đổi – `tedp.vn`)
* **Khóa chính:** `(station_id, parameter, measured_at)`
* **Các cột:**
  * `station_id`, `station_code`, `station_name`: Định danh trạm trên hệ thống TEDP.
  * `measured_at`: Mốc đầu giờ (`+07:00`).
  * `parameter`: `PM205` (PM2.5), `PM10`, `O3`, `SO2`, `NO2`, `CO`.
  * `vn_aqi`: Chỉ số thành phần VN_AQI gốc (số thực chưa làm tròn từ API).
  * `conc_ugm3`: Nồng độ quy đổi ngược sang `µg/m³` theo bảng ngưỡng Quyết định 1459/QĐ-TCMT.
  * `conc_type`: Bản chất giá trị — `nowcast_12h` đối với `PM205`/`PM10` và `avg_1h` đối với các chất khí.

### 4.3. `weather_hourly_YYYY-MM.csv` & `weather_era5_YYYY-MM.csv` (Khí tượng – Open-Meteo)
* **Khóa chính:** `(station_id, measured_at)`
* **Các cột chính:**
  * **Nhiệt – Ẩm (phục vụ bù ẩm cảm biến bụi):** `temperature_2m` (°C), `relative_humidity_2m` (%), `dew_point_2m` (°C), `dew_spread_c` ($T - T_{\text{dew}}$, °C), `vapour_pressure_deficit` (kPa), `apparent_temperature` (°C).
  * **Khí động học & Mưa:** `surface_pressure` (hPa), `wind_speed_10m` (m/s), `wind_direction_10m` (độ), `wind_gusts_10m` (m/s), `precipitation` (mm), `rain` (mm).
  * **Bức xạ & Nghịch nhiệt:** `shortwave_radiation` (W/m²), `cloud_cover` (%), `weather_code` (mã WMO), `boundary_layer_height_m` (m – chiều cao lớp biên khí quyển từ ECMWF IFS, có trong `weather_hourly`).

---

## 5. Quy tắc làm sạch & Lưu ý khi đối chiếu/hiệu chuẩn

1. **Tự động lọc lỗi mốc `00:00` của `moitruongthudo.vn`:** API gốc bị lỗi gán nhầm giá trị lúc `00:05` của ngày hôm trước vào mốc `00:00` của ngày hôm sau trên mọi thông số. Script tự động phát hiện và loại bỏ các bản ghi lỗi này trước khi lưu.
2. **Xử lý khung đứng số 15 phút (`is_hold_window`):** Khi hiệu chuẩn ở độ phân giải 5 phút đối với `PM2.5`/`PM10`, nên lọc `is_hold_window == 0` để tránh các điểm lặp giả tạo vào `00:45–00:55` và `12:45–12:55`.
3. **Cảnh báo sương mù / ngưng tụ cho cảm biến laser dân dụng:** Khi `dew_spread_c <= 2.0` hoặc `relative_humidity_2m >= 80`, cảm biến bụi tán xạ quang học không có sấy tách ẩm thường báo vống do hiệu ứng hút ẩm.
4. **Ghép chuẩn thời gian theo giờ:** Luôn nhóm dữ liệu 5 phút từ `mttd_5min` theo cột `hour_end` (không dùng `floor('h')`) để khớp pha với `tedp_hourly` và dữ liệu khí tượng theo giờ.
5. **Khác biệt giữa `weather_hourly` và `weather_era5`:** Dùng `weather_hourly` để theo dõi hằng ngày (có thêm chiều cao lớp biên `boundary_layer_height_m`); ưu tiên dùng `weather_era5` khi chạy mô hình hồi quy hiệu chuẩn hoặc viết báo cáo nghiên cứu cho các giai đoạn đã chốt (trễ 5 ngày).

---

## 6. Hướng dẫn sử dụng dữ liệu

### Chạy thủ công trên máy cá nhân
```bash
git clone [https://github.com/hiencamcam02/hanoi-air-quality-data.git](https://github.com/hiencamcam02/hanoi-air-quality-data.git)
cd hanoi-air-quality-data
pip install requests pandas

python scripts/crawl_hanoi_aq.py
python scripts/crawl_hanoi_weather.py
```

### Ghép dữ liệu không khí và khí tượng theo giờ bằng Python (Pandas)
```python
import pandas as pd

# Đọc dữ liệu trạm 48 (Công viên Nhân Chính) trong tháng 12/2026
aq = pd.read_csv("data/mttd_5min_2026-12.csv", dtype={"station_id": str})
wx = pd.read_csv("data/weather_hourly_2026-12.csv", dtype={"station_id": str})

# Lọc riêng PM2.5 của trạm 48, bỏ khung hold và tính trung bình giờ theo hour_end
pm25_hourly = (
    aq[(aq["station_id"] == "48") & (aq["parameter"] == "PM2.5") & (aq["is_hold_window"] == 0)]
    .groupby(["station_id", "hour_end"], as_index=False)
    .agg(pm25_ugm3=("value_ugm3", "mean"), n_samples=("value_ugm3", "count"))
    .rename(columns={"hour_end": "measured_at"})
)

# Chỉ giữ các giờ có đủ ít nhất 9/12 mẫu (75%) rồi ghép với khí tượng
pm25_hourly = pm25_hourly[pm25_hourly["n_samples"] >= 9]
df_merged = pd.merge(pm25_hourly, wx, on=["station_id", "measured_at"], how="inner")

print(df_merged[["measured_at", "pm25_ugm3", "temperature_2m", "relative_humidity_2m", "dew_spread_c", "boundary_layer_height_m"]].tail())
```

---

## 7. Lưu ý pháp lý và trích dẫn nguồn

* Dữ liệu chất lượng không khí được thu thập từ các cổng công khai của cơ quan quản lý môi trường (`moitruongthudo.vn`, `tedp.vn`) phục vụ mục đích nghiên cứu, học tập và đối chiếu kỹ thuật nội bộ.
* Dữ liệu khí tượng được cung cấp bởi [Open-Meteo](https://open-meteo.com/) theo giấy phép phi thương mại (CC BY 4.0 cho dữ liệu khí tượng mở).
