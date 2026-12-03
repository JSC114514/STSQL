import {useText,LocaleProvider} from './components/locale';
import React, {lazy,Suspense,useCallback,useEffect,useMemo,useRef,useState} from 'react';
import {createRoot} from 'react-dom/client';
import {episodeUrl} from './api';
import {usePlaybackClock} from './usePlaybackClock';
import {Toolbar} from './components/Toolbar';
import {VerdictBanner,ClauseStrip} from './components/AuditEvidence';
import {AdvancedRules,RuleConsole} from './components/RuleConsole';
import {ResultsConsole} from './components/ResultsConsole';
import {ExportDialog,HistoryDialog,Inspector} from './components/Inspection';
import {EvidenceDeck} from './components/EvidenceDeck';
import {PlanView} from './components/PlanView';
import {boundsObject,groupKey,initialRule,loadCollection,newZone,shortEpisode,taskName} from './components/rules';
import {postJSON,readJSON,useResource} from './components/useResource';
import './workstation.css';

const Legacy=lazy(()=>import('./LegacyWorkbench'));
const Viewport=lazy(()=>import('./components/SceneViewport').then(m=>({default:m.SceneViewport})));
const EMPTY=[];
const scopeOf=scene=>({suite:scene.suite,task_id:scene.task_id});
const compileKey=JSON.stringify;

function filtered(all,tab,onlyVideo) {
  return all.filter(r=>(tab==='E'||r.rule_verdict===tab) && (!onlyVideo || r.has_video));
}
function message(error){return error && <div role="alert" className="station-alert">{error}</div>;}

// 播放状态只由这一层持有。机读规则、分区列表和裁定账本不订阅逐帧更新。
function WorkArea({scene,layout,rule,zones,selectedZone,mode,onModeChange,onPreview,onCommit,selected,
    query,ready,decisions,l2,onDecision,onAdopt,onHistory,canDecide,writing,drawer,onClose,capabilities,hasPreview,advancedProps,focus}) {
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
  const sought=useRef(null);
  useEffect(()=>{
    if(!focus || sought.current===focus || episode?.episode_id!==focus.id)return;
    clock.seek(focus.step);
    sought.current=focus;
  },[focus,episode?.episode_id,clock.seek]);
  const group=selected?.rule_verdict;
  const decision=decisions[selectedId] || null;
  return <main className="main-workspace" data-testid="main-workspace" aria-label={t('轨迹审阅主工作区')}>
    <VerdictBanner result={ready?query:null}/>
    <Suspense fallback={<section className="scene-placeholder">{t('读取三维视口…')}</section>}>
      <Viewport layout={layout.data} frames={frames} intervals={intervals} step={clock.step} playing={clock.playing} zones={zones}
        selectedZoneId={selectedZone?.zone_id||null} mode={mode} onModeChange={onModeChange}
        onPreview={onPreview} onCommit={onCommit} references={references.data?.references||EMPTY} referenceEnabled={referenceEnabled}
        onReferenceToggle={v=>setReferenceEnabled(typeof v==='boolean'?v:x=>!x)} sceneBounds={scene.bounds}/>
    </Suspense>
    <ClauseStrip selected={ready?selected:null} rule={rule}/>
    <EvidenceDeck episode={episode} clock={clock} intervals={intervals} l2Candidates={l2} verdict={group}
      decision={decision} onDecision={onDecision} onAdopt={onAdopt} onHistory={onHistory} busy={writing}
      canDecide={canDecide} taskLabel={taskName(scene)} missingSignals={selected?.missing_signals||EMPTY}/>
    {message(detail.error || layout.error || references.error)}
    {drawer && <Inspector kind={drawer} rule={rule} result={query} capabilities={capabilities}
      onClose={onClose} preview={!ready || hasPreview}>
      {drawer==='advanced' && <AdvancedRules {...advancedProps}>
        <PlanView sceneBounds={scene.bounds} zones={zones} selectedZoneId={selectedZone?.zone_id||null}
        frames={frames} step={clock.step} onPreview={onPreview} onCommit={onCommit}/>
      </AdvancedRules>}
    </Inspector>}
  </main>;
}

