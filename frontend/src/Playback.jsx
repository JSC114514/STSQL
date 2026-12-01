import React from 'react';
import { MotionChart } from './geometry';

// 此组件始终占据同一位置。规则刷新只替换区间；只有切换示范才替换媒体源。
export function Playback({ episode, intervals, threshold, clock, notice }) {
  const { videoRef, step, last, seek } = clock;
  return <div className="evidence">
    <div className="video-label"><h3>双视角回放</h3><span>左 · 前视　右 · 腕部</span></div>
    <video data-testid="media" aria-label="双视角回放视频" width="512" height="256" playsInline
      hidden={!episode?.video_url} preload="auto" ref={videoRef} src={episode?.video_url || undefined}
      loop={clock.loop} onClick={clock.toggle}/>
    {notice && <p className="notice" role="status">{notice}</p>}
    {episode && !episode.video_url && <p className="notice">此轨迹仅含数值记录。</p>}
    {clock.error && <p className="error" role="alert">{clock.error}</p>}
    <div className="transport" aria-label="统一播放控制">
      <button data-testid="play-toggle" className="play-toggle" disabled={!clock.canPlay}
        aria-pressed={clock.playing} onClick={clock.toggle}>{clock.playing ? '暂停' : '播放'} <kbd>空格</kbd></button>
      <button data-testid="previous-step" disabled={!episode || step === 0} onClick={() => seek(step-1)}>上一帧</button>
      <button data-testid="next-step" disabled={!episode || step >= last} onClick={() => seek(step+1)}>下一帧</button>
      <label>倍速 <select data-testid="play-rate" value={clock.rate} onChange={e => clock.setRate(Number(e.target.value))}>
        {[.5,1,2].map(n => <option key={n} value={n}>{n}×</option>)}</select></label>
      <label><input data-testid="play-loop" type="checkbox" checked={clock.loop} onChange={e=>clock.setLoop(e.target.checked)}/>循环</label>
    </div>
    <div className="scrub-line"><input type="range" min="0" max={last} step="1" value={step}
      disabled={!episode} aria-label="播放步号" data-testid="step-slider" onChange={e=>seek(Number(e.target.value))}/>
      <output>Step <b data-testid="playhead">{step}</b> / {last}</output></div>
    {episode && <>
      <div className="video-label"><h3>单步位移</h3><span>米/步</span></div>
      <MotionChart frames={episode.frames} intervals={intervals} step={step} threshold={threshold} onSeek={seek}/>
      <div className="intervals"><span>命中区间</span>{intervals.map(([a,b]) =>
        <button data-testid="hit-interval" key={a} aria-label={'跳转到第 '+a+' 步，区间 '+a+'–'+b}
          onClick={() => seek(a)}>{a===b ? a : a+'–'+b}</button>)}</div>
      <details className="source"><summary>轨迹来源与时间基准</summary><code>{episode.episode_id}</code><p>{episode.time_base_note}</p></details>
    </>}
  </div>;
}
