import {useText,useLanguage,zoneLabel} from './locale';
import React, {useEffect, useState} from 'react';
import {Icon} from './Icon';
import {BOUND_KEYS,boundsArray} from './rules';

function BoundsFields({zone,onCommit}) {
  const t=useText();
  const [values,setValues]=useState(()=>boundsArray(zone.bounds).map(String));
  const [message,setMessage]=useState('');
  useEffect(()=>{
    setValues(boundsArray(zone.bounds).map(n=>String(Number(n.toFixed(7)))));setMessage('');
  },[zone.zone_id,zone.bounds]);
  function finish(){
    const next=values.map(v=>v.trim()===''?NaN:Number(v));
    if (next.some(n=>!Number.isFinite(n)) || [0,2,4].some(i=>next[i]>next[i+1])){
      setMessage(t('请输入有效闭区间，下界应小于或等于上界。'));return;
    }
    setMessage('');
    // 其他轴保留库中 DOUBLE 的完整精度，避免只编辑一个坐标时舍入整个盒。
    const original=boundsArray(zone.bounds);
    const changed=next.map((v,i)=>v===Number(original[i].toFixed(7))?original[i]:v);
    if(changed.some((v,i)=>v!==original[i]))onCommit(changed);
  }
  return <><div className="bound-grid">
    <span className="unit">m</span><span>{t('下界')}</span><span>{t('上界')}</span>
    {['X','Y','Z'].map((axis,i)=><React.Fragment key={axis}><b className="axis-name">{axis}</b>{[i*2,i*2+1].map(k=>
      <input key={k} type="number" step="0.001" value={values[k]} data-testid={'zone-'+BOUND_KEYS[k]}
        aria-label={axis+(k%2?t(' 上界'):t(' 下界'))} onChange={e=>setValues(prev=>prev.map((v,j)=>j===k?e.target.value:v))}
        onBlur={finish} onKeyDown={e=>{if(e.key==='Enter')e.currentTarget.blur();}}/>)}</React.Fragment>)}
    </div>{message && <p className="field-message" role="alert">{t(message)}</p>}</>;
}

function MetricLimit({label,value,quantiles,onCommit,testid,unit=null}) {
  const t=useText();
  // 滑动时只更新刻度。键盘松键或指针松开才提交一次，blur 是无指针输入的后备。
  const current=value??0, max=Math.max(quantiles?.max||0,current,.0001);
  const [draft,setDraft]=useState(current);
  useEffect(()=>setDraft(current),[current]);
  function commit(v){if(Number.isFinite(v) && v>=0 && v!==current)onCommit(v);}
  return <div className="metric-limit">
    <div><span>{label}</span><output className="mono">{(1000*draft).toFixed(2)} <small>{unit ?? t('mm/步')}</small></output></div>
    <input type="range" aria-label={label} data-testid={testid} min="0" max={max} step={max/1000}
      value={draft} onChange={e=>setDraft(Number(e.target.value))}
      onPointerUp={e=>commit(Number(e.currentTarget.value))} onKeyUp={e=>commit(Number(e.currentTarget.value))}
      onBlur={e=>commit(Number(e.currentTarget.value))}/>
    <div className="quantile-presets">{['p50','p95','max'].map(q=><button key={q} type="button" disabled={quantiles?.[q]==null}
      title={t('应用本任务 ')+q.toUpperCase()} onClick={()=>onCommit(quantiles[q],true)}>
      {q==='max'?'Max':q.toUpperCase()} <span className="mono">{quantiles?.[q]==null?'—':(1000*quantiles[q]).toFixed(2)}</span></button>)}</div>
  </div>;
}

function ForceLimit({constraints,hasForce,onChange}) {
  const t=useText(),threshold=constraints.contact_force_threshold_n??15;
  const [draft,setDraft]=useState(String(threshold));
  useEffect(()=>setDraft(String(threshold)),[threshold]);
  function commit(input){
    const value=input.valueAsNumber;
    if(!input.validity.valid || !Number.isFinite(value) || value<0){setDraft(String(threshold));return;}
    if(value!==threshold)onChange({...constraints,require_contact_force:!!constraints.require_contact_force,contact_force_threshold_n:value});
  }
  return <div className="force-clause"><div className="force-controls">
    <label className="force-check"><input type="checkbox" data-testid="require-force" checked={!!constraints.require_contact_force}
      onChange={e=>onChange({...constraints,require_contact_force:e.target.checked,contact_force_threshold_n:threshold})}/>
      {t('接触力超限')}</label>
    <label className="force-value"><input type="number" min="0" step="any" required data-testid="force-threshold"
      aria-label={t('合外力阈值 (N)')} value={draft} onChange={e=>setDraft(e.target.value)}
      onKeyDown={e=>{if(e.key==='Enter')e.currentTarget.blur();}} onBlur={e=>commit(e.currentTarget)}/> N</label>
  </div>{!hasForce && <small data-testid="missing-force">{t('当前数据集缺测')}</small>}</div>;
}

