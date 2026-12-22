"""Geo-Agent 网页演示界面（Streamlit + Folium 交互式地图）。

启动命令：
    uv run streamlit run app.py
"""

from __future__ import annotations

import folium
import streamlit as st
from streamlit_folium import st_folium

from geo_agent import GeoAgent

st.set_page_config(
    page_title="Geo-Agent · 长沙空间分析智能助手",
    page_icon="🗺️",
    layout="wide",
)

EXAMPLE_QUESTIONS = [
    "岳麓区离地铁站 500 米以内有哪些学校？",
    "五一广场周边 1 公里内有哪些咖啡店？",
    "长沙各区地铁站数量和密度排名怎么样？",
    "离湖南大学最近的 5 家医院是哪几家？",
    "岳麓山到五一广场的直线距离有多远？",
    "介绍一下数据库覆盖了长沙哪些区域和设施类别？",
]


def get_agent() -> GeoAgent:
    if "agent" not in st.session_state:
        st.session_state.agent = GeoAgent()
    return st.session_state.agent


def build_map(map_layers: dict) -> folium.Map:
    """根据 Agent 返回的 map_layers 动态构建 Folium 交互式地图。"""
    # 默认居中长沙五一广场；使用 OpenStreetMap WGS84 底图，与数据库 EPSG:4326 坐标严格对齐（无 GCJ-02 偏移）
    m = folium.Map(location=[28.1944, 112.9766], zoom_start=12, tiles="OpenStreetMap")

    bounds: list[list[float]] = []

    # 1. 行政区边界（支持分区数量热力着色）
    districts = map_layers.get("districts") or []
    choropleth = map_layers.get("choropleth") or {}
    max_val = max(choropleth.values()) if choropleth else 0

    for d in districts:
        name = d["name"]
        cnt = choropleth.get(name)
        if choropleth and max_val > 0 and cnt is not None:
            ratio = cnt / max_val
            fill_opacity = 0.15 + 0.45 * ratio
            fill_color = "#1f77b4"
            tooltip_text = f"{name}（面积 {d['area_km2']} km²，数量：{cnt}）"
        else:
            fill_opacity = 0.08
            fill_color = "#2b8cbe"
            tooltip_text = f"{name}（面积 {d['area_km2']} km²）"

        folium.GeoJson(
            d["geojson"],
            name=name,
            style_function=lambda _, fc=fill_color, fo=fill_opacity: {
                "fillColor": fc,
                "color": "#1d4ed8",
                "weight": 2,
                "fillOpacity": fo,
            },
            tooltip=tooltip_text,
        ).add_to(m)

    # 2. 缓冲区圆圈
    for buf in map_layers.get("buffers") or []:
        folium.Circle(
            location=[buf["lat"], buf["lon"]],
            radius=buf["radius_m"],
            color="#f97316",
            weight=1.5,
            fill=True,
            fill_color="#fb923c",
            fill_opacity=0.14,
            tooltip=buf.get("name", "缓冲区"),
        ).add_to(m)
        bounds.append([buf["lat"], buf["lon"]])

    # 3. 测距连线
    for line in map_layers.get("lines") or []:
        folium.PolyLine(
            locations=line["coords"],
            color="#dc2626",
            weight=3,
            dash_array="6, 6",
            tooltip=line.get("name", "测距线"),
        ).add_to(m)
        bounds.extend(line["coords"])

    # 4. 参考点/锚点（如五一广场、地铁站）
    for anchor in map_layers.get("anchors") or []:
        folium.Marker(
            location=[anchor["lat"], anchor["lon"]],
            popup=folium.Popup(
                f"<b>{anchor['name']}</b><br/>类别：{anchor.get('category', '参考点')}",
                max_width=240,
            ),
            tooltip=f"⭐ {anchor['name']}",
            icon=folium.Icon(color="red", icon="star", prefix="fa"),
        ).add_to(m)
        bounds.append([anchor["lat"], anchor["lon"]])

    # 5. 查询命中的目标 POI 点
    for pt in map_layers.get("points") or []:
        dist_info = f"<br/>距离：{pt['distance_m']} 米" if "distance_m" in pt else ""
        near_info = f"<br/>最近参考：{pt['nearest_anchor']}" if "nearest_anchor" in pt else ""
        popup_html = (
            f"<b>{pt['name']}</b><br/>"
            f"类别：{pt.get('category', '')}<br/>"
            f"行政区：{pt.get('district', '')}"
            f"{near_info}{dist_info}"
        )
        folium.CircleMarker(
            location=[pt["lat"], pt["lon"]],
            radius=6,
            color="#1d4ed8",
            weight=1.5,
            fill=True,
            fill_color="#3b82f6",
            fill_opacity=0.85,
            popup=folium.Popup(popup_html, max_width=260),
            tooltip=pt["name"],
        ).add_to(m)
        bounds.append([pt["lat"], pt["lon"]])

    # 如果有查询结果，自动缩放视野到结果范围
    if len(bounds) >= 2:
        m.fit_bounds(bounds, padding=(30, 30))
    elif len(bounds) == 1:
        m.location = bounds[0]
        m.zoom_start = 14

    return m


