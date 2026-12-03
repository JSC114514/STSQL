"""Record CPU Chromium evidence of measured Panda articulation and both playback clocks."""
import argparse
import base64
from contextlib import contextmanager
import html
import io
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

from PIL import Image,ImageChops,ImageDraw,ImageFont
from playwright.sync_api import sync_playwright
from verify_stage1 import http_service
from check_stage2 import layout,wait_counts,webgl
from check_stage2_interaction import after_query,pick_episode
from check_stage3_locale import english_screen


@contextmanager
def chrome(pw,scratch,report):
    exe=os.environ.get("CHROME_BIN") or shutil.which("google-chrome") or shutil.which("chromium")
    if not exe:raise RuntimeError("Set CHROME_BIN to Chrome with H.264 playback support")
    profile=scratch/"chrome-profile"
    angle=os.environ.get("SAFETRAJ_TEST_ANGLE","swiftshader-webgl")
    if angle not in ("swiftshader-webgl","swiftshader"):raise ValueError("Select a software ANGLE driver")
    report["angle_mode"]=angle
    args=[exe,"--headless=new","--no-sandbox","--disable-dev-shm-usage","--no-proxy-server",
          "--use-gl=angle","--use-angle="+angle,"--enable-unsafe-swiftshader","--enable-features=NetworkServiceInProcess",
          "--disable-breakpad","--disable-renderer-backgrounding","--disable-backgrounding-occluded-windows",
          "--no-first-run","--no-default-browser-check","--disable-background-networking","--remote-debugging-port=0",
          "--user-data-dir="+str(profile),"about:blank"]
    with (scratch/"chrome.log").open("w",encoding="utf-8") as log:
        environment=os.environ.copy()
        if environment.get("SAFETRAJ_PRIVATE_BROWSER_BUS")=="1":
            environment["DBUS_SYSTEM_BUS_ADDRESS"]=environment["DBUS_SESSION_BUS_ADDRESS"]
        runtime=scratch/"desktop-runtime"
        runtime.mkdir(mode=0o700,exist_ok=True)
        environment["XDG_RUNTIME_DIR"]=str(runtime)
        # SwiftShader 的默认线程数可能来自整台主机。使软件渲染遵守当前作业的 CPU 亲和性。
        cpus=sorted(os.sched_getaffinity(0)) if hasattr(os,"sched_getaffinity") else list(range(os.cpu_count() or 1))
        workers=min(len(cpus),int(os.environ.get("SAFETRAJ_TEST_RENDER_THREADS",max(1,len(cpus)-1))))
        settings=["[Processor]",f"ThreadCount={workers}"]
        if cpus[-1]<64:settings.append("AffinityMask="+hex(sum(1<<cpu for cpu in cpus)))
        (scratch/"SwiftShader.ini").write_text("\n".join(settings)+"\n",encoding="utf-8")
        report["cpu_rendering"]={"allowed_cpus":cpus,"workers_requested":workers,"driver_configuration":"SwiftShader.ini"}
        proc=subprocess.Popen(args,stdout=log,stderr=log,env=environment,cwd=scratch)
        try:
            active=profile/"DevToolsActivePort"
            for _ in range(300):
                if active.is_file() and active.stat().st_size:break
                if proc.poll() is not None:raise RuntimeError(f"Chrome exited: {proc.returncode}")
                time.sleep(.1)
            port=int(active.read_text(encoding="utf-8").splitlines()[0])
            browser=pw.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
            try:yield browser
            finally:browser.close()
        finally:
            proc.terminate()
            try:proc.wait(8)
            except subprocess.TimeoutExpired:proc.kill();proc.wait()


def settle(page):
    page.evaluate("()=>document.fonts.ready.then(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))))")


def seek(page,step):
    page.get_by_test_id("step-range").evaluate("""(e,k)=>{Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(e,String(k));e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}));}""",step)
    page.wait_for_function("""k=>{const c=document.querySelector('[data-testid=world-canvas]'),v=document.querySelector('video');
      return +c.dataset.robotStep===k && +c.dataset.step===k && (!v||(!v.seeking&&Math.abs(v.currentTime-k/20)<.03))}""",arg=step)
    settle(page)


