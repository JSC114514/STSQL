import React, { useRef, useState } from 'react';
import { MotionChart } from './geometry';

// episode 提供帧序列和视频，hit.intervals 给出该轨迹在当前规则下的闭区间。
export function Playback({ episode, hit, threshold }) {
  const video = useRef(null);
  const pending = useRef(null);
  const [step, setStep] = useState(0);
  const [mediaError, setMediaError] = useState(false);
  // target 是零基步号。媒体按 20 fps 播放；元数据尚未就绪时暂存目标步。
  function seek(target) {
    setStep(target);
    if (video.current?.readyState >= 1) {
      video.current.pause();
      video.current.currentTime = target / 20;
      pending.current = null;
    } else {
      pending.current = target;
    }
  }
  return <div className="evidence">
    <div className="video-label"><h3>双视角回放</h3><span>左 · 前视　右 · 腕部</span></div>
    {episode.has_video && episode.video_url ? <video aria-label="双视角回放视频" width="512" height="256"
      controls playsInline preload="metadata" ref={video} src={episode.video_url}
      onError={() => setMediaError(true)}
      onLoadedMetadata={() => { if (pending.current != null) seek(pending.current); }}
      onTimeUpdate={e => setStep(Math.min(episode.num_frames-1,Math.max(0,Math.floor(e.currentTarget.currentTime*20+0.00001))))}/>
      : <p className="notice">这条轨迹只提供数值记录。</p>}
    {mediaError && <p className="error" role="alert">视频载入失败，请检查媒体文件。仍可查看位移曲线。</p>}
    <div className="video-label"><h3>单步位移</h3><span>第 <b data-testid="playhead">{step}</b> 步 · 米/步</span></div>
    <MotionChart frames={episode.frames} intervals={hit.intervals} step={step} threshold={threshold} onSeek={seek}/>
    <div className="intervals"><span>命中区间</span>{hit.intervals.map(([a,b]) =>
      <button data-testid="hit-interval" key={a} aria-label={'跳转到第 '+a+' 步，区间 '+a+'–'+b} onClick={() => seek(a)}>{a === b ? a : a+'–'+b}</button>)}</div>
    <details className="source"><summary>轨迹来源与时间基准</summary><code>{episode.episode_id}</code><p>{episode.time_base_note}</p></details>
  </div>;
}
