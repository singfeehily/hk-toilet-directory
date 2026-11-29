#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
全港廁所攻略 — 雙引擎座標精準校對腳本 (sync_osm_coords.py v3)

引擎 1（主力）：香港地政總署 GeoInfo Map 官方 API (geodata.gov.hk/gs/api/v1.0.0/locationSearch)
  - 直接以「設施名稱」（如：沙田公共圖書館、藍田公共圖書館、港鐵沙田站）查詢香港政府官方
    HK1980 方格網座標，再以地政總署公式精準轉換為 WGS84 經緯度（誤差約 1-2 米）。
  - 避免共用地址（如沙田大會堂與沙田圖書館同為源禾路1號）導致查錯棟的問題。
引擎 2（後備）：Photon OpenStreetMap 地理編碼 API (photon.komoot.io)
  - 若地政總署 API 未有匹配，自動改用 Photon 反查 OpenStreetMap 座標。
"""

import json
import math
import time
import urllib.parse
import urllib.request
from pathlib import Path

USER_AGENT = "hk-toilet-directory-sync/4.0 (https://github.com/singfeehily/hk-toilet-directory)"
_err_counts = {"geodata": 0, "photon": 0}


def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return r * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def hk1980_to_wgs84(easting: float, northing: float):
    """香港地政總署 HK1980 方格網 (EPSG:2326) -> WGS84 (EPSG:4326)"""
    N0 = 819069.80
    E0 = 836694.05
    phi0 = math.radians(22.0 + 18.0 / 60.0 + 43.68 / 3600.0)
    lam0 = math.radians(114.0 + 10.0 / 60.0 + 42.80 / 3600.0)
    m0 = 1.0
    a = 6378388.0
    f = 1.0 / 297.0
    e2 = 2 * f - f * f

    A0 = 1.0 - e2 / 4.0 - 3.0 * e2 * e2 / 64.0
    A2 = (3.0 / 8.0) * (e2 + e2 * e2 / 4.0)
    A4 = (15.0 / 256.0) * e2 * e2

    M0 = a * (A0 * phi0 - A2 * math.sin(2 * phi0) + A4 * math.sin(4 * phi0))
    dN = northing - N0
    dE = easting - E0
    M = (dN + M0) / m0

    phi_p = M / (a * A0)
    for _ in range(6):
        Mp = a * (A0 * phi_p - A2 * math.sin(2 * phi_p) + A4 * math.sin(4 * phi_p))
        dMp = a * (A0 - 2 * A2 * math.cos(2 * phi_p) + 4 * A4 * math.cos(4 * phi_p))
        phi_p += (M - Mp) / dMp

    sin_p = math.sin(phi_p)
    cos_p = math.cos(phi_p)
    tan_p = math.tan(phi_p)
    v_p = a / math.sqrt(1.0 - e2 * sin_p * sin_p)
    rho_p = a * (1.0 - e2) / ((1.0 - e2 * sin_p * sin_p) ** 1.5)
    psi_p = v_p / rho_p

    lat_hk80 = phi_p - (tan_p / (m0 * rho_p)) * (dE * dE / (2.0 * m0 * v_p))
    lam_hk80 = lam0 + (dE / (m0 * v_p * cos_p)) - (dE ** 3 / (6.0 * (m0 * v_p) ** 3 * cos_p)) * (psi_p + 2.0 * tan_p * tan_p)

    lat_wgs84 = math.degrees(lat_hk80) - (5.5 / 3600.0)
    lng_wgs84 = math.degrees(lam_hk80) + (8.8 / 3600.0)
    return round(lat_wgs84, 6), round(lng_wgs84, 6)


def lookup_geodata_hk(query: str, near_lat: float, near_lng: float, max_dist_m: float = 1500.0):
    """引擎 1：香港地政總署 GeoInfo Map Location Search API"""
    params = urllib.parse.urlencode({"q": query})
    url = f"https://geodata.gov.hk/gs/api/v1.0.0/locationSearch?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            results = json.loads(resp.read().decode("utf-8"))
        if not isinstance(results, list):
            return None
        best = None
        best_dist = float("inf")
        for r in results[:5]:
            x, y = r.get("x"), r.get("y")
            if x is None or y is None:
                continue
            lat_f, lng_f = hk1980_to_wgs84(float(x), float(y))
            d = haversine_m(near_lat, near_lng, lat_f, lng_f)
            if d < best_dist and d <= max_dist_m:
                best_dist = d
                best = (lat_f, lng_f, d, r.get("nameZH") or r.get("nameEN") or "")
        return best
    except Exception as e:
        _err_counts["geodata"] += 1
        if _err_counts["geodata"] <= 3:
            print(f"    [DEBUG] geodata.gov.hk 錯誤 ({query}): {e}")
        return None


def lookup_photon(query: str, near_lat: float, near_lng: float, max_dist_m: float = 1500.0):
    """引擎 2（後備）：Photon OpenStreetMap Geocoder"""
    params = urllib.parse.urlencode({
        "q": query,
        "lat": str(near_lat),
        "lon": str(near_lng),
        "limit": "3",
    })
    url = f"https://photon.komoot.io/api/?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        features = payload.get("features") or []
        best = None
        best_dist = float("inf")
        for f in features:
            coords = (f.get("geometry") or {}).get("coordinates")
            if not coords or len(coords) < 2:
                continue
            lng_f, lat_f = float(coords[0]), float(coords[1])
            d = haversine_m(near_lat, near_lng, lat_f, lng_f)
            if d < best_dist and d <= max_dist_m:
                best_dist = d
                props = f.get("properties") or {}
                best = (round(lat_f, 6), round(lng_f, 6), d, props.get("name") or "")
        return best
    except Exception as e:
        _err_counts["photon"] += 1
        if _err_counts["photon"] <= 3:
            print(f"    [DEBUG] photon.komoot.io 錯誤 ({query}): {e}")
        return None


def calibrate_libraries():
    path = Path("libraries.json")
    if not path.exists():
        print("⏭️ 找不到 libraries.json，跳過")
        return

    data = json.loads(path.read_text(encoding="utf-8"))
    updated = 0
    print(f"📚 開始校對 {len(data)} 間公共圖書館座標...")

    for idx, item in enumerate(data, 1):
        name = (item.get("Name_tc") or item.get("Name_cn") or "").strip()
        old_lat, old_lng = float(item["Latitude"]), float(item["Longitude"])

        # 優先用「圖書館名稱」查地政總署官方 API（精準鎖定圖書館建築，避免共用地址查錯棟）
        res = lookup_geodata_hk(name, old_lat, old_lng)
        src = "地政總署GeoInfo"
        if not res:
            res = lookup_photon(name, old_lat, old_lng)
            src = "OSM-Photon"

        if res:
            new_lat, new_lng, diff, matched = res
            if diff > 5:
                item["Latitude"] = new_lat
                item["Longitude"] = new_lng
                updated += 1
                print(f"  [{idx}/{len(data)}] ✅ {name} -> ({new_lat}, {new_lng}) [{src}: {matched}, 修正 {diff:.0f}m]")
            else:
                print(f"  [{idx}/{len(data)}] ℹ️  {name}: 座標已準確 (偏差 {diff:.0f}m)")
        else:
            print(f"  [{idx}/{len(data)}] ⚠️  {name}: 查無更精確結果，保留現有座標")

        time.sleep(0.15)

    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"💾 libraries.json 校對完成：共更新 {updated} / {len(data)} 間圖書館\n")


def calibrate_mtr():
    path = Path("mtr_toilets.json")
    if not path.exists():
        print("⏭️ 找不到 mtr_toilets.json，跳過")
        return

    data = json.loads(path.read_text(encoding="utf-8"))
    updated = 0
    print(f"🚇 開始校對 {len(data)} 個港鐵站座標...")

    for idx, item in enumerate(data, 1):
        raw_name = (item.get("Name_tc") or "").strip()
        station_q = raw_name.replace("洗手間", "")  # 例如 "港鐵沙田站"
        old_lat, old_lng = float(item["Latitude"]), float(item["Longitude"])

        res = lookup_geodata_hk(station_q, old_lat, old_lng, max_dist_m=1000.0)
        src = "地政總署GeoInfo"
        if not res:
            res = lookup_photon(station_q, old_lat, old_lng, max_dist_m=1000.0)
            src = "OSM-Photon"

        if res:
            new_lat, new_lng, diff, matched = res
            if diff > 5:
                item["Latitude"] = new_lat
                item["Longitude"] = new_lng
                updated += 1
                print(f"  [{idx}/{len(data)}] ✅ {raw_name} -> ({new_lat}, {new_lng}) [{src}: {matched}, 修正 {diff:.0f}m]")
            else:
                print(f"  [{idx}/{len(data)}] ℹ️  {raw_name}: 座標已準確 (偏差 {diff:.0f}m)")
        else:
            print(f"  [{idx}/{len(data)}] ⚠️  {raw_name}: 查無更精確結果，保留現有座標")

        time.sleep(0.15)

    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"💾 mtr_toilets.json 校對完成：共更新 {updated} / {len(data)} 個港鐵站\n")


if __name__ == "__main__":
    calibrate_libraries()
    calibrate_mtr()