def sample(page,detail):
    data=page.get_by_test_id("world-canvas").evaluate("c=>({...c.dataset})")
    step=int(data["robotStep"]);f=detail["frames"][step]
    assert all(abs(float(q)-r)<1e-9 for q,r in zip(data["robotJoints"].split(","),f["joint_angles"],strict=True))
    assert all(abs(float(q)-f[k])<1e-9 for q,k in zip(data["robotFingers"].split(","),("finger_l","finger_r"),strict=True))
    error=math.dist([float(x) for x in data["robotTip"].split(",")],[f["ee_"+a] for a in "xyz"])*1000
    assert error<1 and int(data["playedSegments"])==step and data["robotVisible"]=="true",(step,error,data["robotTip"])
    return dict(step=step,tip_error_mm=error,joints=f["joint_angles"],finger_l=f["finger_l"],finger_r=f["finger_r"],
                active_zones=data["activeZones"].split(",") if data["activeZones"] else [])


def snapshot(page,out,name,report,lang):
    settle(page);size=layout(page)
    if lang=="en":english_screen(page,name,report)
    path=out/name;page.screenshot(path=str(path),animations="disabled")
    with Image.open(path) as im:assert im.size==(1920,1080)
    report["screenshots"][name]=dict(bytes=path.stat().st_size,scroll=size["scroll"],webgl=webgl(page))


def robot_pixels(page):
    toggle=page.get_by_test_id("robot-toggle")
    clip=page.locator(".vp-stage")
    settle(page)
    on=Image.open(io.BytesIO(clip.screenshot())).convert("RGB")
    toggle.click();page.wait_for_function("()=>document.querySelector('[data-testid=world-canvas]').dataset.robotVisible==='false'")
    settle(page)
    off=Image.open(io.BytesIO(clip.screenshot())).convert("RGB")
    toggle.click();page.wait_for_function("()=>document.querySelector('[data-testid=world-canvas]').dataset.robotVisible==='true'")
    diff=ImageChops.difference(on,off)
    visible=diff.convert("L").point(lambda p:255 if p>12 else 0).histogram()[255]
    assert visible>100,f"Arm has no visible mesh: {visible} pixels"
    return diff,visible


def playback(page,detail,video):
    b=page.get_by_test_id
    seek(page,0);before=sample(page,detail);first,n0=robot_pixels(page)
    b("play-toggle").evaluate("""b=>b.addEventListener('click',()=>window.pandaPlayClick=performance.now(),{capture:true,once:true})""")
    b("play-toggle").click()
    # 记录播放首帧等待及稳定播放的吞吐量，分开报告首帧编译成本。
    startup=page.evaluate("""()=>new Promise(resolve=>{
      const c=document.querySelector('[data-testid=world-canvas]'),t=window.pandaPlayClick;
      function sample(now){if(Number(c.dataset.robotStep)>0){resolve(now-t);return;}requestAnimationFrame(sample);}
      requestAnimationFrame(sample);})""")
    timing=page.evaluate("""()=>new Promise(resolve=>{
      const c=document.querySelector('[data-testid=world-canvas]'),first=performance.now(),steps=new Set(),intervals=[];
      let draws=Number(c.dataset.draws),last=first,previous=first,initial=draws,raf=0;
      function tick(now){raf++;steps.add(Number(c.dataset.robotStep));const current=Number(c.dataset.draws);
        if(current!==draws){intervals.push(now-last);last=now;draws=current;}
        if(now-first<3100){requestAnimationFrame(tick);return;}
        intervals.sort((a,b)=>a-b);
        resolve({seconds:(now-first)/1000,raf_fps:1000*(raf-1)/(now-first),draw_fps:1000*(draws-initial)/(now-first),
          raster:[c.width,c.height],css:[c.clientWidth,c.clientHeight],triangles:+c.dataset.triangles,draw_calls:+c.dataset.drawCalls,distinct_steps:steps.size,step_min:Math.min(...steps),step_max:Math.max(...steps),sampled_gap_p95_ms:intervals[Math.floor(.95*(intervals.length-1))],max_draw_gap_ms:Math.max(...intervals)});
      }requestAnimationFrame(tick);})""")
    # 两张图均在同一次连续播放中截取，随后在暂停的同姿态下用开关隔离机械臂像素。
    clip=page.locator(".vp-stage")
    live_steps=[];live_pixels=[]
    for _ in range(2):
        if live_steps:page.wait_for_function("k=>Number(document.querySelector('[data-testid=world-canvas]').dataset.robotStep)>k",arg=live_steps[-1])
        live_steps.append(int(page.get_by_test_id("world-canvas").get_attribute("data-robot-step")))
        live_pixels.append(Image.open(io.BytesIO(clip.screenshot())).convert("RGB"))
    live_changed=ImageChops.difference(*live_pixels).convert("L").point(lambda p:255 if p>12 else 0).histogram()[255]
    assert live_steps[1]>live_steps[0] and live_changed>80,(live_steps,live_changed)
    # 截图可能恰好跨过轨迹末尾。在同一事件内读取状态并触发按钮，避免误启下一轮。
    b("play-toggle").evaluate("""b=>{if(b.getAttribute('aria-pressed')==='true')b.click()}""")
    page.wait_for_function("""()=>document.querySelector('[data-testid=play-toggle]').getAttribute('aria-pressed')==='false'""")
    settle(page)
    assert timing["distinct_steps"]>=5 and timing["step_max"]>timing["step_min"],timing
    after=sample(page,detail)
    # Compare two measured poses at well-separated instants at a fixed camera. Subtract the
    # robot-off image at each instant so a changing marker/trace cannot masquerade as arm motion.
    target=max(range(1,len(detail["frames"])),key=lambda i:math.dist(before["joints"],detail["frames"][i]["joint_angles"]))
    seek(page,target);end=sample(page,detail);second,n1=robot_pixels(page)
    moved=ImageChops.difference(first,second).convert("L").point(lambda p:255 if p>12 else 0).histogram()[255]
    assert moved>80 and math.dist(before["joints"],end["joints"])>.01,(moved,end)
    return dict(media="video" if video else "numeric",timing=timing,played=after,startup_ms=startup,
                continuous_steps=live_steps,continuous_changed_pixels=live_changed,pixel_steps=[0,target],
                enabled_pixels=[n0,n1],changed_robot_pixels=moved)