function TaskSession({meta,initialScene,collection}) {
  const t=useText();
  const [scene,setScene]=useState(initialScene);
  const scope=scopeOf(scene),base='/api/tasks/'+scope.suite+'/'+scope.task_id;
  const [rule,setRule]=useState(()=>initialRule(meta,scene));
  const [selectedZoneId,setZoneId]=useState(rule.zones[0]?.zone_id ?? null);
  const [mode,setMode]=useState('translate'),[preview,setPreview]=useState(null);
  const [id,setId]=useState(null);
  const startingStage=scene.suite==='goal' && scene.task_id.startsWith('37a511c6')?1:0;
  const [stage,setStage]=useState(startingStage),[guide,setGuide]=useState(()=>({stage:startingStage}));
  const applied=useRef(null);
  const [focus,setFocus]=useState(null);
  const [tab,setTab]=useState('H'),[videoOnly,setVideoOnly]=useState(false);
  const [drawer,setDrawer]=useState(''),[modal,setModal]=useState('');
  const [manual,setManual]=useState({}),[writing,setWriting]=useState(false),[error,setError]=useState('');
  const currentScope=useRef(base);currentScope.current=base;
  const lock=useRef(false), mounted=useRef(true);
  useEffect(()=>{mounted.current=true;return ()=>{mounted.current=false;};},[]);
  const queryKey=compileKey(rule);
  const result=useResource(queryKey,signal=>postJSON('/api/query',rule,signal),true);
  const res=result.data?.scope?.suite===scope.suite && result.data.scope.task_id===scope.task_id?result.data:null;
  const stats=useResource(base,signal=>readJSON(base+'/statistics',signal));
  const layout=useResource(base,signal=>readJSON('/api/scene/'+scope.suite+'/'+scope.task_id,signal));
  const ledger=useResource(base+'/'+collection,signal=>readJSON('/api/curation/decisions?'+
    new URLSearchParams({...scope,collection}),signal));
  const decisions=useMemo(()=>({...Object.fromEntries((ledger.data?.decisions||EMPTY).map(r=>[r.episode_id,r])),...manual}),[ledger.data,manual]);
  const all=useMemo(()=>res?Object.values(res.partitions).flat().sort((a,b)=>a.episode_id<b.episode_id?-1:1):[],[res]);
  const indexed=useMemo(()=>new Map(all.map(r=>[r.episode_id,r])),[all]);
  const rows=useMemo(()=>filtered(all,tab,videoOnly),[all,tab,videoOnly]);
  const selected=indexed.get(id);
  const l2Ids=useMemo(()=>new Set((res?.l2_candidates||EMPTY).map(r=>r.episode_id)),[res]);
  const l2=useMemo(()=>(res?.l2_candidates||EMPTY).filter(r=>r.episode_id===id),[res,id]);
  const latest=useRef(null); latest.current={id,tab,videoOnly};
  // 完成查询时保留同任务的原轨迹。即便从 H 变为 S/U，也只更新分组和证据。
  useEffect(()=>{
    if(!result.ready || !res)return;
    if(guide && applied.current!==guide){
      applied.current=guide;
      const queue=guide.stage===3?res.partitions.compliant:res.partitions.violating;
      const named=guide.stage>0 && guide.stage<3 && queue.find(row=>shortEpisode(row.episode_id)==='01 / 21');
      const pick=named || queue.find(row=>row.has_video) || queue[0] || all.find(row=>row.has_video) || all[0];
      setId(pick?.episode_id||null);
      if(pick){
        setTab(pick.rule_verdict);
        setFocus({id:pick.episode_id,step:pick.intervals?.[0]?.start_step??0});
      }
      return;
    }
    const state=latest.current,existing=indexed.get(state.id);
    if(existing){
      if(state.tab!=='E' && state.tab!==existing.rule_verdict)setTab(existing.rule_verdict);
      return;
    }
    const group=res.partitions[groupKey[state.tab]]||[];
    const pick=group.find(r=>r.has_video)||group[0]||all.find(r=>r.has_video)||all[0];
    if(pick){setId(pick.episode_id);setTab(pick.rule_verdict);}
  },[guide,res,result.ready,indexed,all]);
  const displayed=useMemo(()=>preview?rule.zones.map(z=>z.zone_id===preview.id?{...z,bounds:preview.bounds}:z):rule.zones,[rule.zones,preview]);
  const selectedZone=displayed.find(z=>z.zone_id===selectedZoneId);
  const update=useCallback(values=>{setStage(0);setRule(old=>({...old,...values}));setError('');},[]);
  const chooseZone=useCallback(zid=>{setZoneId(zid);setPreview(null);},[]);
  const editZone=useCallback((zid,patch,fromQuantile=false)=>{
    setStage(0);setPreview(null);setRule(old=>({...old,zones:old.zones.map(z=>{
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
  function go(next,nextStage=0){
    if(!next)return;
    const nextRule=initialRule(meta,next);
    if(nextStage===2 || nextStage===3)nextRule.global_constraints.require_contact_force=true;
    if(nextStage===3)nextRule.combinator='AND';
    if(next.suite!==scene.suite || next.task_id!==scene.task_id){setManual({});setId(null);}
    setScene(next);setRule(nextRule);setStage(nextStage);setGuide({stage:nextStage});
    setZoneId(nextRule.zones[0]?.zone_id??null);setMode('translate');setPreview(null);
    setFocus(null);setTab(nextStage===3?'S':'H');setVideoOnly(false);
    setDrawer('');setModal('');setError('');
  }
  function showStage(nextStage){
    go(meta.scenes.find(s=>s.suite==='goal' && s.task_id.startsWith('37a511c6')),nextStage);
  }
  function chooseFilter(nextTab,nextVideo){
    setTab(nextTab);setVideoOnly(nextVideo);
    const matches=filtered(all,nextTab,nextVideo);
    if(!matches.some(r=>r.episode_id===id))setId((matches.find(r=>r.has_video)||matches[0])?.episode_id||null);
  }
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
      if(mounted.current && currentScope.current===base)setManual(old=>({...old,...Object.fromEntries(saved.decisions.map(row=>[row.episode_id,row]))}));
    }catch(e){if(mounted.current && currentScope.current===base)setError(e.message);}
    finally{lock.current=false;if(mounted.current)setWriting(false);}
  }
  const closeDrawer=useCallback(()=>setDrawer(''),[]);
  return <div className="station" data-testid="station" data-task={scene.task_id} data-suite={scene.suite}>
    <Toolbar meta={meta} scene={scene} onTask={go} onStage={showStage} stage={stage} ready={ready && !writing} drawer={drawer}
      onDrawer={d=>setDrawer(v=>v===d?'':d)} onExport={()=>setModal('export')}/>
    <div className="station-body">
      <aside className="station-console" data-testid="console" aria-label={t('查询控制台')}>
        <RuleConsole rule={rule} zones={displayed} selectedId={selectedZoneId} onSelect={chooseZone} onAdd={addZone}
          onRemove={removeZone} onEdit={editZone} onChange={update}/>
        <ResultsConsole result={res} ready={result.ready} tab={tab} onTab={t=>chooseFilter(t,videoOnly)}
          videoOnly={videoOnly} onFilter={(_,v)=>chooseFilter(tab,v)}
          rows={rows} selectedId={id} onSelect={setId} decisions={decisions} l2Ids={l2Ids}/>
      </aside>
      <WorkArea scene={scene} layout={layout} rule={rule} zones={displayed} selectedZone={selectedZone}
        mode={mode} onModeChange={setMode} onPreview={previewBox} onCommit={commitBox} selected={selected} query={res}
        ready={result.ready} decisions={decisions} l2={l2} onDecision={(value,note)=>write(id,value,note)}
        onAdopt={()=>write(null)} onHistory={()=>id&&setModal('history')} canDecide={canDecide}
        writing={writing} drawer={drawer} onClose={closeDrawer} capabilities={meta.dataset_capabilities} hasPreview={!!preview} focus={focus}
        advancedProps={{rule,zones:displayed,selectedId:selectedZoneId,onEdit:editZone,onChange:update,onBounds:commitBox,mode,onModeChange:setMode,stats:stats.data}}/>
    </div>
    {message(error||stats.error||ledger.error||result.error)}
    {modal==='export' && res && <ExportDialog body={boundBody} selectedId={id} onClose={()=>setModal('')}/>}
    {modal==='history' && id && <HistoryDialog collection={collection} id={id} scope={scope} onClose={()=>setModal('')}/>}
  </div>;
}

function App(){
  const t=useText();
  const metadata=useResource('meta',signal=>readJSON('/api/meta',signal));
  const [collection]=useState(loadCollection);
  if(metadata.error)return <p className="boot" role="alert">{metadata.error}</p>;
  const meta=metadata.data;
  if(!meta)return <p className="boot">{t('正在读取工作台…')}</p>;
  if(!meta.supports_policy_queries)return <Suspense fallback={<p className="boot">{t('正在读取校准库…')}</p>}><Legacy/></Suspense>;
  const initial=meta.default_golden_task;
  const active=meta.scenes.find(s=>s.suite===initial?.suite && s.task_id===initial.task_id) || meta.scenes[0];
  if(!active)return <p className="boot">{t('当前数据版本没有可选任务。')}</p>;
  return <TaskSession meta={meta} initialScene={active} collection={collection}/>;
}
createRoot(document.getElementById('root')).render(<LocaleProvider><App/></LocaleProvider>);
