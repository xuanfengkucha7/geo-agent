"""安全只读空间 SQL 查询层（基于 DuckDB Spatial，语法与 PostGIS 高度一致）。

安全与工程特性：
1. 只读连接（read_only=True），杜绝意外写入或删表。
2. 全程使用参数化查询（? 占位符），防止 SQL 注入。
3. 所有米制距离/缓冲区计算均在长沙 UTM 49N 投影坐标系（EPSG:32649）下完成，
   地图展示坐标使用 WGS84（EPSG:4326）。
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import duckdb

from .config import get_settings

# 类别同义词归一化，提升自然语言容错率
CATEGORY_ALIASES: dict[str, str] = {
    "地铁站": "地铁站",
    "地铁": "地铁站",
    "地铁口": "地铁站",
    "轨道交通": "地铁站",
    "学校": "学校",
    "中小学": "学校",
    "小学": "学校",
    "中学": "学校",
    "高中": "学校",
    "初中": "学校",
    "大学": "学校",
    "高校": "学校",
    "幼儿园": "学校",
    "医院": "医院",
    "诊所": "医院",
    "医疗": "医院",
    "公园": "公园",
    "湿地公园": "公园",
    "咖啡店": "咖啡店",
    "咖啡馆": "咖啡店",
    "咖啡": "咖啡店",
    "酒店": "酒店",
    "宾馆": "酒店",
    "住宿": "酒店",
    "商场": "商场",
    "购物中心": "商场",
}

VALID_DISTRICTS = ("岳麓区", "天心区", "芙蓉区", "开福区", "雨花区", "望城区")
VALID_CATEGORIES = ("地铁站", "学校", "医院", "公园", "咖啡店", "酒店", "商场")


def normalize_category(raw: str | None) -> str | None:
    if not raw:
        return None
    text = raw.strip()
    if text in CATEGORY_ALIASES:
        return CATEGORY_ALIASES[text]
    for alias, canon in CATEGORY_ALIASES.items():
        if alias in text:
            return canon
    return text


def normalize_district(raw: str | None) -> str | None:
    if not raw:
        return None
    text = raw.strip()
    if text in ("长沙", "长沙市", "全市", "全部", "所有", "all"):
        return None
    for d in VALID_DISTRICTS:
        if d == text or d.replace("区", "") == text or d in text:
            return d
    return text


class SpatialDB:
    """长沙空间数据库只读查询引擎。"""

    def __init__(self, db_path: Path | None = None):
        self.db_path = Path(db_path or get_settings().duckdb_path)
        if not self.db_path.exists():
            raise FileNotFoundError(
                f"找不到空间数据库 {self.db_path}，请先运行 scripts/fetch_changsha_data.py 和 scripts/build_spatial_db.py"
            )

    def _connect(self) -> duckdb.DuckDBPyConnection:
        con = duckdb.connect(str(self.db_path), read_only=True)
        con.execute("LOAD spatial;")
        return con

    def get_district_geojson(self, district_names: list[str] | None = None) -> list[dict[str, Any]]:
        """获取指定行政区（或全部六区）的 GeoJSON，用于前端地图高亮。"""
        with self._connect() as con:
            if district_names:
                placeholders = ",".join(["?"] * len(district_names))
                rows = con.execute(
                    f"""
                    SELECT name, area_km2, center_lon, center_lat, ST_AsGeoJSON(geom) AS geojson
                    FROM districts
                    WHERE name IN ({placeholders})
                    """,
                    district_names,
                ).fetchall()
            else:
                rows = con.execute(
                    """
                    SELECT name, area_km2, center_lon, center_lat, ST_AsGeoJSON(geom) AS geojson
                    FROM districts
                    ORDER BY name
                    """
                ).fetchall()

        return [
            {
                "name": r[0],
                "area_km2": r[1],
                "center_lon": r[2],
                "center_lat": r[3],
                "geojson": json.loads(r[4]),
            }
            for r in rows
        ]

    def list_districts(self) -> dict[str, Any]:
        """列出长沙六区基本面积与各类 POI 统计。"""
        with self._connect() as con:
            dist_rows = con.execute(
                """
                SELECT d.name, d.area_km2, COUNT(p.osm_id) AS total_pois
                FROM districts d
                LEFT JOIN pois p ON d.name = p.district
                GROUP BY d.name, d.area_km2
                ORDER BY total_pois DESC
                """
            ).fetchall()
            cat_rows = con.execute(
                """
                SELECT category, COUNT(*) AS cnt
                FROM pois
                GROUP BY category
                ORDER BY cnt DESC
                """
            ).fetchall()

        districts_info = [
            {"district": r[0], "area_km2": float(r[1]), "total_pois": int(r[2])}
            for r in dist_rows
        ]
        categories_info = [{"category": r[0], "count": int(r[1])} for r in cat_rows]
        return {
            "districts": districts_info,
            "categories": categories_info,
            "map_layers": {
                "districts": self.get_district_geojson(),
            },
        }

    def resolve_place(self, place_name: str) -> dict[str, Any] | None:
        """将地名解析为精确坐标（依次检索 landmarks -> pois -> districts）。"""
        q = place_name.strip()
        if not q:
            return None

        with self._connect() as con:
            # 1. 优先查常用地标表（精确 -> 模糊）
            row = con.execute(
                """
                SELECT name, category, district, lon, lat, ST_X(geom_utm), ST_Y(geom_utm)
                FROM landmarks
                WHERE name = ? OR name ILIKE ?
                ORDER BY CASE WHEN name = ? THEN 0 ELSE 1 END, LENGTH(name) ASC
                LIMIT 1
                """,
                [q, f"%{q}%", q],
            ).fetchone()
            if row:
                return {
                    "source": "landmark",
                    "name": row[0],
                    "category": row[1],
                    "district": row[2],
                    "lon": float(row[3]),
                    "lat": float(row[4]),
                    "utm_x": float(row[5]),
                    "utm_y": float(row[6]),
                }

            # 2. 查 POI 表
            row = con.execute(
                """
                SELECT name, category, district, lon, lat, ST_X(geom_utm), ST_Y(geom_utm)
                FROM pois
                WHERE name = ? OR name ILIKE ?
                ORDER BY CASE WHEN name = ? THEN 0 ELSE 1 END, LENGTH(name) ASC
                LIMIT 1
                """,
                [q, f"%{q}%", q],
            ).fetchone()
            if row:
                return {
                    "source": "poi",
                    "name": row[0],
                    "category": row[1],
                    "district": row[2],
                    "lon": float(row[3]),
                    "lat": float(row[4]),
                    "utm_x": float(row[5]),
                    "utm_y": float(row[6]),
                }

            # 3. 查行政区中心点
            dist_norm = normalize_district(q)
            row = con.execute(
                """
                SELECT name, '行政区', name, center_lon, center_lat,
                       ST_X(ST_Centroid(geom_utm)), ST_Y(ST_Centroid(geom_utm))
                FROM districts
                WHERE name = ?
                LIMIT 1
                """,
                [dist_norm or q],
            ).fetchone()
            if row:
                return {
                    "source": "district",
                    "name": row[0],
                    "category": row[1],
                    "district": row[2],
                    "lon": float(row[3]),
                    "lat": float(row[4]),
                    "utm_x": float(row[5]),
                    "utm_y": float(row[6]),
                }

        return None

    def search_pois(
        self,
        category: str | None = None,
        district: str | None = None,
        keyword: str | None = None,
        limit: int = 30,
    ) -> dict[str, Any]:
        """按类别、行政区、名称关键词查询 POI。"""
        cat = normalize_category(category)
        dist = normalize_district(district)
        limit = max(1, min(int(limit), 100))

        conditions = []
        params: list[Any] = []
        if cat:
            conditions.append("category = ?")
            params.append(cat)
        if dist:
            conditions.append("district = ?")
            params.append(dist)
        if keyword and keyword.strip():
            conditions.append("name ILIKE ?")
            params.append(f"%{keyword.strip()}%")

        where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""

        with self._connect() as con:
            total = con.execute(f"SELECT COUNT(*) FROM pois {where_sql}", params).fetchone()[0]
            rows = con.execute(
                f"""
                SELECT name, category, sub_type, district, lon, lat
                FROM pois
                {where_sql}
                ORDER BY district, name
                LIMIT ?
                """,
                [*params, limit],
            ).fetchall()

        items = [
            {
                "name": r[0],
                "category": r[1],
                "sub_type": r[2],
                "district": r[3],
                "lon": float(r[4]),
                "lat": float(r[5]),
            }
            for r in rows
        ]
        return {
            "total_count": int(total),
            "returned_count": len(items),
            "filters": {"category": cat, "district": dist, "keyword": keyword},
            "items": items,
            "map_layers": {
                "districts": self.get_district_geojson([dist]) if dist else [],
                "points": items,
            },
        }

    def find_pois_near_place(
        self,
        place_name: str,
        target_category: str,
        radius_m: float = 1000.0,
        district: str | None = None,
        keyword: str | None = None,
        limit: int = 30,
    ) -> dict[str, Any]:
        """缓冲区查询：查找某地标/地点周边 radius_m 米内的指定类别 POI。"""
        anchor = self.resolve_place(place_name)
        if not anchor:
            return {"error": f"未在长沙数据库中找到地点“{place_name}”，可尝试更常见的地名或行政区名。"}

        cat = normalize_category(target_category)
        dist = normalize_district(district)
        radius_m = max(50.0, min(float(radius_m), 20000.0))
        limit = max(1, min(int(limit), 100))

        conditions = [
            "ST_DWithin(geom_utm, ST_Point(?, ?), ?)",
        ]
        params: list[Any] = [anchor["utm_x"], anchor["utm_y"], radius_m]

        if cat:
            conditions.append("category = ?")
            params.append(cat)
        if dist:
            conditions.append("district = ?")
            params.append(dist)
        if keyword and keyword.strip():
            conditions.append("name ILIKE ?")
            params.append(f"%{keyword.strip()}%")

        where_sql = " AND ".join(conditions)

        with self._connect() as con:
            total = con.execute(f"SELECT COUNT(*) FROM pois WHERE {where_sql}", params).fetchone()[0]
            rows = con.execute(
                f"""
                SELECT name, category, sub_type, district, lon, lat,
                       ROUND(ST_Distance(geom_utm, ST_Point(?, ?)), 1) AS dist_m
                FROM pois
                WHERE {where_sql}
                ORDER BY dist_m ASC
                LIMIT ?
                """,
                [anchor["utm_x"], anchor["utm_y"], *params, limit],
            ).fetchall()

        items = [
            {
                "name": r[0],
                "category": r[1],
                "sub_type": r[2],
                "district": r[3],
                "lon": float(r[4]),
                "lat": float(r[5]),
                "distance_m": float(r[6]),
            }
            for r in rows
        ]
        return {
            "anchor": {
                "name": anchor["name"],
                "district": anchor["district"],
                "lon": anchor["lon"],
                "lat": anchor["lat"],
            },
            "radius_m": radius_m,
            "target_category": cat,
            "total_count": int(total),
            "returned_count": len(items),
            "items": items,
            "map_layers": {
                "districts": self.get_district_geojson([dist]) if dist else [],
                "anchors": [anchor],
                "buffers": [
                    {
                        "name": f"{anchor['name']} ({int(radius_m)}m 缓冲区)",
                        "lon": anchor["lon"],
                        "lat": anchor["lat"],
                        "radius_m": radius_m,
                    }
                ],
                "points": items,
            },
        }

    def find_pois_near_category(
        self,
        anchor_category: str,
        target_category: str,
        radius_m: float = 500.0,
        district: str | None = None,
        target_keyword: str | None = None,
        limit: int = 40,
    ) -> dict[str, Any]:
        """空间叠加/邻近连接查询：例如“岳麓区离地铁站 500 米内的学校”。"""
        a_cat = normalize_category(anchor_category)
        t_cat = normalize_category(target_category)
        dist = normalize_district(district)
        radius_m = max(50.0, min(float(radius_m), 10000.0))
        limit = max(1, min(int(limit), 100))

        t_conditions = ["t.category = ?"]
        params: list[Any] = [radius_m, t_cat, a_cat]

        if dist:
            t_conditions.append("t.district = ?")
            params.append(dist)
        if target_keyword and target_keyword.strip():
            t_conditions.append("t.name ILIKE ?")
            params.append(f"%{target_keyword.strip()}%")

        where_sql = " AND ".join(t_conditions) + " AND a.category = ?"
        # 重新组织参数顺序，严格对齐 SQL 中的 ? 顺序
        query_params: list[Any] = [radius_m, t_cat]
        if dist:
            query_params.append(dist)
        if target_keyword and target_keyword.strip():
            query_params.append(f"%{target_keyword.strip()}%")
        query_params.append(a_cat)

        with self._connect() as con:
            rows = con.execute(
                f"""
                WITH matched AS (
                    SELECT
                        t.osm_id,
                        t.name AS target_name,
                        t.category AS target_category,
                        t.sub_type AS target_sub_type,
                        t.district AS target_district,
                        t.lon AS target_lon,
                        t.lat AS target_lat,
                        a.name AS anchor_name,
                        a.lon AS anchor_lon,
                        a.lat AS anchor_lat,
                        ROUND(ST_Distance(t.geom_utm, a.geom_utm), 1) AS dist_m,
                        ROW_NUMBER() OVER (
                            PARTITION BY t.osm_id
                            ORDER BY ST_Distance(t.geom_utm, a.geom_utm) ASC
                        ) AS rn
                    FROM pois t
                    JOIN pois a ON ST_DWithin(t.geom_utm, a.geom_utm, ?)
                    WHERE {where_sql}
                )
                SELECT target_name, target_category, target_sub_type, target_district,
                       target_lon, target_lat, anchor_name, anchor_lon, anchor_lat, dist_m
                FROM matched
                WHERE rn = 1
                ORDER BY dist_m ASC
                """,
                query_params,
            ).fetchall()

        total_count = len(rows)
        sliced = rows[:limit]

        items = []
        anchors_seen: dict[str, dict[str, Any]] = {}
        for r in sliced:
            items.append(
                {
                    "name": r[0],
                    "category": r[1],
                    "sub_type": r[2],
                    "district": r[3],
                    "lon": float(r[4]),
                    "lat": float(r[5]),
                    "nearest_anchor": r[6],
                    "distance_m": float(r[9]),
                }
            )
            if r[6] not in anchors_seen:
                anchors_seen[r[6]] = {
                    "name": r[6],
                    "category": a_cat,
                    "lon": float(r[7]),
                    "lat": float(r[8]),
                }

        anchors_list = list(anchors_seen.values())
        return {
            "anchor_category": a_cat,
            "target_category": t_cat,
            "district": dist or "长沙六区",
            "radius_m": radius_m,
            "total_count": total_count,
            "returned_count": len(items),
            "items": items,
            "map_layers": {
                "districts": self.get_district_geojson([dist]) if dist else [],
                "anchors": anchors_list,
                "buffers": [
                    {
                        "name": f"{a['name']} ({int(radius_m)}m)",
                        "lon": a["lon"],
                        "lat": a["lat"],
                        "radius_m": radius_m,
                    }
                    for a in anchors_list[:25]
                ],
                "points": items,
            },
        }

    def find_nearest_pois(
        self,
        place_name: str,
        target_category: str,
        top_k: int = 5,
        district: str | None = None,
    ) -> dict[str, Any]:
        """最近邻分析（KNN）：查找距离某地点最近的 K 个指定类别 POI。"""
        anchor = self.resolve_place(place_name)
        if not anchor:
            return {"error": f"未在长沙数据库中找到地点“{place_name}”。"}

        cat = normalize_category(target_category)
        dist = normalize_district(district)
        top_k = max(1, min(int(top_k), 30))

        conditions = ["category = ?"]
        params: list[Any] = [anchor["utm_x"], anchor["utm_y"], cat]
        if dist:
            conditions.append("district = ?")
            params.append(dist)

        where_sql = " AND ".join(conditions)

        with self._connect() as con:
            rows = con.execute(
                f"""
                SELECT name, category, sub_type, district, lon, lat,
                       ROUND(ST_Distance(geom_utm, ST_Point(?, ?)), 1) AS dist_m
                FROM pois
                WHERE {where_sql}
                ORDER BY dist_m ASC
                LIMIT ?
                """,
                [*params, top_k],
            ).fetchall()

        items = [
            {
                "name": r[0],
                "category": r[1],
                "sub_type": r[2],
                "district": r[3],
                "lon": float(r[4]),
                "lat": float(r[5]),
                "distance_m": float(r[6]),
            }
            for r in rows
        ]
        return {
            "anchor": {
                "name": anchor["name"],
                "district": anchor["district"],
                "lon": anchor["lon"],
                "lat": anchor["lat"],
            },
            "target_category": cat,
            "top_k": top_k,
            "items": items,
            "map_layers": {
                "districts": self.get_district_geojson([dist]) if dist else [],
                "anchors": [anchor],
                "points": items,
            },
        }

    def count_and_rank_by_district(self, category: str) -> dict[str, Any]:
        """按行政区统计某类设施的数量与空间密度（个/km²）并排名。"""
        cat = normalize_category(category)
        with self._connect() as con:
            rows = con.execute(
                """
                SELECT d.name,
                       d.area_km2,
                       COUNT(p.osm_id) AS cnt,
                       ROUND(COUNT(p.osm_id) / NULLIF(d.area_km2, 0), 3) AS density_per_km2
                FROM districts d
                LEFT JOIN pois p ON d.name = p.district AND p.category = ?
                GROUP BY d.name, d.area_km2
                ORDER BY cnt DESC, density_per_km2 DESC
                """,
                [cat],
            ).fetchall()

        ranking = [
            {
                "rank": idx + 1,
                "district": r[0],
                "area_km2": float(r[1]),
                "count": int(r[2]),
                "density_per_km2": float(r[3] or 0.0),
            }
            for idx, r in enumerate(rows)
        ]
        return {
            "category": cat,
            "total_count": sum(r["count"] for r in ranking),
            "ranking": ranking,
            "map_layers": {
                "districts": self.get_district_geojson(),
                "choropleth": {r["district"]: r["count"] for r in ranking},
            },
        }

    def calculate_distance_places(self, place1: str, place2: str) -> dict[str, Any]:
        """计算长沙两个地名之间的直线距离（基于 UTM 49N 投影坐标，同时给出球面参考值）。"""
        p1 = self.resolve_place(place1)
        p2 = self.resolve_place(place2)
        if not p1:
            return {"error": f"未找到地点：{place1}"}
        if not p2:
            return {"error": f"未找到地点：{place2}"}

        dx = p1["utm_x"] - p2["utm_x"]
        dy = p1["utm_y"] - p2["utm_y"]
        dist_m = round(math.hypot(dx, dy), 1)
        dist_km = round(dist_m / 1000.0, 2)

        return {
            "from": {"name": p1["name"], "lon": p1["lon"], "lat": p1["lat"]},
            "to": {"name": p2["name"], "lon": p2["lon"], "lat": p2["lat"]},
            "distance_m": dist_m,
            "distance_km": dist_km,
            "map_layers": {
                "anchors": [p1, p2],
                "lines": [
                    {
                        "name": f"{p1['name']} → {p2['name']} ({dist_km} km)",
                        "coords": [[p1["lat"], p1["lon"]], [p2["lat"], p2["lon"]]],
                    }
                ],
            },
        }
