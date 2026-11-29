#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
全港廁所攻略 — 一鍵校對全港公共圖書館 (libraries.json) 及港鐵站 (mtr_toilets.json) 精準座標

原理：
直接透過 OpenStreetMap Overpass API，一次過拉取全港所有公共圖書館 (amenity=library)
及港鐵站 (railway=station) 的真實建築物／車站中心座標（6 位小數精準度），
並自動與本地 libraries.json / mtr_toilets.json 配對覆蓋座標，同時保留所有樓層、閘內外及貼士欄位。

優點：
- 只需 2 次 API 請求，全程約 5-10 秒完成（無需逐個查詢等幾分鐘）
- 座標與網頁 OpenStreetMap 底圖 100% 完全對齊，不會再偏位
"""

import json
import math
import urllib.parse
import urllib.request
from pathlib import Path

OVERPASS_URLS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]
USER_AGENT = "hk-toilet-directory-sync/2.0 (https://github.com/singfeehily/hk-toilet-directory)"


def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return r * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def query_overpass(ql: str) -> list:
    data = urllib.parse.urlencode({"data": ql}).encode("utf-8")
    for url in OVERPASS_URLS:
        try:
            req = urllib.request.Request(url, data=data, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=45) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
                return payload.get("elements", [])
        except Exception as e:
            print(f"⚠️ Overpass 節點 {url} 失敗: {e}")
    return []


def extract_point(el: dict):
    if "lat" in el and "lon" in el:
        return float(el["lat"]), float(el["lon"])
    center = el.get("center")
    if center and "lat" in center and "lon" in center:
        return float(center["lat"]), float(center["lon"])
    return None


def norm(s: str) -> str:
    return (
        s.replace(" ", "")
        .replace("　", "")
        .replace("臺", "台")
        .replace("蔴", "麻")
        .replace("邨", "村")
        .lower()
    )


def get_names(tags: dict) -> list:
    keys = ["name:zh-HK", "name:zh-Hant", "name:zh", "name:yue", "name", "official_name:zh", "alt_name:zh"]
    out = []
    for k in keys:
        v = (tags.get(k) or "").strip()
        if v and v not in out:
            out.append(v)
    return out


def calibrate_libraries():
    path = Path("libraries.json")
    if not path.exists():
        print("⏭️ 找不到 libraries.json，跳過")
        return

    print("📚 正在從 OpenStreetMap 拉取全港公共圖書館真實建築座標...")
    ql = """
    [out:json][timeout:40];
    (
      node["amenity"="library"](22.15,113.82,22.57,114.45);
      way["amenity"="library"](22.15,113.82,22.57,114.45);
      relation["amenity"="library"](22.15,113.82,22.57,114.45);
    );
    out center;
    """
    elements = query_overpass(ql)
    print(f"ℹ️  Overpass 回傳 {len(elements)} 筆圖書館建築點位")

    osm_libs = []
    for el in elements:
        pt = extract_point(el)
        if not pt:
            continue
        names = get_names(el.get("tags") or {})
        if names:
            osm_libs.append((names, [norm(n) for n in names], pt[0], pt[1]))

    data = json.loads(path.read_text(encoding="utf-8"))
    updated = 0
    unmatched = []

    for item in data:
        target = (item.get("Name_tc") or item.get("Name_cn") or "").strip()
        if not target:
            continue
        t_norm = norm(target)
        t_short = norm(target.replace("公共圖書館", ""))
        old_lat, old_lng = float(item["Latitude"]), float(item["Longitude"])

        # 優先精準名配對，其次包含配對，再按距離最近挑選
        candidates = []
        for raw_names, norm_names, lat, lng in osm_libs:
            dist = haversine_m(old_lat, old_lng, lat, lng)
            if dist > 2000:
                continue
            if any(t_norm == nn for nn in norm_names):
                candidates.append((0, dist, lat, lng, raw_names[0]))
            elif any(t_norm in nn or nn in t_norm for nn in norm_names):
                candidates.append((1, dist, lat, lng, raw_names[0]))
            elif len(t_short) >= 2 and any(t_short in nn for nn in norm_names):
                candidates.append((2, dist, lat, lng, raw_names[0]))

        if candidates:
            candidates.sort(key=lambda x: (x[0], x[1]))
            _, dist, new_lat, new_lng, matched_name = candidates[0]
            item["Latitude"] = round(new_lat, 6)
            item["Longitude"] = round(new_lng, 6)
            updated += 1
            print(f"  ✅ {target} -> ({item['Latitude']}, {item['Longitude']}) [配對: {matched_name}, 修正 {dist:.0f}m]")
        else:
            unmatched.append(target)

    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"💾 libraries.json 完成：成功對齊 {updated} / {len(data)} 間圖書館")
    if unmatched:
        print(f"⚠️ 未配對 ({len(unmatched)}): {', '.join(unmatched)}")


def calibrate_mtr():
    path = Path("mtr_toilets.json")
    if not path.exists():
        print("⏭️ 找不到 mtr_toilets.json，跳過")
        return

    print("\n🚇 正在從 OpenStreetMap 拉取全港港鐵站真實中心座標...")
    ql = """
    [out:json][timeout:40];
    (
      node["railway"="station"](22.15,113.82,22.57,114.45);
      way["railway"="station"](22.15,113.82,22.57,114.45);
      relation["railway"="station"](22.15,113.82,22.57,114.45);
    );
    out center;
    """
    elements = query_overpass(ql)
    print(f"ℹ️  Overpass 回傳 {len(elements)} 筆車站點位")

    osm_stations = []
    for el in elements:
        pt = extract_point(el)
        if not pt:
            continue
        names = get_names(el.get("tags") or {})
        if names:
            osm_stations.append((names, [norm(n) for n in names], pt[0], pt[1]))

    data = json.loads(path.read_text(encoding="utf-8"))
    updated = 0

    for item in data:
        raw = (item.get("Name_tc") or "").strip()
        # 例如 "港鐵藍田站洗手間" -> "藍田" / "藍田站"
        station_full = raw.replace("港鐵", "").replace("洗手間", "")
        station_short = station_full.replace("站", "")
        sf_norm, ss_norm = norm(station_full), norm(station_short)
        old_lat, old_lng = float(item["Latitude"]), float(item["Longitude"])

        candidates = []
        for raw_names, norm_names, lat, lng in osm_stations:
            dist = haversine_m(old_lat, old_lng, lat, lng)
            if dist > 1500:
                continue
            if any(nn in (sf_norm, ss_norm) for nn in norm_names):
                candidates.append((0, dist, lat, lng, raw_names[0]))
            elif any(ss_norm in nn for nn in norm_names):
                candidates.append((1, dist, lat, lng, raw_names[0]))

        if candidates:
            candidates.sort(key=lambda x: (x[0], x[1]))
            _, dist, new_lat, new_lng, matched_name = candidates[0]
            item["Latitude"] = round(new_lat, 6)
            item["Longitude"] = round(new_lng, 6)
            updated += 1
            print(f"  ✅ {raw} -> ({item['Latitude']}, {item['Longitude']}) [配對: {matched_name}, 修正 {dist:.0f}m]")

    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"💾 mtr_toilets.json 完成：成功對齊 {updated} / {len(data)} 個港鐵站")


if __name__ == "__main__":
    calibrate_libraries()
    calibrate_mtr()
