/**
 * Geo-Agent 在线空间工作台（支持滚轮缩放、拖拽平移、图层开关、6 组真实长沙空间场景）
 */

import { GEO_AGENT_DATA } from "./changsha_data.js";

const COS_LAT = Math.cos((28.2 * Math.PI) / 180);

function formatMarkdownBold(text) {
  return text.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
}

export function initWorkbench() {
  const chipsEl = document.getElementById("wb-scenarios");
  const promptEl = document.getElementById("wb-user-prompt");
  const toolEl = document.getElementById("wb-tool-name");
  const sqlEl = document.getElementById("wb-sql");
  const argsEl = document.getElementById("wb-args");
  const answerEl = document.getElementById("wb-agent-answer");
  const latencyEl = document.getElementById("wb-latency");
  const canvas = document.getElementById("workbench-canvas");
  const tooltip = document.getElementById("wb-tooltip");
  const cursorCoordEl = document.getElementById("wb-cursor-coord");

  const toggleDistricts = document.getElementById("toggle-districts");
  const toggleBuffers = document.getElementById("toggle-buffers");
  const togglePois = document.getElementById("toggle-pois");
  const btnZoomIn = document.getElementById("btn-zoom-in");
  const btnZoomOut = document.getElementById("btn-zoom-out");
  const btnReset = document.getElementById("btn-reset-view");

  if (!chipsEl || !canvas) return;
  const ctx = canvas.getContext("2d");

  const scenarios = GEO_AGENT_DATA.scenarios;
  let active = scenarios[0];
  let animStart = performance.now();

  // 相机状态（支持缩放和平移）
  let zoom = 1;
  let panX = 0;
  let panY = 0;
  let dragging = false;
  let lastX = 0;
  let lastY = 0;
  let hitTargets = [];

  chipsEl.innerHTML = scenarios
    .map(
      (s, i) =>
        `<button type="button" class="sc-chip ${i === 0 ? "is-active" : ""}" data-sc="${s.id}">${s.short}</button>`
    )
    .join("");

  function selectScenario(id) {
    const found = scenarios.find((s) => s.id === id);
    if (!found) return;
    active = found;
    zoom = 1;
    panX = 0;
    panY = 0;
    animStart = performance.now();

    chipsEl.querySelectorAll(".sc-chip").forEach((b) => {
      b.classList.toggle("is-active", b.dataset.sc === id);
    });

    promptEl.textContent = active.prompt;
    toolEl.textContent = `${active.tool}()`;
    sqlEl.textContent = active.sql;
    argsEl.textContent = `args = ${JSON.stringify(active.args)}`;
    answerEl.innerHTML = formatMarkdownBold(active.answer);
    latencyEl.textContent = `${active.elapsed_ms} ms`;
  }

  chipsEl.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-sc]");
    if (btn) selectScenario(btn.dataset.sc);
  });

  btnZoomIn?.addEventListener("click", () => {
    zoom = Math.min(6, zoom * 1.28);
  });
  btnZoomOut?.addEventListener("click", () => {
    zoom = Math.max(0.6, zoom / 1.28);
  });
  btnReset?.addEventListener("click", () => {
    zoom = 1;
    panX = 0;
    panY = 0;
  });

  canvas.addEventListener(
    "wheel",
    (e) => {
      e.preventDefault();
      const factor = e.deltaY < 0 ? 1.14 : 1 / 1.14;
      zoom = Math.max(0.6, Math.min(7, zoom * factor));
    },
    { passive: false }
  );

  canvas.addEventListener("pointerdown", (e) => {
    dragging = true;
    lastX = e.clientX;
    lastY = e.clientY;
    canvas.setPointerCapture?.(e.pointerId);
  });

  window.addEventListener("pointerup", () => {
    dragging = false;
  });

  function getProjection(w, h) {
    const [minLon, minLat, maxLon, maxLat] = active.view_bbox;
    const pad = 42;
    const spanX = (maxLon - minLon) * COS_LAT;
    const spanY = maxLat - minLat;
    const baseScale = Math.min((w - pad * 2) / spanX, (h - pad * 2) / spanY);
    const scale = baseScale * zoom;
    const midLon = (minLon + maxLon) / 2;
    const midLat = (minLat + maxLat) / 2;

    const project = (lon, lat) => [
      w / 2 + (lon - midLon) * COS_LAT * scale + panX,
      h / 2 - (lat - midLat) * scale + panY,
    ];
    const unproject = (sx, sy) => [
      midLon + (sx - w / 2 - panX) / (COS_LAT * scale),
      midLat - (sy - h / 2 - panY) / scale,
    ];
    return { scale, project, unproject };
  }

  canvas.addEventListener("pointermove", (e) => {
    const rect = canvas.getBoundingClientRect();
    const mx = e.clientX - rect.left;
    const my = e.clientY - rect.top;

    if (dragging) {
      panX += e.clientX - lastX;
      panY += e.clientY - lastY;
      lastX = e.clientX;
      lastY = e.clientY;
      tooltip.hidden = true;
      return;
    }

    const { unproject } = getProjection(rect.width, rect.height);
    const [lon, lat] = unproject(mx, my);
    if (cursorCoordEl) {
      cursorCoordEl.textContent = `${lat.toFixed(4)}°N · ${lon.toFixed(4)}°E`;
    }

    let best = null;
    let bestD = 13;
    for (const pt of hitTargets) {
      const d = Math.hypot(pt.x - mx, pt.y - my);
      if (d < bestD) {
        bestD = d;
        best = pt;
      }
    }

    if (best) {
      tooltip.hidden = false;
      tooltip.textContent = best.meta ? `${best.name} · ${best.meta}` : best.name;
      tooltip.style.left = `${Math.min(rect.width - 190, mx + 14)}px`;
      tooltip.style.top = `${Math.max(54, my - 12)}px`;
    } else {
      tooltip.hidden = true;
    }
  });

  canvas.addEventListener("mouseleave", () => {
    tooltip.hidden = true;
  });

  function resize() {
    const rect = canvas.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.max(1, Math.floor(rect.width * dpr));
    canvas.height = Math.max(1, Math.floor(rect.height * dpr));
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  resize();
  window.addEventListener("resize", resize);

  function render(now) {
    const w = canvas.clientWidth;
    const h = canvas.clientHeight;
    if (w < 10 || h < 10) {
      requestAnimationFrame(render);
      return;
    }

    ctx.clearRect(0, 0, w, h);

    // 测绘经纬参考网格
    ctx.strokeStyle = "rgba(148, 163, 184, 0.06)";
    ctx.lineWidth = 1;
    for (let x = 40; x < w; x += 48) {
      ctx.beginPath();
      ctx.moveTo(x, 0);
      ctx.lineTo(x, h);
      ctx.stroke();
    }
    for (let y = 40; y < h; y += 48) {
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.lineTo(w, y);
      ctx.stroke();
    }

    const { scale, project } = getProjection(w, h);
    const t = Math.max(0, (now - animStart) * 0.001);
    const reveal = Math.max(0.05, Math.min(1, t / 0.55));
    const pulse = (Math.max(0, now) * 0.00085) % 1;

    // 1. 行政区图层
    if (!toggleDistricts || toggleDistricts.checked) {
      const choro = active.choropleth || null;
      const maxVal = choro ? Math.max(...Object.values(choro)) : 1;

      for (const d of GEO_AGENT_DATA.districts) {
        const isFocus = active.focus_district === d.name;
        let fill = "rgba(15, 23, 42, 0.35)";
        let stroke = "rgba(148, 163, 184, 0.28)";

        if (choro && choro[d.name] !== undefined) {
          const r = choro[d.name] / maxVal;
          fill = `rgba(34, 211, 238, ${(0.08 + r * 0.38).toFixed(2)})`;
          stroke = "rgba(34, 211, 238, 0.58)";
        } else if (isFocus) {
          fill = "rgba(34, 211, 238, 0.12)";
          stroke = "rgba(34, 211, 238, 0.72)";
        }

        for (const ring of d.rings) {
          ctx.beginPath();
          ring.forEach(([lon, lat], i) => {
            const [sx, sy] = project(lon, lat);
            if (i === 0) ctx.moveTo(sx, sy);
            else ctx.lineTo(sx, sy);
          });
          ctx.closePath();
          ctx.fillStyle = fill;
          ctx.fill();
          ctx.strokeStyle = stroke;
          ctx.lineWidth = isFocus ? 1.6 : 1;
          ctx.stroke();
        }

        // 行政区标签
        const [lx, ly] = project(d.cx, d.cy);
        if (lx > 20 && lx < w - 20 && ly > 56 && ly < h - 20) {
          ctx.font = '500 11px "Noto Sans SC", sans-serif';
          ctx.fillStyle = choro ? "#e0f2fe" : "rgba(148, 163, 184, 0.65)";
          const label = choro ? `${d.name} (${choro[d.name]})` : d.name;
          ctx.fillText(label, lx - 22, ly);
        }
      }
    }

    // 2. 缓冲区与测距/最近邻连线图层
    if (!toggleBuffers || toggleBuffers.checked) {
      if (active.radius_deg > 0 && active.anchors.length) {
        const rPx = Math.max(2, active.radius_deg * scale * reveal);
        for (const a of active.anchors) {
          const [ax, ay] = project(a.lon, a.lat);
          ctx.fillStyle = "rgba(245, 158, 11, 0.11)";
          ctx.strokeStyle = "rgba(245, 158, 11, 0.58)";
          ctx.lineWidth = 1.3;
          ctx.beginPath();
          ctx.arc(ax, ay, rPx, 0, Math.PI * 2);
          ctx.fill();
          ctx.stroke();

          if (active.anchors.length === 1) {
            ctx.strokeStyle = `rgba(245, 158, 11, ${(1 - pulse) * 0.62})`;
            ctx.beginPath();
            ctx.arc(ax, ay, Math.max(2, rPx * (0.35 + pulse * 0.65)), 0, Math.PI * 2);
            ctx.stroke();
          }
        }
      }

      if (active.lines && active.lines.length) {
        active.lines.forEach((line, idx) => {
          const [x1, y1] = project(line.from[0], line.from[1]);
          const [x2, y2] = project(line.to[0], line.to[1]);
          ctx.save();
          ctx.strokeStyle = "#10b981";
          ctx.lineWidth = 2;
          ctx.setLineDash([6, 5]);
          ctx.beginPath();
          ctx.moveTo(x1, y1);
          ctx.lineTo(x1 + (x2 - x1) * reveal, y1 + (y2 - y1) * reveal);
          ctx.stroke();
          ctx.restore();

          if (line.label && reveal > 0.7) {
            const frac = active.lines.length > 1 ? 0.52 + (idx % 3) * 0.16 : 0.5;
            const mx = x1 + (x2 - x1) * frac;
            const my = y1 + (y2 - y1) * frac;
            const xShift = idx % 2 === 0 ? 7 : -38;
            ctx.font = '600 11px "JetBrains Mono", monospace';
            ctx.fillStyle = "#6ee7b7";
            ctx.fillText(line.label, mx + xShift, my - 5);
          }
        });
      }
    }

    // 3. POI 点位与锚点图层
    hitTargets = [];
    if (!togglePois || togglePois.checked) {
      const visibleCount = Math.max(0, Math.floor(active.points.length * reveal));
      for (let i = 0; i < visibleCount; i++) {
        const p = active.points[i];
        const [px, py] = project(p.lon, p.lat);
        if (px < -10 || px > w + 10 || py < -10 || py > h + 10) continue;

        ctx.fillStyle = "#22d3ee";
        ctx.shadowColor = "#22d3ee";
        ctx.shadowBlur = 7;
        ctx.beginPath();
        ctx.arc(px, py, active.points.length <= 10 ? 5 : 3.4, 0, Math.PI * 2);
        ctx.fill();
        ctx.shadowBlur = 0;

        hitTargets.push({ x: px, y: py, name: p.name, meta: p.meta });
      }

      for (const a of active.anchors) {
        const [ax, ay] = project(a.lon, a.lat);
        ctx.fillStyle = "#f59e0b";
        ctx.shadowColor = "#f59e0b";
        ctx.shadowBlur = 12;
        ctx.beginPath();
        ctx.arc(ax, ay, active.anchors.length <= 2 ? 6.2 : 4.2, 0, Math.PI * 2);
        ctx.fill();
        ctx.shadowBlur = 0;

        if (active.anchors.length <= 2) {
          ctx.font = '600 12px "Noto Sans SC", sans-serif';
          ctx.fillStyle = "#fcd34d";
          ctx.fillText(`★ ${a.name}`, ax + 10, ay - 6);
        }
        hitTargets.push({ x: ax, y: ay, name: `★ ${a.name}`, meta: a.kind });
      }
    }

    requestAnimationFrame(render);
  }

  selectScenario(scenarios[0].id);
  requestAnimationFrame(render);
}
