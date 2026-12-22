"""下载长沙市六区（岳麓、天心、芙蓉、开福、雨花、望城）的 OpenStreetMap 真实空间数据。

数据保存为 GeoPackage：data/changsha.gpkg，包含三个图层：
- districts: 行政区边界（Polygon/MultiPolygon，含面积 km²）
- pois: 地铁站、学校、医院、公园、咖啡店、酒店、商场等设施点（含所属行政区）
- landmarks: 长沙常见地标参考表（便于自然语言地名解析）
"""

from pathlib import Path
import time
import warnings
import geopandas as gpd
import osmnx as ox
import pandas as pd
import requests
from shapely.geometry import Point

warnings.filterwarnings("ignore")

# 配置 osmnx（用于获取行政区边界）与高速 Overpass 镜像（用于拉取 POI）
ox.settings.timeout = 180
ox.settings.use_cache = True
ox.settings.cache_folder = "data/.osmnx_cache"
OVERPASS_URL = "https://overpass.openstreetmap.fr/api/interpreter"
HTTP_HEADERS = {"User-Agent": "geo-agent-changsha/0.1 (student GIS project)"}

DATA_DIR = Path("data")
DATA_DIR.mkdir(exist_ok=True)
OUTPUT_GPKG = DATA_DIR / "changsha.gpkg"

# 长沙主城六区（UTM 49N = EPSG:32649 用于精确面积和距离计算）
UTM_CRS = "EPSG:32649"
WGS84_CRS = "EPSG:4326"

DISTRICTS = [
    ("岳麓区", ["岳麓区, 长沙市, 湖南省, 中国", "Yuelu District, Changsha, China"]),
    ("天心区", ["天心区, 长沙市, 湖南省, 中国", "Tianxin District, Changsha, China"]),
    ("芙蓉区", ["芙蓉区, 长沙市, 湖南省, 中国", "Furong District, Changsha, China"]),
    ("开福区", ["开福区, 长沙市, 湖南省, 中国", "Kaifu District, Changsha, China"]),
    ("雨花区", ["雨花区, 长沙市, 湖南省, 中国", "Yuhua District, Changsha, China"]),
    ("望城区", ["望城区, 长沙市, 湖南省, 中国", "Wangcheng District, Changsha, China"]),
]

# 需要抓取的 POI 类别与对应的 OSM 标签
POI_CATEGORIES = {
    "地铁站": {"station": "subway"},
    "学校": {"amenity": ["school", "university", "college", "kindergarten"]},
    "医院": {"amenity": ["hospital", "clinic"]},
    "公园": {"leisure": "park"},
    "咖啡店": {"amenity": "cafe"},
    "酒店": {"tourism": "hotel"},
    "商场": {"shop": "mall"},
}

# 长沙常见地标（WGS84 坐标，作为自然语言地名检索兜底）
LANDMARKS = [
    ("五一广场", "商圈地标", "芙蓉区", 112.9766, 28.1944),
    ("岳麓山", "风景名胜", "岳麓区", 112.9369, 28.1835),
    ("橘子洲", "风景名胜", "岳麓区", 112.9619, 28.1886),
    ("长沙国金中心IFS", "商圈地标", "芙蓉区", 112.9772, 28.1924),
    ("湖南大学", "高校", "岳麓区", 112.9445, 28.1784),
    ("中南大学(校本部)", "高校", "岳麓区", 112.9278, 28.1725),
    ("中南大学(新校区)", "高校", "岳麓区", 112.9360, 28.1576),
    ("湖南师范大学", "高校", "岳麓区", 112.9446, 28.1890),
    ("梅溪湖", "风景名胜", "岳麓区", 112.8935, 28.1932),
    ("湖南省博物院", "文化场馆", "开福区", 112.9935, 28.2116),
    ("长沙火车站", "交通枢纽", "芙蓉区", 113.0124, 28.1938),
    ("长沙南站", "交通枢纽", "雨花区", 113.0652, 28.1469),
    ("黄花国际机场", "交通枢纽", "长沙县", 113.2196, 28.1892),
    ("湘雅医院", "医院", "开福区", 112.9822, 28.2143),
    ("烈士公园", "公园", "开福区", 112.9949, 28.2102),
    ("洋湖湿地公园", "公园", "岳麓区", 112.9261, 28.1257),
    ("南门口", "商圈地标", "天心区", 112.9718, 28.1830),
    ("坡子街", "商圈地标", "天心区", 112.9710, 28.1898),
    ("德思勤城市广场", "商圈地标", "雨花区", 113.0145, 28.1112),
    ("万家丽国际购物广场", "商圈地标", "芙蓉区", 113.0308, 28.1967),
]


def fetch_districts() -> gpd.GeoDataFrame:
    print("📍 1/3 正在获取长沙市六区行政边界...")
    rows = []
    for cn_name, queries in DISTRICTS:
        gdf = None
        for q in queries:
            try:
                res = ox.geocode_to_gdf(q)
                if not res.empty and res.geometry.iloc[0].geom_type in ("Polygon", "MultiPolygon"):
                    gdf = res
                    break
            except Exception as e:
                print(f"  ⚠️ 查询 {q} 失败: {e}")
        if gdf is None:
            raise RuntimeError(f"无法获取 {cn_name} 的行政区边界")
        geom = gdf.geometry.iloc[0]
        rows.append({"name": cn_name, "geometry": geom})
        print(f"  ✅ {cn_name} 边界获取成功 ({geom.geom_type})")

    districts_gdf = gpd.GeoDataFrame(rows, crs=WGS84_CRS)
    # 投影到 UTM 49N 计算精确面积（平方千米）
    districts_utm = districts_gdf.to_crs(UTM_CRS)
    districts_gdf["area_km2"] = (districts_utm.geometry.area / 1e6).round(2)
    return districts_gdf


