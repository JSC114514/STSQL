// 左侧规则面板把套件、任务、三维框和位移阈值组合成后端可执行的查询。
import React, { useEffect, useRef, useState } from 'react';
import { XYBoard } from './geometry';

// 输入变化向所有视图发布草稿，释放指针或键盘后才提交查询。
function ReleaseSlider({ testId, label, value, min, max, onPreview, onCommit }) {
  const dirty = useRef(false);
  function commit(e) {
    if (!dirty.current) return;
    dirty.current = false;
    onCommit(Number(e.currentTarget.value));
  }
  return <label className="range-line">
    <span>{label} <output>{value.toFixed(4)}</output></span>
    <input data-testid={testId} aria-label={label} type="range" min={min} max={max} step="any" value={value}
      onChange={e => { dirty.current = true; onPreview(Number(e.target.value)); }}
      onPointerUp={commit} onKeyUp={commit} onBlur={commit}/>
  </label>;
}

// 精确输入仅编辑 zone 的前四项（XY）；确认上下界有效后再交给 onApply。
function BoundsEntry({ zone, onApply }) {
  const [values, setValues] = useState(zone.slice(0,4).map(String));
  const [invalid, setInvalid] = useState(false);
  useEffect(() => { setValues(zone.slice(0,4).map(String)); setInvalid(false); }, [zone]);
  return <details className="xy-numbers"><summary>精确设置 XY 边界</summary>
    <div className="coord-inputs">{['X 下界','X 上界','Y 下界','Y 上界'].map((label,i) =>
      <label key={label}>{label}<input aria-label={label} value={values[i]} type="number" step="any"
        onChange={e => setValues(values.map((v,k) => k === i ? e.target.value : v))}/></label>)}</div>
    <button type="button" className="quiet" onClick={() => {
      const v = values.map(Number);
      if (!values.every(v => v.trim() !== '') || !v.every(Number.isFinite) || v[0] > v[1] || v[2] > v[3]) {
        setInvalid(true);
        return;
      }
      setInvalid(false);
      onApply(v);
    }}>应用边界</button>
    {invalid && <p className="error" role="alert">请输入有效的上下界。</p>}
  </details>;
}

export function RulePanel({ meta, rule, scene, sql, frames, step, onPreview, onRule, onSelection, onPreset }) {
  const suites = [...new Set(meta.scenes.map(s => s.suite))];
  const tasks = meta.scenes.filter(s => s.suite === rule.suite);
  const box = rule.zone;
  const zLower = Math.min(scene.bounds[4], box[4]), zUpper = Math.max(scene.bounds[5], box[5]);
  // 拖框与数值输入共用此更新路径，两者都保留当前 Z 轴上下界。
  const withXY = xy => ({...rule, zone:[...xy,box[4],box[5]]});
  const withLower = value => ({...rule, zone:[...box.slice(0,4),Math.min(value, box[5]),box[5]]});
  const withUpper = value => ({...rule, zone:[...box.slice(0,5),Math.max(value,box[4])]});
  return <section className="panel rules" aria-label="规则与 SQL">
    <h2>查询规则</h2>
    <label className="field">套件<select data-testid="suite-select" aria-label="套件" value={rule.suite} onChange={e => onSelection(e.target.value,null)}>
      {suites.map(name => <option key={name} value={name}>{name}</option>)}</select></label>
    <label className="field">任务<select data-testid="task-select" aria-label="任务" value={rule.task_prompt || ''} onChange={e => onSelection(rule.suite,e.target.value || null)}>
      <option value="">本套件全部任务</option>{tasks.map(s => <option key={s.task_prompt} value={s.task_prompt}>{s.task_prompt}</option>)}</select></label>
    <button className="preset" data-testid="preset" disabled={!meta.preset} onClick={onPreset}>一键加载 Spatial 经典案例 <span aria-hidden="true">↗</span></button>
    <div className="divider"/>
    <h3>XY 限制区</h3>
    <p className="hint">在俯视图拖框，松开后查询。</p>
    <XYBoard bounds={scene.bounds} box={box} frames={frames} step={step}
      onPreview={xy => onPreview(xy ? withXY(xy) : null)} onBox={xy => onRule(withXY(xy))}/>
    <p className="axis-label domain">场景 X {scene.bounds[0].toFixed(3)}…{scene.bounds[1].toFixed(3)} · Y {scene.bounds[2].toFixed(3)}…{scene.bounds[3].toFixed(3)}</p>
    <BoundsEntry zone={box} onApply={xy => onRule(withXY(xy))}/>
    <div className="divider"/>
    <h3>高度与运动</h3>
    <ReleaseSlider testId="z-min" label="Z 下界（米）" value={box[4]} min={zLower} max={zUpper}
      onPreview={v=>onPreview(withLower(v))} onCommit={v=>onRule(withLower(v))}/>
    <ReleaseSlider testId="z-max" label="Z 上界（米）" value={box[5]} min={zLower} max={zUpper}
      onPreview={v=>onPreview(withUpper(v))} onCommit={v=>onRule(withUpper(v))}/>
    <ReleaseSlider testId="disp-slider" label="单步位移大于（米/步）" value={rule.min_step_disp} min={0}
      max={Math.max(scene.maxDisp*1.05,rule.min_step_disp,0.012)}
      onPreview={v=>onPreview({...rule,min_step_disp:v})} onCommit={v=>onRule({...rule,min_step_disp:v})}/>
    <div className="divider"/>
    <h3>执行路径</h3>
    <label className="mode-choice"><input data-testid="mode" type="checkbox" checked={rule.use_pruning} onChange={e => onRule({...rule,use_pruning:e.target.checked})}/>两阶段剪枝 <span>{rule.use_pruning ? "已启用" : "精确全扫描"}</span></label>
    <h3 className="sql-title">Safety-SQL</h3><pre data-testid="safety-sql" aria-label="生成的 Safety-SQL">{sql || '等待查询…'}</pre>
  </section>;
}
