"""将 SpatialDB 的空间 SQL 能力封装为大模型可直接调用的工具集（Function Calling）。

关键工程设计（面试亮点）：
- 上下文分离（Payload Separation）：数据库返回的 GeoJSON 边界和大量坐标点只存入
  ToolContext.map_layers 供前端地图渲染，不塞进大模型上下文，大幅节省 Token 并提升推理准确率。
- 全程记录工具调用轨迹（ToolContext.traces），便于前端展示 Agent 思考步骤与答辩演示。
"""

from __future__ import annotations

from dataclasses import dataclass, field
import time
from typing import Any, Callable

from .spatial_db import SpatialDB, VALID_CATEGORIES, VALID_DISTRICTS


@dataclass
class ToolTrace:
    tool_name: str
    args: dict[str, Any]
    summary: str
    elapsed_ms: int


@dataclass
class ToolContext:
    """单轮对话期间的工具状态容器（保存轨迹和地图图层）。"""

    db: SpatialDB
    traces: list[ToolTrace] = field(default_factory=list)
    map_layers: dict[str, Any] = field(default_factory=dict)

    def reset_turn(self) -> None:
        self.traces.clear()
        self.map_layers.clear()

    def record(self, name: str, args: dict[str, Any], raw_result: dict[str, Any], elapsed_ms: int) -> dict[str, Any]:
        # 分离地图可视化数据，不把大体积 GeoJSON 塞给大模型
        layers = raw_result.pop("map_layers", None)
        if layers:
            for k, v in layers.items():
                if v:
                    self.map_layers[k] = v

        if "error" in raw_result:
            summary = f"提示: {raw_result['error']}"
        elif "total_count" in raw_result:
            summary = f"命中 {raw_result['total_count']} 条记录"
        elif "ranking" in raw_result:
            summary = f"完成 {len(raw_result['ranking'])} 个行政区统计排名"
        elif "distance_km" in raw_result:
            summary = f"直线距离 {raw_result['distance_km']} km"
        elif "districts" in raw_result:
            summary = f"返回 {len(raw_result['districts'])} 个行政区概览"
        elif "items" in raw_result:
            summary = f"返回 {len(raw_result['items'])} 条记录"
        else:
            summary = "执行成功"

        self.traces.append(ToolTrace(tool_name=name, args=args, summary=summary, elapsed_ms=elapsed_ms))
        return raw_result


