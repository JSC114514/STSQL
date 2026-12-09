import React from 'react';
import {useLanguage,useText,zoneLabel} from './locale';

const verdictLabels={H:'送审 H',U:'待定 U',S:'通过 S'};

function recoveryText(result,lang) {
  const {recovered_hits:h,recovered_passes:s,prevented_silent_passes:leaks}=result.baseline_comparison;
  const parts=[];
  if(h)parts.push(lang==='en'?'+'+h+' hits':'多查实 '+h+' 条送审');
  if(s)parts.push(lang==='en'?'+'+s+' passes':'多放行 '+s+' 条合规');
  if(!parts.length)parts.push(lang==='en'?'+0 verdicts':'新增确定结论 0 条');
  return lang==='en'?'vs. Reject-All: '+parts.join(' · ')+' · vs. SQL WHERE: '+leaks+' leaks blocked':
    '比整组拒判'+parts.join(' · ')+' · 比 WHERE 拦截 '+leaks+' 条漏放';
}

function realForceText(result,lang) {
  if(result?.scope.dataset_id!=='fmb' || result.combinator!=='AND')return '';
  const {violating,compliant,unknown}=result.partitions;
  const sample=violating[0]||compliant[0]||unknown[0];
  const clauses=sample?.clause_results||[];
  const zones=result.rule_snapshot.zones.filter(z=>z.enabled);
  if(clauses.length!==2 || !clauses.some(c=>c.clause_id==='contact_force') || zones.length!==1 || zones[0].type!=='keep_out')return '';
  const entered= row=>row.clause_results.some(c=>c.clause_id===zones[0].zone_id && c.status==='T');
  const low=compliant.filter(entered).length, high=violating.length;
  return lang==='en'?'Real force observed: '+high+' T∧T hits, '+low+' T∧F passes':
    '真机力觉实算：'+high+' 条框内超限送审 · '+low+' 条框内未超限通过';
}

export function VerdictBanner({result}) {
  const t=useText(), lang=useLanguage(), f=result?.funnel;
  const partial=f && (f.full_obs_episodes<f.E || result.query_meta.missing_signals?.length>0);
  const comparison=partial && result.naive_baseline_summary?recoveryText(result,lang):realForceText(result,lang);
  return <section className="verdict-banner" data-testid="verdict-banner" aria-label={t('机器审核结果')} aria-busy={!f}>
    {['H','U','S'].map(k=><div className={'verdict-block tone-'+k} key={k}><span>{t(verdictLabels[k])}</span>
      <b data-testid={'verdict-'+k}>{f?.[k]??'—'}</b></div>)}
    <div className="verdict-measure"><span>{t('去重命中步')}</span><b>{f?.hit_frames??'—'}</b></div>
    <div className="verdict-measure"><span>{t('复核帧缩减率')}</span><b data-testid="review-ratio">
      {f?.review_frame_reduction_ratio==null?'—':(100*f.review_frame_reduction_ratio).toFixed(1)+'%'}</b></div>
    {comparison && <strong className="baseline-comparison" data-testid="baseline-comparison">{comparison}</strong>}
  </section>;
}

function clauseName(clause,rule,lang,t) {
  const zone=rule.zones.find(z=>z.zone_id===clause.clause_id || z.name===clause.clause_name);
  if(zone)return zoneLabel(zone.name,lang);
  if(clause.clause_id.includes('contact_force'))return t('接触力');
  if(clause.clause_id.includes('non_target'))return t('非目标物位移');
  if(clause.clause_id==='__global_disp__')return t('全局位移');
  if(clause.clause_id==='__global_jerk__')return t('全局三阶差分');
  return zoneLabel(clause.clause_name,lang);
}

function clauseText(clause,rule,lang,t,jointStep) {
  const displayStatus=clause.status==='?'?'u':clause.status;
  const ranges=clause.hit_intervals||[];
  const first=jointStep==null?ranges[0]:ranges.find(i=>i.start_step<=jointStep && jointStep<=i.end_step);
  let evidence='';
  if(clause.status==='T' && first){
    const range=first.start_step===first.end_step?String(first.start_step):first.start_step+'–'+first.end_step;
    evidence=lang==='en'?'steps '+range:range+' 步';
  }else if(displayStatus==='u' && clause.missing_signals?.length){
    evidence=(lang==='en'?'missing ':'缺 ')+clause.missing_signals.join(', ');
  }
  return '['+clauseName(clause,rule,lang,t)+': '+displayStatus+(evidence?' · '+evidence:'')+']';
}

export function ClauseStrip({selected,rule,step}) {
  const t=useText(),lang=useLanguage();
  const clauses=selected?.clause_results||[];
  const and=rule.combinator==='AND';
  const verdict=selected?.rule_verdict;
  const atCursor=selected?.intervals.some(i=>i.start_step<=step && step<=i.end_step);
  const jointStep=and && verdict==='H'?(atCursor?step:selected.intervals?.[0]?.start_step):null;
  let basis='';
  if(and && clauses.length>1 && !clauses.some(c=>c.status==='F')){
    if(verdict==='H')basis=t('同一步全部命中');
    if(verdict==='S')basis=t('每一步至少一项为假');
    if(verdict==='U')basis=t('仍有采样步待定');
  }
  return <div className="clause-strip" data-testid="clause-strip" aria-live="polite">
    <span className="strip-key">{and?t('同帧判定'):t('条款证据')}</span>
    {selected?<><span className="clause-formula">
      {clauses.length?clauses.map(c=>clauseText(c,rule,lang,t,jointStep)).join(' '+rule.combinator+' '):t('无启用条款')}
      {basis?' · '+basis:''}</span><span className={'strip-verdict tone-'+verdict}>⇒ {t(verdictLabels[verdict])}</span></>:<span>—</span>}
  </div>;
}
