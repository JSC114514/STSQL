import {useText,useLanguage} from './locale';
import React, {useEffect,useRef,useState} from 'react';
import { Icon } from './Icon';
import { decisionLabels, shortEpisode } from './rules';
import {fetchData,postOptions} from '../api';

export function Inspector({kind,onClose,rule,result,capabilities,children,preview}) {
  const t=useText();
  const [compare,setCompare]=useState(null);
  const [running,setRunning]=useState(false);
  const [error,setError]=useState('');
  const request=useRef(null),lastHash=useRef(null);
  const hash=result?.rule_version_hash;
  lastHash.current=hash;
  useEffect(()=>{
    request.current?.abort();setCompare(null);setRunning(false);setError('');
    return ()=>request.current?.abort();
  },[hash,kind]);
  useEffect(()=>{
    const key=e=>{if(e.key==='Escape' && !document.querySelector('dialog[open]'))onClose();};
    document.addEventListener('keydown',key);return ()=>document.removeEventListener('keydown',key);
  },[onClose]);
  async function measure() {
    const ac=new AbortController();request.current=ac;setRunning(true);setError('');
    try {
      const pair={};
      for(const strategy of ['full_scan','summary_pruned']){
        const response=await fetchData('/api/query',postOptions({...rule,strategy},ac.signal));
        const value=await response.json();
        if(value.rule_version_hash!==hash)throw Error(t('规则已更改，请重新对照。'));
        pair[strategy]=value.query_meta.strategy_sql_ms;
      }
      if(!ac.signal.aborted && lastHash.current===hash)setCompare(pair);
    }catch(e){if(!ac.signal.aborted)setError(e.message);}
    finally{if(request.current===ac && !ac.signal.aborted)setRunning(false);}
  }
  const f=result?.funnel;
  return <aside className={'inspector inspector-'+kind} aria-label={kind==='sql'?t('SQL 透视'):t('高级设置')}
    data-testid={kind+'-drawer'}><div className="overlay-title"><h2><Icon name={kind==='sql'?'code':'grid'}/>{kind==='sql'?t('SQL 透视'):t('高级设置')}</h2>
    <button type="button" className="icon-btn" aria-label={t('关闭抽屉')} data-testid="drawer-close" onClick={onClose}><Icon name="x"/></button></div>
    <div className="inspector-scroll">{kind==='advanced'?children:<>
      <div className="inspect-caption"><h3>Safety-SQL</h3><span>{preview?t('坐标预览中'):t('已执行规则')}</span></div>
      <pre data-testid="sql-code" className="sql-code">{result?.query_meta?.safety_sql_text||result?.safety_sql||t('查询中…')}</pre>
      <div className="inspect-caption"><h3>{t('执行路径')}</h3><button type="button" onClick={measure} disabled={!result || running || preview}
        data-testid="compare-strategy"><Icon name="compare" size={13}/>{running?t('对照中…'):t('实测两条路径')}</button></div>
      {compare && <div className="comparison" data-testid="strategy-comparison">{[['full_scan',t('全表扫描')],['summary_pruned',t('摘要剪枝')]].map(([k,title])=>
        <div key={k}><span>{title}</span><b className="mono">{compare[k].toFixed(2)} ms</b></div>)}</div>}
      <p className="inspect-note">{compare?t('同一规则各运行一次，数值为策略 SQL 时间。'):t('两条路径使用相同的规则和任务范围。')}</p>
      {error&&<p role="alert">{error}</p>}
      {f && <><h3>{t('查询漏斗')}</h3><dl className="inspector-funnel">{[
        ['总轨',f.E],['快车道',f.S_fast],['精算候选',f.C],['绕行排雷',f.fp_eliminated_count],['确定结论',f.classified_count],['全条款完整观测',f.full_obs_episodes],
        ['命中步',f.hit_frames],['当前 SQL 耗时',result.query_meta.sql_ms.toFixed(2)+' ms'],
      ].map(([label,value])=><React.Fragment key={label}><dt>{t(label)}</dt><dd>{value??'—'}</dd></React.Fragment>)}</dl></>}
      <h3>{t('观测通道')}</h3><div className="capabilities">{[true,false].map(available=><section key={String(available)}>
        <h4><i className={available?'ok':'unknown'}/>{available?t('已采集'):t('缺失')}</h4>{capabilities.filter(c=>c.available===available).map(c=>
        <code key={c.signal}>{c.signal}</code>)}</section>)}</div>
    </>}</div></aside>;
}

function Dialog({title,testid,onClose,children,icon}) {
  const t=useText();
  const ref=useRef(null);
  useEffect(()=>{
    const dlg=ref.current,previous=document.activeElement;
    dlg.showModal();
    return ()=>{dlg.close();previous?.focus?.({preventScroll:true});};
  },[]);
  return <dialog className="audit-dialog" ref={ref} data-testid={testid} aria-label={title} onCancel={onClose}
    onClick={e=>{if(e.target===e.currentTarget && e.target.matches(':modal')){
      const b=e.target.getBoundingClientRect();if(e.clientX<b.left||e.clientX>b.right||e.clientY<b.top||e.clientY>b.bottom)onClose();
    }}}>
    <div className="overlay-title"><h2><Icon name={icon}/>{title}</h2><button type="button" data-testid="modal-close" className="icon-btn" onClick={onClose} aria-label={t('关闭')}><Icon name="x"/></button></div>{children}</dialog>;
}

