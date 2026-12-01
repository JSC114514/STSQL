"""Check actual GLTFLoader objects and HTTP responses against the exporter’s MuJoCo references."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import struct

from PIL import Image, ImageChops, ImageStat

# 在浏览器真正绘制过的模型树上取 POSITION。getX/Y/Z 会解码 glTF 归一化整数属性。
MEASURE = """references => {
  const root=window.qaRenderedModel.root;
  root.updateWorldMatrix(true,true);
  let probeCount=0, vertices=0, maxProbe=0, maxBound=0, textured=0;
  const textures=new Set();
  for(const ref of references){
    const node=root.getObjectByName(ref.node);
    if(!node) throw Error('Missing geometry node '+ref.node);
    const lo=[Infinity,Infinity,Infinity],hi=[-Infinity,-Infinity,-Infinity];
    const nearest=ref.probes.map(()=>Infinity);
    let hasMesh=false,hasMap=false;
    node.traverse(o=>{
      if(!o.isMesh) return;
      const a=o.geometry.attributes.position, n=o.geometry.attributes.normal;
      if(!n || !a || n.count!==a.count) throw Error('Missing positions/normals at '+ref.node);
      hasMesh=true; vertices+=a.count;
      for(const mat of [].concat(o.material)){
        if(!mat.map)continue;
        if(!o.geometry.attributes.uv)throw Error('Textured mesh without UVs at '+ref.node);
        const img=mat.map.source.data;
        if(!img || !img.width || !img.height || Math.max(img.width,img.height)>512)throw Error('Invalid texture');
        hasMap=true;textures.add(mat.map);
      }
      const m=o.matrixWorld.elements;
      for(let i=0;i<a.count;i++){
        const x=a.getX(i),y=a.getY(i),z=a.getZ(i);
        const X=m[0]*x+m[4]*y+m[8]*z+m[12], Y=m[1]*x+m[5]*y+m[9]*z+m[13], Z=m[2]*x+m[6]*y+m[10]*z+m[14];
        lo[0]=Math.min(lo[0],X);lo[1]=Math.min(lo[1],Y);lo[2]=Math.min(lo[2],Z);
        hi[0]=Math.max(hi[0],X);hi[1]=Math.max(hi[1],Y);hi[2]=Math.max(hi[2],Z);
        for(let j=0;j<ref.probes.length;j++){
          const p=ref.probes[j],dx=p[0]-X,dy=p[1]-Y,dz=p[2]-Z;
          nearest[j]=Math.min(nearest[j],dx*dx+dy*dy+dz*dz);
        }
      }
    });
    if(!hasMesh || (ref.textured && !hasMap))throw Error('Missing visual surface at '+ref.node);
    for(let i=0;i<3;i++)maxBound=Math.max(maxBound,Math.abs(lo[i]-ref.bounds[0][i]),Math.abs(hi[i]-ref.bounds[1][i]));
    maxProbe=Math.max(maxProbe,Math.sqrt(Math.max(...nearest)));
    probeCount+=nearest.length;
    if(hasMap)textured++;
  }
  const gl=document.querySelector('[data-testid=world-canvas]').getContext('webgl2');
  return {geometry_nodes:references.length,vertices,probes:probeCount,max_probe_mm:maxProbe*1000,
          max_bounds_mm:maxBound*1000,textured_geoms:textured,texture_instances:textures.size,
          gl_error:gl.getError(),context_lost:gl.isContextLost()};
}"""


def wait_model(page, task_id):
    page.wait_for_function("""id=>window.qaRenderedModel?.taskId===id &&
        document.querySelector('[data-testid=world-canvas]')?.dataset.modelState==='real'""",arg=task_id,timeout=45000)


def frame_pair_difference(a, b):
    # 避开顶部工具条和底部手柄提示；同一相机、同一帧，比较模型与包围盒。
    with Image.open(BytesIO(a)) as first, Image.open(BytesIO(b)) as second:
        w,h=first.size
        crop=(w//5,h//4,w*4//5,h*4//5)
        left=first.crop(crop).convert('RGB')
        right=second.crop(crop).convert('RGB')
        return sum(ImageStat.Stat(ImageChops.difference(left,right)).mean)/3


def verify_models(page, url, directory: Path, out: Path):
    control=page.get_by_test_id
    meta=page.request.get(url+'/api/meta').json()
    viewport=page.locator('.world-viewport')
    reports=[]
    (out/'scenes').mkdir(exist_ok=True)
    for scene in meta['scenes']:
        suite, task, prompt=scene['suite'],scene['task_id'],scene['task_prompt']
        api=f'/api/scene/{suite}/{task}'
        layout=page.request.get(url+api).json()
        model=layout['model']
        response=page.request.get(url+layout['glb_url'])
        assert response.ok and response.headers['content-type']=='model/gltf-binary'
        payload=response.body()
        header=struct.unpack_from('<4sII',payload)
        assert header == (b'glTF',2,len(payload))
        assert len(payload)==model['bytes'] and len(payload)<=5_000_000, (prompt,len(payload))
        assert sha256(payload).hexdigest()==model['sha256']
        assert 'immutable' in response.headers['cache-control']
        etag=response.headers['etag']
        assert page.request.get(url+layout['glb_url'],headers={'If-None-Match':etag}).status==304
        assert page.request.get(url+api+'/model.glb?v=outdated').status==404
        if control('suite-select').input_value()!=suite:
            control('suite-select').select_option(suite)
        if control('task-select').input_value()!=prompt:
            control('task-select').select_option(prompt)
        wait_model(page,task)
        refs=json.loads((directory/suite/'.checks'/(task+'.json')).read_text(encoding="utf-8"))
        assert refs['sha256']==model['sha256'] and refs['source_sha256']==layout['source']['state_sha256']
        assert model['excluded_robot_visuals']>0
        expected_owners={obj['name'] for obj in layout['objects']}
        owners={g['owner'] for g in refs['geoms']}
        assert expected_owners<=owners and '@robot' not in owners and '@arena' in owners
        actual=page.evaluate(MEASURE,refs['geoms'])
        assert actual['gl_error']==0 and not actual['context_lost'] and actual['texture_instances']>0
        assert actual['geometry_nodes']==model['visual_geoms']
        assert actual['max_bounds_mm']<=1.0 and actual['max_probe_mm']<=1.0, (prompt,actual)
        name=suite+'-'+task+'.png'
        photo=viewport.screenshot(path=str(out/'scenes'/name))
        # 每个任务都实际切换模式；像素变化确认 GLB 已出现在工作台截图中。
        labels=control('object-labels-toggle')
        labels.uncheck()
        assert page.locator('.object-tag:visible').count()==0
        real=viewport.screenshot()
        control('real-model-toggle').uncheck()
        page.wait_for_function("()=>document.querySelector('[data-testid=world-canvas]').dataset.modelState==='boxes'")
        boxes=viewport.screenshot()
        difference=frame_pair_difference(real,boxes)
        assert difference>5,(prompt,difference)
        control('real-model-toggle').check();wait_model(page,task)
        labels.check()
        reports.append(dict(suite=suite,task_id=task,prompt=prompt,bytes=len(payload),
                            export_wall_s=model['export_wall_s'],export_cpu_s=model['export_cpu_s'],
                            jpeg_limit_px=model['max_texture_px'],cache_304=True,
                            real_vs_box_rgb_mean_diff=round(difference,2),**actual))
        (out/'visual-models.json').write_text(json.dumps(reports,indent=2,ensure_ascii=False)+'\n', encoding="utf-8")

    preset=meta['preset']['rule']
    control('preset').click()
    classic=next(s for s in meta['scenes'] if s['suite']==preset['suite'] and s['task_prompt']==preset['task_prompt'])
    wait_model(page,classic['task_id'])
    interval=control('hit-interval').filter(has_text='20–26')
    interval.click()
    page.wait_for_function("()=>document.querySelector('video').currentTime===1 && !document.querySelector('video').seeking")
    # 真正发出 GLB 请求但没有文件时，JSON 标签、框、视频仍可用。
    page.route('**/model.glb*', lambda route:route.fulfill(status=404,body='missing model'))
    page.reload()
    page.wait_for_function("()=>document.querySelector('[data-testid=world-canvas]')?.dataset.modelState==='error'")
    assert page.locator('.object-tag:visible').count()==len(page.request.get(url+
        '/api/scene/'+classic['suite']+'/'+classic['task_id']).json()['objects'])
    interval.click()
    control('play-toggle').click()
    page.wait_for_function("()=>!document.querySelector('video').paused && document.querySelector('video').currentTime>1.12")
    control('play-toggle').click()
    page.unroute('**/model.glb*')
    page.reload()
    wait_model(page,classic['task_id'])
    interval.click()
    page.wait_for_function("()=>document.querySelector('video').currentTime===1 && !document.querySelector('video').seeking")
    labels=control('object-labels-toggle')
    labels.uncheck()
    viewport.screenshot(path=str(out/'scene-real.png'))
    labels.check()
    page.evaluate('window.scrollTo(0,0)')
    page.screenshot(path=str(out/'workbench-real.png'),full_page=True)
    return reports
