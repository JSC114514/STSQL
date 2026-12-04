import {useText} from './locale';
import React, { useLayoutEffect, useMemo, useRef, useState } from 'react';

// 多个框命中同一步时，曲线和时间条只画一次高亮。按框归因保留在下方各个区间按钮中。
export function mergedRanges(intervals) {
  const sorted = intervals.map(({start_step, end_step}) => [start_step, end_step])
    .sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  const runs = [];
  for (const [low, high] of sorted) {
    const last = runs[runs.length - 1];
    if (last && low <= last[1] + 1) last[1] = Math.max(last[1], high);
    else runs.push([low, high]);
  }
  return runs;
}

function scaleTop(frames, field, factor, threshold) {
  let peak = threshold ?? 0;
  for (const frame of frames) {
    if (Number.isFinite(frame[field])) peak = Math.max(peak, frame[field] * factor);
  }
  if (!peak) return 1;
  const power = 10 ** Math.floor(Math.log10(peak));
  return (Math.ceil(peak / power * 2) / 2) * power;
}

function label(value) {
  if (value === 0) return '0';
  return Number(value.toPrecision(3)).toString();
}

function useSize() {
  const ref = useRef(null);
  const [size, setSize] = useState({width: 600, height: 120});
  useLayoutEffect(() => {
    const wrapper = ref.current;
    if (!wrapper) return;
    function measure() {
      const width = wrapper.clientWidth;
      const height = wrapper.clientHeight;
      if (width > 0 && height > 0) {
        setSize(old => old.width === width && old.height === height ? old : {width, height});
      }
    }
    const observer = new ResizeObserver(measure);
    measure();
    observer.observe(wrapper);
    return () => observer.disconnect();
  }, []);
  return [ref, size];
}

export function FrameEvidenceChart({frames, step, ranges, field, onSeek, zoneRanges=[],threshold=null,hasZones=false}) {
  const t=useText();
  const [ref, {width, height}] = useSize();
  const last = Math.max(0, frames.length - 1);
  const left = 32, top = 9, right = 12, bottom = 20;
  const w = Math.max(1, width - left - right);
  const h = Math.max(1, height - top - bottom);
  const force=field==='contact_force',factor=force?1:1000;
  const limit=force?threshold:null;
  const maximum = useMemo(() => scaleTop(frames,field,factor,limit), [frames,field,factor,limit]);
  const x = k => left + w * k / Math.max(last, 1);
  const y = v => top + h * (1 - v / maximum);
  // 仅在轨迹、度量、实际逻辑区间或绘图区尺寸改变时重建曲线；播放时只移动游标。
  const paths = useMemo(() => {
    let normal = '', hit = '', index = 0, prev = null;
    const points = [];
    for (const frame of frames) {
      const value = frame[field];
      while (index < ranges.length && frame.step > ranges[index][1]) index++;
      const flagged = index < ranges.length && frame.step >= ranges[index][0];
      if (!Number.isFinite(value)) { prev = null; continue; }
      const here = x(frame.step).toFixed(2) + ',' + y(value * factor).toFixed(2);
      normal += (prev ? ' L' : ' M') + here;
      if (flagged) {
        if(force){
          if(limit!=null && value>limit && (!hasZones || zoneRanges.some(([a,b])=>a<=frame.step && frame.step<=b)))
            points.push([frame.step,value]);
        } else if (!prev) points.push([frame.step, value * factor]);
        else hit += ' M' + prev + ' L' + here;
      }
      prev = here;
    }
    return {normal, hit, points};
  }, [frames,field,factor,force,ranges,zoneRanges,limit,hasZones,width,height,maximum,last]);
  const xTicks = [...new Set([0, .25, .5, .75, 1].map(f => Math.round(f * last)))];
  const unit = force?'N':field === 'jerk_step' ? t('mm/步³') : t('mm/步');
  const current = frames[step]?.[field];

  function seekAt(event) {
    if (!frames.length) return;
    const rect = event.currentTarget.getBoundingClientRect();
    const px = (event.clientX - rect.left) * width / rect.width;
    onSeek(Math.min(last, Math.max(0, Math.round((px - left) * last / w))));
  }

  return <div className="ed-chart" ref={ref}>
    <svg data-testid="motion-chart" data-step={step} data-metric={field} viewBox={`0 0 ${width} ${height}`}
      preserveAspectRatio="none" role="slider" tabIndex={last ? 0 : -1}
      aria-label={t('运动曲线时间游标')+', '+unit} aria-valuemin="0" aria-valuemax={last} aria-valuenow={step}
      onClick={seekAt} onKeyDown={e => {
        if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
          e.preventDefault();
          onSeek(Math.max(0, Math.min(last, step + (e.key === 'ArrowRight' ? 1 : -1))));
        } else if (e.key === 'Home' || e.key === 'End') {
          e.preventDefault(); onSeek(e.key === 'Home' ? 0 : last);
        }
      }}>
      {(force?zoneRanges:ranges).map(([a, b]) => {
        const x0 = Math.max(left, x(a - .5));
        const x1 = Math.min(left + w, x(b + .5));
        return <rect key={a} data-zone-start={force?a:undefined} data-end={b} x={x0} y={top} width={Math.max(x1-x0, 1)} height={h} fill={force?'#e7eff9':'#FDECEC'}/>;
      })}
      {[0, .5, 1].map(f => <g key={f}>
        <line className="ed-gridline" x1={left} y1={y(f*maximum)} x2={left+w} y2={y(f*maximum)}/>
        <text x={left-6} y={y(f*maximum)} textAnchor="end" dominantBaseline="middle">{label(f*maximum)}</text>
      </g>)}
      {xTicks.map(k => <g key={k}>
        <line x1={x(k)} y1={top+h} x2={x(k)} y2={top+h+3} className="ed-gridline"/>
        <text x={x(k)} y={height-3} textAnchor={k===0?'start':k===last?'end':'middle'}>{k}</text>
      </g>)}
      {limit!=null && <g data-testid="force-limit-line" data-limit={limit}><line x1={left} x2={left+w}
        y1={y(limit)} y2={y(limit)} stroke="#88541b" strokeDasharray="5 4"/><text x={left+w-3}
        y={Math.max(12,y(limit)-3)} textAnchor="end">{label(limit)} N</text></g>}
      <path d={paths.normal} stroke="#2563EB" strokeWidth="1.8" fill="none" strokeLinejoin="round"/>
      <path d={paths.hit} stroke="#DC2626" strokeWidth="2.1" fill="none" strokeLinejoin="round"/>
      {paths.points.map(([k, v]) => <circle key={k} data-hit-step={k} r="2.2" fill="#DC2626" cx={x(k)} cy={y(v)}/>)}
      {frames.length > 0 && <g data-testid="chart-cursor" data-step={step}>
        <line x1={x(step)} y1={top} x2={x(step)} y2={top+h} stroke="#111827" strokeWidth="1.2"/>
        {Number.isFinite(current) && <circle cx={x(step)} cy={y(current*factor)} r="3.3" fill="#111827" stroke="white" strokeWidth="1.4"/>}
      </g>}
    </svg>
  </div>;
}
