import {useText,useLanguage,LanguageSwitch} from './locale';
import React from 'react';
import { Icon } from './Icon';
import { goldenTitles, suiteNames, taskName } from './rules';

function SwitchPair({title,values,selected,prefix,onChange}) {
  return <div className="switch-pair" role="group" aria-label={title}>{values.map(([key,text])=>
    <button type="button" key={key} aria-pressed={selected===key} data-testid={prefix+'-'+key}
      onClick={()=>onChange(key)}>{text}</button>)}</div>;
}

export function Toolbar({meta,scene,rule,onTask,onPreset,presetKey,onChange,query,ready,kept,reviewed,total,drawer,onDrawer,onExport}) {
  const t=useText();
  const lang=useLanguage();
  const options=meta.scenes.filter(s=>s.suite===scene.suite);
  return <header className="station-toolbar" data-testid="toolbar">
    <div className="wordmark"><svg viewBox="0 0 26 26" width="25" height="25" fill="none" stroke="currentColor"
      strokeWidth="1.5" strokeLinejoin="round" aria-hidden="true"><path d="m13 2 10 5.6v10.8L13 24 3 18.4V7.6Zm0 11.3L23 7.6M13 13.3 3 7.6m10 5.7V24"/><path stroke="#2563eb" d="m7.5 15.7 2.7-1.3 4 2.2 3.8-2.2"/></svg>SafeTraj-SQL</div>
    <div className="toolbar-group scope-select">
      <select aria-label={t('场景套件')} data-testid="suite-select" value={scene.suite} onChange={e=>{
        const next=meta.scenes.find(s=>s.suite===e.target.value); if(next)onTask(next);
      }}>{meta.suites.map(k=><option key={k} value={k}>{suiteNames[k] || k}</option>)}</select>
      <Icon name="chevron-right" size={13}/>
      <select className="task-select" aria-label={t('具体任务')} data-testid="task-select" title={scene.task_prompt}
        value={scene.task_id} onChange={e=>onTask(options.find(s=>s.task_id===e.target.value))}>
        {options.map(s=><option key={s.task_id} value={s.task_id}>{t(taskName(s))}</option>)}</select>
      <label className="presets"><Icon name="layers" size={14}/><span>{t('典型案例')}</span><Icon name="chevron-down" size={12}/>
        <select aria-label={t('典型案例')} data-testid="preset-select" value={presetKey} onChange={e=>onPreset(e.target.value)}>
          <option value="">{t('选择典型案例')}</option>
          {meta.golden_presets.map(p=><option key={p.task_id} value={p.task_id}>{t(goldenTitles[p.task_id.slice(0,8)] || p.task_prompt)}</option>)}
          {meta.preset && <option value="classic">{t('经典 Spatial · 20–26 步')}</option>}
        </select></label>
    </div>
    <div className="toolbar-group plan-controls">
      <SwitchPair title={t('执行策略')} prefix="strategy" selected={rule.strategy} onChange={v=>onChange({strategy:v})}
        values={[[ 'full_scan',t('全表扫描')],['summary_pruned',t('摘要剪枝')]]}/>
      <SwitchPair title={t('几何判定')} prefix="geometry" selected={rule.geometry_mode} onChange={v=>onChange({geometry_mode:v})}
        values={[[ 'point',t('采样点')],['segment',t('薄墙线段')]]}/>
      <span className="sql-time mono" data-testid="sql-time" title={t('本次请求的全部 SQL 耗时')}><Icon name="clock" size={12}/>{ready?query.query_meta.sql_ms.toFixed(1):'…'} ms</span>
    </div>
    <div className="toolbar-group toolbar-actions">
      <span className="retention" data-testid="review-summary" title={t('人工审阅进度')}><i/>
        {reviewed ? <>{t('已保留')} <b className="mono">{kept}/{total}</b> ({(100*kept/total).toFixed(1)}%)</> :
          <>{t('已裁定')} <b className="mono">0/{total}</b> · {lang==='en'?'S':t('合规')} {query?.funnel.S ?? '…'}</>}
      </span>
      <button type="button" className="quiet" data-testid="sql-toggle" aria-pressed={drawer==='sql'} onClick={()=>onDrawer('sql')}><Icon name="code"/>{t('SQL 透视')}</button>
      <button type="button" className="quiet" data-testid="xy-toggle" aria-pressed={drawer==='xy'} onClick={()=>onDrawer('xy')}><Icon name="grid"/>{t('2D 俯视')}</button>
      <button type="button" className="primary" data-testid="export-open" disabled={!ready} onClick={onExport}><Icon name="download" size={15}/>{t('导出清单')}</button>
      <LanguageSwitch/>
    </div>
  </header>;
}
