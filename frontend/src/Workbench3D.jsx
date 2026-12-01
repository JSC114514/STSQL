import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { createWorkbench } from './workbenchScene';
import { containsStep } from './zone';

const views=[['default','斜视默认'],['top','俯视'],['side','侧视'],['reset','复位']];

export function Workbench3D({ layout, frames, intervals, step, box, onPreview, onCommit, loading }) {
  const [open,setOpen]=useState(true);
  const [mode,setMode]=useState('translate');
  const [real,setReal]=useState(true);
  const [labels,setLabels]=useState(true);
  const [modelStatus,setModelStatus]=useState('missing');
  const [failed,setFailed]=useState(false);
  const [view,setView]=useState('default');
  const host=useRef(null),engine=useRef(null);
  const latest=useRef(null);
  latest.current={onPreview,onCommit,box};
  useLayoutEffect(() => {
    if (!open || failed) return;
    try {
      engine.current=createWorkbench(host.current,{
        preview:bounds=>latest.current.onPreview(bounds),commit:bounds=>latest.current.onCommit(bounds),
        modelStatus:setModelStatus, fail:()=>setFailed(true)
      });
    } catch {
      setFailed(true);
      return;
    }
    return () => {engine.current?.dispose();engine.current=null;};
  },[open,failed]);
  useLayoutEffect(() => {
    engine.current?.setRoom(layout,frames,latest.current.box);
    setView('default');
  },[layout,frames,open,failed]);
  useLayoutEffect(() => {engine.current?.setPath(frames,intervals);},[frames,intervals,open,failed]);
  useLayoutEffect(() => {engine.current?.setBox(box);},[box,open,failed]);
  useLayoutEffect(() => {engine.current?.setStep(frames[step]);},[frames,step,open,failed]);
  useLayoutEffect(() => {engine.current?.setMode(mode);},[mode,open,failed]);
  useLayoutEffect(()=>{engine.current?.setReal(real);},[real,open,failed]);
  useLayoutEffect(()=>{engine.current?.setModel(layout);},[layout,open,failed]);
  useLayoutEffect(()=>{engine.current?.setLabels(labels);},[labels,open,failed]);
  useEffect(() => {
    if (!open || failed) return;
    const keydown=e=>{
      if (e.ctrlKey || e.altKey || e.metaKey || e.target.closest?.('input,select,textarea,[contenteditable="true"]')) return;
      const key=e.key.toLowerCase();
      if (key==='t' || key==='s') {e.preventDefault();setMode(key==='t'?'translate':'scale');}
    };
    window.addEventListener('keydown',keydown);return ()=>window.removeEventListener('keydown',keydown);
  },[open,failed]);
  const inside=containsStep(box,frames[step]);
  return <section className="world" aria-label="三维工作台">
    <div className="world-heading"><h3>3D 工作台</h3>
      <button data-testid="world-toggle" aria-expanded={open} onClick={()=>{setOpen(!open);setFailed(false);}}>
        {open?'收起':'展开'}</button></div>
    {open && <>
      {failed ? <p className="notice">此浏览器的 WebGL 视口不可用。双视角视频、2D 画板与播放控制仍可使用。</p> :
        <div className="world-viewport">
          <div className="world-host" ref={host}/>
          <div className="world-views" aria-label="三维视角">{views.map(([id,name])=>
            <button key={id} data-testid={'view-'+id} aria-pressed={view===id} onClick={()=>{
              engine.current?.cameraView(id);setView(id==='reset'?'default':id);
            }}>{name}</button>)}</div>
          <div className="world-options" aria-label="场景显示">
            <label><input data-testid="real-model-toggle" type="checkbox"
              checked={Boolean(layout?.glb_url && real && modelStatus!=='error')}
              disabled={!layout?.glb_url} onChange={e=>{if (modelStatus==='error') engine.current?.setReal(true);setReal(e.target.checked);}}/>真实场景</label>
            <label><input data-testid="object-labels-toggle" type="checkbox" checked={labels}
              disabled={!layout?.objects?.length} onChange={e=>setLabels(e.target.checked)}/>物体标签</label>
          </div>
          <div className="world-transform" aria-label="禁区手柄模式">
            <button data-testid="mode-translate" aria-pressed={mode==='translate'} onClick={()=>setMode('translate')}>移动 <kbd>T</kbd></button>
            <button data-testid="mode-scale" aria-pressed={mode==='scale'} onClick={()=>setMode('scale')}>缩放 <kbd>S</kbd></button>
          </div>
          <span data-testid="zone-state" data-inside={inside} className={'zone-state '+(inside?'inside':'')}>
            <i/>{frames[step] ? (inside?'末端在框内':'末端在框外') : '未选轨迹'}</span>
        </div>}
      <div className="world-caption"><span data-testid="scene-source">{loading ? '读取布局…' : layout?.available ?
        '任务参考初态 #'+layout.source.initial_state_index+' · '+layout.objects.length+' 个物体 · 支撑面 '+layout.table_z.toFixed(3)+' m · '+
        (modelStatus==='real' ? '原始模型' : modelStatus==='loading' ? '载入原始模型…' : modelStatus==='error' || !layout.glb_url ? '模型不可用，显示包围盒' : '包围盒') :
        '参考网格 · 支撑面高度未标定'}</span><span>世界坐标 · Z 向上</span></div>
      {!failed && <p className="world-help">左键旋转 · 右键平移 · 滚轮缩放 · 拖轴编辑禁区</p>}
    </>}
  </section>;
}
