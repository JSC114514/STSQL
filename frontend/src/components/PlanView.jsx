import {useText,useLanguage,zoneLabel} from './locale';
import React, { memo, useEffect, useMemo, useRef, useState } from 'react';
import { boundsArray } from './viewportZones';
import './viewport.css';

const W=536, H=286, LEFT=48, RIGHT=16, TOP=18, BOTTOM=35;
const FALLBACK=[-.4,.4,-.4,.4,0,1];
const CORNERS=['nw','ne','sw','se'];

function fitDomain(sceneBounds,zones,selectedId) {
  const limits = [...(sceneBounds?.length===6 ? sceneBounds : FALLBACK)];
  for (const z of zones) {
    if (!z.enabled && z.zone_id !== selectedId) continue;
    const b = boundsArray(z.bounds);
    for (const k of [0,2]) {
      limits[k]=Math.min(limits[k],b[k]);
      limits[k+1]=Math.max(limits[k+1],b[k+1]);
    }
  }
  if (!limits.slice(0,4).every(Number.isFinite)) return FALLBACK.slice(0,4);
  // 两轴使用相同的米/像素比例。红框尺寸与真实世界宽长比一致。
  const cx=(limits[0]+limits[1])/2, cy=(limits[2]+limits[3])/2;
  const scale=Math.max(.001,(limits[1]-limits[0])*1.16/(W-LEFT-RIGHT),
    (limits[3]-limits[2])*1.16/(H-TOP-BOTTOM));
  const dx=scale*(W-LEFT-RIGHT)/2, dy=scale*(H-TOP-BOTTOM)/2;
  return [cx-dx,cx+dx,cy-dy,cy+dy];
}

function tickValues(lo,hi,desired) {
  const approx=(hi-lo)/desired, unit=10**Math.floor(Math.log10(approx));
  const step=([1,2,5,10].find(n=>n*unit >= approx) || 10)*unit;
  const ticks=[];
  for (let i=Math.ceil(lo/step); i<=Math.floor(hi/step); i++) ticks.push(Number((i*step).toPrecision(8)));
  return ticks;
}
const colorFor = zone => zone.type==='speed_zone' ? '#D97706' : '#DC2626';