def create_gis_tools(ctx: ToolContext) -> list[Callable[..., dict[str, Any]]]:
    """创建绑定了 ToolContext 的 GIS 工具函数列表。"""

    def list_changsha_overview() -> dict[str, Any]:
        """获取长沙市六区（岳麓区、天心区、芙蓉区、开福区、雨花区、望城区）的面积和数据库内各类 POI 的总数量概览。

        当用户询问数据库里有哪些区域、支持哪些类别、或整体概况时调用此工具。
        """
        t0 = time.perf_counter()
        res = ctx.db.list_districts()
        return ctx.record("list_changsha_overview", {}, res, int((time.perf_counter() - t0) * 1000))

    def search_pois(
        category: str = "",
        district: str = "",
        keyword: str = "",
        limit: int = 25,
    ) -> dict[str, Any]:
        """按设施类别、行政区和名称关键词查询长沙市的 POI 设施。

        Args:
            category: 设施类别，支持：地铁站、学校、医院、公园、咖啡店、酒店、商场（留空表示不限类别）。
            district: 长沙行政区名，支持：岳麓区、天心区、芙蓉区、开福区、雨花区、望城区（留空表示长沙六区）。
            keyword: 名称关键词，例如 "中学"、"小学"、"湘雅"、"星巴克"（留空表示不过滤）。
            limit: 最多返回多少条明细，默认 25，最大 100。
        """
        t0 = time.perf_counter()
        args = {"category": category, "district": district, "keyword": keyword, "limit": limit}
        res = ctx.db.search_pois(
            category=category or None,
            district=district or None,
            keyword=keyword or None,
            limit=limit,
        )
        return ctx.record("search_pois", args, res, int((time.perf_counter() - t0) * 1000))

    def find_pois_near_place(
        place_name: str,
        target_category: str,
        radius_m: float = 1000.0,
        district: str = "",
        keyword: str = "",
        limit: int = 25,
    ) -> dict[str, Any]:
        """缓冲区空间查询：查找长沙某个具体地点/地标周边指定半径（米）内的目标设施。

        适用场景举例：“五一广场周围 1 公里内有哪些咖啡店？”、“中南大学周边 800 米内有哪些地铁站？”。

        Args:
            place_name: 中心地名或地标名，例如 "五一广场"、"岳麓山"、"湖南大学"、"长沙南站"。
            target_category: 要查找的目标类别：地铁站、学校、医院、公园、咖啡店、酒店、商场。
            radius_m: 缓冲区半径，单位为米（例如 500、1000、2000）。
            district: 可选，限定结果所属行政区（如 "岳麓区"），留空不限。
            keyword: 可选，过滤目标名称关键词（如 "小学"、"中学"）。
            limit: 最多返回条数，默认 25。
        """
        t0 = time.perf_counter()
        args = {
            "place_name": place_name,
            "target_category": target_category,
            "radius_m": radius_m,
            "district": district,
            "keyword": keyword,
            "limit": limit,
        }
        res = ctx.db.find_pois_near_place(
            place_name=place_name,
            target_category=target_category,
            radius_m=radius_m,
            district=district or None,
            keyword=keyword or None,
            limit=limit,
        )
        return ctx.record("find_pois_near_place", args, res, int((time.perf_counter() - t0) * 1000))

    def find_pois_near_category(
        anchor_category: str,
        target_category: str,
        radius_m: float = 500.0,
        district: str = "",
        target_keyword: str = "",
        limit: int = 30,
    ) -> dict[str, Any]:
        """两类要素之间的空间邻近/叠加分析：查找距离某类设施指定半径内的另一类设施。

        适用场景举例：“找出岳麓区离地铁站 500 米以内的学校”、“天心区离医院 1 公里内的酒店”。

        Args:
            anchor_category: 参考设施类别（建立缓冲区的一方），例如 "地铁站"、"医院"、"公园"。
            target_category: 目标设施类别（被筛选的一方），例如 "学校"、"酒店"、"咖啡店"。
            radius_m: 空间邻近距离阈值，单位为米，默认 500。
            district: 可选，限定目标设施所在行政区（如 "岳麓区"），留空表示长沙六区。
            target_keyword: 可选，对目标设施名称做关键词过滤（如只找 "小学" 或 "中学"）。
            limit: 最多返回条数，默认 30。
        """
        t0 = time.perf_counter()
        args = {
            "anchor_category": anchor_category,
            "target_category": target_category,
            "radius_m": radius_m,
            "district": district,
            "target_keyword": target_keyword,
            "limit": limit,
        }
        res = ctx.db.find_pois_near_category(
            anchor_category=anchor_category,
            target_category=target_category,
            radius_m=radius_m,
            district=district or None,
            target_keyword=target_keyword or None,
            limit=limit,
        )
        return ctx.record("find_pois_near_category", args, res, int((time.perf_counter() - t0) * 1000))

    def find_nearest_pois(
        place_name: str,
        target_category: str,
        top_k: int = 5,
        district: str = "",
    ) -> dict[str, Any]:
        """最近邻分析（KNN）：查找距离某个地点最近的 K 个指定类别设施。

        适用场景举例：“离五一广场最近的 3 家医院是哪几家？”、“岳麓山附近最近的地铁站是哪个？”。

        Args:
            place_name: 起点地名，例如 "五一广场"、"岳麓山"、"长沙南站"。
            target_category: 目标设施类别：地铁站、学校、医院、公园、咖啡店、酒店、商场。
            top_k: 返回最近的几个，默认 5。
            district: 可选，限定行政区。
        """
        t0 = time.perf_counter()
        args = {
            "place_name": place_name,
            "target_category": target_category,
            "top_k": top_k,
            "district": district,
        }
        res = ctx.db.find_nearest_pois(
            place_name=place_name,
            target_category=target_category,
            top_k=top_k,
            district=district or None,
        )
        return ctx.record("find_nearest_pois", args, res, int((time.perf_counter() - t0) * 1000))

    def count_and_rank_by_district(category: str) -> dict[str, Any]:
        """分区统计与密度排名：按长沙六个行政区统计某类设施的总数与空间密度（个/平方千米）并从高到低排名。

        适用场景举例：“长沙各区地铁站数量和密度排名”、“哪个区的医院最多？”。

        Args:
            category: 设施类别：地铁站、学校、医院、公园、咖啡店、酒店、商场。
        """
        t0 = time.perf_counter()
        args = {"category": category}
        res = ctx.db.count_and_rank_by_district(category=category)
        return ctx.record("count_and_rank_by_district", args, res, int((time.perf_counter() - t0) * 1000))

    def calculate_distance_between_places(place1: str, place2: str) -> dict[str, Any]:
        """计算长沙两个地名/地标之间的精确直线距离（基于 UTM 49N 投影坐标）。

        Args:
            place1: 第一个地名，例如 "岳麓山"、"湖南大学"。
            place2: 第二个地名，例如 "五一广场"、"长沙南站"。
        """
        t0 = time.perf_counter()
        args = {"place1": place1, "place2": place2}
        res = ctx.db.calculate_distance_places(place1=place1, place2=place2)
        return ctx.record("calculate_distance_between_places", args, res, int((time.perf_counter() - t0) * 1000))

    return [
        list_changsha_overview,
        search_pois,
        find_pois_near_place,
        find_pois_near_category,
        find_nearest_pois,
        count_and_rank_by_district,
        calculate_distance_between_places,
    ]


__all__ = [
    "ToolContext",
    "ToolTrace",
    "create_gis_tools",
    "VALID_CATEGORIES",
    "VALID_DISTRICTS",
]
