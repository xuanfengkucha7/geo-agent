import { initHeroBackground } from "./hero_bg.js";
import { initWorkbench } from "./workbench.js";

const GIS_TOOLS = [
  {
    fn: "list_changsha_overview()",
    title: "全市六区覆盖概览",
    desc: "返回长沙主城六区面积、POI 总数与 7 大设施类别分布统计。",
    sql: "GROUP BY d.name, d.area_km2",
  },
  {
    fn: "search_pois(category, district, keyword)",
    title: "多条件属性与空间检索",
    desc: "按设施类别、行政区与中文关键词安全检索真实 OSM 设施，自动归一化同义词。",
    sql: "WHERE category = ? AND district = ? AND name ILIKE ?",
  },
  {
    fn: "find_pois_near_place(place, category, radius_m)",
    title: "单点米制缓冲区分析",
    desc: "三级地名解析（地标→POI→区中心）后，在 UTM 49N 坐标系下精准筛选指定半径内要素。",
    sql: "ST_DWithin(geom_utm, ST_Point(?, ?), ?)",
  },
  {
    fn: "find_pois_near_category(anchor, target, radius_m)",
    title: "两类要素空间邻近叠加",
    desc: "跨类别空间连接，例如“岳麓区离地铁站 500 米以内的学校”，按最近参考点去重排序。",
    sql: "JOIN pois a ON ST_DWithin(t.geom_utm, a.geom_utm, ?)",
  },
  {
    fn: "find_nearest_pois(place, category, top_k)",
    title: "最近邻空间查询（KNN）",
    desc: "查找距离任意长沙地标或坐标最近的 K 个目标设施并输出精确米制距离。",
    sql: "ORDER BY ST_Distance(geom_utm, ST_Point(?, ?)) ASC LIMIT ?",
  },
  {
    fn: "count_and_rank_by_district(category)",
    title: "分区统计与空间密度排名",
    desc: "按六区统计目标类别总数与空间密度（个/km²），自动生成分级设色地图数据。",
    sql: "ROUND(COUNT(p.osm_id) / d.area_km2, 3) AS density",
  },
  {
    fn: "calculate_distance_between_places(p1, p2)",
    title: "地标间精确投影测距",
    desc: "解析两处地名并基于 EPSG:32649 计算直线距离，同步绘制空间测距连线。",
    sql: "SQRT(POWER(dx, 2) + POWER(dy, 2)) -- UTM 49N",
  },
];

const ARCH_HIGHLIGHTS = [
  {
    num: "01 // DUAL-CRS PROJECTION",
    title: "WGS84 渲染 × UTM 49N 米制计算",
    desc: "网页地图需要 EPSG:4326 经纬度，但直接对经纬度做 ST_DWithin 会把 500 算成“500 度”。建库时同步维护长沙专属投影列 geom_utm（EPSG:32649），保证每个缓冲区与测距都精确到米。",
  },
  {
    num: "02 // PAYLOAD SEPARATION",
    title: "上下文载荷分离，省 Token 且防幻觉",
    desc: "行政区 GeoJSON 多边形动辄数千坐标点。ToolContext 会将 map_layers 拦截在本地内存直接供地图渲染，只把精简结构化明细交给大模型总结，既省钱又避免大模型“绕晕”。",
  },
  {
    num: "03 // DUAL-MODEL ADAPTER",
    title: "Gemini + 国产模型（OpenAI 兼容）一键切换",
    desc: "默认支持 Gemini（google-genai 自动函数调用），同时内置 OpenAI 兼容显式 while 循环后端（支持 DeepSeek / 通义千问 / 智谱），改一行 .env 即可在无代理环境演示。",
  },
  {
    num: "04 // READ-ONLY & POSTGIS READY",
    title: "只读参数化 SQL + PostGIS 无缝迁移",
    desc: "DuckDB Spatial 以只读模式打开，全程使用 ? 占位符杜绝 SQL 注入；同时随仓库提供等价 PostgreSQL + PostGIS 建表与 GIST 空间索引脚本（sql/postgis_schema.sql）。",
  },
];

const BENCHMARKS = [
  ["01", "岳麓区离地铁站 500 米以内有哪些学校？", "find_pois_near_category", "districts · anchors · buffers · points"],
  ["02", "五一广场周边 1 公里内有哪些咖啡店？", "find_pois_near_place", "anchors · buffers · points"],
  ["03", "长沙各区地铁站数量和密度排名怎么样？", "count_and_rank_by_district", "districts · choropleth"],
  ["04", "离湖南大学最近的 3 家医院是哪几家？", "find_nearest_pois", "anchors · points"],
  ["05", "岳麓山到五一广场的直线距离有多远？", "calculate_distance_between_places", "anchors · lines"],
  ["06", "长沙有什么好吃的特色小吃？（边界防误调测试）", "（无 — 正确识别非库内问题）", "（无）"],
];

function renderStaticSections() {
  const toolsEl = document.getElementById("tools-grid");
  if (toolsEl) {
    toolsEl.innerHTML = GIS_TOOLS.map(
      (t) => `
      <div class="tool-card">
        <div class="tool-card__fn mono">${t.fn}</div>
        <h3 class="tool-card__title">${t.title}</h3>
        <p class="tool-card__desc">${t.desc}</p>
        <div class="tool-card__sql mono">${t.sql}</div>
      </div>
    `
    ).join("");
  }

  const archEl = document.getElementById("arch-grid");
  if (archEl) {
    archEl.innerHTML = ARCH_HIGHLIGHTS.map(
      (a) => `
      <div class="arch-card">
        <div class="arch-card__num mono">${a.num}</div>
        <h3>${a.title}</h3>
        <p>${a.desc}</p>
      </div>
    `
    ).join("");
  }

  const benchEl = document.getElementById("bench-tbody");
  if (benchEl) {
    benchEl.innerHTML = BENCHMARKS.map(
      ([id, q, fn, layers]) => `
      <tr>
        <td class="mono" style="color:var(--text-dim)">${id}</td>
        <td>${q}</td>
        <td class="mono" style="color:var(--cyan);font-size:0.78rem">${fn}</td>
        <td class="mono" style="color:var(--text-muted);font-size:0.76rem">${layers}</td>
        <td><span class="pass-pill mono">✓ PASS</span></td>
      </tr>
    `
    ).join("");
  }
}

function setupCopyButtons() {
  const toast = document.getElementById("toast");
  function showToast(msg) {
    if (!toast) return;
    toast.textContent = msg;
    toast.hidden = false;
    clearTimeout(toast._t);
    toast._t = setTimeout(() => {
      toast.hidden = true;
    }, 2200);
  }

  document.addEventListener("click", async (e) => {
    const btn = e.target.closest("[data-copy]");
    if (!btn) return;
    const text = btn.dataset.copy;
    try {
      await navigator.clipboard.writeText(text);
      showToast(`✓ 已复制命令：${text}`);
    } catch {
      showToast(`命令：${text}`);
    }
  });
}

renderStaticSections();
setupCopyButtons();
initHeroBackground();
initWorkbench();
