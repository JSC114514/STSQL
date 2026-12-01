import React, { useMemo, useRef, useState } from 'react';

const W = 320, H = 180;
const padding = 10;

// 按 suite 和可选 task 选取场景，再合并每个坐标轴的最小值和最大值。
export function sceneFor(scenes, suite, task) {
  const matches = scenes.filter(s => s.suite === suite && (!task || s.task_prompt === task));
  const bounds = Array.from({ length: 6 }, (_, i) =>
    (i % 2 ? Math.max : Math.min)(...matches.map(s => s.bounds[i])));
  return { bounds, maxDisp: Math.max(0.001, ...matches.map(s => s.max_step_disp || 0)) };
}

// bounds 是场景范围，box 是查询框；显示范围取二者并集，以便完整显示预设框。
export function XYBoard({ bounds, box, frames, step, onPreview, onBox }) {
  const [domain, freezeDomain] = useState(null);
  const svg = useRef(null);
  const start = useRef(null);
  const [xMin,xMax,yMin,yMax] = domain || [Math.min(bounds[0], box[0]), Math.max(bounds[1], box[1]),
    Math.min(bounds[2], box[2]), Math.max(bounds[3], box[3])];
  const sx = (W - padding * 2) / Math.max(1e-6, xMax - xMin);
  const sy = (H - padding * 2) / Math.max(1e-6, yMax - yMin);
  const x = v => padding + (v - xMin) * sx;
  const y = v => H - padding - (v - yMin) * sy;
  // SVG 的 Y 轴朝下；将指针位置换算为世界坐标时翻转 Y，并限制在可见范围内。
  function world(event) {
    const r = svg.current.getBoundingClientRect();
    const px = (event.clientX - r.left) / r.width * W;
    const py = (event.clientY - r.top) / r.height * H;
    return [
      Math.max(xMin, Math.min(xMax, xMin + (px - padding) / sx)),
      Math.max(yMin, Math.min(yMax, yMin + (H - padding - py) / sy)),
    ];
  }
  function rectangle(a, b) {
    return [Math.min(a[0], b[0]), Math.max(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[1], b[1])];
  }
  const visible = box;
  const current = frames?.[step];
  const path = useMemo(() => frames?.map(f => x(f.ee_x)+','+y(f.ee_y)).join(' '),
    [frames,xMin,xMax,yMin,yMax]);
  return <div className="board-wrap">
    <div className="axis-label"><span>Y ↑</span><span>世界坐标 · 米</span></div>
    <svg data-testid="xy-board" className="board" ref={svg} role="img" aria-label="XY 俯视画板，拖动选择限制区" viewBox={'0 0 ' + W + ' ' + H} preserveAspectRatio="none"
      onPointerDown={e => {
        if (e.button !== 0) return;
        e.currentTarget.setPointerCapture(e.pointerId);
        start.current = world(e);
        freezeDomain([xMin,xMax,yMin,yMax]);
      }}
      onPointerMove={e => { if (start.current) onPreview(rectangle(start.current, world(e))); }}
      onPointerCancel={() => { start.current = null; freezeDomain(null); onPreview(null); }}
      onPointerUp={e => {
        if (!start.current) return;
        const next = rectangle(start.current, world(e));
        start.current = null;
        freezeDomain(null);
        onBox(next);
      }}>
      <defs><pattern id="grid" width="24" height="24" patternUnits="userSpaceOnUse"><path d="M24 0 H0 V24" fill="none" stroke="#d6ded5" strokeWidth="1"/></pattern></defs>
      <rect width={W} height={H} fill="url(#grid)"/>
      {frames?.length > 0 && <polyline points={path} fill="none" stroke="#307c68" strokeWidth="1.6"/>}
      <rect data-testid="xy-zone" data-bounds={visible.slice(0,4).join(',')} x={x(visible[0])} y={y(visible[3])} width={Math.max(1, x(visible[1]) - x(visible[0]))} height={Math.max(1, y(visible[2]) - y(visible[3]))} fill="#e3563626" stroke="#c14d32" strokeWidth="1.7" strokeDasharray="5 3"/>
      {current && <circle data-testid="xy-marker" data-step={step} cx={x(current.ee_x)} cy={y(current.ee_y)} r="3.8" fill="#c73826" stroke="white" strokeWidth="1.2"/>}
    </svg>
    <div className="axis-label"><span>X → {xMin.toFixed(3)} … {xMax.toFixed(3)}</span><span>Y {yMin.toFixed(3)} … {yMax.toFixed(3)}</span></div>
  </div>;
}

// frames 按步号排序，intervals 包含首尾步。横轴点击位置舍入为最近步号，用于视频定位。
export function MotionChart({ frames, intervals, step, threshold, onSeek }) {
  const width = 720, height = 92, pad = 6;
  const last = frames.length - 1;
  const peak = Math.max(0.001, threshold, ...frames.map(f => f.step_disp || 0)) * 1.05;
  const x = s => pad + s / Math.max(1, last) * (width - 2 * pad);
  const y = d => height - pad - d / peak * (height - 2 * pad);
  // 缺失位移的步断开折线，避免把缺值画成零位移。
  let line = '', previousValid = false;
  for (const frame of frames) {
    const valid = frame.step_disp != null;
    if (valid) line += (previousValid ? ' L' : ' M') + x(frame.step) + ' ' + y(frame.step_disp);
    previousValid = valid;
  }
  return <div className="motion-chart">
    <svg data-testid="disp-chart" role="img" aria-label="逐帧位移折线，红色区间命中，点击定位" preserveAspectRatio="none" viewBox={'0 0 ' + width + ' ' + height}
      onClick={e => {
        const r = e.currentTarget.getBoundingClientRect();
        const px = (e.clientX - r.left) * width / r.width;
        onSeek(Math.min(last, Math.max(0, Math.round((px - pad) * last / (width - pad * 2)))));
      }}>
      {[.25, .5, .75].map(n => <line key={n} x1="0" x2={width} y1={height*n} y2={height*n} stroke="#e5e8e1"/>)}
      {intervals.map(([a,b]) => <rect key={a} x={x(a-.5)} y="0" width={Math.max(2, x(b+.5)-x(a-.5))} height={height} fill="#f1b8a8"/>)}
      <line x1="0" x2={width} y1={y(threshold)} y2={y(threshold)} stroke="#b17e36" strokeDasharray="4 4"/>
      <path d={line} stroke="#236c5c" fill="none" strokeWidth="2"/>
      <line data-testid="chart-cursor" data-step={step} x1={x(step)} x2={x(step)} y1="0" y2={height} stroke="#273f38" strokeWidth="1.5"/>
    </svg>
    <div className="axis-label"><span>0</span><span>步号</span><span>{last}</span></div>
  </div>;
}
