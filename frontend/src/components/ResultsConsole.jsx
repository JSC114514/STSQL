import {useText,useLanguage,zoneLabel} from './locale';
import React from 'react';
import {Icon} from './Icon';
import {shortEpisode,decisionLabels} from './rules';

const tabs=[['S','合规'],['H','违规'],['U','未知'],['E','全部']];
const compactTabs={S:'Pass S',H:'Hit H',U:'Unk U',E:'All E'};
const metrics=[['E','总轨'],['S_fast','快车道'],['C','精算候选'],['FP','绕行排雷']];
export const ResultsConsole=React.memo(function ResultsConsole({result,ready,tab,onTab,fp,videoOnly,onFilter,
    rows,selectedId,onSelect,decisions,l2Ids}) {
  const t=useText();
  const lang=useLanguage();
  const f=result?.funnel;
  const ratio=f?.review_frame_reduction_ratio;
  return <section className="results-console" aria-label={t('筛选与轨迹列表')} aria-busy={!ready}>
    <div className="funnel">
      <h2><Icon name="filter" size={15}/>{t('查询漏斗')}</h2>
      <div className="funnel-grid">{metrics.map(([key,name])=><div key={key} title={key==='FP'?t('摘要入选，精算后归还合规'):t(name)}>
        <span>{t(name)} <code>{key}</code></span><b className="mono" data-testid={'stat-'+key}>{!f?'—':key==='FP'?f.fp_eliminated_count:f[key]}</b></div>)}</div>
      <div className="reduction"><span>{t('复核帧缩减率')}</span><span className="reduction-track" aria-hidden="true"><i style={{width:(ratio==null?0:ratio*100)+'%'}}/></span>
        <b className="mono" data-testid="review-ratio">{ratio==null?'—':(100*ratio).toFixed(1)+'%'}</b></div>
    </div>
    <div className="list-heading"><h2><Icon name="list"/>{t('轨迹列表')}</h2><span className="mono">{rows.length} {t('条')}</span></div>
    <div className="result-tabs" role="tablist" aria-label={t('轨迹分集')}>{tabs.map(([k,label])=>
      <button key={k} type="button" role="tab" aria-selected={tab===k} data-tab={k} data-testid={'tab-'+k} title={lang==='en'?t(label)+' '+k:undefined}
        aria-label={lang==='en'?t(label)+' '+k+' '+(f?.[k]??'…'):undefined} onClick={()=>onTab(k)}>
        {lang==='en'?compactTabs[k]:label} <span className="mono" data-testid={k==='E'?'tab-count-E':'stat-'+k}>{f?.[k]??'—'}</span></button>)}</div>
    <div className="list-filters"><label><input type="checkbox" data-testid="filter-fp" checked={fp} onChange={e=>onFilter('fp',e.target.checked)}/>{t('仅看假阳性')}</label>
      <label><input type="checkbox" data-testid="filter-video" checked={videoOnly} onChange={e=>onFilter('video',e.target.checked)}/>{t('仅看含视频')}</label></div>
    <div role="listbox" aria-label={t('轨迹，编号为分片 / 片内序号')} className="episode-list">
      {rows.map(row=>{
        const mark=decisions[row.episode_id]?.human_decision || 'pending';
        const zones=row.zone_ids?.map(z=>zoneLabel(row.intervals?.find(i=>i.zone_id===z)?.zone_name||z,lang)).join(t('、'));
        const subtitle=row.rule_verdict==='U' ? (row.missing_signals.includes('contact_force')?t('缺接触力'):row.missing_signals.join(t('、'))||t('缺少判定器')) :
          row.rule_verdict==='H' ? (zones+' · '+row.hit_frames+t(' 步')) : row.was_false_positive?t('绕行 · FP'):t('快车道');
        return <button type="button" role="option" key={row.episode_id} data-testid="episode-row" data-id={row.episode_id}
          data-verdict={row.rule_verdict} data-has-video={row.has_video} data-selected={row.episode_id===selectedId}
          aria-selected={row.episode_id===selectedId} title={row.episode_id+' · '+subtitle+' · '+t(decisionLabels[mark])} onClick={()=>onSelect(row.episode_id)}>
          <span className={'verdict-letter verdict-'+row.rule_verdict}>{row.rule_verdict}</span>
          <span className="episode-short mono">{shortEpisode(row.episode_id)}</span>
          <span className="list-icon">{row.has_video && <Icon name="video" size={13}/>}</span>
          <span className="row-reason">{subtitle}{l2Ids.has(row.episode_id)?t(' · L2 待复核'):''}</span>
          <i className={'decision-dot dot-'+mark} aria-label={t('人工')+t(decisionLabels[mark])}/></button>;
      })}
      {!rows.length && <p className="empty-compact">{ready?t('当前筛选没有轨迹。'):t('正在查询轨迹…')}</p>}
    </div>
  </section>;
});
