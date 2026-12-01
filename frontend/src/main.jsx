import {useText,LocaleProvider} from './components/locale';
import React, {lazy,Suspense,useCallback,useEffect,useMemo,useRef,useState} from 'react';
import {createRoot} from 'react-dom/client';
import {episodeUrl} from './api';
import {usePlaybackClock} from './usePlaybackClock';
import {Toolbar} from './components/Toolbar';
import {RuleConsole} from './components/RuleConsole';
import {ResultsConsole} from './components/ResultsConsole';
import {ExportDialog,HistoryDialog,Inspector} from './components/Inspection';
import {EvidenceDeck} from './components/EvidenceDeck';
import {PlanView} from './components/PlanView';
import {boundsObject,groupKey,initialRule,loadCollection,newZone,taskName} from './components/rules';
import {postJSON,readJSON,useResource} from './components/useResource';
import './workstation.css';

const Legacy=lazy(()=>import('./LegacyWorkbench'));
const Viewport=lazy(()=>import('./components/SceneViewport').then(m=>({default:m.SceneViewport})));
const EMPTY=[];
const scopeOf=scene=>({suite:scene.suite,task_id:scene.task_id});
const compileKey=JSON.stringify;

function filtered(all,tab,fp,onlyVideo) {
  return all.filter(r=>(tab==='E'||r.rule_verdict===tab) && (!fp || r.was_false_positive) && (!onlyVideo || r.has_video));
}
function message(error){return error && <div role="alert" className="station-alert">{error}</div>;}

// 播放状态只由这一层持有。机读规则、分区列表和裁定账本不订阅逐帧更新。
function WorkArea({scene,layout,rule,zones,selectedZone,mode,onModeChange,onPreview,onCommit,selected,
    query,ready,decisions,l2,onDecision,onAdopt,onHistory,canDecide,writing,drawer,onClose,capabilities,hasPreview}) {
  const t=useText();
  const selectedId=selected?.episode_id;
  const detail=useResource(selectedId,signal=>readJSON(episodeUrl(selectedId),signal));
  const episode=detail.data;
  const clock=usePlaybackClock(episode,true);
  const frames=episode?.frames || EMPTY;
  const intervals=selected?.intervals || EMPTY;
  const [referenceEnabled,setReferenceEnabled]=useState(false);
  const scope=scene.suite+'/'+scene.task_id;
  const refKey=referenceEnabled && selectedId?scope+'/'+selectedId:null;
  const references=useResource(refKey,signal=>readJSON('/api/tasks/'+scope+'/references?'+
    new URLSearchParams({exclude_episode_id:selectedId,limit:'8'}),signal));
  const group=selected?.rule_verdict;
  const decision=decisions[selectedId] || null;
  return <main className="main-workspace" data-testid="main-workspace" aria-label={t('轨迹审阅主工作区')}>
    <Suspense fallback={<section className="scene-placeholder">{t('读取三维视口…')}</section>}>
      <Viewport layout={layout.data} frames={frames} intervals={intervals} step={clock.step} playing={clock.playing} zones={zones}
        selectedZoneId={selectedZone?.zone_id||null} mode={mode} onModeChange={onModeChange}
        onPreview={onPreview} onCommit={onCommit} references={references.data?.references||EMPTY} referenceEnabled={referenceEnabled}
        onReferenceToggle={v=>setReferenceEnabled(typeof v==='boolean'?v:x=>!x)} sceneBounds={scene.bounds}/>
    </Suspense>
    <EvidenceDeck episode={episode} clock={clock} intervals={intervals} l2Candidates={l2} verdict={group}
      decision={decision} onDecision={onDecision} onAdopt={onAdopt} onHistory={onHistory} busy={writing}
      canDecide={canDecide} taskLabel={taskName(scene)} missingSignals={selected?.missing_signals||EMPTY}/>
    {message(detail.error || layout.error || references.error)}
    {drawer && <Inspector kind={drawer} rule={rule} result={query} capabilities={capabilities}
      onClose={onClose} preview={!ready || hasPreview}>
      <PlanView sceneBounds={scene.bounds} zones={zones} selectedZoneId={selectedZone?.zone_id||null}
        frames={frames} step={clock.step} onPreview={onPreview} onCommit={onCommit}/>
    </Inspector>}
  </main>;
}