export function RuleConsole({rule,zones,selectedId,onSelect,onAdd,onRemove,onEdit,onChange,hasForce}) {
  const t=useText(),lang=useLanguage(),full=zones.length>=5;
  return <section className="rule-console" aria-label={t('审核条款')}>
    <div className="console-heading"><h2><Icon name="sliders"/>{t('审核条款')}</h2>
      <div className="switch-pair small">{['OR','AND'].map(op=><button type="button" key={op}
        data-testid={'combinator-'+op} aria-pressed={rule.combinator===op} onClick={()=>onChange({combinator:op})}>{op}</button>)}</div>
    </div>
    <div className="rules-scroll">
      <div className="add-zones">{[['keep_out','禁区','add-keep'],['speed_zone','限速区','add-speed']].map(([type,label,id])=>
        <button type="button" key={type} data-testid={id} disabled={full} title={full?t('最多五个框'):t('添加')+t(label)}
          onClick={()=>onAdd(type)}><Icon name="plus" size={13}/>{t(label)}</button>)}</div>
      <div className="zone-list">{zones.map(z=><div key={z.zone_id} className={'zone-row '+(selectedId===z.zone_id?'selected ':'')+(z.enabled?'enabled ':'disabled ')+z.type}
        data-testid="zone-row" data-zone-id={z.zone_id} data-enabled={z.enabled} data-selected={selectedId===z.zone_id}
        onClick={()=>onSelect(z.zone_id)}>
        <button type="button" className="zone-pick" title={t('编辑 ') + zoneLabel(z.name,lang)} aria-pressed={selectedId===z.zone_id}
          onClick={()=>onSelect(z.zone_id)}><i/>{zoneLabel(z.name,lang)}</button>
        <button type="button" className="icon-btn" data-testid="zone-enabled" aria-pressed={z.enabled} aria-label={(z.enabled?t('停用'):t('启用')) + zoneLabel(z.name,lang)}
          title={z.enabled?t('已启用，点击停用'):t('已停用，点击启用')} onClick={e=>{e.stopPropagation();onEdit(z.zone_id,{enabled:!z.enabled});}}>
          <Icon name={z.enabled?'eye':'eye-off'} size={15}/></button>
        <button type="button" className="icon-btn" data-testid="zone-remove" aria-label={t('删除') + zoneLabel(z.name,lang)} title={t('删除框')}
          onClick={e=>{e.stopPropagation();onRemove(z.zone_id);}}><Icon name="trash" size={14}/></button>
      </div>)}</div>

      <ForceLimit key={rule.dataset_id} constraints={rule.global_constraints} hasForce={hasForce}
        onChange={global_constraints=>onChange({global_constraints})}/>
    </div>
  </section>;
}

