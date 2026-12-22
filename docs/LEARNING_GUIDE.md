# Geo-Agent 项目原理与面试讲解手册

> 这份文档专门写给你自己看：帮助你彻底看懂项目里的每一块代码，在比赛答辩和实习面试时能讲清楚“做了什么、为什么这么设计、遇到什么坑”。

---

## 一、项目整体架构（1 分钟讲清楚）

```mermaid
flowchart LR
    U["用户中文提问<br/>例如：岳麓区离地铁站500米内的学校"] --> UI["Streamlit 网页前端<br/>app.py"]
    UI --> AG["GeoAgent 核心调度<br/>src/geo_agent/agent.py"]
    AG <--> LLM["大模型大脑<br/>Gemini / DeepSeek(OpenAI兼容)"]
    AG --> TL["GIS 工具层（Function Calling）<br/>src/geo_agent/tools.py"]
    TL --> DB["DuckDB Spatial 空间数据库<br/>src/geo_agent/spatial_db.py"]
    DB --> DATA["长沙六区真实 OSM 数据<br/>data/changsha.duckdb"]
    TL -- "仅把 GeoJSON/点坐标<br/>写入 map_layers" --> MAP["Folium 交互式地图<br/>实时高亮与缩放"]
```

### 目录结构速查
- `scripts/fetch_changsha_data.py`：用 `osmnx` 从 OpenStreetMap 拉取长沙主城六区（岳麓、天心、芙蓉、开福、雨花、望城）的行政边界和 7 类 POI（地铁站、学校、医院、公园、咖啡店、酒店、商场），空间连接补齐所属行政区，导出 `data/changsha.gpkg`。
- `scripts/build_spatial_db.py`：把 GeoPackage 导入嵌入式空间数据库 **DuckDB Spatial**（`data/changsha.duckdb`），同时保留 WGS84 与 UTM 49N 两套几何列。
- `sql/postgis_schema.sql`：等价的 PostgreSQL + PostGIS 建表与 GIST 空间索引脚本（随时可迁移到服务端）。
- `src/geo_agent/config.py`：配置管理，支持通过 `.env` 一键切换 `gemini` 或国产模型（`openai` 兼容接口）。
- `src/geo_agent/spatial_db.py`：只读、参数化的空间 SQL 查询引擎（执行 `ST_DWithin`、`ST_Distance`、`ST_AsGeoJSON` 等）。
- `src/geo_agent/tools.py`：把空间 SQL 封装成 7 个带类型标注和 docstring 的大模型工具函数，同时记录调用轨迹与地图图层。
- `src/geo_agent/agent.py`：Agent 核心逻辑（Gemini 自动函数调用 + OpenAI 兼容显式 `while` 工具循环）。
- `app.py`：Streamlit 网页界面（左边聊天 + 展开查看工具调用过程，右边 Folium 实时地图）。
- `scripts/eval_agent.py`：自动化评测脚本（检验工具命中率、回答质量、闲聊边界控制）。

---

## 二、5 个最值得在面试/答辩里讲的设计亮点

### 亮点 1：为什么要存两套坐标系（EPSG:4326 与 EPSG:32649）？
- **WGS84（EPSG:4326）** 的单位是“经纬度（度）”，前端网页地图（Folium/Leaflet）需要它来画点画线。
- 如果直接在 4326 上用 `ST_DWithin(geom1, geom2, 500)`，500 的单位会变成“500 度”，结果完全错误！
- 长沙位于东经 112°–114°，对应 **UTM Zone 49N（EPSG:32649）** 平面投影坐标系，单位是**米**。
- 所以我们在建库时同时存了 `geom`（4326，画图用）和 `geom_utm`（32649，算距离和缓冲区用）。这是非常典型的 GIS 工程规范。