def comparison(browser,files,metadata,path):
    """Lay out two unaltered Chrome viewports and measured captions on a single 1080p page."""
    def image_url(data):
        return "data:image/png;base64,"+base64.b64encode(data).decode("ascii")

    def caption(size,lines):
        image=Image.new("RGB",size,"white")
        draw=ImageDraw.Draw(image)
        for y,points,text in lines:
            font=ImageFont.truetype("DejaVuSans.ttf",points)
            draw.text((20,y),text,fill="#162030",font=font)
        stream=io.BytesIO()
        image.save(stream,format="PNG")
        return image_url(stream.getvalue())

    doc=browser.new_page(viewport={"width":1920,"height":1080},device_scale_factor=1)
    try:
        doc.bring_to_front()
        heading="SafeTraj-SQL  /  Wine Bottle on Rack  /  Entry into a keep-out zone"
        head=caption((1920,64),[(15,25,heading)])
        panels=[]
        for image,row,title in zip(files,metadata,("Before entry","First sample inside"),strict=True):
            xyz=row["xyz"].split(", ")
            lines=[(83,22,title),(148,26,f"Step {row['step']}"),(196,19,row["label"]),
                   (256,17,"Recorded tool point"),*((290+i*35,18,a+"   "+v+" m") for i,(a,v) in enumerate(zip("XYZ",xyz,strict=True)))]
            side=caption((292,506),lines)
            panels.append(f'<section><img class="scene" alt="Recorded viewport" src="{image_url(image)}"><img alt="{html.escape(title)} at step {row["step"]}" src="{side}"></section>')
        css=("*{box-sizing:border-box}html,body{height:100%;width:100%;margin:0}body{display:grid;grid-template-rows:64px repeat(2,minmax(0,1fr))}"
             "section{display:grid;min-height:0;grid-template:minmax(0,1fr)/minmax(0,1fr) 292px;border-top:1px solid #ccd2d7}"
             "img{display:block;min-width:0;min-height:0;width:100%;height:100%;object-fit:contain}.scene{background:#f4f5f7}")
        doc.set_content(f'<!doctype html><html lang="en"><head><meta charset="utf-8"><style>{css}</style></head><body><img alt="{heading}" src="{head}">'+''.join(panels)+'</body></html>')
        doc.evaluate("()=>Promise.all([...document.images].map(i=>i.decode()))")
        settle(doc)
        dims=doc.evaluate("()=>[document.documentElement.scrollWidth, document.documentElement.scrollHeight]")
        assert dims==[1920,1080],dims
        doc.screenshot(path=str(path))
        with Image.open(path) as picture:
            assert picture.size==(1920,1080)
            for box in ((2,2,1918,59),(1640,75,1918,557),(1640,584,1918,1069)):
                dark=sum(picture.crop(box).convert("L").histogram()[:150])
                assert dark>150,f"Caption did not reach the screenshot: {box}, {dark} pixels"
    finally:doc.close()