def extract_name(row: pd.Series) -> str:
    for col in ("name:zh", "name", "name:en"):
        val = row.get(col)
        if pd.notna(val) and str(val).strip():
            return str(val).strip()
    return ""


def query_overpass_bbox(bbox: tuple[float, float, float, float], tags: dict) -> list[dict]:
    """向 Overpass API 发送单次 bbox 查询，支持 node / way / relation 并返回中心坐标。"""
    west, south, east, north = bbox
    bbox_str = f"{south},{west},{north},{east}"
    clauses = []
    for k, v in tags.items():
        if isinstance(v, list):
            regex = "|".join(v)
            clauses.append(f'nwr["{k}"~"^({regex})$"]({bbox_str});')
        else:
            clauses.append(f'nwr["{k}"="{v}"]({bbox_str});')
    ql = f"[out:json][timeout:60];({''.join(clauses)});out center;"
    resp = requests.post(OVERPASS_URL, data={"data": ql}, headers=HTTP_HEADERS, timeout=65)
    resp.raise_for_status()
    return resp.json().get("elements", [])


def fetch_pois(districts_gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    print("\n📍 2/3 正在从 OpenStreetMap 获取长沙六区 POI 数据...", flush=True)
    bbox = tuple(districts_gdf.total_bounds)  # (west, south, east, north)
    all_records = []

    for category, tags in POI_CATEGORIES.items():
        print(f"  ⏳ 获取类别：{category} ...", flush=True)
        try:
            elements = query_overpass_bbox(bbox, tags)
        except Exception as e:
            print(f"  ⚠️ 类别 {category} 获取失败: {e}", flush=True)
            continue

        sub_rows = []
        for el in elements:
            el_tags = el.get("tags") or {}
            name = (
                el_tags.get("name:zh")
                or el_tags.get("name")
                or el_tags.get("name:en")
                or ""
            ).strip()
            if not name:
                continue

            if "lon" in el and "lat" in el:
                lon, lat = float(el["lon"]), float(el["lat"])
            elif "center" in el:
                lon, lat = float(el["center"]["lon"]), float(el["center"]["lat"])
            else:
                continue

            sub_type = ""
            for k in ("amenity", "leisure", "tourism", "shop", "station", "school"):
                if el_tags.get(k):
                    sub_type = str(el_tags[k])
                    break

            sub_rows.append(
                {
                    "osm_id": f"{el.get('type', 'osm')}_{el.get('id')}",
                    "name": name,
                    "category": category,
                    "sub_type": sub_type,
                    "lon": round(lon, 6),
                    "lat": round(lat, 6),
                    "geometry": Point(lon, lat),
                }
            )

        if sub_rows:
            df_cat = pd.DataFrame(sub_rows)
            # 同名同类别且坐标非常接近的去重（OSM 常把地铁站站厅和出入口标重复）
            df_cat["lon_r"] = df_cat["lon"].round(3)
            df_cat["lat_r"] = df_cat["lat"].round(3)
            df_cat = df_cat.drop_duplicates(subset=["category", "name", "lon_r", "lat_r"])
            df_cat = df_cat.drop(columns=["lon_r", "lat_r"])
            all_records.append(df_cat)
            print(f"  ✅ {category}: 清洗后保留 {len(df_cat)} 条有名称记录", flush=True)
        else:
            print(f"  ⚠️ 类别 {category} 无有效名称记录", flush=True)
        time.sleep(0.8)  # 礼貌限速

    if not all_records:
        raise RuntimeError("未能获取到任何 POI 数据")

    pois_df = pd.concat(all_records, ignore_index=True)
    pois_gdf = gpd.GeoDataFrame(pois_df, geometry="geometry", crs=WGS84_CRS)

    # 空间连接：只保留落在长沙六区行政边界内的 POI，并标注所属行政区
    joined = gpd.sjoin(
        pois_gdf,
        districts_gdf[["name", "geometry"]].rename(columns={"name": "district"}),
        how="inner",
        predicate="within",
    )
    joined = joined.drop(columns=["index_right"], errors="ignore")
    joined = joined.drop_duplicates(subset=["osm_id"])
    return joined


def build_landmarks() -> gpd.GeoDataFrame:
    print("\n📍 3/3 正在构建长沙常用地标表...")
    rows = [
        {
            "name": name,
            "category": cat,
            "district": dist,
            "lon": lon,
            "lat": lat,
            "geometry": Point(lon, lat),
        }
        for name, cat, dist, lon, lat in LANDMARKS
    ]
    return gpd.GeoDataFrame(rows, crs=WGS84_CRS)


def main():
    districts_gdf = fetch_districts()
    pois_gdf = fetch_pois(districts_gdf)
    landmarks_gdf = build_landmarks()

    if OUTPUT_GPKG.exists():
        OUTPUT_GPKG.unlink()

    districts_gdf.to_file(OUTPUT_GPKG, layer="districts", driver="GPKG")
    pois_gdf.to_file(OUTPUT_GPKG, layer="pois", driver="GPKG")
    landmarks_gdf.to_file(OUTPUT_GPKG, layer="landmarks", driver="GPKG")

    print("\n" + "=" * 55)
    print(f"🎉 长沙真实空间数据已保存到: {OUTPUT_GPKG.resolve()}")
    print("\n【行政区概览】")
    print(districts_gdf[["name", "area_km2"]].to_string(index=False))
    print("\n【各类 POI 覆盖统计】")
    print(pois_gdf.groupby(["category", "district"]).size().unstack(fill_value=0))
    print(f"\n总计：{len(districts_gdf)} 个行政区，{len(pois_gdf)} 条 POI，{len(landmarks_gdf)} 个常用地标")


if __name__ == "__main__":
    main()
