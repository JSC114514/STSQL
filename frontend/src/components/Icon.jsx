import React from 'react';

// 操作图标共享 24 × 24 视框和 1.5 px 线宽，名称仍由按钮文字或 aria-label 给出。
const paths = {
  cube:'m12 2 9 5v10l-9 5-9-5V7l9-5Zm0 10 9-5M12 12 3 7m9 5v10',
  layers:'m12 3 9 5-9 5-9-5 9-5Zm-9 9 9 5 9-5M3 16l9 5 9-5',
  sliders:'M3 6h7m4 0h7M3 12h2m4 0h12M3 18h11m4 0h3M10 3v6m-5 0v6m9 0v6',
  code:'m8 7-5 5 5 5m8-10 5 5-5 5m-3-14-3 20',
  grid:'M3 3h18v18H3zM9 3v18m6-18v18M3 9h18M3 15h18',
  focus:'M8 3H3v5m13-5h5v5M3 16v5h5m13-5v5h-5M8 12h8m-4-4v8',
  chart:'M3 3v17h18M6 14l4-6 4 4 5-6',
  wave:'M2 12h4l3-7 5 14 3-9 2 2h3',
  video:'M3 6h12v12H3zM15 10l6-3v10l-6-3',
  monitor:'M3 4h18v13H3zM8 21h8m-4-4v4',
  play:'m8 4 12 8-12 8z',pause:'M8 4v16M16 4v16',
  previous:'M5 5v14m13-14L8 12l10 7z',next:'M19 5v14M6 5l10 7-10 7z',
  repeat:'M4 11V9a4 4 0 0 1 4-4h11m-3-3 3 3-3 3M20 13v2a4 4 0 0 1-4 4H5m3 3-3-3 3-3',
  history:'M3 11a9 9 0 1 1 2 7M3 5v6h6m3-4v6l4 2',
  check:'m4 12 5 5L20 6',x:'m6 6 12 12M18 6 6 18',
  clock:'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0Zm-9-5v6l4 2',
  'chevron-down':'m6 9 6 6 6-6','chevron-right':'m9 5 7 7-7 7',
  'arrow-right':'M3 12h17m-6-6 6 6-6 6',download:'M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5',
  eye:'M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Zm13 0a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z',
  'eye-off':'m3 3 18 18M10.5 5.1 12 5c6.5 0 10 7 10 7a17 17 0 0 1-3.2 4.1M6.3 6.5A21 21 0 0 0 2 12s3.5 7 10 7a12 12 0 0 0 4.7-1M10 10a3 3 0 0 0 4 4',
  plus:'M12 5v14M5 12h14',minus:'M5 12h14',trash:'M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7',
  move:'M12 2v20M2 12h20M9 5l3-3 3 3M9 19l3 3 3-3M5 9l-3 3 3 3m14-6 3 3-3 3',
  scale:'M4 20h6m-6 0v-6M20 4h-6m6 0v6M4 20 20 4',
  box:'m12 3 8 4.5v9L12 21l-8-4.5v-9L12 3Zm0 9 8-4.5M12 12l-8-4.5m8 4.5v9',
  limit:'M3 17a9 9 0 1 1 18 0M12 15l5-6m-6 7a1 1 0 1 0 2 0 1 1 0 0 0-2 0',
  list:'M8 6h13M8 12h13M8 18h13M3 6h1m-1 6h1m-1 6h1',
  filter:'M3 4h18l-7 8v6l-4 2v-8z',file:'M5 3h9l5 5v13H5zM14 3v6h5M8 13h8m-8 4h8',
  compare:'M3 7h16m-4-4 4 4-4 4M21 17H5m4-4-4 4 4 4',
  info:'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM12 11v6m0-10v1',
  database:'M3 6c0-4 18-4 18 0s-18 4-18 0Zm0 0v12c0 4 18 4 18 0V6M3 12c0 4 18 4 18 0',
};
export function Icon({name,size=16,...props}){
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" {...props}>
    <path d={paths[name] || paths.info}/></svg>;
}