### 亮点 2：上下文分离（Payload Separation）
- 空间查询返回的行政区 GeoJSON 多边形动辄几千个坐标点。
- 如果直接把 GeoJSON 塞进 Function Calling 的返回值传给大模型，会瞬间浪费大量 Token，还可能把模型“绕晕”。
- 我们的做法（见 `src/geo_agent/tools.py` 的 `ToolContext.record`）：把 `map_layers`（GeoJSON 边界、缓冲区圆圈、点坐标）**拦截下来留在本地内存**直接给前端画地图；只把精简的结构化统计和名称列表返给大模型。

### 亮点 3：模型适配层（双后端设计）
- 开发阶段用 Gemini（免费额度友好、函数调用准确），但考虑到比赛评委或面试官可能在国内网络环境下打开演示，我们在 `agent.py` 里同时实现了 `openai` 兼容后端（显式 `while` 循环调用 DeepSeek / 通义千问）。
- 只需修改 `.env` 里的 `LLM_PROVIDER=openai`，一行代码不用改就能无缝切换。

### 亮点 4：数据库安全（防 SQL 注入 + 只读模式）
- 让大模型自由写 SQL（Text-to-SQL）在生产环境风险很高（容易写出语法错误、慢查询甚至删表语句）。
- 我们采用 **受控工具函数 + 只读连接（`read_only=True`）+ 参数化查询（`?` 占位符）**：大模型只负责决策“调哪个工具、传什么参数”，底层 SQL 由我们写死并校验参数范围（如半径上限、返回条数上限），既安全又稳定。

### 亮点 5：为什么选 DuckDB Spatial，而不是一上来装 PostgreSQL？
- DuckDB Spatial 是单文件嵌入式空间数据库（类似 SQLite 之于关系型数据库，但原生支持空间分析函数 `ST_DWithin` / `ST_Distance` / `ST_Intersects`），SQL 语法与 PostGIS 高度一致。
- 好处：**零运维、克隆仓库就能跑、极易部署到云端演示**；同时我们保留了 `sql/postgis_schema.sql`，数据量上千万级时可以平滑迁到 PostgreSQL + PostGIS + GIST 索引。

---

## 三、高频面试 / 答辩追问清单（附回答思路）

1. **Q：大模型是怎么调用你写的 GIS 函数的？它真的执行了你的 Python 代码吗？**
   - A：不是。大模型只根据函数的名字、参数类型和 docstring，输出一段结构化的“调用指令（函数名 + JSON 参数）”。真正执行函数的是我们本地的 Python 程序，算完后把结果塞回给大模型，模型再组织语言回答。
2. **Q：如果大模型调错了工具、传错了参数，或者数据库查出来为空怎么办？**
   - A：我们在 `spatial_db.py` 里做了同义词归一化（比如把“中小学/小学”归一化到“学校”，把“岳麓”归一化到“岳麓区”）、地名三级兜底检索（地标表 → POI 表 → 行政区中心）；如果还是查不到，工具会返回明确的中文错误提示，System Prompt 约束大模型如实告知用户数据边界，绝不编造。
3. **Q：怎么防止大模型出现“空间幻觉”（瞎编距离和数量）？**
   - A：通过 System Prompt 强约束“凡涉及数字/位置必须先调工具”，并把 `temperature` 调低到 `0.2`；同时在前端提供可展开的“Agent 工具调用过程”，让用户一眼看到答案是从哪条真实空间查询算出来的。
4. **Q：OpenStreetMap 在国内数据不全，你怎么看？后续怎么优化？**
   - A：这正是我们评测时发现的真实边界。后续优化方向有三条：① 接入高德/百度开放平台 POI API 做实时补充；② 接入政府公开的地理信息数据集或比赛指定数据；③ 引入 MCP（Model Context Protocol）把工具标准化，方便对接更多外部地理数据源。
5. **Q：你这个项目怎么改造成一个比赛作品？**
   - A：目前的“自然语言 → 空间工具 → 地图可视化”是通用骨架。只要换掉底层数据表并增加 1–2 个垂直领域工具（例如：加入 DEM/内涝风险面图层做“应急避难选址 Agent”，或加入人口热力/竞品点做“商业选址 Agent”），就能直接贴合 Esri 杯、SuperMap 杯或计算机设计大赛的赛题。
