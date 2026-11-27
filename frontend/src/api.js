// 向同源服务发起请求，将 FastAPI 的错误详情保留给界面显示。
export async function fetchData(url, options) {
  const response = await fetch(url, options);
  if (!response.ok) {
    const text = await response.text();
    let detail;
    try { detail = JSON.parse(text).detail; } catch { detail = text; }
    throw new Error(typeof detail === 'string' ? detail : '请求失败（HTTP ' + response.status + '）');
  }
  return response;
}

// signal 由调用方传入，在用户切换规则时取消上一次请求。
export function postOptions(body, signal) {
  return { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), signal };
}

// 稳定轨迹键含多级斜线，仅编码各路径段，使后端能还原整条键。
export function episodeUrl(id) {
  return '/api/episode/' + id.split('/').map(encodeURIComponent).join('/');
}