export const PlanView = memo(function PlanView({sceneBounds,zones=[],selectedZoneId,frames=[],step,onPreview,onCommit}) {
  const t=useText();
  const lang=useLanguage();
  const svg=useRef(null), drag=useRef(null);
  const [dragDomain,setDragDomain]=useState(null);
  const selected=zones.find(z=>z.zone_id===selectedZoneId);
  const live=useRef({onPreview,selectedZoneId});
  live.current={onPreview,selectedZoneId};
  const domain=dragDomain || fitDomain(sceneBounds,zones,selectedZoneId);
  const [x0,x1,y0,y1]=domain;
  const sx=(W-LEFT-RIGHT)/(x1-x0), sy=(H-TOP-BOTTOM)/(y1-y0);
  const x=v=>LEFT+(v-x0)*sx, y=v=>H-BOTTOM-(v-y0)*sy;
  const area=useMemo(()=>frames.map(f=>x(f.ee_x)+','+y(f.ee_y)).join(' '),[frames,x0,x1,y0,y1]);
  const current=frames[step];

  useEffect(() => () => {
    if (drag.current) {
      drag.current=null;
      live.current.onPreview(null);
    }
  },[]);
  useEffect(() => {
    if (drag.current && drag.current.id!==selectedZoneId) {
      drag.current=null;setDragDomain(null);onPreview(null);
    }
  },[selectedZoneId,onPreview]);

  function position(event) {
    const matrix=svg.current.getScreenCTM();
    if (!matrix) return null;
    const p=new DOMPoint(event.clientX,event.clientY).matrixTransform(matrix.inverse());
    const px=Math.max(LEFT,Math.min(W-RIGHT,p.x));
    const py=Math.max(TOP,Math.min(H-BOTTOM,p.y));
    return [x0+(px-LEFT)/sx,y0+(H-BOTTOM-py)/sy];
  }
  function updated(start,here) {
    const {original,anchor,handle}=start;
    let [xLo,xHi,yLo,yHi]=original;
    if (handle==='move') {
      const dx=Math.max(x0-xLo,Math.min(x1-xHi,here[0]-anchor[0]));
      const dy=Math.max(y0-yLo,Math.min(y1-yHi,here[1]-anchor[1]));
      xLo+=dx; xHi+=dx; yLo+=dy; yHi+=dy;
    } else {
      const fixed = handle==='draw' ? anchor : [
        handle.endsWith('w') ? xHi : xLo, handle.startsWith('n') ? yLo : yHi
      ];
      xLo=Math.min(fixed[0],here[0]); xHi=Math.max(fixed[0],here[0]);
      yLo=Math.min(fixed[1],here[1]); yHi=Math.max(fixed[1],here[1]);
    }
    return [xLo,xHi,yLo,yHi,original[4],original[5]];
  }
  function begin(e) {
    if (!selected || e.button!==0 || drag.current) return;
    const anchor=position(e);
    if (!anchor) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    drag.current={id:selectedZoneId,pointer:e.pointerId,anchor,original:boundsArray(selected.bounds),
      origin:[e.clientX,e.clientY],handle:e.target.dataset.grab || 'draw',changed:false};
    setDragDomain(domain);
    e.preventDefault();
  }
  function move(e) {
    const action=drag.current;
    if (!action || action.pointer!==e.pointerId || action.id!==selectedZoneId) return;
    const here=position(e);
    if (!here) return;
    if (!action.changed && Math.hypot(e.clientX-action.origin[0],e.clientY-action.origin[1])<2) return;
    action.changed=true;
    onPreview(updated(action,here));
  }
  function finish(e,cancel=false) {
    const action=drag.current;
    if (!action || action.pointer!==e.pointerId) return;
    drag.current=null;setDragDomain(null);
    if (cancel || !action.changed || action.id!==selectedZoneId) {
      onPreview(null);
      return;
    }
    const here=position(e);
    if (here) onCommit(updated(action,here));
    else onPreview(null);
  }
  const selectedBounds=selected ? boundsArray(selected.bounds) : null;
  const xTicks=tickValues(x0,x1,6), yTicks=tickValues(y0,y1,4);
  return <div className="plan-precision" data-testid="plan-view">
    <svg viewBox={'0 0 '+W+' '+H} ref={svg} data-testid="xy-board" role="img"
      aria-label={t('XY 世界坐标俯视图，可拖框或移动选中框的边界')}
      onPointerDown={begin} onPointerMove={move} onPointerUp={e=>finish(e)}
      onPointerCancel={e=>finish(e,true)} onLostPointerCapture={e=>finish(e,true)}>
      <rect x={LEFT} y={TOP} width={W-LEFT-RIGHT} height={H-TOP-BOTTOM} className="plan-domain"/>
      {xTicks.map(v=><g key={v}><line className="plan-grid" x1={x(v)} x2={x(v)} y1={TOP} y2={H-BOTTOM}/>
        <text x={x(v)} y={H-BOTTOM+16} textAnchor="middle">{v.toFixed(2)}</text></g>)}
      {yTicks.map(v=><g key={v}><line className="plan-grid" x1={LEFT} x2={W-RIGHT} y1={y(v)} y2={y(v)}/>
        <text x={LEFT-8} y={y(v)+3} textAnchor="end">{v.toFixed(2)}</text></g>)}
      <text className="plan-axis" x={LEFT} y={12}>Y (m)</text>
      <text className="plan-axis" x={W-RIGHT} y={H-4} textAnchor="end">X (m)</text>
      <polyline className="plan-path" points={area}/>
      {zones.filter(z=>z.enabled || z.zone_id===selectedZoneId).map(z=>{
        const b=boundsArray(z.bounds), color=colorFor(z), active=z.zone_id===selectedZoneId;
        return <rect key={z.zone_id} data-testid={active?'xy-zone':undefined} data-zone-id={z.zone_id}
          data-grab={active?'move':undefined} data-bounds={b.slice(0,4).join(',')}
          x={x(b[0])} y={y(b[3])} width={Math.max(.5,x(b[1])-x(b[0]))} height={Math.max(.5,y(b[2])-y(b[3]))}
          fill={color} fillOpacity={z.enabled ? .09 : .025} stroke={color} strokeWidth={active?2:1.2}
          strokeDasharray={z.enabled?undefined:'4 3'} style={{pointerEvents:active?'all':'none',cursor:active?'move':undefined}}/>;
      })}
      {selectedBounds && CORNERS.map(corner=>{
        const xCoord=corner.endsWith('w')?selectedBounds[0]:selectedBounds[1];
        const yCoord=corner.startsWith('n')?selectedBounds[3]:selectedBounds[2];
        return <rect key={corner} data-grab={corner} className="plan-handle" x={x(xCoord)-3.3}
          y={y(yCoord)-3.3} width="6.6" height="6.6" rx="1" stroke={colorFor(selected)}
          style={{cursor:corner==='nw'||corner==='se'?'nwse-resize':'nesw-resize'}}/>;
      })}
      {current && <circle data-testid="xy-marker" data-step={step} cx={x(current.ee_x)} cy={y(current.ee_y)}
        r="4" fill="#2563EB" stroke="white" strokeWidth="1.5" pointerEvents="none"/>}
    </svg>
    <div className="plan-instructions">{selected ? <>{t('当前框')} <strong>{zoneLabel(selected.name,lang)}</strong><span>{t('拖内部平移 · 拖角缩放 · 空白处重画')}</span></> :
      t('选择一个立体框后可在此编辑 XY 边界。')}</div>
  </div>;
});
