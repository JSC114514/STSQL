import {useText,useLanguage,zoneLabel} from './locale';
import React from 'react';
import {Icon} from './Icon';
import {shortEpisode,decisionLabels} from './rules';

const tabs=[['H','送审'],['U','待定'],['S','通过'],['E','全部']];
const compactTabs={S:'Pass S',H:'Hit H',U:'Unk U',E:'All E'};
export const ResultsConsole=React.memo(function ResultsConsole({result,ready,tab,onTab,videoOnly,onFilter,
    rows,selectedId,onSelect,decisions,l2Ids,onWitness}) {
  const t=useText();
  const lang=useLanguage();
  const f=result?.funnel;
  return <section className="results-console" aria-label={t('筛选与轨迹列表')} aria-busy={!ready}>
    <div className="list-heading"><h2><Icon name="list"/>{t('队列名单')}</h2><span className="mono">{rows.length} {t('条')}</span></div>
    <div className="result-tabs" role="tablist" aria-label={t('轨迹分集')}>{tabs.map(([k,label])=>
      <button key={k} type="button" role="tab" aria-selected={tab===k} data-tab={k} data-testid={'tab-'+k} title={lang==='en'?t(label)+' '+k:undefined}
        aria-label={lang==='en'?t(label)+' '+k+' '+(f?.[k]??'…'):undefined} onClick={()=>onTab(k)}>
        {lang==='en'?compactTabs[k]:label+(k==='E'?'':' '+k)} <span className="mono" data-testid={k==='E'?'tab-count-E':'stat-'+k}>{f?.[k]??'—'}</span></button>)}</div>
    <div className="list-filters">
      <label><input type="checkbox" data-testid="filter-video" checked={videoOnly} onChange={e=>onFilter('video',e.target.checked)}/>{t('仅含视频')}</label>
      {onWitness && <div className="witness-pair">{[['000034',170],['000025',114]].map(([serial,step])=>
        <button key={serial} type="button" data-testid={'witness-'+serial} disabled={!ready}
          aria-pressed={shortEpisode(selectedId)===serial} onClick={()=>onWitness(serial,step)}>{serial}</button>)}</div>}</div>
    <div role="listbox" aria-label={t('轨迹，编号为分片 / 片内序号')} className="episode-list">
      {rows.map(row=>{
        const mark=decisions[row.episode_id]?.human_decision || 'pending';
        const zones=row.zone_ids?.map(z=>zoneLabel(row.intervals?.find(i=>i.zone_id===z)?.zone_name||z,lang)).join(t('、'));
        const subtitle=row.rule_verdict==='U' ? (row.missing_signals?.includes('contact_force')?t('缺接触力'):row.missing_signals?.join(t('、'))||t('缺少判定器')) :
          row.rule_verdict==='H' ? ((zones?zones+' · ':'')+row.hit_frames+t(' 步')) : t('通过当前规则');
        return <button type="button" role="option" key={row.episode_id} data-testid="episode-row" data-id={row.episode_id}
          data-verdict={row.rule_verdict} data-has-video={row.has_video} data-selected={row.episode_id===selectedId}
          aria-selected={row.episode_id===selectedId} title={row.episode_id+' · '+subtitle+' · '+t(decisionLabels[mark])} onClick={()=>onSelect(row.episode_id)}>
          <span className={'verdict-letter verdict-'+row.rule_verdict}>{row.rule_verdict}</span>
          <span className="episode-short mono">{shortEpisode(row.episode_id)}</span>
          <span className="list-icon">{row.has_video && <Icon name="video" size={13}/>}</span>
          <span className="row-reason">{subtitle}{l2Ids.has(row.episode_id)?t(' · L2 待复核'):''}</span>
          {mark!=='pending' && <span className="row-decision">
            <b className={'decision-pill '+mark}>{lang==='en'?(mark==='keep'?'KEEP':'EXCL'):decisionLabels[mark]}</b>
            {decisions[row.episode_id].is_override && <b className="decision-pill override">{lang==='en'?'OVR':'覆判'}</b>}
          </span>}</button>;
      })}
      {!rows.length && <p className="empty-compact">{ready?t('当前筛选没有轨迹。'):t('正在查询轨迹…')}</p>}
    </div>
  </section>;
});
