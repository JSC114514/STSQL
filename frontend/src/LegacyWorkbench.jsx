// 工作台入口：协调规则、查询结果、回放轨迹和跨查询累计的人工决定。
import React, { useEffect, useState } from 'react';
import { episodeUrl, fetchData, postOptions } from './api';
import { sceneFor } from './geometry';
import { Playback } from './Playback';
import { RulePanel } from './RulePanel';
import { usePlaybackClock } from './usePlaybackClock';
import { previewSQL } from './zone';
const Workbench3D=React.lazy(()=>import('./Workbench3D').then(({Workbench3D})=>({default:Workbench3D})));
const EMPTY=[];
import './style.css';

function tabCollection() {
  const key = 'safetraj-review-collection';
  const id = 'workbench-' + (globalThis.crypto?.randomUUID?.() || Date.now().toString(36)+'-'+Math.random().toString(36).slice(2));
  try {
    const previous = sessionStorage.getItem(key);
    if (previous) return previous;
    sessionStorage.setItem(key,id);
  } catch { /* 禁用浏览器存储时，本页仍可在当前审核集合内工作。 */ }
  return id;
}

function shortId(id) {
  const fields = id.split('/');
  const shard = fields[fields.length - 2].match(/(\d+)-of-/);
  return '分片 '+(shard ? Number(shard[1]) : fields[fields.length-2])+' · 轨迹 '+fields[fields.length-1];
}

// key 标识当前要显示的数据。切换时中止旧请求，将 AbortSignal 交给 loader。
function useResource(key, loader, keepPrevious=false) {
  const [state, setState] = useState({key:null,data:null,error:null});
  useEffect(() => {
    if (!key) return;
    const controller = new AbortController();
    loader(controller.signal)
      .then(data => { if (!controller.signal.aborted) setState({key,data,error:null}); })
      .catch(error => { if (!controller.signal.aborted) setState(prev=>({key,data:keepPrevious ? prev.data : null,error:error.message})); });
    return () => controller.abort();
  }, [key]);
  const ready=Boolean(key && state.key===key);
  return {data:ready || (key && keepPrevious) ? state.data : null, ready,
    error:ready ? state.error : null};
}

function ErrorBox({ message }) {
  return message && <p role="alert" className="error">{message}</p>;
}