def retake_entry(page,browser,url,out,previous,report):
    assert previous["status"]=="passed" and report["inventory_sha256"]==previous["inventory_sha256"]
    b=page.get_by_test_id
    response=after_query(page,lambda:page.goto(url+"/?lang=en",wait_until="domcontentloaded"));wait_counts(page,response)
    for idx in (1,2):
        response=after_query(page,b("zone-enabled").nth(idx).click);wait_counts(page,response)
    entry=previous["entry"]
    detail=pick_episode(page,url,entry["episode_id"])
    page.wait_for_function("""()=>{const c=document.querySelector('[data-testid=world-canvas]');return c?.dataset.robotState==='ready'&&c.dataset.modelState==='real'}""")
    views=[]
    for i,row in enumerate(entry["steps"]):
        step=row["step"];seek(page,step)
        state=sample(page,detail)
        assert (entry["zone_id"] in state["active_zones"])==(i==1)
        assert row["xyz"]==", ".join(f"{detail['frames'][step]['ee_'+a]:.4f}" for a in "xyz")
        assert page.locator(f'.vp-zone-name[data-zone-id={json.dumps(entry["zone_id"])}]').get_attribute("data-hit")==str(i==1).lower()
        views.append(page.locator(".vp-stage").screenshot())
    name="en_05_gripper_zone_entry.png"
    comparison(browser,views,entry["steps"],out/name)
    report["entry"]=entry
    report["screenshots"][name]={"bytes":(out/name).stat().st_size,"scroll":[1920,1080],
                                 "webgl":webgl(page),"caption_pixels_verified":True}