# ---------- 页面初始化 ----------
if "messages" not in st.session_state:
    st.session_state.messages = []
if "latest_map_layers" not in st.session_state:
    st.session_state.latest_map_layers = {}
if "pending_question" not in st.session_state:
    st.session_state.pending_question = None

# ---------- 侧边栏 ----------
with st.sidebar:
    st.title("🗺️ Geo-Agent")
    st.caption("自然语言驱动的长沙市 GIS 空间分析助手")

    try:
        agent = get_agent()
        st.success(f"模型已就绪：`{agent.provider} / {agent.model_name}`")
    except Exception as e:
        st.error(f"初始化失败：{e}")
        st.stop()

    if st.button("🔄 清空对话与地图", use_container_width=True):
        agent.reset_conversation()
        st.session_state.messages = []
        st.session_state.latest_map_layers = {}
        st.rerun()

    st.divider()
    st.subheader("💡 试试这些问题")
    for q in EXAMPLE_QUESTIONS:
        if st.button(q, use_container_width=True):
            st.session_state.pending_question = q
            st.rerun()

    st.divider()
    st.markdown(
        """
        **技术栈**
        - 大模型：Gemini / OpenAI 兼容适配
        - 空间计算：DuckDB Spatial（UTM 49N 米制）
        - 数据源：OpenStreetMap 长沙六区真实数据
        - 地图前端：Streamlit + Folium
        """
    )

# ---------- 主体：左聊天，右地图 ----------
col_chat, col_map = st.columns([1.05, 1.15], gap="large")

with col_chat:
    st.subheader("💬 空间分析对话")
    chat_container = st.container(height=540)

    with chat_container:
        if not st.session_state.messages:
            st.info("你好！直接用中文提问长沙的空间问题，或点击左侧示例问题开始体验。")

        for msg in st.session_state.messages:
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])
                if msg.get("traces"):
                    with st.expander(f"🔍 查看 Agent 工具调用过程（{len(msg['traces'])} 步）"):
                        for idx, tr in enumerate(msg["traces"], start=1):
                            st.markdown(
                                f"**步骤 {idx}**：`{tr['tool_name']}` — {tr['summary']}（{tr['elapsed_ms']} ms）"
                            )
                            st.json(tr["args"])

    user_input = st.chat_input("例如：岳麓区离地铁站 500 米以内有哪些学校？")
    if st.session_state.pending_question:
        user_input = st.session_state.pending_question
        st.session_state.pending_question = None

    if user_input:
        st.session_state.messages.append({"role": "user", "content": user_input})
        with st.spinner("🧠 Agent 正在调用空间数据库分析中..."):
            reply = agent.ask(user_input)

        traces_dict = [
            {
                "tool_name": t.tool_name,
                "args": t.args,
                "summary": t.summary,
                "elapsed_ms": t.elapsed_ms,
            }
            for t in reply.traces
        ]
        st.session_state.messages.append(
            {
                "role": "assistant",
                "content": reply.text,
                "traces": traces_dict,
            }
        )
        if reply.map_layers:
            st.session_state.latest_map_layers = reply.map_layers
        st.rerun()

with col_map:
    st.subheader("🗺️ 实时空间可视化（长沙市）")
    layers = st.session_state.latest_map_layers
    if not layers:
        # 初始默认展示长沙六区轮廓
        layers = {"districts": agent.db.get_district_geojson()}

    fmap = build_map(layers)
    st_folium(fmap, width=None, height=580, returned_objects=[])
