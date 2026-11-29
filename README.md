🧻 全港廁所攻略地圖 (HK Toilet Directory)

一個專為香港人而設嘅互動式全港洗手間搜尋地圖，整合全港 18 區商場、食環署公廁、康文署體育館、社區設施及公園洗手間，提供樓層攻略、無障礙／育嬰室篩選、即時定位同步行導航功能。

🌐 線上體驗： https://singfeehily.github.io/hk-toilet-directory/

✨ 主要功能

🗺️ 全屏互動地圖與智能聚合：採用 Leaflet 及 MarkerCluster，縮放流暢不卡頓，支援點擊平滑聚焦。

🏬 齊全商場與樓層攻略：收錄全港核心旗艦商場及各區屋邨商場，提供具體洗手間樓層、少人排隊貼士、育嬰室及無障礙資訊。

🚨 一鍵「急搵最近」：自動獲取 GPS 定位，即時鎖定最近洗手間、規劃地圖步行路線及估算步行分鐘，亦支援一鍵跳轉 Google Maps 導航。

🔍 多維度即時篩選：

分類篩選：商場、精選推薦、公廁、體育館、社區設施、流動便溺設施、我的收藏

條件篩選：全港 18 區、♿ 無障礙設施、🕒 24 小時開放、🍼 育嬰室

關鍵字搜尋：支援搜尋地區、商場中英文名、地址、樓層及備註

❤️ 個人收藏 & 🌙 深色模式：支援本機儲存常用洗手間清單，並提供日間／深色模式一鍵切換。

📱 跨裝置響應式設計：針對手機優化（支援三段式底部抽屜上下掃動手勢、Safe Area 適配及防自動放大），同時兼顧平板及桌面瀏覽體驗。

📊 數據來源與整合架構

本網站透過前端並行載入多組開放數據與精選補丁，並內置座標去重及無效設施過濾機制：

檔案名稱

數據來源與用途

malls.json

全港 18 區精選大型商場資料庫（含詳細樓層及貼士）

osm_malls.geojson

OpenStreetMap 全港屋邨及各區商場座標補充庫

mall_floors.json

屋邨及各區商場嘅樓層、地址及攻略補丁檔

toilets.xml

香港政府 DATA.GOV.HK 食環署公廁及流動廁所官方資料（已過濾非廁所設施）

facility-sc.json

香港政府 DATA.GOV.HK 康文署體育館官方資料

toilets.json

社區會堂及其他公營設施補充資料

export.geojson

OpenStreetMap 公園／社區洗手間數據（已透過座標反查補全中文名稱與地址）

🤖 自動更新與維護工具

每月自動同步政府資料：透過 GitHub Actions (.github/workflows/update-gov-data.yml)，每月 1 號香港時間早上 08:00 自動從政府官網下載並驗證最新嘅 toilets.xml 及 facility-sc.json，如有更新即自動部署至 GitHub Pages。

座標反查補全腳本 (enrich_export_geojson.py)：使用 Python 標準庫呼叫 OpenStreetMap Nominatim API，自動為無名公園／社區洗手間補齊中文地標名稱與街道地址，支援斷點續傳。

🛠️ 技術棧

前端：HTML5、CSS3 (Glassmorphism + Responsive Design)、Vanilla JavaScript

地圖與外掛：Leaflet、Leaflet.markercluster、Leaflet Routing Machine

底圖與路線：OpenStreetMap、OSRM

部署與自動化：GitHub Pages、GitHub Actions

📄 資料版權與免責聲明

政府設施數據來自香港特別行政區政府「資料一線通」(DATA.GOV.HK)。

地圖底圖及部分地點數據來自 © OpenStreetMap contributors (ODbL)。

洗手間開放時間、樓層及設施狀態可能隨時變動，一切以現場實際情況為準。