def run(page,browser,url,out,report):
    b=page.get_by_test_id
    def idle_cadence():
        return page.evaluate("""()=>new Promise(resolve=>{let n=0;const start=performance.now();
            function tick(t){n++;if(t-start<1050)requestAnimationFrame(tick);else resolve(1000*(n-1)/(t-start));}
            requestAnimationFrame(tick);})""")
    report["blank_page_raf_fps"]=idle_cadence()
    response=after_query(page,lambda:page.goto(url+"/?lang=zh",wait_until="domcontentloaded"))
    wait_counts(page,response)
    page.wait_for_function("""()=>{const c=document.querySelector('[data-testid=world-canvas]');return c?.dataset.robotState==='ready'&&c.dataset.robotVisible==='true'&&c.dataset.modelState==='real'&&document.querySelector('video')?.readyState>=2}""",timeout=65000)
    report["idle_workspace_raf_fps"]=idle_cadence()
    snapshot(page,out,"zh_01_panda_workbench.png",report,"zh")
    b("lang-en").click()
    response=after_query(page,b("strategy-summary_pruned").click)
    assert response["query_meta"]["strategy"]=="summary_pruned"
    report["default_strategy_sql_ms"]=response["query_meta"]["strategy_sql_ms"]
    f=wait_counts(page,response);assert (f["S"],f["H"],f["fp_eliminated_count"])==(19,17,15)
    tabs=b("tab-S").locator("..").evaluate("""e=>[...e.querySelectorAll('button')].map(b=>{const r=document.createRange();
      r.selectNodeContents(b.firstChild);const a=r.getBoundingClientRect(),v=b.querySelector('.mono').getBoundingClientRect();
      return {label:b.firstChild.textContent.trim(),one_line:r.getClientRects().length===1&&Math.abs(a.y+a.height/2-v.y-v.height/2)<3&&b.scrollWidth<=b.clientWidth+1}})""")
    assert all(t["one_line"] for t in tabs) and [x["label"] for x in tabs]==["Pass S","Hit H","Unk U","All E"],tabs
    report["tabs"]=tabs
    snapshot(page,out,"en_01_default_workbench.png",report,"en")
    for k in (1,2):response=after_query(page,b("zone-enabled").nth(k).click);wait_counts(page,response)
    f=response["funnel"];assert (f["S"],f["H"])==(6,30)
    zones={z["zone_id"]:z for z in response["rule_snapshot"]["zones"]};chosen=None
    for row in sorted(response["partitions"]["violating"],key=lambda x:(not x["has_video"],-len(x["zone_ids"]))):
        if not row["has_video"]:continue
        detail=page.request.get(url+"/api/episode/"+row["episode_id"]).json()
        for interval in row["intervals"]:
            k=interval["start_step"];zone=zones.get(interval["zone_id"])
            if not zone or zone["type"]!="keep_out":continue
            z=zone["bounds"]
            if k<1:continue
            prev,cur=detail["frames"][k-1:k+1]
            inside=lambda fr,margin:all(z[a+"_min"]+margin<=fr["ee_"+a]<=z[a+"_max"]-margin for a in "xyz")
            if inside(cur,.0008) and not inside(prev,-.0008):
                chosen=(row,detail,k,interval["zone_id"]);break
        if chosen:break
    if chosen is None:raise ValueError("No observable entry into a preset zone")
    row,detail,k,zid=chosen;pick_episode(page,url,row["episode_id"])
    report["video_playback"]=playback(page,detail,True)
    views=[];points=[]
    for step,in_zone in ((k-1,False),(k,True)):
        seek(page,step);actual=sample(page,detail)
        assert (zid in actual["active_zones"])==in_zone
        tag=page.locator(f".vp-zone-name[data-zone-id={json.dumps(zid)}]")
        assert tag.get_attribute("data-hit")==str(in_zone).lower()
        views.append(page.locator(".vp-stage").screenshot())
        points.append(dict(step=step,label=zid+(" · inside" if in_zone else " · outside"),
                           xyz=", ".join(f"{detail['frames'][step]['ee_'+a]:.4f}" for a in "xyz")))
    snapshot(page,out,"en_02_multi_zone_review.png",report,"en")
    comparison(browser,views,points,out/"en_05_gripper_zone_entry.png")
    report["entry"]={"episode_id":row["episode_id"],"zone_id":zid,"steps":points}
    report["screenshots"]["en_05_gripper_zone_entry.png"]={"bytes":(out/"en_05_gripper_zone_entry.png").stat().st_size,
          "scroll":[1920,1080],"source":"two unmodified viewport captures of adjacent recorded steps"}
    b("tab-E").click()
    row=next(r for r in response["partitions"]["violating"] if not r["has_video"])
    detail=pick_episode(page,url,row["episode_id"])
    report["numeric_playback"]=playback(page,detail,False)
    seek(page,row["intervals"][0]["start_step"])
    snapshot(page,out,"en_04_numeric_virtual_clock.png",report,"en")
    b("global-options").click()
    u=after_query(page,b("require-force").check);wait_counts(page,u)
    assert u["funnel"]["U"]==36
    b("sql-toggle").click();snapshot(page,out,"en_03_unknown_sql_drawer.png",report,"en")


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--release",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    p.add_argument("--entry-from",type=Path,help="Retake only the captioned entry from a previously verified playback report")
    a=p.parse_args();out=a.out.resolve();out.mkdir(parents=True,exist_ok=True)
    report={"errors":[],"screenshots":{},"job":os.getenv("SAFETRAJ_RUN_ID"),"status":"running",
            "inventory_sha256":json.loads((a.release/"build_report.json").read_text(encoding="utf-8"))["inventory_sha256"]}
    try:
        with tempfile.TemporaryDirectory() as td:
            scratch=Path(td)
            with http_service(a.release.resolve(),scratch) as client,sync_playwright() as pw,chrome(pw,scratch,report) as browser:
                page=browser.new_page(viewport={"width":1920,"height":1080},device_scale_factor=1)
                page.bring_to_front()
                session=browser.new_browser_cdp_session()
                page.set_default_timeout(45000)
                page.on("crash",lambda *_:report["errors"].append("renderer crashed"))
                page.on("pageerror",lambda e:report["errors"].append(str(e)))
                page.on("console",lambda m:report["errors"].append(m.text) if m.type=="error" else None)
                page.on("response",lambda r:report["errors"].append(f"{r.status} {r.url}") if r.status>=400 else None)
                report["browser"]=browser.version
                try:
                    url=str(client.base_url).rstrip("/")
                    if a.entry_from:retake_entry(page,browser,url,out,json.loads(a.entry_from.read_text(encoding="utf-8")),report)
                    else:run(page,browser,url,out,report)
                    ids=[x["id"] for x in session.send("SystemInfo.getProcessInfo")["processInfo"] if x["type"].lower()=="gpu"]
                    if ids and Path("/proc").is_dir():
                        tasks=Path("/proc")/str(ids[0])/"task"
                        names=[f.read_text(encoding="utf-8").strip() for f in tasks.glob("*/comm") if f.is_file()]
                        report["gpu_process_threads"]={name:names.count(name) for name in sorted(set(names))}

                except BaseException:
                    try:
                        report["failure_state"]=page.locator("body").evaluate("""b=>({url:location.href,text:b.innerText.slice(0,1800),canvas:{...document.querySelector('[data-testid=world-canvas]')?.dataset},media:document.querySelector('video')?.readyState})""")
                    except Exception:pass
                    if (scratch/"chrome.log").exists():shutil.copy2(scratch/"chrome.log",out/"chrome-failure.log")
                    try:page.screenshot(path=str(out/"failure.png"),timeout=3000)
                    except Exception:pass
                    raise
        if report["errors"]:raise RuntimeError(report["errors"])
        report["status"]="passed"
    except BaseException as exc:report.update(status="failed",error=str(exc));raise
    finally:(out/"browser.json").write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
