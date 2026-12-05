import os
import time
import urllib3
import requests
import pandas as pd
from datetime import datetime, timedelta, timezone

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

VN_TZ = timezone(timedelta(hours=7))
DATA_DIR = "data"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; HanoiAQRefCrawler/1.0)"}

# 1. Cấu hình moitruongthudo.vn
MTTD_STATIONS = {
    48: "Cong vien Nhan Chinh - Khuat Duy Tien",
    14: "So 46 pho Luu Quang Vu",
    15: "Minh Khai - Bac Tu Liem",
}

# 2. Cấu hình tedp.vn (Hà Nội)
HANOI_PROVINCE_ID = "28429342215451431160939106671"
AQI_LEVELS = [0, 50, 100, 150, 200, 300, 400, 500]
BREAKPOINTS = {
    "PM205": [0, 25, 50, 80, 150, 250, 350, 500],
    "PM10":  [0, 50, 150, 250, 350, 420, 500, 600],
    "O3":    [0, 160, 200, 300, 400, 800, 1000, 1200],
    "SO2":   [0, 125, 350, 550, 800, 1600, 2100, 2630],
    "NO2":   [0, 100, 200, 700, 1200, 2350, 3100, 3850],
    "CO":    [0, 10000, 30000, 45000, 60000, 90000, 120000, 150000],
}


def safe_get_json(url: str, params: dict = None, timeout: int = 30):
    try:
        r = requests.get(url, params=params, headers=HEADERS, timeout=timeout)
        r.raise_for_status()
        return r.json()
    except requests.exceptions.SSLError:
        r = requests.get(url, params=params, headers=HEADERS, timeout=timeout, verify=False)
        r.raise_for_status()
        return r.json()


def vn_aqi_to_ugm3(param: str, aqi_val: float):
    bps = BREAKPOINTS.get(param)
    if bps is None or aqi_val is None or aqi_val < 0 or aqi_val >= 500:
        return None
    for i in range(len(AQI_LEVELS) - 1):
        i_low, i_high = AQI_LEVELS[i], AQI_LEVELS[i + 1]
        if i_low <= aqi_val <= i_high:
            bp_low, bp_high = bps[i], bps[i + 1]
            val = ((aqi_val - i_low) / (i_high - i_low)) * (bp_high - bp_low) + bp_low
            return round(val, 4)
    return None


def upsert_monthly_csv(df: pd.DataFrame, prefix: str, pk_cols: list):
    if df.empty:
        return
    os.makedirs(DATA_DIR, exist_ok=True)
    df["ym"] = df["measured_at"].str.slice(0, 7)  # YYYY-MM

    for ym, group in df.groupby("ym"):
        path = os.path.join(DATA_DIR, f"{prefix}_{ym}.csv")
        new_part = group.drop(columns=["ym"])
        if os.path.exists(path):
            old_part = pd.read_csv(path, dtype={"station_id": str})
            combined = pd.concat([old_part, new_part], ignore_index=True)
            combined = combined.drop_duplicates(subset=pk_cols, keep="last")
        else:
            combined = new_part.drop_duplicates(subset=pk_cols, keep="last")

        combined = combined.sort_values(by=["measured_at", "station_id", "parameter"])
        combined.to_csv(path, index=False, encoding="utf-8")
        print(f"[SAVED] {path}: {len(combined)} dong")


def crawl_moitruongthudo():
    rows = []
    for st_id, st_name in MTTD_STATIONS.items():
        url = f"https://moitruongthudo.vn/public/dailystat/{st_id}"
        try:
            payload = safe_get_json(url)
        except Exception as e:
            print(f"[WARN] MTTD tram {st_id} loi: {e}")
            continue

        for param, items in payload.items():
            if not isinstance(items, list):
                continue
            by_dt = {}
            for entry in items:
                t_str, v_str = entry.get("time"), entry.get("value")
                if not t_str or v_str is None:
                    continue
                try:
                    dt = datetime.strptime(t_str.strip(), "%Y-%m-%d %H:%M")
                    by_dt[dt] = float(v_str)
                except (ValueError, TypeError):
                    continue

            for dt in sorted(by_dt.keys()):
                val = by_dt[dt]
                # Loc bug moc 00:00 bi gan nham gia tri 00:05 ngay hom truoc
                if dt.hour == 0 and dt.minute == 0:
                    prev_0005 = dt - timedelta(days=1) + timedelta(minutes=5)
                    if prev_0005 in by_dt and abs(by_dt[prev_0005] - val) < 1e-6:
                        continue

                # Lam tron len dau gio (H:00) de khop khung tinh trung binh gio cua TEDP
                if dt.minute == 0:
                    hour_end = dt
                else:
                    hour_end = dt.replace(minute=0) + timedelta(hours=1)

                is_hold = int(dt.hour in (0, 12) and 45 <= dt.minute <= 55)
                rows.append({
                    "station_id": str(st_id),
                    "station_name": st_name,
                    "parameter": param,
                    "measured_at": dt.strftime("%Y-%m-%dT%H:%M:00+07:00"),
                    "hour_end": hour_end.strftime("%Y-%m-%dT%H:00:00+07:00"),
                    "value_ugm3": val,
                    "is_hold_window": is_hold,
                })
        time.sleep(1)

    df = pd.DataFrame(rows)
    upsert_monthly_csv(df, "mttd_5min", ["station_id", "parameter", "measured_at"])


def crawl_tedp():
    now = datetime.now(VN_TZ)
    start = now - timedelta(hours=48)
    st_url = (
        "https://tedp.vn/api/stations/search/"
        "findByIsPublicAndStationTypeAndNullableProvinceId"
    )
    try:
        st_data = safe_get_json(st_url, {
            "stationType": 4,
            "isPublic": "true",
            "provinceId": HANOI_PROVINCE_ID,
        })
        stations = st_data.get("_embedded", {}).get("stations", [])
    except Exception as e:
        print(f"[WARN] TEDP danh sach tram loi: {e}")
        return

    rows = []
    hour_url = (
        "https://tedp.vn/api/aqi_hour/search/"
        "findByStationIdAndGetTimeBetweenOrderByGetTimeDesc"
    )
    for st in stations:
        st_id = str(st["stationId"])
        st_code = st.get("stationCode", "")
        st_name = st.get("stationName", "")
        try:
            h_data = safe_get_json(hour_url, {
                "stationId": st_id,
                "from": start.strftime("%Y-%m-%dT%H:%M:%S"),
                "to": now.strftime("%Y-%m-%dT%H:%M:%S"),
            })
            records = h_data.get("_embedded", {}).get("aqi_hour", [])
        except Exception as e:
            print(f"[WARN] TEDP aqi_hour {st_code} loi: {e}")
            continue

        for rec in records:
            measured_at = rec["getTime"] + "+07:00"
            data = rec.get("data") or {}
            for param, val in data.items():
                if param == "aqi" or val is None:
                    continue
                conc = vn_aqi_to_ugm3(param, float(val))
                conc_type = "nowcast_12h" if param in ("PM205", "PM10") else "avg_1h"
                rows.append({
                    "station_id": st_id,
                    "station_code": st_code,
                    "station_name": st_name,
                    "measured_at": measured_at,
                    "parameter": param,
                    "vn_aqi": round(float(val), 4),
                    "conc_ugm3": conc,
                    "conc_type": conc_type,
                })
        time.sleep(0.5)

    df = pd.DataFrame(rows)
    upsert_monthly_csv(df, "tedp_hourly", ["station_id", "parameter", "measured_at"])


if __name__ == "__main__":
    crawl_moitruongthudo()
    crawl_tedp()
