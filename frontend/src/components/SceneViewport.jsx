import {useLanguage, useText} from './locale';
import React, { memo, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { createWorkbench } from '../workbenchScene';
import './viewport.css';

const EMPTY = [];
const FALLBACK_DOMAIN = [-.4,.4,-.4,.4,.8,1.3];
const VIEWS = [['default','斜视'], ['top','俯视'], ['side','侧视']];

function ViewIcon({type}) {
  const shape = {
    cube: <><path d="M3.4 6.5 10 3l6.6 3.5v7L10 17l-6.6-3.5z"/><path d="m3.5 6.5 6.5 3.6 6.5-3.6M10 10.1v6.8"/></>,
    reset: <><path d="M4 7.8a6.1 6.1 0 1 1-.1 4.1"/><path d="M4 3.5v4.7h4.6"/></>,
    labels: <><path d="M3.5 4h8l5 5-6.4 6.4-6.6-6.6z"/><circle cx="7.2" cy="7.1" r=".9"/></>,
    refs: <><path d="m2 13 4.3-2 4.5.4L17.8 5M2 16l4.8-2.5 4.4-.1 6.7-5.1M2 9.8 6.1 8l4.1.3 7.6-6"/></>,
  }[type];
  return <svg viewBox="0 0 20 20" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">{shape}</svg>;
}

export const SceneViewport = memo(function SceneViewport({
  layout, frames=EMPTY, intervals=EMPTY, step=0, playing=false, zones=EMPTY, selectedZoneId,
  mode='translate', onModeChange, onPreview, onCommit, references=EMPTY,
  referenceEnabled=false, onReferenceToggle, sceneBounds,metricFrame=false,
}) {
  const t=useText();
  const lang=useLanguage();
  const title=metricFrame?t('三维规则与末端轨迹（真机米制坐标系）'):
    t('三维规则与机械臂轨迹（桌面道具为初态 t=0）');
  const host = useRef(null), engine = useRef(null);
  const [robot,setRobot]=useState(true);
  const [real, setReal] = useState(true);
  const [showLabels, setShowLabels] = useState(true);
  const [view, setView] = useState('default');
  const [modelStatus, setModelStatus] = useState('loading');
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const callbacks = useRef({});
  callbacks.current = {onPreview,onCommit,onModeChange};
  const domain = sceneBounds?.length === 6 && sceneBounds.every(Number.isFinite) ? sceneBounds : FALLBACK_DOMAIN;
  useEffect(() => {
    host.current?.querySelector('canvas')?.setAttribute('aria-label', t('三维工作台'));
  }, [t, attempt]);
  const domainSignature = domain.join(',');
  const refPaths = referenceEnabled ? references : EMPTY;

  useLayoutEffect(() => {
    let live = true;
    try {
      engine.current = createWorkbench(host.current, {
        preview: bounds => callbacks.current.onPreview(bounds),
        commit: bounds => callbacks.current.onCommit(bounds),
        modelStatus: status => { if (live) setModelStatus(status); },
        fail: () => { if (live) setFailed(true); },
      }, {workstation:true});
    } catch {
      setFailed(true);
    }
    return () => {
      live = false;
      engine.current?.dispose();
      engine.current = null;
    };
  }, [attempt]);

  // 选轨、播放和编辑规则均沿用相机与真实场景，仅在切任务/载入参考布局时拟合。
  useLayoutEffect(() => {
    engine.current?.setRoom(layout, EMPTY, domain);
    engine.current?.setModel(layout);
    setView('default');
  }, [layout, domainSignature, attempt]);
  useLayoutEffect(() => { engine.current?.setZones(zones, selectedZoneId); }, [zones, selectedZoneId, attempt]);
  useLayoutEffect(() => { engine.current?.setMode(mode); }, [mode, attempt]);
  useLayoutEffect(() => { engine.current?.setPath(frames, intervals); }, [frames, intervals, attempt]);
  useLayoutEffect(() => { engine.current?.setPlaying(playing); }, [playing, attempt]);
  useLayoutEffect(() => { engine.current?.setStep(frames[step]); }, [step, frames, attempt]);
  useLayoutEffect(() => { engine.current?.setReferences(refPaths); }, [refPaths, attempt]);
  useLayoutEffect(() => { engine.current?.setRobot(robot); }, [robot, attempt]);
  useLayoutEffect(() => { engine.current?.setReal(real); }, [real, attempt]);
  useLayoutEffect(() => { engine.current?.setLabels(showLabels); }, [showLabels, attempt]);

  useEffect(() => {
    function shortcut(event) {
      if (event.repeat || event.ctrlKey || event.altKey || event.metaKey ||
          event.target.closest?.('input,textarea,select,dialog,[role="dialog"],[contenteditable="true"]') ||
          document.querySelector('dialog[open],[role="dialog"][aria-modal="true"]')) return;
      const key = event.key.toLowerCase();
      if (key === 't' || key === 's') {
        event.preventDefault();
        callbacks.current.onModeChange?.(key === 't' ? 'translate' : 'scale');
      }
    }
    window.addEventListener('keydown', shortcut);
    return () => window.removeEventListener('keydown', shortcut);
  }, []);

  function setCamera(next) {
    engine.current?.cameraView(next);
    setView(next === 'reset' ? 'default' : next);
  }
  const sceneLabel = modelStatus === 'real' ? t('MuJoCo 实景') : modelStatus === 'loading' ? t('载入模型…') :
    layout?.available ? t('物体包围盒') : t('参考网格');
  return <section className="vp-panel" data-testid="scene-viewport" aria-label={t('三维工作台')}>
    <header className="vp-heading">
      <div className="vp-heading-title"><ViewIcon type="cube"/><h2>{title}</h2>{!layout?.glb_url && <span className="vp-model-kind">{sceneLabel}</span>}</div>
      <div className="vp-tools" aria-label={t('三维视口工具')}>
        <div className="vp-view-group" aria-label={t('相机视角')}>
          {VIEWS.map(([key,label]) => <button type="button" key={key} data-testid={'view-'+key} aria-pressed={view===key}
            onClick={() => setCamera(key)}>{t(label)}</button>)}
          <button type="button" data-testid="view-reset" className="vp-reset" title={t('复位相机')} aria-label={t('复位相机')}
            onClick={()=>setCamera('reset')}><ViewIcon type="reset"/></button>
        </div>
        <div className="vp-display-group" aria-label={t('显示图层')}>
          {layout?.robot && <button type="button" data-testid="robot-toggle" aria-pressed={robot}
            onClick={()=>setRobot(v=>!v)}><ViewIcon type="cube"/>{t('机械臂')}</button>}
          <button type="button" data-testid="real-model-toggle" aria-pressed={Boolean(real && layout?.glb_url && modelStatus!=='error')}
            disabled={!layout?.glb_url} onClick={() => {
              if (modelStatus === 'error') { setReal(true); engine.current?.setReal(true); }
              else setReal(v=>!v);
            }}><ViewIcon type="cube"/>{t('实景')}</button>
          <button type="button" data-testid="object-labels-toggle" disabled={!layout?.objects?.length} aria-pressed={Boolean(layout?.objects?.length && showLabels)}
            onClick={()=>setShowLabels(v=>!v)}><ViewIcon type="labels"/>{t('标签')}</button>
          <button type="button" data-testid="reference-toggle" aria-pressed={referenceEnabled}
            title={t('叠加同任务的其他轨迹，最多 8 条')} onClick={()=>onReferenceToggle?.(!referenceEnabled)}>
            <ViewIcon type="refs"/>{t('参考轨')}{referenceEnabled && refPaths.length>0 ? ' '+refPaths.length : ''}
          </button>
        </div>
      </div>
    </header>
    <div className="vp-stage">
      <div ref={host} className="vp-host world-host"/>
      {modelStatus==='loading' && <div className="vp-load-strip" data-testid="scene-loading" role="status">
        {lang==='en' ? 'Loading tabletop model…' : '正在载入桌面模型…'}
      </div>}
      {failed && <div className="vp-unavailable" role="status">
        <span>{t('浏览器的三维视口暂不可用')}</span>
        <button type="button" onClick={()=>{setFailed(false);setAttempt(v=>v+1);}}>{t('重新加载')}</button>
      </div>}
      <div className="vp-legend" aria-label={t('轨迹图例')}>
        <span><i className="vp-line-normal"/>{t('末端轨迹')}</span><span><i className="vp-line-hit"/>{lang==='en' ? 'Review interval' : '送审区间'}</span>
        {referenceEnabled && <span><i className="vp-line-ref"/>{t('参考轨迹')}</span>}
      </div>
    </div>
    <footer className="vp-footer">
      <span data-testid="scene-source">{layout?.available ?
        <>{t('参考初态')} <b>#{layout.source?.initial_state_index ?? 0}</b><i/>{t('物体')} <b>{layout.objects?.length ?? 0}</b><i/>{t('支撑面')} <b>{layout.table_z?.toFixed(3)} m</b></> :
        t(metricFrame?'基座零高参考平面 · 桌面高度未标定':'支撑面高度未标定')}</span>
      {layout?.robot && <span>{t(metricFrame?'实录七轴关节 · 光点为实测末端':'机械臂按实录关节同步，物体状态以原视频为准')}</span>}
      <span className="vp-coord-note">{t(metricFrame?'基座坐标 · Z 向上 · m':'世界坐标 · Z 向上 · m')}</span>
    </footer>
  </section>;
});
