import os
import time
import requests
import pandas as pd
from datetime import datetime, timedelta, timezone

VN_TZ = timezone(timedelta(hours=7))
DATA_DIR = "data"
HEADERS = {"User-Agent": "HanoiAQWeatherCrawler/1.0"}

# Tọa độ khớp với các trạm quan trắc đang thu thập tại Hà Nội
LOCATIONS = {
    "48": {
        "name": "Cong vien Nhan Chinh - Khuat Duy Tien",
        "lat": 21.0031,
        "lon": 105.7947,
    },
    "14": {
        "name": "So 46 pho Luu Quang Vu",
        "lat": 21.0127,
        "lon": 105.8035,
    },
    "15": {
        "name": "Minh Khai - Bac Tu Liem",
        "lat": 21.0490,
        "lon": 105.7420,
    },
    "HN_BKHN": {
        "name": "So 1 duong Giai Phong - DH Bach Khoa",
        "lat": 21.0052,
        "lon": 105.8418,
    },
}

HOURLY_VARS = [
    "temperature_2m",
    "relative_humidity_2m",
    "dew_point_2m",
    "apparent_temperature",
    "vapour_pressure_deficit",
    "surface_pressure",
    "precipitation",
    "rain",
    "cloud_cover",
    "wind_speed_10m",
    "wind_direction_10m",
    "wind_gusts_10m",
    "shortwave_radiation",
    "weather_code",
]


def upsert_monthly_csv(df: pd.DataFrame, prefix: str, pk_cols: list):
    if df.empty:
        return
    os.makedirs(DATA_DIR, exist_ok=True)
    df["ym"] = df["measured_at"].str.slice(0, 7)

    for ym, group in df.groupby("ym"):
        path = os.path.join(DATA_DIR, f"{prefix}_{ym}.csv")
        new_part = group.drop(columns=["ym"])
        if os.path.exists(path):
            old_part = pd.read_csv(path, dtype={"station_id": str})
            combined = pd.concat([old_part, new_part], ignore_index=True)
            combined = combined.drop_duplicates(subset=pk_cols, keep="last")
        else:
            combined = new_part.drop_duplicates(subset=pk_cols, keep="last")

        combined = combined.sort_values(by=["measured_at", "station_id"])
        combined.to_csv(path, index=False, encoding="utf-8")
        print(f"[SAVED] {path}: {len(combined)} dong")


def fetch_daily_weather_hourly():
    """Thu thập khí tượng theo giờ cho hôm nay và 2 ngày trước (chỉ giữ giờ đã trôi qua)."""
    now_vn = datetime.now(VN_TZ)
    cutoff_naive = now_vn.replace(minute=0, second=0, microsecond=0, tzinfo=None)
    all_rows = []

    for st_id, info in LOCATIONS.items():
        # 1. Lấy bộ 14 biến khí tượng tiêu chuẩn theo giờ
        params = {
            "latitude": info["lat"],
            "longitude": info["lon"],
            "hourly": ",".join(HOURLY_VARS),
            "wind_speed_unit": "ms",
            "timezone": "Asia/Bangkok",
            "past_days": 2,
            "forecast_days": 1,
        }
        try:
            resp = requests.get(
                "https://api.open-meteo.com/v1/forecast",
                params=params,
                headers=HEADERS,
                timeout=30,
            )
            resp.raise_for_status()
            hourly = resp.json().get("hourly", {})
        except Exception as exc:
            print(f"[WARN] Open-Meteo forecast loi tai tram {st_id}: {exc}")
            continue

        # 2. Lấy thêm chiều cao lớp biên khí quyển (BLH) từ ECMWF IFS (tách riêng để tránh lỗi chéo)
        blh_map = {}
        try:
            blh_resp = requests.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": info["lat"],
                    "longitude": info["lon"],
                    "hourly": "boundary_layer_height",
                    "models": "ecmwf_ifs",
                    "timezone": "Asia/Bangkok",
                    "past_days": 2,
                    "forecast_days": 1,
                },
                headers=HEADERS,
                timeout=30,
            )
            if blh_resp.ok:
                blh_h = blh_resp.json().get("hourly", {})
                blh_map = dict(zip(blh_h.get("time", []), blh_h.get("boundary_layer_height", [])))
        except Exception as exc:
            print(f"[WARN] Khong lay duoc BLH cho tram {st_id}: {exc}")

        times = hourly.get("time", [])
        for idx, t_str in enumerate(times):
            dt = datetime.strptime(t_str, "%Y-%m-%dT%H:%M")
            if dt > cutoff_naive:
                continue  # Không lưu dữ liệu dự báo tương lai

            row = {
                "station_id": str(st_id),
                "station_name": info["name"],
                "measured_at": dt.strftime("%Y-%m-%dT%H:00:00+07:00"),
                "boundary_layer_height_m": blh_map.get(t_str),
            }
            for var in HOURLY_VARS:
                arr = hourly.get(var, [])
                row[var] = arr[idx] if idx < len(arr) else None

            # Tính sẵn khoảng cách nhiệt độ - điểm sương để lọc sương mù / ngưng tụ
            t2m = row.get("temperature_2m")
            td2m = row.get("dew_point_2m")
            row["dew_spread_c"] = (
                round(t2m - td2m, 2) if (t2m is not None and td2m is not None) else None
            )
            all_rows.append(row)

        time.sleep(0.5)

    df = pd.DataFrame(all_rows)
    upsert_monthly_csv(df, "weather_hourly", ["station_id", "measured_at"])


def fetch_era5_reanalysis():
    """Tự động kéo bổ sung dữ liệu tái phân tích chuẩn nghiên cứu (ERA5-Land/ERA5) trễ 5 ngày."""
    today = datetime.now(VN_TZ).date()
    end_date = today - timedelta(days=5)
    start_date = today - timedelta(days=10)
    all_rows = []

    for st_id, info in LOCATIONS.items():
        params = {
            "latitude": info["lat"],
            "longitude": info["lon"],
            "start_date": start_date.strftime("%Y-%m-%d"),
            "end_date": end_date.strftime("%Y-%m-%d"),
            "hourly": ",".join(HOURLY_VARS),
            "wind_speed_unit": "ms",
            "timezone": "Asia/Bangkok",
        }
        try:
            resp = requests.get(
                "https://archive-api.open-meteo.com/v1/archive",
                params=params,
                headers=HEADERS,
                timeout=45,
            )
            resp.raise_for_status()
            hourly = resp.json().get("hourly", {})
        except Exception as exc:
            print(f"[WARN] Open-Meteo archive (ERA5) loi tai tram {st_id}: {exc}")
            continue

        times = hourly.get("time", [])
        for idx, t_str in enumerate(times):
            dt = datetime.strptime(t_str, "%Y-%m-%dT%H:%M")
            row = {
                "station_id": str(st_id),
                "station_name": info["name"],
                "measured_at": dt.strftime("%Y-%m-%dT%H:00:00+07:00"),
            }
            for var in HOURLY_VARS:
                arr = hourly.get(var, [])
                row[var] = arr[idx] if idx < len(arr) else None

            t2m = row.get("temperature_2m")
            td2m = row.get("dew_point_2m")
            row["dew_spread_c"] = (
                round(t2m - td2m, 2) if (t2m is not None and td2m is not None) else None
            )
            all_rows.append(row)

        time.sleep(0.5)

    df = pd.DataFrame(all_rows)
    upsert_monthly_csv(df, "weather_era5", ["station_id", "measured_at"])


if __name__ == "__main__":
    fetch_daily_weather_hourly()
    fetch_era5_reanalysis()