export default function LegacyWorkbench() {
  const metadata = useResource('meta', async signal => (await fetchData('/api/meta',{signal})).json());
  const [rule, setRule] = useState(null);
  const [preferred, setPreferred] = useState(null);
  const [draft,setDraft]=useState(null);
  const [notice,setNotice]=useState('');
  const [decisions, setDecisions] = useState({});
  const [collection] = useState(tabCollection);
  const [changedByTask, setChangedByTask] = useState({});
  const [marking, setMarking] = useState(false);
  const [download, setDownload] = useState('');
  const [exportError, setExportError] = useState('');
  const [exporting, setExporting] = useState(false);
  const meta = metadata.data;
  useEffect(() => {
    if (!meta?.scenes?.length) return;
    const scene=meta.scenes[0];
    setRule(meta.preset?.rule || {suite:scene.suite,task_prompt:scene.task_prompt,zone:scene.bounds,min_step_disp:0,use_pruning:true});
    setPreferred(meta.preset?.episode_id || null);
  }, [meta]);
  // 查询中保留上次完成的结果与当前媒体。只有最新的有效响应可以更换轨迹。
  const key = rule ? JSON.stringify(rule) : null;
  const query = useResource(key, async signal => (await fetchData('/api/query',postOptions(rule,signal))).json(),true);
  const result = query.data;
  const hits = result?.hits || EMPTY;
  const chosen=preferred;
  const hit=hits.find(h=>h.episode_id===chosen);
  const evidence=useResource(chosen, async signal=>(await fetchData(episodeUrl(chosen),{signal})).json());
  const episode=evidence.data;
  const clock=usePlaybackClock(episode,Boolean(hit));
  const pause=clock.pause;
  useEffect(()=>{
    if (!query.ready || query.error || !result || hit) return;
    pause();
    if (hits.length) {
      setPreferred((hits.find(h=>h.has_video) || hits[0]).episode_id);
      setNotice(chosen ? '上一条轨迹已移出结果，已暂停并切换到首条命中。' : '');
    } else if (chosen) {
      setNotice('当前轨迹已移出命中结果，播放已暂停。');
      if (episode && (episode.suite!==rule.suite || (rule.task_prompt && episode.task_prompt!==rule.task_prompt))) {
        setPreferred(null);
      }
    }
  },[query.ready,query.error,result,hit,hits,chosen,episode,rule,pause]);
  const scopeScene=meta?.scenes.find(s=>s.suite===rule?.suite && s.task_prompt===rule?.task_prompt);
  const reviewKey = meta?.supports_policy_queries && scopeScene
    ? [meta.source_dataset.inventory_sha256,scopeScene.suite,scopeScene.task_id].join('/') : null;
  const saved = useResource(reviewKey,async signal=>{
    const params = new URLSearchParams({suite:scopeScene.suite,task_id:scopeScene.task_id,collection});
    const data = await (await fetchData('/api/curation/decisions?'+params,{signal})).json();
    return Object.fromEntries(data.decisions.map(row=>[row.episode_id,row.human_decision]));
  });
  const sameScope=episode && episode.suite===rule?.suite && (!rule.task_prompt || episode.task_prompt===rule.task_prompt);
  const layoutTask=sameScope ? episode : scopeScene;
  const layoutKey=layoutTask ? '/api/scene/'+encodeURIComponent(layoutTask.suite)+'/'+encodeURIComponent(layoutTask.task_id) : null;
  const layout=useResource(layoutKey,async signal=>(await fetchData(layoutKey,{signal})).json());
  const displayed=draft || rule;
  const frames=sameScope ? episode.frames : EMPTY;
  const intervals=hit?.intervals || EMPTY;
  const settled=query.ready && !query.error && !draft && Boolean(result);
  function pick(id) {
    if (id!==chosen) pause();
    setPreferred(id);setNotice('');
  }
  const current = meta?.supports_policy_queries ? {...saved.data,...changedByTask[reviewKey]} : decisions;
  const keep = Object.keys(current).filter(id => current[id] === 'keep');
  const exclude = Object.keys(current).filter(id => current[id] === 'exclude');
  const total = meta?.supports_policy_queries ? (scopeScene?.num_episodes || 0) : (meta?.total_episodes || 0);
  const canReview = settled && !marking && (!meta?.supports_policy_queries || (reviewKey && result.policy_rule && saved.ready && !saved.error));
  const reviewRequest = () => ({collection,rule:result.policy_rule,expected_rule_version_hash:result.rule_version_hash,
    expected_inventory_sha256:meta.source_dataset.inventory_sha256});
  // 生产库在点击时绑定当前屏幕上的规则和证据；撤销选择会留下明确的 pending 记录。
  const mark = async (ids, value) => {
    if (meta.supports_policy_queries) {
      setMarking(true);setDownload('');setExportError('');
      try {
        const choices=ids.map(episode_id=>({episode_id,human_decision:value || 'pending'}));
        const res=await fetchData('/api/curation/decisions',postOptions({...reviewRequest(),decisions:choices}));
        const submitted=await res.json();
        const updated=Object.fromEntries(submitted.decisions.map(row=>[row.episode_id,row.human_decision]));
        setChangedByTask(prev=>({...prev,[reviewKey]:{...prev[reviewKey],...updated}}));
      } catch(error) { setExportError(error.message); }
      finally { setMarking(false); }
      return;
    }
    setDecisions(prev => {
      const next = {...prev};
      for (const id of ids) {
        if (value) next[id] = value;
        else delete next[id];
      }
      return next;
    });
    setDownload('');
  };
  function changeRule(next) { setDraft(null); setRule(next); setNotice(''); setDownload(''); setExportError(''); }
  function selectScope(suite, task_prompt) {
    // 按新任务的实际范围重置三维框，避免沿用上一场景的坐标。
    const scope = sceneFor(meta.scenes,suite,task_prompt);
    changeRule({...rule,suite,task_prompt,zone:scope.bounds});
  }
  function preset() { if (meta.preset) {pick(meta.preset.episode_id); changeRule({...meta.preset.rule});} }
  // 服务端核对当前规则和累计决定，浏览器将返回的 JSON 保存为文件。
  async function exportJSON() {
    setExporting(true); setDownload(''); setExportError('');
    try {
      const response = meta.supports_policy_queries
        ? await fetchData('/api/curation/export',postOptions(reviewRequest()))
        : await fetchData('/api/export',postOptions({rule,keep,exclude}));
      const objectUrl = URL.createObjectURL(await response.blob());
      const link = document.createElement('a');
      link.href = objectUrl; link.download = 'safetraj-cleaning-manifest.json';
      document.body.appendChild(link); link.click(); link.remove();
      setTimeout(() => URL.revokeObjectURL(objectUrl), 5000);
      setDownload('已生成清洗清单');
    } catch (error) { setExportError(error.message); }
    finally { setExporting(false); }
  }
  const active = meta && rule;
  const scene = active ? sceneFor(meta.scenes,rule.suite,rule.task_prompt) : null;
  return <>
    <header><div className="brand"><i aria-hidden="true"/><span>SafeTraj<span className="brand-sql">-SQL</span></span></div><span className="collection">LIBERO <span>/</span> 轨迹审阅工作台</span></header>
    <main>
      <div className="page-heading"><div><p>具身示范数据</p><h1>轨迹审阅</h1></div>{meta && <span className="dataset-total"><strong>{meta.total_episodes}</strong> 条已入库轨迹</span>}</div>
      <ErrorBox message={metadata.error}/>
      {!active && !metadata.error && <p role="status">正在读取数据集…</p>}
      {active && <div className="columns">
        <RulePanel meta={meta} rule={displayed} scene={scene} frames={frames} step={clock.step}
          sql={settled ? result.safety_sql : previewSQL(displayed)} onPreview={setDraft} onRule={changeRule} onSelection={selectScope} onPreset={preset}/>
        <section className="panel results" aria-label="查询结果与证据">
          <div className="panel-heading"><h2>命中与回放</h2><span className="timing">{result ? result.query_ms.toFixed(2)+' ms' : '—'}</span></div>
          <div data-testid="counts" className="metrics" aria-live="polite">
            {[[result?.eligible_episodes,'有资格 E'],[result?.candidate_episodes,'候选 C'],[result?.hit_episodes,'命中 H']].map(([v,n]) =>
              <div key={n}><span>{n}</span><strong>{v ?? '—'}</strong></div>)}
          </div>
          {result && <p className="metrics-foot">{rule.use_pruning ? '两阶段剪枝' : '精确全扫描'} · 排除 {result.pruned_ratio == null ? '—' : (100*result.pruned_ratio).toFixed(1)+'%'} 轨迹候选</p>}
          <ErrorBox message={query.error}/>
          {!query.ready && !query.error && <p className="notice" role="status">正在查询…</p>}
          {result && hits.length === 0 && <p className="notice" role="status">当前规则没有命中。可扩大限制区或降低位移阈值。</p>}
          {hits.length > 0 && <>
            <h3>命中轨迹</h3>
            <div className="hits" aria-label="命中轨迹列表">{hits.map(h =>
              <button className="hit" aria-pressed={chosen === h.episode_id} key={h.episode_id} onClick={() => pick(h.episode_id)}>
                <span><strong>{shortId(h.episode_id)}</strong><small>{h.task_prompt}</small></span><em>{h.hit_frames} 帧</em>
              </button>)}</div>
          </>}
          <ErrorBox message={evidence.error}/>
          <React.Suspense fallback={<p role="status">加载 3D 工作台…</p>}>
            <Workbench3D layout={layout.data} loading={Boolean(layoutKey && !layout.ready)} frames={frames}
              intervals={intervals} step={clock.step} box={displayed.zone}
              onPreview={box=>setDraft(box ? {...rule,zone:box} : null)}
              onCommit={box=>changeRule({...rule,zone:box})}/>
          </React.Suspense>
          <Playback episode={episode} intervals={intervals} threshold={displayed.min_step_disp}
            clock={clock} notice={notice}/>
          {meta.supports_policy_queries && episode && !episode.has_video && <p className="notice">该轨迹保留了数值记录，未选入 300 条回放视频。</p>}
        </section>
        <aside className="panel decisions" aria-label="清洗决策与导出">
          <h2>清洗决策</h2>
          <div className="remaining"><span>{meta.supports_policy_queries ? '当前任务明确保留' : '剩余可用轨迹'}</span><p><strong>{meta.supports_policy_queries ? keep.length : total-exclude.length}</strong><span> / {total}</span></p></div>
          <dl>{[['标记保留',keep.length],['标记排除',exclude.length],['待复核',total-keep.length-exclude.length]].map(([k,v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
          <div className="divider"/><h3>当前轨迹</h3>
          <p className="hint">{chosen ? shortId(chosen) : '尚未选择轨迹'}</p>
          <div className="decision-buttons">{[['keep','标记保留'],['exclude','标记排除']].map(([v,n]) =>
            <button key={v} data-testid={'decide-'+v} disabled={!canReview || !hit} className={v} aria-pressed={!!chosen && current[chosen] === v}
              onClick={() => mark([chosen],current[chosen] === v ? null : v)}>{n}</button>)}</div>
          <h3 className="bulk-title">本次命中列表</h3>
          <div className="bulk"><button disabled={!canReview || !hits.length} onClick={() => mark(hits.map(h => h.episode_id),'keep')}>全部标记保留</button>
            <button disabled={!canReview || !hits.length} onClick={() => mark(hits.map(h => h.episode_id),'exclude')}>全部标记排除</button></div>
          <div className="divider"/><p className="hint">{meta.supports_policy_queries
            ? (scopeScene ? '清单保留每次裁定时的规则与证据，导出范围为当前任务。' : '选择具体任务后可标记或导出。')
            : '决定跨查询累计。清单包含当前规则和全库的保留、排除记录。'}</p>
          <button data-testid="export" className="export" disabled={!canReview || exporting} onClick={exportJSON}>{exporting ? '正在生成…' : '导出 JSON 清单'} <span aria-hidden="true">↓</span></button>
          <div className="export-state" role="status">{marking ? '正在保存…' : download}</div><ErrorBox message={exportError || saved.error}/>
        </aside>
      </div>}
    </main>
  </>;
}