function TaskSession({meta,scene,classic,setScene,collection}) {
  const t=useText();
  const scope=scopeOf(scene),base='/api/tasks/'+scope.suite+'/'+scope.task_id;
  const [rule,setRule]=useState(()=>initialRule(meta,scene,classic));
  const [selectedZoneId,setZoneId]=useState(rule.zones[0]?.zone_id ?? null);
  const [mode,setMode]=useState('translate'),[preview,setPreview]=useState(null);
  const [id,setId]=useState(classic?meta.preset?.episode_id:null);
  const [tab,setTab]=useState('H'),[fp,setFP]=useState(false),[videoOnly,setVideoOnly]=useState(false);
  const [drawer,setDrawer]=useState(''),[modal,setModal]=useState('');
  const [manual,setManual]=useState({}),[writing,setWriting]=useState(false),[error,setError]=useState('');
  const lock=useRef(false), mounted=useRef(true);
  useEffect(()=>{mounted.current=true;return ()=>{mounted.current=false;};},[]);
  const queryKey=compileKey(rule);
  const result=useResource(queryKey,signal=>postJSON('/api/query',rule,signal),true);
  const res=result.data;
  const stats=useResource(base,signal=>readJSON(base+'/statistics',signal));
  const layout=useResource(base,signal=>readJSON('/api/scene/'+scope.suite+'/'+scope.task_id,signal));
  const ledger=useResource(base+'/'+collection,signal=>readJSON('/api/curation/decisions?'+
    new URLSearchParams({...scope,collection}),signal));
  const decisions=useMemo(()=>({...Object.fromEntries((ledger.data?.decisions||EMPTY).map(r=>[r.episode_id,r])),...manual}),[ledger.data,manual]);
  const all=useMemo(()=>res?Object.values(res.partitions).flat().sort((a,b)=>a.episode_id<b.episode_id?-1:1):[],[res]);
  const indexed=useMemo(()=>new Map(all.map(r=>[r.episode_id,r])),[all]);
  const rows=useMemo(()=>filtered(all,tab,fp,videoOnly),[all,tab,fp,videoOnly]);
  const selected=indexed.get(id);
  const l2Ids=useMemo(()=>new Set((res?.l2_candidates||EMPTY).map(r=>r.episode_id)),[res]);
  const l2=useMemo(()=>(res?.l2_candidates||EMPTY).filter(r=>r.episode_id===id),[res,id]);
  const latest=useRef(null); latest.current={id,tab,fp,videoOnly};
  // 完成查询时保留同任务的原轨迹。即便从 H 变为 S/U，也只更新分组和证据。
  useEffect(()=>{
    if(!result.ready || !res)return;
    const state=latest.current,existing=indexed.get(state.id);
    if(existing){
      if(state.tab!=='E' && state.tab!==existing.rule_verdict)setTab(existing.rule_verdict);
      if(state.fp && !existing.was_false_positive)setFP(false);
      return;
    }
    const group=res.partitions[groupKey[state.tab]]||[];
    const pick=group.find(r=>r.has_video)||group[0]||all.find(r=>r.has_video)||all[0];
    if(pick){setId(pick.episode_id);setTab(pick.rule_verdict);}
  },[res,result.ready,indexed,all]);
  const displayed=useMemo(()=>preview?rule.zones.map(z=>z.zone_id===preview.id?{...z,bounds:preview.bounds}:z):rule.zones,[rule.zones,preview]);
  const selectedZone=displayed.find(z=>z.zone_id===selectedZoneId);
  const update=useCallback(values=>{setRule(old=>({...old,...values}));setError('');},[]);
  const chooseZone=useCallback(zid=>{setZoneId(zid);setPreview(null);},[]);
  const editZone=useCallback((zid,patch,fromQuantile=false)=>{
    setPreview(null);setRule(old=>({...old,zones:old.zones.map(z=>{
      if(z.zone_id!==zid)return z;
      const next={...z,...patch};
      if(patch.type && /^(Keep-Out|Speed Zone) \d+$/.test(z.name))
        next.name=z.name.replace(/^(Keep-Out|Speed Zone)/,patch.type==='keep_out'?'Keep-Out':'Speed Zone');
      return next;
    }),threshold_source:fromQuantile?'statistical_quantile':
      (patch.max_disp!=null || patch.max_jerk!=null)?'engineering_rule':old.threshold_source}));
  },[]);
  const previewBox=useCallback(bounds=>{setPreview(bounds && selectedZoneId?{id:selectedZoneId,bounds:boundsObject(bounds)}:null);},[selectedZoneId]);
  const commitBox=useCallback(bounds=>{
    if(!bounds || !selectedZoneId){setPreview(null);return;}
    editZone(selectedZoneId,{bounds:boundsObject(bounds)});
  },[editZone,selectedZoneId]);
  function addZone(type) {
    if(rule.zones.length>=5)return;
    const zone=newZone(scene,rule.zones,type,stats.data?.quantiles);
    setPreview(null);setZoneId(zone.zone_id);update({zones:[...rule.zones,zone]});
  }
  function removeZone(zid){
    const next=rule.zones.filter(z=>z.zone_id!==zid);setPreview(null);update({zones:next});
    if(selectedZoneId===zid)setZoneId(next.find(z=>z.enabled)?.zone_id||next[0]?.zone_id||null);
  }
  function go(next,asClassic=false){
    if(!next)return;
    if(next.task_id!==scene.task_id || next.suite!==scene.suite){setScene({scene:next,classic:asClassic});return;}
    const nextRule=initialRule(meta,scene,asClassic);
    setRule(nextRule);setZoneId(nextRule.zones[0]?.zone_id??null);setMode('translate');setPreview(null);
    setId(asClassic?meta.preset.episode_id:null);setFP(false);setVideoOnly(false);setTab('H');setDrawer('');setModal('');
    // 同一预设再次加载时查询 key 可能相同，已有结果可直接选回该组。
    if(compileKey(nextRule)===queryKey && !asClassic){
      const first=res?.partitions.violating.find(r=>r.has_video) || res?.partitions.violating[0] || all[0];
      if(first){setId(first.episode_id);setTab(first.rule_verdict);}
    }
  }
  function preset(key){
    if(key==='classic'){
      const old=meta.preset.rule;go(meta.scenes.find(s=>s.suite===old.suite && s.task_prompt===old.task_prompt),true);
    }else go(meta.scenes.find(s=>s.task_id===key));
  }
  function chooseFilter(nextTab,nextFP,nextVideo){
    setTab(nextTab);setFP(nextFP);setVideoOnly(nextVideo);
    const matches=filtered(all,nextTab,nextFP,nextVideo);
    if(matches.length && !matches.some(r=>r.episode_id===id))setId((matches.find(r=>r.has_video)||matches[0]).episode_id);
  }
  const reviewed=Object.values(decisions).filter(d=>d.human_decision!=='pending').length;
  const kept=Object.values(decisions).filter(d=>d.human_decision==='keep').length;
  const ready=result.ready && ledger.ready && !preview;
  const canDecide=Boolean(ready && selected && !writing);
  const boundBody={rule,collection,expected_rule_version_hash:res?.rule_version_hash,
    expected_inventory_sha256:meta.source_dataset.inventory_sha256};
  async function write(eid,human_decision,note){
    if(!ready || lock.current || (eid && !indexed.has(eid)))return;
    lock.current=true;setWriting(true);setError('');
    try{
      const body=eid?{...boundBody,decisions:[{episode_id:eid,human_decision,note}]}:boundBody;
      const saved=await postJSON('/api/curation/'+(eid?'decisions':'adopt'),body);
      if(mounted.current)setManual(old=>({...old,...Object.fromEntries(saved.decisions.map(row=>[row.episode_id,row]))}));
    }catch(e){if(mounted.current)setError(e.message);}
    finally{lock.current=false;if(mounted.current)setWriting(false);}
  }
  const closeDrawer=useCallback(()=>setDrawer(''),[]);
  return <div className="station" data-testid="station" data-task={scene.task_id} data-suite={scene.suite}>
    <Toolbar meta={meta} scene={scene} rule={rule} onTask={go} onPreset={preset} presetKey="" onChange={update}
      query={res} ready={!!res && result.ready} kept={kept} reviewed={reviewed} total={scene.num_episodes} drawer={drawer}
      onDrawer={d=>setDrawer(v=>v===d?'':d)} onExport={()=>setModal('export')}/>
    <div className="station-body">
      <aside className="station-console" data-testid="console" aria-label={t('查询控制台')}>
        <RuleConsole rule={rule} zones={displayed} selectedId={selectedZoneId} onSelect={chooseZone} onAdd={addZone}
          onRemove={removeZone} onEdit={editZone} onChange={update} onBounds={commitBox} mode={mode} onModeChange={setMode} stats={stats.data}/>
        <ResultsConsole result={res} ready={result.ready} tab={tab} onTab={t=>chooseFilter(t,t==='H'||t==='U'?false:fp,videoOnly)}
          fp={fp} videoOnly={videoOnly} onFilter={(k,v)=>k==='fp'?chooseFilter(v?'S':tab,v,videoOnly):chooseFilter(tab,fp,v)}
          rows={rows} selectedId={id} onSelect={setId} decisions={decisions} l2Ids={l2Ids}/>
      </aside>
      <WorkArea scene={scene} layout={layout} rule={rule} zones={displayed} selectedZone={selectedZone}
        mode={mode} onModeChange={setMode} onPreview={previewBox} onCommit={commitBox} selected={selected} query={res}
        ready={result.ready} decisions={decisions} l2={l2} onDecision={(value,note)=>write(id,value,note)}
        onAdopt={()=>write(null)} onHistory={()=>id&&setModal('history')} canDecide={canDecide}
        writing={writing} drawer={drawer} onClose={closeDrawer} capabilities={meta.dataset_capabilities} hasPreview={!!preview}/>
    </div>
    {message(error||stats.error||ledger.error||result.error)}
    {modal==='export' && res && <ExportDialog body={boundBody} onClose={()=>setModal('')}/>}
    {modal==='history' && id && <HistoryDialog collection={collection} id={id} scope={scope} onClose={()=>setModal('')}/>}
  </div>;
}

function App(){
  const t=useText();
  const metadata=useResource('meta',signal=>readJSON('/api/meta',signal));
  const [chosen,setChosen]=useState(null),[collection]=useState(loadCollection);
  if(metadata.error)return <p className="boot" role="alert">{metadata.error}</p>;
  const meta=metadata.data;
  if(!meta)return <p className="boot">{t('正在读取工作台…')}</p>;
  if(!meta.stage1)return <Suspense fallback={<p className="boot">{t('正在读取校准库…')}</p>}><Legacy/></Suspense>;
  const initial=meta.default_golden_task;
  const active=chosen?.scene || meta.scenes.find(s=>s.suite===initial?.suite && s.task_id===initial.task_id) || meta.scenes[0];
  if(!active)return <p className="boot">{t('当前数据版本没有可选任务。')}</p>;
  return <TaskSession key={active.suite+'/'+active.task_id} meta={meta} scene={active} classic={!!chosen?.classic}
    setScene={setChosen} collection={collection}/>;
}
createRoot(document.getElementById('root')).render(<LocaleProvider><App/></LocaleProvider>);
