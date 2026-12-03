import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';

// 轨迹来源切换时才更换时钟。修改规则、更新证据区间不影响当前帧或播放状态。
export function usePlaybackClock(episode, enabled = true) {
  const videoRef = useRef(null);
  const transport = useRef(null);
  const [step, setStep] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [rate, setRate] = useState(1);
  const [loop, setLoop] = useState(false);
  const [error, setError] = useState('');
  const options = useRef({rate, loop});
  options.current = {rate, loop};
  const id = episode?.episode_id;
  const url = episode?.video_url || null;
  const count = episode?.num_frames || 0;
  const last = Math.max(0, count - 1);
  const fps = episode?.video_fps || 20;
  const canPlay = Boolean(id && count > 1 && enabled);

  useLayoutEffect(() => {
    setStep(0);
    setPlaying(false);
    setError('');
    if (!id || !count) return;

    const video = url ? videoRef.current : null;
    let running = false;
    let live = true;
    let raf = 0;
    let pendingSeek = null;
    // Seek inside the presentation interval. Exact boundaries can round to the preceding frame.
    const frameTime = k => (k + 0.25) / fps;
    let virtualPosition = 0;
    let virtualRate = options.current.rate;
    let sampledAt = performance.now();

    function stop() {
      running = false;
      cancelAnimationFrame(raf);
      raf = 0;
      setPlaying(false);
    }
    function sample(time) {
      if (video) {
        if (video.readyState >= 1 && pendingSeek == null && !video.seeking) {
          setStep(Math.max(0, Math.min(last, Math.round(video.currentTime * fps))));
        }
        return;
      }
      if (running) {
        // 虚拟位置包含帧间小数。rAF 被浏览器降频时，恢复后仍按经过的真实时间走时。
        virtualPosition += Math.max(0, time - sampledAt) * fps * virtualRate / 1000;
        sampledAt = time;
        if (virtualPosition >= count) {
          if (options.current.loop) virtualPosition %= count;
          else {
            virtualPosition = last;
            stop();
          }
        }
      }
      setStep(Math.min(last, Math.floor(virtualPosition)));
    }
    function tick() {
      raf = 0;
      sample(performance.now());
      if (running) raf = requestAnimationFrame(tick);
    }
    function start() {
      if (running) return;
      sampledAt = performance.now();
      running = true;
      setPlaying(true);
      if (!raf) raf = requestAnimationFrame(tick);
    }
    function pause() {
      sample(performance.now());
      video?.pause();
      stop();
    }
    function seek(target) {
      if (!Number.isFinite(target)) return;
      const k = Math.max(0, Math.min(last, Math.round(target)));
      pause();
      setStep(k);
      if (video) {
        if (video.readyState >= 2 && !video.seeking && Math.abs(video.currentTime - frameTime(k)) < .0001) {
          pendingSeek = null;
          return;
        }
        pendingSeek = k;
        if (video.readyState >= 2) video.currentTime = frameTime(k);
      } else {
        virtualPosition = k;
      }
    }
    function toggle() {
      if (running || (video && !video.paused)) {
        pause();
      } else if (video) {
        if (video.ended || video.currentTime >= last / fps) seek(0);
        setError('');
        video.play().catch(reason => {
          if (live && reason.name !== 'AbortError') setError('视频播放失败，请重新播放。');
        });
      } else {
        if (virtualPosition >= last) {
          virtualPosition = 0;
          setStep(0);
        }
        start();
      }
    }
    function setSpeed(nextRate) {
      if (video) video.playbackRate = nextRate;
      else {
        sample(performance.now());
        virtualRate = nextRate;
      }
    }
    function mediaReady() {
      video.playbackRate = options.current.rate;
      if (pendingSeek != null && video.readyState >= 2) video.currentTime = frameTime(pendingSeek);
      else sample(performance.now());
    }
    function mediaSeeked() {
      if (!video.seeking) pendingSeek = null;
      sample(performance.now());
    }
    const events = {
      play: start, playing: start,
      pause: () => { sample(performance.now()); stop(); },
      ended: () => { sample(performance.now()); stop(); },
      loadeddata: mediaReady, seeked: mediaSeeked,
      timeupdate: () => sample(performance.now()),
      error: () => { stop(); setError('视频载入失败。'); },
    };
    if (video) {
      for (const [name, fn] of Object.entries(events)) video.addEventListener(name, fn);
      if (video.readyState >= 1) mediaReady();
      if (!video.paused) start();
    }
    transport.current = {pause, seek, toggle, setSpeed};
    return () => {
      live = false;
      running = false;
      cancelAnimationFrame(raf);
      if (video) {
        for (const [name, fn] of Object.entries(events)) video.removeEventListener(name, fn);
        video.pause();
      }
      transport.current = null;
    };
  }, [id, url, count, last, fps]);

  useLayoutEffect(() => { transport.current?.setSpeed(rate); }, [rate]);
  const pause = useCallback(() => transport.current?.pause(), []);
  const seek = useCallback(target => transport.current?.seek(target), []);
  const toggle = useCallback(() => { if (canPlay) transport.current?.toggle(); }, [canPlay]);
  useEffect(() => {
    const keydown = event => {
      if (!canPlay || event.code !== 'Space' || event.altKey || event.ctrlKey || event.metaKey ||
          event.defaultPrevented || event.target.closest?.('input,select,textarea,[contenteditable="true"],[role="dialog"]') ||
          document.querySelector('dialog[open],[aria-modal="true"]')) return;
      event.preventDefault();
      if (!event.repeat) toggle();
    };
    window.addEventListener('keydown', keydown);
    return () => window.removeEventListener('keydown', keydown);
  }, [toggle, canPlay]);

  return {videoRef, step, last, playing, rate, setRate, loop, setLoop, error, pause, seek, toggle, canPlay};
}
