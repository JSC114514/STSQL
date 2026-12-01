import * as THREE from 'three';

const ns='http://www.w3.org/2000/svg';

// 标签沿视口两侧排布。每次相机发生变化才重算投影；播放小球移动时复用布局。
export function objectLabels(host, nearby = false) {
  const svg=document.createElementNS(ns,'svg');
  svg.classList.add('world-leaders');
  svg.setAttribute('aria-hidden','true');
  host.appendChild(svg);
  const entries=[];
  const point=new THREE.Vector3();
  function add(tag,color) {
    const line=document.createElementNS(ns,'line');
    const dot=document.createElementNS(ns,'circle');
    line.setAttribute('stroke',color);dot.setAttribute('fill',color);dot.setAttribute('r','2');
    svg.append(line,dot);
    tag.element.style.borderLeftColor=color;
    tag.element.title=tag.element.textContent;
    entries.push({tag,line,dot});
  }
  function arrange(camera,w,h) {
    const visible=[];
    for (const item of entries) {
      item.tag.getWorldPosition(point).project(camera);
      const inView=point.z>=-1 && point.z<=1 && Math.abs(point.x)<=1 && Math.abs(point.y)<=1;
      item.line.style.display=item.dot.style.display=item.tag.element.style.display=inView?'':'none';
      if (inView) visible.push({item,x:(point.x+1)*w/2,y:(1-point.y)*h/2});
    }
    visible.sort((a,b)=>a.x-b.x);
    const split=Math.ceil(visible.length/2), pad=8, top=70, bottom=h-44;
    const nearLeft = visible.length ? visible[0].x - 36 : pad;
    const nearRight = visible.length ? visible[visible.length-1].x + 36 : w-pad;
    for (const [side,items] of [visible.slice(0,split),visible.slice(split)].entries()) {
      if (!items.length) continue;
      items.sort((a,b)=>a.y-b.y);
      const gap=Math.min(23,(bottom-top)/Math.max(1,items.length-1));
      let prev=top-gap;
      for (const entry of items) {
        entry.row=Math.max(prev+gap,Math.min(bottom,Math.max(top,entry.y)));prev=entry.row;
      }
      let next=bottom+gap;
      for (let i=items.length-1;i>=0;i--) {
        const entry=items[i], {tag,line,dot}=entry.item;
        entry.row=Math.min(entry.row,next-gap);next=entry.row;
        const el=tag.element;
        el.style.maxWidth=Math.max(65,w*.36)+'px';
        const width=el.offsetWidth, height=el.offsetHeight;
        const x = nearby
          ? Math.max(pad, Math.min(w - pad - width, side === 0 ? nearLeft - width : nearRight))
          : (side === 0 ? pad : w - pad - width);
        el.style.transform='translate('+x+'px,'+(entry.row-height/2)+'px)';
        line.setAttribute('x1',String(side===0 ? x+width : x));line.setAttribute('y1',String(entry.row));
        line.setAttribute('x2',String(entry.x));line.setAttribute('y2',String(entry.y));
        dot.setAttribute('cx',String(entry.x));dot.setAttribute('cy',String(entry.y));
      }
    }
  }
  function clear() {entries.length=0;svg.replaceChildren();}
  return {add,arrange,clear,dispose:()=>svg.remove()};
}
