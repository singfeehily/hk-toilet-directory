#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
全港廁所攻略 — export.geojson 座標反查自動補全工具 (enrich_export_geojson.py)

功能：
1. 讀取 export.geojson，自動過濾已廢棄／已拆卸／私人／禁區點位。
2. 自動合併 30 米內的無名重複點位（例如同一公園分開標記的男廁、女廁）。
3. 針對缺少「名稱」或「地址」的社區／公園洗手間，呼叫免費 OpenStreetMap Nominatim API
   自動反查該座標的繁體中文公園名、地標名與街道地址。
4. 內置斷點續傳（geocode_cache.json）：每查 20 筆自動存檔，隨時 Ctrl+C 中斷再重跑也不會重頭查。
5. 預設輸出為 export_enriched.geojson；加上 --overwrite 參數可直接覆蓋 export.geojson。

用法：
  先試跑 10 筆測試效果：
    python enrich_export_geojson.py --limit 10

  跑完全部並直接覆蓋 export.geojson：
    python enrich_export_geojson.py --overwrite
"""

import argparse
import json
import math
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

INPUT_FILE = Path("export.geojson")
OUTPUT_FILE = Path("export_enriched.geojson")
CACHE_FILE = Path("geocode_cache.json")

USER_AGENT = "hk-toilet-directory-enricher/1.0 (https://github.com/singfeehily/hk-toilet-directory)"
RATE_LIMIT_SEC = 1.15  # Nominatim 免費 API 規定每秒最多 1 次請求


def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return r * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def get_geojson_center(geom: dict):
    if not geom or "coordinates" not in geom:
        return None
    gtype = geom.get("type")
    coords = geom.get("coordinates")
    if gtype == "Point" and len(coords) >= 2:
        return float(coords[1]), float(coords[0])
    ring = None
    if gtype == "Polygon" and coords and coords[0]:
        ring = coords[0]
    elif gtype == "MultiPolygon" and coords and coords[0] and coords[0][0]:
        ring = coords[0][0]
    if ring:
        lat = sum(c[1] for c in ring) / len(ring)
        lng = sum(c[0] for c in ring) / len(ring)
        return float(lat), float(lng)
    return None


def reverse_geocode(lat: float, lng: float) -> dict:
    """呼叫 Nominatim API 反查繁體中文地標與地址"""
    params = urllib.parse.urlencode({
        "format": "jsonv2",
        "lat": f"{lat:.6f}",
        "lon": f"{lng:.6f}",
        "zoom": "18",
        "addressdetails": "1",
        "accept-language": "zh-HK,zh-Hant,zh",
    })
    url = f"https://nominatim.openstreetmap.org/reverse?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
        print(f"  ⚠️ API 請求失敗 ({lat:.5f}, {lng:.5f}): {e}")
        return {}


def build_name_and_address(geo_resp: dict, existing_name: str, existing_addr: str):
    """從 Nominatim 回傳結果整理出乾淨的中文名稱與地址"""
    addr_obj = geo_resp.get("address") or {}
    poi_name = (geo_resp.get("name") or "").strip()

    # 挑選最貼切的地標名（公園、遊樂場、郊野公園、建築物、屋苑等）
    landmark_keys = [
        "leisure", "park", "tourism", "amenity", "building",
        "shop", "neighbourhood", "quarter", "suburb", "village", "road"
    ]
    landmark = poi_name
    if not landmark or landmark in ("洗手間", "公廁", "廁所", "Toilets", "Public Toilet"):
        landmark = ""
        for k in landmark_keys:
            val = (addr_obj.get(k) or "").strip()
            if val and val not in ("香港", "Hong Kong", "洗手間", "公廁"):
                landmark = val
                break

    new_name = existing_name
    if not new_name and landmark:
        if any(s in landmark for s in ("洗手間", "公廁", "廁所")):
            new_name = landmark
        else:
            new_name = f"{landmark}洗手間"

    # 組合乾淨中文地址：分區 + 街道 + 門牌
    suburb = (
        addr_obj.get("suburb")
        or addr_obj.get("quarter")
        or addr_obj.get("city_district")
        or addr_obj.get("town")
        or addr_obj.get("village")
        or ""
    ).strip()
    road = (addr_obj.get("road") or addr_obj.get("pedestrian") or addr_obj.get("path") or "").strip()
    house_no = (addr_obj.get("house_number") or "").strip()

    parts = []
    if suburb and suburb not in ("香港", "Hong Kong"):
        parts.append(suburb)
    if road and road != suburb:
        parts.append(road + (f" {house_no}" if house_no else ""))
    elif landmark and landmark != suburb and not parts:
        parts.append(landmark)

    new_addr = existing_addr
    if not new_addr and parts:
        new_addr = " ".join(parts)

    return new_name, new_addr


def main():
    parser = argparse.ArgumentParser(description="座標反查自動補全 export.geojson 名稱與地址")
    parser.add_argument("--limit", type=int, default=0, help="限制本次最多查詢幾筆（0=全部，建議先用 --limit 10 測試）")
    parser.add_argument("--overwrite", action="store_true", help="完成後直接覆蓋 export.geojson")
    args = parser.parse_args()

    if not INPUT_FILE.exists():
        print(f"❌ 找不到 {INPUT_FILE}，請將本腳本放在與 export.geojson 相同的資料夾。")
        return

    with INPUT_FILE.open("r", encoding="utf-8") as f:
        geo = json.load(f)

    # 載入斷點快取
    cache = {}
    if CACHE_FILE.exists():
        try:
            with CACHE_FILE.open("r", encoding="utf-8") as f:
                cache = json.load(f)
            print(f"ℹ️  已載入快取 {len(cache)} 筆紀錄（將自動跳過已查詢點位）")
        except Exception:
            cache = {}

    raw_features = geo.get("features", [])
    cleaned_features = []
    seen_coords = []

    # 步驟 1：過濾無效點位 & 合併 30 米內的無名重複點
    for feat in raw_features:
        props = feat.get("properties") or {}
        if (
            props.get("abandoned") == "yes"
            or props.get("demolished:building")
            or props.get("access") in ("no", "private", "permit")
            or props.get("border_zone") == "yes"
        ):
            continue

        center = get_geojson_center(feat.get("geometry"))
        if not center:
            continue
        lat, lng = center

        raw_name = (
            props.get("name:zh")
            or props.get("name:zh-HK")
            or props.get("name:yue")
            or props.get("name:zh_CN")
            or props.get("name")
            or props.get("addr:housename")
            or ""
        ).strip()

        # 若無名且 30 米內已有其他點位，視為同地點（如男女廁分開標記）直接跳過
        if not raw_name and any(haversine_m(lat, lng, clat, clng) < 30 for clat, clng in seen_coords):
            continue

        seen_coords.append((lat, lng))
        cleaned_features.append((feat, lat, lng, raw_name))

    print(f"ℹ️  原始點位：{len(raw_features)} → 過濾去重後：{len(cleaned_features)}")

    # 步驟 2：逐筆反查缺名或缺地址的點位
    queried_this_run = 0
    enriched_count = 0

    try:
        for idx, (feat, lat, lng, raw_name) in enumerate(cleaned_features, 1):
            props = feat.setdefault("properties", {})
            existing_addr = (
                props.get("addr:full")
                or props.get("addr:street:zh")
                or props.get("addr:street")
                or props.get("addr:place")
                or ""
            ).strip()

            # 如果已經有中文名同地址，唔使再查
            if raw_name and existing_addr:
                continue

            cache_key = str(props.get("@id") or f"{lat:.5f},{lng:.5f}")

            if cache_key in cache:
                res_name, res_addr = cache[cache_key].get("name", ""), cache[cache_key].get("addr", "")
            else:
                if args.limit > 0 and queried_this_run >= args.limit:
                    continue

                geo_resp = reverse_geocode(lat, lng)
                queried_this_run += 1
                res_name, res_addr = build_name_and_address(geo_resp, raw_name, existing_addr)
                cache[cache_key] = {"name": res_name, "addr": res_addr}

                print(f"[{queried_this_run}] ({lat:.5f}, {lng:.5f}) → 名稱: {res_name or '—'} ｜ 地址: {res_addr or '—'}")

                # 每 20 筆存一次快取，防止中斷白跑
                if queried_this_run % 20 == 0:
                    with CACHE_FILE.open("w", encoding="utf-8") as cf:
                        json.dump(cache, cf, ensure_ascii=False, indent=2)

                time.sleep(RATE_LIMIT_SEC)

            if not raw_name and res_name:
                props["name:zh"] = res_name
                enriched_count += 1
            if not existing_addr and res_addr:
                props["addr:full"] = res_addr

    except KeyboardInterrupt:
        print("\n⏸️  已手動中斷！正在保存目前進度至快取與輸出檔...")

    # 保存快取
    with CACHE_FILE.open("w", encoding="utf-8") as cf:
        json.dump(cache, cf, ensure_ascii=False, indent=2)

    # 保存結果 GeoJSON
    out_geo = {
        "type": "FeatureCollection",
        "generator": geo.get("generator", "overpass-turbo"),
        "copyright": geo.get("copyright", ""),
        "timestamp": geo.get("timestamp", ""),
        "features": [item[0] for item in cleaned_features],
    }

    target_path = INPUT_FILE if args.overwrite else OUTPUT_FILE
    with target_path.open("w", encoding="utf-8") as of:
        json.dump(out_geo, of, ensure_ascii=False)

    print("=" * 55)
    print(f"✅ 本次完成！新查詢 API：{queried_this_run} 筆｜已補全名稱：{enriched_count} 筆")
    print(f"💾 快取已存：{CACHE_FILE}（共 {len(cache)} 筆）")
    print(f"📄 已輸出：{target_path}")
    print("=" * 55)


if __name__ == "__main__":
    main()