export function AdvancedRules({rule,zones,selectedId,onEdit,onChange,onBounds,mode,onModeChange,stats,children}) {
  const t=useText(),lang=useLanguage();
  const selected=zones.find(z=>z.zone_id===selectedId);
  const g=rule.global_constraints,q=stats?.quantiles;
  function globalChange(key,value,quantile=false) {
    const constraints={...g};
    if(value==null || value===false)delete constraints[key];else constraints[key]=value;
    const metric=key==='max_disp'||key==='max_jerk';
    onChange({global_constraints:constraints,...(metric && value!=null
      ?{threshold_source:quantile?'statistical_quantile':'engineering_rule'}:{})});
  }
  return <div className="advanced-rules">
      <div className="execution-controls">
        {[
          ['strategy','执行策略',[['full_scan','全表扫描'],['summary_pruned','摘要剪枝']]],
          ['geometry_mode','几何判定',[['point','采样点'],['segment','薄墙线段']]],
        ].map(([key,label,options])=><div key={key}><span>{t(label)}</span><div className="switch-pair">
          {options.map(([value,name])=><button type="button" key={value} aria-pressed={rule[key]===value}
            data-testid={(key==='strategy'?'strategy':'geometry')+'-'+value} onClick={()=>onChange({[key]:value})}>{t(name)}</button>)}</div></div>)}
      </div>
      {selected && <label className="field-inline">{zoneLabel(selected.name,lang)} <select aria-label={t('立体框类型')}
        data-testid="zone-type" value={selected.type} onChange={e=>onEdit(selected.zone_id,e.target.value==='speed_zone'?
          {type:'speed_zone',max_disp:selected.max_disp??q?.step_disp?.p95??.010}:{type:'keep_out',max_disp:null,max_jerk:null})}>
          <option value="keep_out">{t('障碍')}</option><option value="speed_zone">{t('限速')}</option></select></label>}
      {selected ? <div className="zone-editor">
        <div className="zone-tools"><span>{t('所选框范围')}</span><div className="switch-pair small" role="group" aria-label={t('手柄模式')}>
          {['translate','scale'].map((v,i)=><button type="button" key={v} data-testid={'mode-'+v} aria-pressed={mode===v}
            onClick={()=>onModeChange(v)}><Icon name={i?'scale':'move'} size={12}/>{i?t('缩放'):t('移动')} <kbd>{i?'S':'T'}</kbd></button>)}</div></div>
        <BoundsFields key={selected.zone_id} zone={selected} onCommit={onBounds}/>
        {selected.type==='speed_zone' && <MetricLimit label={t('区内位移上限')} testid="zone-disp" value={selected.max_disp}
          quantiles={q?.step_disp} onCommit={(v,fromQ)=>onEdit(selected.zone_id,{max_disp:v},fromQ)}/>}
        {selected.type==='speed_zone' && <div className="zone-jerk">
          <label><input type="checkbox" checked={selected.max_jerk!=null} onChange={e=>onEdit(selected.zone_id,
            {max_jerk:e.target.checked?(q?.jerk?.p95??.004):null},e.target.checked)}/>{t('区内三阶差分上限')}</label>
          {selected.max_jerk!=null && <MetricLimit label={t('区内三阶差分')} testid="zone-jerk" unit={t('mm/步³')}
            value={selected.max_jerk} quantiles={q?.jerk} onCommit={(v,fromQ)=>onEdit(selected.zone_id,{max_jerk:v},fromQ)}/>}
        </div>}
      </div> : <p className="empty-compact">{t('当前任务没有空间框，可添加障碍禁区或限速区。')}</p>}
      <div className="extension-controls">
        {[[ 'max_disp',t('全局位移'),q?.step_disp,t('mm/步')],['max_jerk',t('全局三阶差分'),q?.jerk,t('mm/步³')]].map(([k,label,quant,unit])=>
          <div key={k}><label><input type="checkbox" checked={g[k]!=null} data-testid={'global-'+k}
            onChange={e=>globalChange(k,e.target.checked?(quant?.p95??.01):null,e.target.checked)}/>{label}{t('上限')}</label>
            {g[k]!=null && <MetricLimit label={label} testid={k+'-slider'} value={g[k]} quantiles={quant} unit={unit}
              onCommit={(v,fromQ)=>globalChange(k,v,fromQ)}/>}</div>)}
        <label><input data-testid="l2-toggle" type="checkbox" checked={rule.l2_high_release.enabled}
          onChange={e=>onChange({l2_high_release:{...rule.l2_high_release,enabled:e.target.checked}})}/>{t('L2 高位开爪人工复核')}</label>
        {rule.l2_high_release.enabled && <label className="field-inline">{t('相对支撑面高度 (m)')}<input type="number" min="0" step=".01"
          value={rule.l2_high_release.min_height} onChange={e=>{if(e.target.value!=='' && e.target.valueAsNumber>=0)
            onChange({l2_high_release:{enabled:true,min_height:e.target.valueAsNumber}});}}/></label>}
        <label><input type="checkbox" checked={!!g.require_non_target_displacement}
          onChange={e=>globalChange('require_non_target_displacement',e.target.checked)}/>{t('要求非目标物位移')}</label>
        <label className="field-inline">{t('阈值来源')}<select value={rule.threshold_source}
          onChange={e=>onChange({threshold_source:e.target.value})}><option value="engineering_rule">{t('工程规则')}</option>
          <option value="statistical_quantile">{t('样本分位数')}</option><option value="standard_reference">{t('标准参考')}</option></select></label>
      </div>
      <details><summary>{t('2D 俯视')}</summary>{children}</details>
    </div>;
}
