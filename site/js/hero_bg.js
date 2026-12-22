/**
 * Hero 区全屏沉浸式空间背景（长沙六区真实矢量轮廓 + 动态扫描等高环 + 鼠标微视差）
 */

import { GEO_AGENT_DATA } from "./changsha_data.js";

const COS_LAT = Math.cos((28.2 * Math.PI) / 180);

export function initHeroBackground() {
  const canvas = document.getElementById("hero-canvas");
  if (!canvas) return;
  const ctx = canvas.getContext("2d");

  let mx = 0;
  let my = 0;
  let tx = 0;
  let ty = 0;

  window.addEventListener("mousemove", (e) => {
    tx = (e.clientX / window.innerWidth - 0.5) * 24;
    ty = (e.clientY / window.innerHeight - 0.5) * 18;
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

  const [minLon, minLat, maxLon, maxLat] = GEO_AGENT_DATA.bbox;

  function render(now) {
    const w = canvas.clientWidth;
    const h = canvas.clientHeight;
    if (w < 10 || h < 10) {
      requestAnimationFrame(render);
      return;
    }

    mx += (tx - mx) * 0.06;
    my += (ty - my) * 0.06;

    ctx.clearRect(0, 0, w, h);

    // 精密测绘背景格网
    ctx.strokeStyle = "rgba(34, 211, 238, 0.055)";
    ctx.lineWidth = 1;
    const step = 56;
    for (let x = (mx % step) + step; x < w; x += step) {
      ctx.beginPath();
      ctx.moveTo(x, 0);
      ctx.lineTo(x, h);
      ctx.stroke();
    }
    for (let y = (my % step) + step; y < h; y += step) {
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.lineTo(w, y);
      ctx.stroke();
    }

    // 投影真实长沙六区边界到背景
    const spanX = (maxLon - minLon) * COS_LAT;
    const spanY = maxLat - minLat;
    const scale = Math.min(w / spanX, h / spanY) * 1.15;
    const ox = (w - spanX * scale) / 2 - mx;
    const oy = (h - spanY * scale) / 2 + my;

    const project = (lon, lat) => [
      ox + (lon - minLon) * COS_LAT * scale,
      h - (oy + (lat - minLat) * scale),
    ];

    for (const d of GEO_AGENT_DATA.districts) {
      for (const ring of d.rings) {
        ctx.beginPath();
        ring.forEach(([lon, lat], i) => {
          const [sx, sy] = project(lon, lat);
          if (i === 0) ctx.moveTo(sx, sy);
          else ctx.lineTo(sx, sy);
        });
        ctx.closePath();
        ctx.fillStyle = "rgba(34, 211, 238, 0.03)";
        ctx.fill();
        ctx.strokeStyle = "rgba(34, 211, 238, 0.22)";
        ctx.lineWidth = 1.1;
        ctx.stroke();
      }
    }

    // 五一广场中心雷达扫描波
    const [cx, cy] = project(112.9766, 28.1944);
    const wave = (Math.max(0, now) * 0.00028) % 1;
    const maxR = Math.min(w, h) * 0.48;
    for (let k = 0; k < 3; k++) {
      const p = (wave + k / 3) % 1;
      const r = Math.max(2, p * maxR);
      ctx.strokeStyle = `rgba(16, 185, 129, ${(1 - p) * 0.28})`;
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.arc(cx, cy, r, 0, Math.PI * 2);
      ctx.stroke();
    }

    requestAnimationFrame(render);
  }

  requestAnimationFrame(render);
}
