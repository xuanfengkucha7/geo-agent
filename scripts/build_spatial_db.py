"""将 data/changsha.gpkg 导入 DuckDB Spatial 空间数据库（data/changsha.duckdb）。

关键 GIS 设计：
- 同时保存 WGS84（EPSG:4326，用于网页地图显示）与 UTM 49N（EPSG:32649，单位为米，用于精确缓冲区/距离计算）。
- 所有空间分析都由 DuckDB Spatial 扩展（ST_DWithin / ST_Distance / ST_Intersects 等）通过标准空间 SQL 执行。
"""

from pathlib import Path
import duckdb
import geopandas as gpd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
GPKG_PATH = PROJECT_ROOT / "data" / "changsha.gpkg"
DB_PATH = PROJECT_ROOT / "data" / "changsha.duckdb"
UTM_CRS = "EPSG:32649"


def main():
    if not GPKG_PATH.exists():
        raise FileNotFoundError(f"找不到 {GPKG_PATH}，请先运行 scripts/fetch_changsha_data.py")

    if DB_PATH.exists():
        DB_PATH.unlink()

    print("🦆 正在初始化 DuckDB Spatial 空间数据库...")
    con = duckdb.connect(str(DB_PATH))
    con.execute("INSTALL spatial; LOAD spatial;")

    # 1. 导入行政区表（districts）
    districts = gpd.read_file(GPKG_PATH, layer="districts")
    districts_utm = districts.to_crs(UTM_CRS)
    districts_df = districts[["name", "area_km2"]].copy()
    districts_df["wkt_4326"] = districts.geometry.to_wkt()
    districts_df["wkt_utm"] = districts_utm.geometry.to_wkt()
    # 行政区中心点，用于地图快速定位
    centroids = districts_utm.geometry.centroid.to_crs("EPSG:4326")
    districts_df["center_lon"] = centroids.x.round(6)
    districts_df["center_lat"] = centroids.y.round(6)

    con.register("districts_raw", districts_df)
    con.execute(
        """
        CREATE TABLE districts AS
        SELECT
            name,
            area_km2,
            center_lon,
            center_lat,
            ST_GeomFromText(wkt_4326) AS geom,
            ST_GeomFromText(wkt_utm)  AS geom_utm
        FROM districts_raw;
        """
    )

    # 2. 导入 POI 表（pois）
    pois = gpd.read_file(GPKG_PATH, layer="pois")
    pois_utm = pois.to_crs(UTM_CRS)
    pois_df = pois[["osm_id", "name", "category", "sub_type", "district", "lon", "lat"]].copy()
    pois_df["wkt_4326"] = pois.geometry.to_wkt()
    pois_df["wkt_utm"] = pois_utm.geometry.to_wkt()

    con.register("pois_raw", pois_df)
    con.execute(
        """
        CREATE TABLE pois AS
        SELECT
            osm_id,
            name,
            category,
            sub_type,
            district,
            lon,
            lat,
            ST_GeomFromText(wkt_4326) AS geom,
            ST_GeomFromText(wkt_utm)  AS geom_utm
        FROM pois_raw;
        """
    )

    # 3. 导入地标表（landmarks）
    landmarks = gpd.read_file(GPKG_PATH, layer="landmarks")
    landmarks_utm = landmarks.to_crs(UTM_CRS)
    landmarks_df = landmarks[["name", "category", "district", "lon", "lat"]].copy()
    landmarks_df["wkt_4326"] = landmarks.geometry.to_wkt()
    landmarks_df["wkt_utm"] = landmarks_utm.geometry.to_wkt()

    con.register("landmarks_raw", landmarks_df)
    con.execute(
        """
        CREATE TABLE landmarks AS
        SELECT
            name,
            category,
            district,
            lon,
            lat,
            ST_GeomFromText(wkt_4326) AS geom,
            ST_GeomFromText(wkt_utm)  AS geom_utm
        FROM landmarks_raw;
        """
    )

    # 验证空间 SQL 能否正常工作
    d_cnt = con.execute("SELECT COUNT(*) FROM districts").fetchone()[0]
    p_cnt = con.execute("SELECT COUNT(*) FROM pois").fetchone()[0]
    l_cnt = con.execute("SELECT COUNT(*) FROM landmarks").fetchone()[0]

    sample = con.execute(
        """
        SELECT s.name AS school, m.name AS subway, ROUND(ST_Distance(s.geom_utm, m.geom_utm)) AS dist_m
        FROM pois s
        JOIN pois m ON ST_DWithin(s.geom_utm, m.geom_utm, 500)
        WHERE s.category = '学校' AND m.category = '地铁站' AND s.district = '岳麓区'
        ORDER BY dist_m ASC
        LIMIT 5;
        """
    ).fetchall()

    con.close()

    print(f"✅ 数据库构建完成: {DB_PATH}")
    print(f"   - districts: {d_cnt} 条")
    print(f"   - pois:      {p_cnt} 条")
    print(f"   - landmarks: {l_cnt} 条")
    print("\n🔎 空间 SQL 自检（岳麓区离地铁站 500m 内的前 5 所学校）：")
    for row in sample:
        print(f"   - {row[0]} 距离 {row[1]} 约 {int(row[2])} 米")


if __name__ == "__main__":
    main()
