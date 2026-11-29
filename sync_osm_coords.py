#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
全港廁所攻略 — 雙引擎座標精準校對腳本 (sync_osm_coords.py v2)

引擎 1（主力）：香港政府資科辦 (OGCIO) 官方地址解析服務 API (als.ogcio.gov.hk)
  - 直接查閱香港政府官方 WGS84 座標，速度極快、不會被 GitHub Actions 封鎖。
引擎 2（後備）：OpenStreetMap Nominatim API
  - 若政府 API 未能匹配（例如部分港鐵站），自動以 1.2km 範圍框反查 OSM 真實座標。
"""

import json
import math
import time
import urllib.parse
import urllib.request
from pathlib import Path

USER_AGENT = "hk-toilet-directory-sync/3.0 (https://github.com/singfeehily/hk-toilet-directory)"


def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return r * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def lookup_hk_als(query: str, near_lat: float, near_lng: float, max_dist_m: float = 1200.0):
    """使用香港政府 OGCIO Address Lookup Service (ALS) 查詢官方 WGS84 座標"""
    params = urllib.parse.urlencode({"q": query, "n": "3"})
    url = f"https://www.als.ogcio.gov.hk/lookup?{params}"
    req = urllib.request.Request(
        url,
        headers={"Accept": "application/json", "User-Agent": USER_AGENT},
    )
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        suggestions = payload.get("SuggestedAddress") or []
        best = None
        best_dist = float("inf")
        for s in suggestions:
            prem = (s.get("Address") or {}).get("PremisesAddress") or {}
            geo = prem.get("GeospatialInformation")
            geo_list = geo if isinstance(geo, list) else ([geo] if isinstance(geo, dict) else [])
            for g in geo_list:
                lat = g.get("Latitude")
                lng = g.get("Longitude")
                if lat is None or lng is None:
                    continue
                lat_f, lng_f = float(lat), float(lng)
                d = haversine_m(near_lat, near_lng, lat_f, lng_f)
                if d < best_dist and d <= max_dist_m:
                    best_dist = d
                    best = (round(lat_f, 6), round(lng_f, 6), d)
        return best
    except Exception:
        return None


def lookup_nominatim(query: str, near_lat: float, near_lng: float, max_dist_m: float = 1200.0):
    """後備：使用 OpenStreetMap Nominatim 在原座標附近範圍框內反查"""
    viewbox = f"{near_lng - 0.015},{near_lat + 0.015},{near_lng + 0.015},{near_lat - 0.015}"
    params = urllib.parse.urlencode({
        "q": query,
        "format": "jsonv2",
        "limit": "3",
        "countrycodes": "hk",
        "viewbox": viewbox,
        "bounded": "1",
    })
    url = f"https://nominatim.openstreetmap.org/search?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            results = json.loads(resp.read().decode("utf-8"))
        best = None
        best_dist = float("inf")
        for r in results:
            lat_f, lng_f = float(r["lat"]), float(r["lon"])
            d = haversine_m(near_lat, near_lng, lat_f, lng_f)
            if d < best_dist and d <= max_dist_m:
                best_dist = d
                best = (round(lat_f, 6), round(lng_f, 6), d)
        return best
    except Exception:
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
        addr = (item.get("Address_tc") or item.get("Address_cn") or "").strip()
        old_lat, old_lng = float(item["Latitude"]), float(item["Longitude"])

        # 優先用完整地址查政府 ALS，其次用圖書館名查 ALS，最後用 Nominatim
        res = None
        src = ""
        if addr:
            res = lookup_hk_als(addr, old_lat, old_lng)
            src = "HK-ALS(地址)"
        if not res and name:
            res = lookup_hk_als(name, old_lat, old_lng)
            src = "HK-ALS(名稱)"
        if not res and name:
            time.sleep(1.0)
            res = lookup_nominatim(name, old_lat, old_lng)
            src = "OSM-Nominatim"

        if res:
            new_lat, new_lng, diff = res
            if diff > 5:
                item["Latitude"] = new_lat
                item["Longitude"] = new_lng
                updated += 1
                print(f"  [{idx}/{len(data)}] ✅ {name} -> ({new_lat}, {new_lng}) [{src}, 修正 {diff:.0f}m]")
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

        res = lookup_hk_als(station_q, old_lat, old_lng, max_dist_m=1000.0)
        src = "HK-ALS"
        if not res:
            time.sleep(1.0)
            res = lookup_nominatim(station_q, old_lat, old_lng, max_dist_m=1000.0)
            src = "OSM-Nominatim"

        if res:
            new_lat, new_lng, diff = res
            if diff > 5:
                item["Latitude"] = new_lat
                item["Longitude"] = new_lng
                updated += 1
                print(f"  [{idx}/{len(data)}] ✅ {raw_name} -> ({new_lat}, {new_lng}) [{src}, 修正 {diff:.0f}m]")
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
