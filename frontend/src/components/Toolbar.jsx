import React from 'react';
import {useText,useLanguage,LanguageSwitch} from './locale';
import {Icon} from './Icon';
import {suiteNames,taskName} from './rules';

const scenes=[
  ['① 过程证据 (P1)','1. Process Evidence (P1)'],
  ['② 缺测 OR (P2)','2. Missing-Sensor OR (P2)'],
  ['③ 缺测 AND (P2)','3. Missing-Sensor AND (P2)'],
];

export function Toolbar({meta,scene,onTask,onStage,stage,ready,drawer,onDrawer,onExport}) {
  const t=useText(), lang=useLanguage();
  const optionKey=s=>meta.scenes.filter(other=>other.task_id===s.task_id).length>1?s.suite+'/'+s.task_id:s.task_id;
  return <header className="station-toolbar" data-testid="toolbar">
    <div className="wordmark" title={t('策略驱动的合规审计数据库')}><svg viewBox="0 0 26 26" width="25" height="25" fill="none" stroke="currentColor"
      strokeWidth="1.5" strokeLinejoin="round" aria-hidden="true"><path d="m13 2 10 5.6v10.8L13 24 3 18.4V7.6Zm0 11.3L23 7.6M13 13.3 3 7.6m10 5.7V24"/><path stroke="#2563eb" d="m7.5 15.7 2.7-1.3 4 2.2 3.8-2.2"/></svg>SafeTraj-SQL</div>
    <nav className="stage-actions" aria-label={t('演示场景')}>
      {scenes.map(([zh,en],i)=><button key={en} type="button" data-testid={'scene-'+(i+1)}
        aria-pressed={stage===i+1} onClick={()=>onStage(i+1)}>{lang==='en'?en:zh}</button>)}
    </nav>
    <div className="toolbar-group scope-select">
      <select className="task-select" aria-label={t('具体任务')} data-testid="task-select"
        title={scene.task_prompt} value={optionKey(scene)} onChange={e=>onTask(meta.scenes.find(s=>optionKey(s)===e.target.value))}>
        {meta.suites.map(suite=><optgroup key={suite} label={suiteNames[suite]||suite}>
          {meta.scenes.filter(s=>s.suite===suite).map(s=><option key={s.task_id} value={optionKey(s)}>
            {t(taskName(s))}</option>)}</optgroup>)}
      </select>
    </div>
    <div className="toolbar-group toolbar-actions">
      <button type="button" className="quiet" data-testid="advanced-toggle" aria-pressed={drawer==='advanced'} onClick={()=>onDrawer('advanced')}><Icon name="sliders"/>{t('高级设置')}</button>
      <button type="button" className="quiet" data-testid="sql-toggle" aria-pressed={drawer==='sql'} onClick={()=>onDrawer('sql')}><Icon name="code"/>{t('SQL 透视')}</button>
      <button type="button" className="primary" data-testid="export-open" disabled={!ready} onClick={onExport}><Icon name="download" size={15}/>{t('导出清单')}</button>
      <LanguageSwitch/>
    </div>
  </header>;
}
