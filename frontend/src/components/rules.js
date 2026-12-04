export const BOUND_KEYS = ['x_min','x_max','y_min','y_max','z_min','z_max'];
export const boundsObject = values => Object.fromEntries(BOUND_KEYS.map((k,i)=>[k,values[i]]));
export const boundsArray = bounds => BOUND_KEYS.map(k=>bounds[k]);
export const suiteNames = {goal:'LIBERO Goal',object:'LIBERO Object',spatial:'LIBERO Spatial','10':'LIBERO 10'};
export const goldenTitles = {
  '37a511c6':'酒瓶上架','2d112bee':'字母汤入篮','8959d2a3':'木柜上的碗放入盘中','9f1272e8':'杯子入微波炉并关门',
};
export const taskName = scene => scene && (goldenTitles[scene.task_id.slice(0,8)] || scene.task_prompt);
export const groupKey = {S:'compliant',H:'violating',U:'unknown'};
export const decisionLabels = {keep:'保留',exclude:'排除',pending:'待复核'};
export function shortEpisode(id) {
  if (!id) return '';
  const [shard,record] = id.split('/').slice(-2);
  if (id.startsWith('fmb/')) return record;
  const serial = /-(\d+)-of-/.exec(shard)?.[1];
  return serial ? `${String(Number(serial)).padStart(2,'0')} / ${String(Number(record)).padStart(2,'0')}` : id;
}
export function initialRule(meta,scene,classic=false) {
  const preset=meta.golden_presets.find(p=>p.suite===scene.suite && p.task_id===scene.task_id);
  const zones=classic ? [{zone_id:'classic',name:'Classic Speed Zone',type:'speed_zone',enabled:true,
    bounds:boundsObject(meta.preset.rule.zone),max_disp:meta.preset.rule.min_step_disp,max_jerk:null}] :
    (preset?.zones || []).map((z,i)=>({...z,name:'Keep-Out '+(i+1),enabled:i===0}));
  return {dataset_id:scene.dataset_id,suite:scene.suite,task_id:scene.task_id,zones,
    combinator:preset?.combinator || 'OR',global_constraints:{...preset?.global_constraints},geometry_mode:'point',
    strategy:'full_scan',threshold_source:'engineering_rule',l2_high_release:{enabled:false,min_height:0.20}};
}
export function newZone(scene,zones,type,quantiles) {
  let serial=1;
  while (zones.some(z=>z.zone_id==='zone-'+serial)) serial++;
  const limits=scene.bounds;
  const values=limits.flatMap((low,i)=>{
    if (i%2) return [];
    const mid=(low+limits[i+1])/2, half=Math.max(.005,(limits[i+1]-low)*.12);
    return [Number((mid-half).toFixed(5)),Number((mid+half).toFixed(5))];
  });
  return {zone_id:'zone-'+serial,name:(type==='keep_out'?'Keep-Out ':'Speed Zone ')+serial,type,enabled:true,
    bounds:boundsObject(values),max_disp:type==='speed_zone'?(quantiles?.step_disp?.p95 ?? .010):null,max_jerk:null};
}
export function loadCollection() {
  const key='safetraj-review-collection';
  const fresh='workbench-'+(globalThis.crypto?.randomUUID?.() || Date.now().toString(36)+'-'+Math.random().toString(36).slice(2));
  try {
    const current=sessionStorage.getItem(key) || fresh;
    sessionStorage.setItem(key,current);
    return current;
  } catch { return fresh; }
}
