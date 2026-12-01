import {useEffect,useRef,useState} from 'react';
import {fetchData,postOptions} from '../api';
export const readJSON = (url,signal) => fetchData(url,{signal}).then(r=>r.json());
export const postJSON = (url,body,signal) => fetchData(url,postOptions(body,signal)).then(r=>r.json());

// 每个 key 对应唯一响应。规则刷新保留旧结果以维持画面，提交只使用已完成的当前 key。
export function useResource(key,load,retain=false) {
  const fn=useRef(load);fn.current=load;
  const [out,setOut]=useState({key:null,data:null,error:''});
  useEffect(()=>{
    if(!key)return;
    const controller=new AbortController();
    Promise.resolve().then(()=>fn.current(controller.signal)).then(data=>{
      if(!controller.signal.aborted)setOut({key,data,error:''});
    }).catch(error=>{
      if(!controller.signal.aborted)setOut(old=>({key,data:retain?old.data:null,error:error.message}));
    });
    return ()=>controller.abort();
  },[key,retain]);
  const current=Boolean(key && key===out.key);
  return {data:(current || (key && retain))?out.data:null,ready:current && !out.error,error:current?out.error:''};
}
