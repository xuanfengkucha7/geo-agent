# Geo-Agent · 自然语言驱动的长沙市 GIS 空间分析智能体

一个结合 **大模型 Function Calling（AI Agent）**、**DuckDB Spatial 空间 SQL** 与 **交互式地图可视化** 的 GIS + AI 实践项目，以 **长沙市主城六区真实 OpenStreetMap 空间数据** 为演示场景。

> 💬 用自然语言提问（例如“岳麓区离地铁站 500 米以内有哪些学校？”），Agent 自动拆解意图、调用投影坐标系下的空间 SQL 工具计算精确结果，并同步在网页地图上高亮展示。
>
> 🌐 **在线产品展示官网（含 6 场景交互式长沙空间工作台）**：https://xuanfengkucha7.github.io/geo-agent/

---

## 核心特性

- **真实长沙空间数据**：覆盖长沙主城六区（岳麓、天心、芙蓉、开福、雨花、望城）行政区边界、**1,378 条真实 POI**（地铁站 131、学校 610、公园 203、医院 158、酒店 140、商场 68、咖啡店 68）及 20 个常用地标。
- **标准 GIS 投影计算**：同时维护 WGS84（`EPSG:4326`，用于地图渲染）与长沙局部投影坐标系 UTM Zone 49N（`EPSG:32649`，用于精确米制距离与缓冲区 `ST_DWithin` / `ST_Distance` 计算）。
- **7 个受控 GIS 工具（Function Calling）**：
  1. `list_changsha_overview` — 长沙六区面积与 POI 覆盖概览
  2. `search_pois` — 按类别、行政区、关键词检索设施
  3. `find_pois_near_place` — 单点缓冲区查询（如“五一广场 1 公里内咖啡店”）
  4. `find_pois_near_category` — 两类要素空间邻近叠加（如“岳麓区离地铁站 500 米内学校”）
  5. `find_nearest_pois` — 最近邻分析（KNN，如“离湖南大学最近的 3 家医院”）
  6. `count_and_rank_by_district` — 分区数量统计与空间密度（个/km²）排名
  7. `calculate_distance_between_places` — 地标间精确直线测距
- **上下文分离（Payload Separation）**：将大体积 GeoJSON 边界与点集拦截在本地内存供地图渲染，仅向大模型返回精简统计与明细，节省 Token 并降低幻觉。
- **双模型适配**：默认支持 **Gemini**（`google-genai`），同时内置 **OpenAI 兼容接口**（DeepSeek / 通义千问 / 智谱），通过 `.env` 一键切换，方便国内无代理环境演示。
- **安全只读数据库**：空间数据库以只读模式打开，全程使用参数化 SQL 防注入；另附等价 PostgreSQL + PostGIS 建表与 GIST 空间索引脚本（`sql/postgis_schema.sql`）。

---

## 系统架构

```mermaid
flowchart LR
    U["用户中文提问"] --> UI["Streamlit 网页前端<br/>app.py"]
    UI --> AG["GeoAgent 核心调度<br/>src/geo_agent/agent.py"]
    AG <--> LLM["大模型大脑<br/>Gemini / DeepSeek(OpenAI兼容)"]
    AG --> TL["GIS 工具层（Function Calling）<br/>src/geo_agent/tools.py"]
    TL --> DB["DuckDB Spatial 只读空间 SQL<br/>src/geo_agent/spatial_db.py"]
    DB --> DATA["长沙六区真实数据<br/>data/changsha.duckdb"]
    TL -- "GeoJSON / 缓冲区 / 点位" --> MAP["Folium 交互式地图"]
```

---

## 快速运行

### 1. 配置环境变量
```bash
cp .env.example .env
# 打开 .env，填入你的 GEMINI_API_KEY（或切换为 LLM_PROVIDER=openai 填入 DeepSeek/通义千问 Key）
```

### 2. 启动网页版交互界面（推荐）
仓库已包含构建好的长沙空间数据（也可按第 4 步自行重新拉取）：
```bash
uv run streamlit run app.py
```

### 3. 启动命令行交互模式 / 自动化评测
```bash
uv run geo-agent                    # 命令行多轮对话
uv run python scripts/eval_agent.py # 运行 6 项端到端评测（实测 6/6 通过）
```

### 4. 重新拉取长沙 OSM 数据并重建空间数据库（可选）
```bash
uv run python scripts/fetch_changsha_data.py
uv run python scripts/build_spatial_db.py
```

---

## 项目文档

- [项目原理与面试讲解手册](docs/LEARNING_GUIDE.md) — 面向答辩与技术面试的架构拆解、设计亮点与高频问答
- [PostGIS 等价建表脚本](sql/postgis_schema.sql) — 迁移到 PostgreSQL + PostGIS 的表结构与 GIST 空间索引
