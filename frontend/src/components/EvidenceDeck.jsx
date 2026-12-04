import {useText,useLanguage,zoneLabel} from './locale';
import React, { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { FrameEvidenceChart, mergedRanges } from './FrameEvidenceChart';
import { Icon } from './Icon';
import './evidence.css';

const EMPTY = [];
const DECISIONS = [
  ['keep','保留','check'], ['exclude','排除','x'], ['pending','待复核','clock'],
];

function reading(value, factor = 1, digits = 3) {
  return Number.isFinite(value) ? (value * factor).toFixed(digits) : '—';
}

function ChannelValue({label, value, unit}) {
  return <div className="ed-channel">
    <dt>{label}</dt>
    <dd><b>{value}</b><small>{unit}</small></dd>
  </div>;
}

function Telemetry({frame, step, hit, verdict, missingSignals}) {
  const t=useText();
  const state = verdict === 'U' ? t('不可判') : hit ? t('命中') : t('未命中');
  return <div className="ed-telemetry" data-testid="numeric-panel" data-step={step}>
    <div className="ed-telemetry-head">
      <span><Icon name="monitor" size={16}/>{t('仅数值回放（无本地 MP4）')}</span>
      <strong className={'ed-state '+(verdict === 'U' ? 'unknown' : hit ? 'hit' : 'clear')}>{state}</strong>
    </div>
    <dl>
      <ChannelValue label={t('末端 X')} value={reading(frame?.ee_x)} unit="m"/>
      <ChannelValue label={t('末端 Y')} value={reading(frame?.ee_y)} unit="m"/>
      <ChannelValue label={t('末端 Z')} value={reading(frame?.ee_z)} unit="m"/>
      <ChannelValue label={t('单步位移')} value={reading(frame?.step_disp, 1000, 2)} unit={t('mm/步')}/>
      <ChannelValue label={t('三阶差分')} value={reading(frame?.jerk_step, 1000, 2)} unit={t('mm/步³')}/>
      <ChannelValue label={t('夹爪开度')} value={reading(frame?.gripper_width, 1, 4)} unit="m"/>
    </dl>
    {verdict==='U' && missingSignals.length>0 && <div className="ed-missing">{t('缺失通道')} <code>{missingSignals.join(' · ')}</code></div>}
  </div>;
}

function Transport({clock, episode, ranges}) {
  const t=useText();
  const {step, last, seek} = clock;
  return <div className="ed-transport">
    <div className="ed-scrub">
      <div className="ed-track" aria-hidden="true">
        <span className="ed-progress" style={{width:`${100 * step / Math.max(1,last)}%`}}/>
        {ranges.map(([a,b]) => {
          const l = Math.max(0, (a-.5) / Math.max(1,last)*100);
          const r = Math.min(100, (b+.5) / Math.max(1,last)*100);
          return <span key={a} className="ed-track-hit" style={{left:`${l}%`, width:`${r-l}%`}}/>;
        })}
      </div>
      <input className="ed-range" type="range" data-testid="step-range" min="0" max={last} step="1" value={step}
        disabled={!episode || !last} aria-label={t('播放步号')} onChange={e=>seek(Number(e.target.value))}/>
    </div>
    <div className="ed-transport-row">
      <button type="button" data-testid="play-toggle" className="ed-play" disabled={!clock.canPlay}
        aria-label={clock.playing ? t('暂停') : t('播放')} aria-pressed={clock.playing} title={t('播放 / 暂停（空格键）')} onClick={clock.toggle}>
        <Icon name={clock.playing?'pause':'play'} size={15}/><span>{clock.playing?t('暂停'):t('播放')}</span>
      </button>
      <button type="button" className="ed-icon-button" data-testid="prev-step" disabled={!episode || step<=0}
        aria-label={t('上一帧')} title={t('上一帧（−1）')} onClick={()=>seek(step-1)}><Icon name="previous" size={15}/></button>
      <button type="button" className="ed-icon-button" data-testid="next-step" disabled={!episode || step>=last}
        aria-label={t('下一帧')} title={t('下一帧（+1）')} onClick={()=>seek(step+1)}><Icon name="next" size={15}/></button>
      <label className="ed-rate"><span className="ed-sr-only">{t('播放倍速')}</span>
        <select data-testid="rate-select" value={clock.rate} onChange={e=>clock.setRate(Number(e.target.value))}>
          {[.5,1,2].map(n=><option value={n} key={n}>{n}×</option>)}
        </select><Icon name="chevron-down" size={11}/>
      </label>
      <button type="button" className="ed-icon-button ed-loop" data-testid="loop-toggle" aria-label={t('循环播放')}
        title={t('循环播放')} aria-pressed={clock.loop} onClick={()=>clock.setLoop(!clock.loop)}><Icon name="repeat" size={15}/></button>
      <output data-testid="step-readout" data-step={step} aria-label={t('当前步号')} className="ed-position">
        Step <b>{step}</b><span> / {last}</span>
      </output>
    </div>
    {clock.error && <span className="ed-media-error" role="alert">{t(clock.error)}</span>}
  </div>;
}

function intervalText(interval, lang, t) {
  const {start_step:a, end_step:b} = interval;
  const name = zoneLabel(interval.zone_name || interval.zone_id,lang);
  if (interval.match_kind !== 'segment_crossing') return name+' · '+(a===b ? a : a+'–'+b);
  const firstPair = '['+(a-1)+', '+a+']';
  const lastPair = '['+(b-1)+', '+b+']';
  return name+' · '+firstPair+(a===b?'':' … '+lastPair)+t(' · 插值');
}

function EvidenceIntervals({intervals, l2Candidates, verdict, missingSignals, onSeek,step}) {
  const t=useText();
  const lang=useLanguage();
  return <div className="ed-navigation">
    <div className="ed-interval-line">
      <span className="ed-nav-title">{t('命中区间')}</span>
      <div className="ed-chips" aria-label={t('命中区间')}>
        {intervals.length===0 && <span className="ed-none">{verdict==='U'
          ? t('不可判')+(missingSignals.length?t(' · 缺少 ')+missingSignals.join(t('、')):'')
          : t('无命中区间')}</span>}
        {intervals.map(item=>{
          const crossing = item.match_kind === 'segment_crossing';
          const target = crossing ? Math.max(0,item.start_step-1) : item.start_step;
          const text = intervalText(item,lang,t);
          return <button type="button" className="ed-chip" key={[item.zone_id,item.start_step,item.match_kind].join('/')}
            data-testid="hit-interval" data-start={item.start_step} data-end={item.end_step}
            data-kind={item.match_kind} data-target={target} aria-current={item.start_step<=step && step<=item.end_step?'step':undefined} title={text+t('，跳转至 Step ')+target}
            onClick={()=>onSeek(target)}>
            <span className={'ed-chip-key '+(item.rule_type==='speed_zone'?'speed':'')}/>{text}
          </button>;
        })}
      </div>
    </div>
    {l2Candidates.length>0 && <div className="ed-interval-line ed-l2-line">
      <span className="ed-nav-title">{t('L2 高位开爪')}</span>
      <div className="ed-chips" aria-label={t('高位开爪人工复核候选')}>
        {l2Candidates.map(candidate=><button type="button" className="ed-chip ed-l2" data-testid="l2-chip"
          data-step={candidate.step} key={candidate.step} onClick={()=>onSeek(candidate.step)}
          title={lang==='en' ? `Height above surface: ${reading(candidate.relative_z)} m, seek to step ${candidate.step}` : `高于支撑面 ${reading(candidate.relative_z)} m，跳至 Step ${candidate.step}`}>
          Step {candidate.step} · {reading(candidate.relative_z,1000,0)} mm</button>)}
      </div>
    </div>}
  </div>;
}

function ReviewControls({episodeId, decision, onDecision, onAdopt, onHistory, busy, canDecide}) {
  const t=useText();
  const [note, setNote] = useState(decision?.note || '');
  // 切轨载入该轨迹的已保存备注，规则刷新不覆盖正在输入的文字。
  useEffect(()=>setNote(decision?.note || ''),[episodeId,decision?.note]);
  return <div className="ed-review">
    <div className="ed-review-head">
      <span className="ed-nav-title">{t('人工裁定')}</span>
      <div className="ed-decisions" role="group" aria-label={t('本轨迹人工裁定')}>
        {DECISIONS.map(([id,label,icon])=><button type="button" key={id} data-testid={'decision-'+id}
          aria-pressed={(decision?.human_decision || 'pending')===id} className={'ed-decision '+id}
          onClick={()=>onDecision(id,note)} disabled={busy || !canDecide || !episodeId}>
          <Icon name={icon} size={13}/>{t(label)}</button>)}
      </div>
      {decision?.is_override && <span data-testid="override-badge" className="ed-override">{t('人工覆判')}</span>}
      <button type="button" data-testid="history-button" className="ed-history" onClick={onHistory}
        disabled={!episodeId || busy}><Icon name="history" size={14}/>{t('历史')}</button>
    </div>
    <div className="ed-review-entry">
      <input type="text" data-testid="decision-note" aria-label={t('裁定备注')} placeholder={t('裁定备注（选填）')}
        value={note} disabled={!episodeId || busy} maxLength={2000} onChange={e=>setNote(e.target.value)}/>
      <button type="button" data-testid="adopt-rules" onClick={onAdopt} disabled={busy || !canDecide}>{t('按当前规则批量采纳')}</button>
    </div>
  </div>;
}

function PausedVideoFrame({videoRef,step,fps}) {
  const frame=useRef(null);
  useLayoutEffect(()=>{
    const video=videoRef.current,canvas=frame.current;
    if(!video || !canvas)return;
    let ticket;
    function paint() {
      if(video.readyState<2 || video.seeking || Math.round(video.currentTime*fps)!==step)return;
      const context=canvas.getContext('2d');
      if(!context)return;
      context.drawImage(video,0,0,canvas.width,canvas.height);
      canvas.hidden=false;
    }
    function onFrame(_,metadata) {
      if(Math.round(metadata.mediaTime*fps)===step)paint();
      else ticket=video.requestVideoFrameCallback(onFrame);
    }
    canvas.hidden=true;
    paint();
    if(video.requestVideoFrameCallback)ticket=video.requestVideoFrameCallback(onFrame);
    video.addEventListener('seeked',paint);
    video.addEventListener('loadeddata',paint);
    return ()=>{
      if(ticket!=null)video.cancelVideoFrameCallback(ticket);
      video.removeEventListener('seeked',paint);
      video.removeEventListener('loadeddata',paint);
    };
  },[step,fps,videoRef]);
  return <canvas ref={frame} width="512" height="256" className="ed-paused-frame" aria-hidden="true" hidden/>;
}

export function EvidenceDeck({datasetId,guide,hasForce,episode, clock, intervals = EMPTY, clauses=EMPTY,rule,l2Candidates = EMPTY, verdict, decision,
  onDecision, onAdopt, onHistory, busy, canDecide, missingSignals = EMPTY}) {
  const t=useText();
  const [metric,setMetric] = useState(null);
  const realRobot=datasetId==='fmb';
  const field=metric?.guide===guide && metric?.dataset===datasetId?metric.field:(hasForce?'contact_force':'step_disp');
  const setField=field=>setMetric({dataset:datasetId,guide,field});
  const frames = episode?.frames || EMPTY;
  const frame = frames[clock.step];
  const ranges = useMemo(()=>mergedRanges(intervals),[intervals]);
  const hit = ranges.some(([a,b])=>a<=clock.step && clock.step<=b);
  const force=field==='contact_force';
  const jointSamples=rule.geometry_mode==='point' && rule.combinator==='AND' && hasForce &&
    clauses.length>1 && clauses.some(c=>c.clause_id==='contact_force');
  const chips=useMemo(()=>jointSamples?ranges.map(([start_step,end_step])=>({
    start_step,end_step,zone_id:'AND',zone_name:'AND',match_kind:'point'
  })):intervals,[jointSamples,ranges,intervals]);
  const threshold=rule.global_constraints.require_contact_force?(rule.global_constraints.contact_force_threshold_n??15):null;
  const unit = force?'N':field==='jerk_step' ? t('mm/步³') : t('mm/步');
  // 禁区使用逐条款几何证据，保留最终通过的轨迹在框内的采样区间。
  const zoneRanges=useMemo(()=>{
    const active=rule.zones.filter(z=>z.enabled),keepIds=new Set(active.filter(z=>z.type==='keep_out').map(z=>z.zone_id));
    const portions=clauses.filter(c=>keepIds.has(c.clause_id)).flatMap(c=>c.hit_intervals);
    const speed=active.filter(z=>z.type==='speed_zone');
    if(speed.length)for(const f of frames){
      if(speed.some(({bounds:b})=>['x','y','z'].every(a=>f['ee_'+a]>=b[a+'_min'] && f['ee_'+a]<=b[a+'_max'])))
        portions.push({start_step:f.step,end_step:f.step});
    }
    return mergedRanges(portions);
  },[rule.zones,clauses,frames]);
  const zonePeak=useMemo(()=>{
    let peak=null;
    for(const [a,b] of zoneRanges)for(let k=a;k<=b;k++){
      const f=frames[k];
      if(Number.isFinite(f?.contact_force) && (!peak || f.contact_force>peak.contact_force))peak=f;
    }
    return peak;
  },[frames,zoneRanges]);
  return <div className="evidence-deck" data-testid="evidence-deck">
    <section className="ed-media" aria-label={t('同步证据回放')}>
      <header className="ed-panel-head"><h2><Icon name="video" size={17}/>{(episode?.video_url?t('双视角实录（物体实时运动证据）'):t('数值证据'))}</h2>
        <span className="ed-spec">{episode?(episode.video_url?'512 × 256 · ':'')+episode.video_fps+' fps':'—'}</span>
      </header>
      <div className={'ed-surface '+(episode?.video_url?'has-video':'')}>
        {episode?.video_url ? <div className="ed-cameras">
          <video key={episode.episode_id} data-testid="episode-video" width="512" height="256" aria-label={t(realRobot?'侧视与腕部同步视频':'前视与腕部同步视频')}
            muted playsInline preload="auto" ref={clock.videoRef} src={episode.video_url} loop={clock.loop} onClick={clock.toggle}/>
          {!clock.playing && <PausedVideoFrame key={'frame-'+episode.episode_id} videoRef={clock.videoRef} step={clock.step} fps={episode.video_fps}/>}
          <span className="ed-camera ed-camera-front">{t(realRobot?'侧面相机':'前视')}</span>
          <span className="ed-camera ed-camera-wrist">{t('腕部')}</span>
        </div> : episode ? <Telemetry frame={frame} step={clock.step} hit={hit} verdict={verdict} missingSignals={missingSignals}/>
          : <span className="ed-empty">{t('读取轨迹…')}</span>}
      </div>
      <Transport clock={clock} episode={episode} ranges={ranges}/>
    </section>
    <section className="ed-analysis" aria-label={t('运动曲线与人工裁定')}>
      <header className="ed-panel-head"><h2><Icon name="wave" size={17}/>{t('运动曲线')}</h2>
        <span className="ed-metric-reading" data-testid="metric-reading">{reading(frame?.[field], force?1:1000, 2)} <small>{unit}</small></span>
        <div className="ed-metric-switch" role="group" aria-label={t('运动曲线指标')}>
          <button type="button" data-testid="metric-disp" aria-pressed={field==='step_disp'}
            onClick={()=>setField('step_disp')}>{t('单步位移')}</button>
          <button type="button" data-testid="metric-jerk" aria-pressed={field==='jerk_step'}
            onClick={()=>setField('jerk_step')}>{t('三阶差分')}</button>
          <button type="button" data-testid="metric-force" aria-pressed={force}
            onClick={()=>setField('contact_force')}>{t('合外力 (N)')}</button>
        </div>
      </header>
      {force && !hasForce?<p className="ed-force-empty" data-testid="force-empty">{t('当前归档未记录 contact_force 通道。')}</p>:
        <FrameEvidenceChart frames={frames} step={clock.step} ranges={ranges} field={field} onSeek={clock.seek}
          threshold={threshold} zoneRanges={zoneRanges} hasZones={rule.zones.some(z=>z.enabled)}/>}
      {force && hasForce && <div className="force-legend"><span><i/>{t('框内采样步')}</span>
        <span><i/>{t('同帧命中')}</span>{zonePeak && <button type="button" data-testid="zone-peak"
          onClick={()=>clock.seek(zonePeak.step)}>{t('框内峰值')} {zonePeak.contact_force.toFixed(1)} N · {zonePeak.step}</button>}</div>}
      <EvidenceIntervals intervals={chips} step={clock.step} l2Candidates={l2Candidates} verdict={verdict}
        missingSignals={missingSignals} onSeek={clock.seek}/>
      <ReviewControls episodeId={episode?.episode_id} decision={decision} onDecision={onDecision}
        onAdopt={onAdopt} onHistory={onHistory} busy={busy} canDecide={canDecide}/>
    </section>
  </div>;
}
