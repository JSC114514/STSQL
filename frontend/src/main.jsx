// 工作台入口：协调规则、查询结果、回放轨迹和跨查询累计的人工决定。
import React, { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { episodeUrl, fetchData, postOptions } from './api';
import { sceneFor } from './geometry';
import { Playback } from './Playback';
import { RulePanel } from './RulePanel';
import './style.css';

function shortId(id) {
  const fields = id.split('/');
  const shard = fields[fields.length - 2].match(/(\d+)-of-/);
  return '分片 '+(shard ? Number(shard[1]) : fields[fields.length-2])+' · 轨迹 '+fields[fields.length-1];
}

// key 标识当前要显示的数据。切换时中止旧请求，将 AbortSignal 交给 loader。
function useResource(key, loader) {
  const [state, setState] = useState({key:null,data:null,error:null});
  useEffect(() => {
    if (!key) return;
    const controller = new AbortController();
    loader(controller.signal)
      .then(data => { if (!controller.signal.aborted) setState({key,data,error:null}); })
      .catch(error => { if (!controller.signal.aborted) setState({key,data:null,error:error.message}); });
    return () => controller.abort();
  }, [key]);
  return state.key === key ? state : {key,data:null,error:null};
}

function ErrorBox({ message }) {
  return message && <p role="alert" className="error">{message}</p>;
}

function App() {
  const metadata = useResource('meta', async signal => (await fetchData('/api/meta',{signal})).json());
  const [rule, setRule] = useState(null);
  const [preferred, setPreferred] = useState(null);
  const [decisions, setDecisions] = useState({});
  const [download, setDownload] = useState('');
  const [exportError, setExportError] = useState('');
  const [exporting, setExporting] = useState(false);
  const meta = metadata.data;
  useEffect(() => {
    if (!meta?.preset?.rule) return;
    setRule(meta.preset.rule);
    setPreferred(meta.preset.episode_id);
  }, [meta]);
  // 任一规则参数改变都会生成新查询键；单纯切换回放轨迹只需读取该条证据。
  const key = rule ? JSON.stringify(rule) : null;
  const query = useResource(key, async signal => (await fetchData('/api/query',postOptions(rule,signal))).json());
  const result = query.data;
  const hits = result?.hits || [];
  const hit = hits.find(h => h.episode_id === preferred) || hits[0] || null;
  const chosen = hit?.episode_id || null;
  const evidence = useResource(chosen, async signal => (await fetchData(episodeUrl(chosen),{signal})).json());
  const keep = Object.keys(decisions).filter(id => decisions[id] === 'keep');
  const exclude = Object.keys(decisions).filter(id => decisions[id] === 'exclude');
  // ids 是本次选择的轨迹；value 为空时撤销决定，其他轨迹的标记继续保留。
  const mark = (ids, value) => {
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
  function changeRule(next) { setRule(next); setDownload(''); setExportError(''); }
  function selectScope(suite, task_prompt) {
    // 按新任务的实际范围重置三维框，避免沿用上一场景的坐标。
    const scope = sceneFor(meta.scenes,suite,task_prompt);
    setPreferred(null);
    changeRule({...rule,suite,task_prompt,zone:scope.bounds});
  }
  function preset() { setPreferred(meta.preset.episode_id); changeRule({...meta.preset.rule}); }
  // 服务端核对当前规则和累计决定，浏览器将返回的 JSON 保存为文件。
  async function exportJSON() {
    setExporting(true); setDownload(''); setExportError('');
    try {
      const response = await fetchData('/api/export',postOptions({rule,keep,exclude}));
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
        <RulePanel meta={meta} rule={rule} scene={scene} frames={evidence.data?.frames} sql={result?.safety_sql}
          onRule={changeRule} onSelection={selectScope} onPreset={preset}/>
        <section className="panel results" aria-label="查询结果与证据">
          <div className="panel-heading"><h2>命中与回放</h2><span className="timing">{result ? result.query_ms.toFixed(2)+' ms' : '—'}</span></div>
          <div data-testid="counts" className="metrics" aria-live="polite">
            {[[result?.eligible_episodes,'有资格 E'],[result?.candidate_episodes,'候选 C'],[result?.hit_episodes,'命中 H']].map(([v,n]) =>
              <div key={n}><span>{n}</span><strong>{v ?? '—'}</strong></div>)}
          </div>
          {result && <p className="metrics-foot">{rule.use_pruning ? '两阶段剪枝' : '精确全扫描'} · 排除 {result.pruned_ratio == null ? '—' : (100*result.pruned_ratio).toFixed(1)+'%'} 轨迹候选</p>}
          <ErrorBox message={query.error}/>
          {!result && !query.error && <p className="notice" role="status">正在查询…</p>}
          {result && hits.length === 0 && <p className="notice" role="status">当前规则没有命中。可扩大限制区或降低位移阈值。</p>}
          {hits.length > 0 && <>
            <h3>命中轨迹</h3>
            <div className="hits" aria-label="命中轨迹列表">{hits.map(h =>
              <button className="hit" aria-pressed={chosen === h.episode_id} key={h.episode_id} onClick={() => setPreferred(h.episode_id)}>
                <span><strong>{shortId(h.episode_id)}</strong><small>{h.task_prompt}</small></span><em>{h.hit_frames} 帧</em>
              </button>)}</div>
            <ErrorBox message={evidence.error}/>
            {evidence.data ? <Playback key={chosen} episode={evidence.data} hit={hit} threshold={rule.min_step_disp}/>
              : !evidence.error && <p className="notice">正在读取轨迹…</p>}
          </>}
        </section>
        <aside className="panel decisions" aria-label="清洗决策与导出">
          <h2>清洗决策</h2>
          <div className="remaining"><span>剩余可用轨迹</span><p><strong>{meta.total_episodes-exclude.length}</strong><span> / {meta.total_episodes}</span></p></div>
          <dl>{[['标记保留',keep.length],['标记排除',exclude.length],['待复核',meta.total_episodes-keep.length-exclude.length]].map(([k,v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
          <div className="divider"/><h3>当前轨迹</h3>
          <p className="hint">{chosen ? shortId(chosen) : '尚未选择轨迹'}</p>
          <div className="decision-buttons">{[['keep','标记保留'],['exclude','标记排除']].map(([v,n]) =>
            <button key={v} data-testid={'decide-'+v} disabled={!chosen} className={v} aria-pressed={!!chosen && decisions[chosen] === v}
              onClick={() => mark([chosen],decisions[chosen] === v ? null : v)}>{n}</button>)}</div>
          <h3 className="bulk-title">本次命中列表</h3>
          <div className="bulk"><button disabled={!hits.length} onClick={() => mark(hits.map(h => h.episode_id),'keep')}>全部标记保留</button>
            <button disabled={!hits.length} onClick={() => mark(hits.map(h => h.episode_id),'exclude')}>全部标记排除</button></div>
          <div className="divider"/><p className="hint">决定跨查询累计。清单包含当前规则和全库的保留、排除记录。</p>
          <button data-testid="export" className="export" disabled={!result || exporting} onClick={exportJSON}>{exporting ? '正在生成…' : '导出 JSON 清单'} <span aria-hidden="true">↓</span></button>
          <div className="export-state" role="status">{download}</div><ErrorBox message={exportError}/>
        </aside>
      </div>}
    </main>
  </>;
}

createRoot(document.getElementById('root')).render(<App/>);