function manifestPreview(data,id,lang){
  const row=data.decisions.find(d=>d.episode_id===id) || data.decisions.find(d=>d.is_override) || data.decisions[0];
  const sample={
    schema_version:data.schema_version,combinator:data.combinator,
    ...(row?{episode_id:row.episode_id,rule_verdict:row.rule_verdict,human_decision:row.human_decision,
      is_override:row.is_override,rule_version_hash:row.rule_version_hash,
      clause_results:(row.clause_results||[]).map(c=>({clause_id:c.clause_id,status:c.status,missing_signals:c.missing_signals,
        hit_intervals:(c.hit_intervals||[]).map(({start_step,end_step})=>({start_step,end_step}))}))}:{}),
    naive_baseline_summary:data.naive_baseline_summary,baseline_comparison:data.baseline_comparison,
  };
  const lines=Object.entries(sample).map(([key,value])=>{
    const encoded=key==='clause_results'
      ? '[\n'+value.map(clause=>'    '+JSON.stringify(clause)).join(',\n')+'\n  ]'
      : JSON.stringify(value);
    return '  '+JSON.stringify(key)+': '+encoded;
  });
  const raw='{\n'+lines.join(',\n')+'\n}';
  return lang==='en'?raw.replace(/[\u3400-\u9fff]/g,c=>'\\u'+c.charCodeAt(0).toString(16).padStart(4,'0')):raw;
}
export function ExportDialog({body,selectedId,onClose}) {
  const t=useText();
  const lang=useLanguage();
  const [payload,setPayload]=useState(null),[error,setError]=useState(''),[down,setDown]=useState(false);
  const key=JSON.stringify(body);
  useEffect(()=>{
    const ac=new AbortController();
    fetchData('/api/curation/export',postOptions(body,ac.signal)).then(r=>r.text()).then(raw=>{
      if(!ac.signal.aborted)setPayload({raw,data:JSON.parse(raw)});
    }).catch(e=>{if(!ac.signal.aborted)setError(e.message);});
    return ()=>ac.abort();
  },[key]);
  const summary=payload?.data.curation_summary;
  function download(){
    const blob=new Blob([payload.raw],{type:'application/json'}),url=URL.createObjectURL(blob);
    const a=document.createElement('a');a.href=url;a.download='safetraj-'+payload.data.scope.task_id.slice(0,8)+'-manifest.json';
    document.body.append(a);a.click();a.remove();window.setTimeout(()=>URL.revokeObjectURL(url),1500);setDown(true);
  }
  return <Dialog title={t('导出清洗清单')} testid="export-modal" icon="file" onClose={onClose}>
    <div className="dialog-content">{summary?<><p className="manifest-scope">{payload.data.scope.task_prompt}</p>
      <div className="manifest-metrics">{[[t('保留'),'kept_count'],[t('排除'),'excluded_count'],[t('待复核'),'pending_count'],[t('人工覆判'),'override_count']].map(([label,k])=>
        <div key={k}><span>{label}</span><b>{summary[k]}</b></div>)}</div>
      <p className="manifest-retention">{t('最终保留率')} <b className="mono">{(100*(summary.final_retention_rate||0)).toFixed(1)}%</b></p>
      <p className="inspect-note">{t('清单保留来源键、规则版本、命中步区间与人工裁定。媒体仍由原始数据集或生产发布保存，下载文件仅引用这些证据。')}</p>
      <details open><summary>{t('所选轨迹 · 清单摘录')}</summary><pre data-testid="manifest-preview">{manifestPreview(payload.data,selectedId,lang)}</pre></details></>:<p role="status">{error||t('正在生成清单…')}</p>}</div>
    <footer><span className="muted" role="status">{down?t('已下载'):payload?(new Blob([payload.raw]).size/1000).toFixed(1)+' kB':''}</span>
      <button className="primary" data-testid="manifest-download" disabled={!payload} onClick={download}><Icon name="download"/>{t('下载 JSON')}</button></footer>
  </Dialog>;
}

export function HistoryDialog({scope,id,collection,onClose}) {
  const t=useText();
  const [history,setHistory]=useState(null),[error,setError]=useState('');
  useEffect(()=>{
    const ac=new AbortController();
    const params=new URLSearchParams({...scope,episode_id:id,collection});
    fetchData('/api/curation/history?'+params,{signal:ac.signal}).then(r=>r.json()).then(r=>{if(!ac.signal.aborted)setHistory(r);})
      .catch(e=>{if(!ac.signal.aborted)setError(e.message);});return ()=>ac.abort();
  },[scope.dataset_id,scope.suite,scope.task_id,id,collection]);
  return <Dialog title={t('历史裁定')} icon="history" testid="history-modal" onClose={onClose}><div className="dialog-content">
    <p className="manifest-scope">{t('轨迹')} <b className="mono">{shortEpisode(id)}</b></p>
    {history?history.decisions.length?<ol className="history-list">{[...history.decisions].reverse().map(r=><li key={r.revision}>
      <strong>{r.rule_verdict} → {t(decisionLabels[r.human_decision])} {r.is_override?t(' · 人工覆判'):''}</strong>
      <time className="mono">{r.decided_at}</time><code>{t('规则')} {r.rule_version_hash.slice(0,12)}</code>{r.note && <p>{r.note}</p>}</li>)}</ol>:
      <p>{t('该轨迹尚无已提交的裁定。')}</p>:<p>{error||t('正在读取历史…')}</p>}
  </div></Dialog>;
}
