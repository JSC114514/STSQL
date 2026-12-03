"""Exercise the public workbench in software-rendered Chrome and capture the four paper views."""
import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.parse import unquote, urlsplit

from PIL import Image, ImageChops, ImageStat
from playwright.sync_api import expect, sync_playwright

from check_stage35_browser import chrome, settle
from verify_stage1 import http_service
from safetraj.ingest import ffmpeg_path


# Read rendered copy and accessible control strings. Include text in the scrollable
# inspector/manifest, plus all choices in selects, but exclude application source.
INSPECT = r"""lang => {
  const selectors = '[title],[aria-label],[placeholder],[alt],input,option';
  const strings = [document.title, document.body.innerText];
  for (const el of document.querySelectorAll(selectors)) {
    for (const attr of ['title','aria-label','placeholder','alt'])
      if (el.hasAttribute(attr)) strings.push(el.getAttribute(attr));
    if (el.tagName === 'INPUT' && el.type==='text') strings.push(el.value);
    if (el.tagName === 'OPTION') strings.push(el.textContent);
  }
  const source = strings.filter(Boolean).join('\n');
  const wrong = lang === 'en' ? /\p{Script=Han}/gu : /\u67d0/gu;
  const effects = [];
  for (const el of document.querySelectorAll('body *')) {
    for (const pseudo of [null, '::before','::after']) {
      const st=getComputedStyle(el,pseudo);
      if (pseudo && ['none','normal'].includes(st.content)) continue;
      if (/gradient\(/i.test(st.backgroundImage) ||
          (st.backdropFilter && st.backdropFilter !== 'none'))
        effects.push(el.tagName + '.' + el.className);
    }
  }
  const scroll=document.scrollingElement;
  return {language: document.documentElement.lang, scroll: [scroll.scrollWidth,scroll.scrollHeight],
    viewport:[innerWidth,innerHeight], client:[scroll.clientWidth,scroll.clientHeight],
    language_errors:[...source.matchAll(wrong)].slice(0,8).map(m => source.slice(Math.max(0,m.index-15),m.index+32)),
    emoji:source.match(/\p{Extended_Pictographic}/gu)||[], effects};
}"""

READY_SCRIPT = """() => {
 document.addEventListener('safetraj:modelready',evt => {
   const canvas=document.querySelector('[data-testid=world-canvas]');
   if (!canvas) return;
   window.tabletopPaints.push({task:evt.detail.taskId, uuid:canvas.dataset.modelUuid,
     source:canvas.dataset.modelCache, paint_ms:+canvas.dataset.modelPaintMs,
     attach_ms:+canvas.dataset.modelAttachMs, at:performance.now()});
 });
 window.tabletopPaints=[];
}"""


def check_page(page, lang):
    settle(page)
    scanned = page.evaluate(INSPECT, lang)
    assert scanned["language"].startswith(lang) and scanned["scroll"] == scanned["client"] == scanned["viewport"] == [1920,1080], scanned
    assert not any(scanned[key] for key in ("language_errors","emoji","effects")), scanned
    # Reading the WebGL error flag also detects problems that never reach console.error.
    webgl = page.get_by_test_id("world-canvas").evaluate("""c=>{
      const gl=c.getContext('webgl2');
      const info=gl.getExtension('WEBGL_debug_renderer_info');
      return {error:gl.getError(), lost:gl.isContextLost(),
        renderer:info ? gl.getParameter(info.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER)};
    }""")
    assert not webgl["lost"] and webgl["error"] == 0 and "SwiftShader" in webgl["renderer"], webgl
    return {**scanned, "webgl":webgl}


def decoded_frame(page, release):
    video=page.locator('video')
    path=urlsplit(video.evaluate('v=>v.currentSrc')).path
    step=int(page.get_by_test_id('world-canvas').get_attribute('data-step'))
    assert path.startswith('/media/') and path.count('/')==2
    assert int(page.get_by_test_id('chart-cursor').get_attribute('data-step'))==step
    assert int(page.get_by_test_id('world-canvas').get_attribute('data-robot-step'))==step
    source=release/'media'/Path(unquote(path)).name
    frame=subprocess.check_output([str(ffmpeg_path()), '-loglevel','error','-threads','1','-i',str(source),
        '-vf',f'select=eq(n\\,{step})','-frames:v','1','-f','image2pipe','-vcodec','png','-threads','1','-'])
    return Image.open(io.BytesIO(frame)).convert('RGB'),step,video.bounding_box()


def camera_errors(screen, reference, bounds):
    # Compare each camera separately, away from the two overlaid camera labels.
    x,y,w,h=(bounds[k] for k in ('x','y','width','height'))
    crop=screen.crop(tuple(round(v) for v in (x,y,x+w,y+h))).convert('RGB')
    def view(im, camera):
        w,h=im.size
        return im.crop((round((.02+.5*camera)*w),round(.16*h),
                        round((.48+.5*camera)*w),round(.94*h))).resize((110,90),Image.Resampling.BOX)
    errors=[]
    for cam in (0,1):
        diff=ImageChops.difference(view(crop,cam),view(reference,cam))
        errors.append(round(sum(ImageStat.Stat(diff).mean)/3,3))
    return errors


def capture(page, out, name, report, release=None):
    checked = check_page(page, "en")
    path = out / name
    # currentTime and seeked can update before the new surface is composited into a screenshot.
    # Commit the actual screenshot only after both views agree with the independent decoder.
    reference=decoded_frame(page,release) if release else None
    deadline=time.monotonic()+10
    while True:
        raw=page.screenshot(animations="disabled", full_page=False)
        if not reference:
            break
        frame,step,bounds=reference
        with Image.open(io.BytesIO(raw)) as screen:
            errors=camera_errors(screen,frame,bounds)
        if max(errors)<=5:
            checked["video_frame_check"]={"source_step":step,"mae_rgb_0_255_front_wrist":errors,"limit_per_view":5}
            break
        if time.monotonic()>deadline:
            (out/('diagnostic-'+name)).write_bytes(raw)
            checked["media_state"]=page.locator('video').evaluate("""v=>({time:v.currentTime,seeking:v.seeking,
                ready:v.readyState,url:v.currentSrc,paused:v.paused,overlay:v.nextElementSibling?.hidden})""")
            report["failed_frame"]={**checked,"step":step,"mae":errors}
            raise AssertionError((name,step,errors,"Rendered video disagrees with source MP4"))
        settle(page)
    path.write_bytes(raw)
    with Image.open(path) as shot:
        assert shot.size == (1920,1080)
        shot.verify()
    report["screenshots"][name] = {**checked,"sha256":hashlib.sha256(path.read_bytes()).hexdigest(),"bytes":path.stat().st_size}


def scene(page, index, lang="en"):
    b = page.get_by_test_id
    b(f"scene-{index}").click()
    expected = [(17,0,19), (17,19,0), (0,17,19)][index-1]
    for label, n in zip("HUS", expected):
        expect(b("verdict-"+label)).to_have_text(re.compile(r"(?<![0-9])"+str(n)+r"(?![0-9])"),timeout=25000)
    verdict = "H" if index < 3 else "S"
    selected = page.locator('[data-testid="episode-row"][aria-selected=true]')
    expect(selected).to_have_attribute("data-verdict",verdict)
    if index < 3:
        expect(selected).to_contain_text(re.compile(r"0?1\s*/\s*0?21"))
    if lang == "en":
        for term in ("Review H","Unknown U","Pass S"):
            expect(b("verdict-banner")).to_contain_text(term)
    text = b("clause-strip")
    expect(text).to_be_visible()
    if lang=="en":
        expect(text).to_contain_text(re.compile(r"\b"+("T" if index < 3 else "F")+r"\b"))
        expect(text).to_contain_text("Review H" if index<3 else "Pass S")
    if index==1:
        expect(b("p2-recovery")).not_to_be_visible()
    else:
        expect(text).to_contain_text("OR" if index==2 else "AND")
        expect(text).to_contain_text("contact_force")
        expect(text).to_contain_text("?")
        badge=b("p2-recovery")
        expect(badge).to_contain_text("0/36/0")
        if lang=="en":
            expect(badge).to_contain_text("+17 confirmed hits" if index==2 else "+19 confirmed passes")
    page.wait_for_function("""()=>{const c=document.querySelector('[data-testid=world-canvas]');return c?.dataset.modelState==='real' && c.dataset.robotVisible==='true' && c.dataset.modelTask.startsWith('37a511c6')}""")
    if index < 3:
        # The scene button itself must seek to a hit. Do not move the playback position in the test.
        page.wait_for_function("""()=>{
          const c=document.querySelector('[data-testid=world-canvas]'), v=document.querySelector('video');
          const n=Number(c?.dataset.step), hit=[...document.querySelectorAll('[data-testid=hit-interval]')].some(i=>Number(i.dataset.start)<=n&&n<=Number(i.dataset.end));
          return hit && Number(c.dataset.robotStep)===n && v?.readyState>=2 && !v.seeking && Math.abs(v.currentTime-n/20)<.055;
        }""",timeout=30000)
    return {"queue":dict(zip("HUS",expected)), "episode_id":selected.get_attribute("data-id"),
            "step":b("world-canvas").get_attribute("data-step"),"banner":b("verdict-banner").inner_text(),
            "clause_strip":text.inner_text(), "badge":b("p2-recovery").inner_text() if index>1 else None}


def cache_check(page, requests):
    b=page.get_by_test_id
    goldens=["8959d2a3","2d112bee","9f1272e8"]
    page.wait_for_function("""ids=>ids.every(id=>performance.getEntriesByType('resource').some(
      r=>r.name.includes('/'+id)&&r.name.includes('/model.glb')))""",arg=goldens,timeout=45000)
    first=page.evaluate("window.tabletopPaints.find(e=>e.task.startsWith('37a511c6'))")
    assert first and first["source"]=="cold" and first["uuid"],first
    select=b("task-select")
    original=select.input_value()
    options=select.locator("option").evaluate_all("opts=>opts.map(o=>o.value)")
    other=next(k for k in options if "8959d2a3" in k)
    def count(prefix):
        return sum(1 for url in requests if "/"+prefix in urlsplit(url).path)
    before=count("37a511c6")
    assert before==1,requests
    def switch(value,prefix):
        seen=page.evaluate("window.tabletopPaints.length")
        select.evaluate("""e=>e.addEventListener('change',()=>window.taskChangedAt=performance.now(),
                         {once:true,capture:true})""")
        select.select_option(value)
        page.wait_for_function("([n,p])=>window.tabletopPaints.slice(n).some(e=>e.task.startsWith(p))",arg=[seen,prefix])
        return page.evaluate("""([n,p])=>{
          const painted=window.tabletopPaints.slice(n).find(e=>e.task.startsWith(p));
          return {...painted, selection_to_static_render_ms:painted.at-window.taskChangedAt};
        }""",[seen,prefix])
    prefetched=switch(other,goldens[0])
    revisited=switch(original,"37a511c6")
    assert prefetched["source"]=="memory" and count(goldens[0])==1,prefetched
    assert revisited["source"]=="memory" and revisited["uuid"]==first["uuid"] and count("37a511c6")==before,(first,revisited,requests)
    # Pair the same task and the same input event for a cold visit and a subsequent memory hit.
    # Use a task outside the four guides so idle preloading cannot warm the cold arm.
    fresh=next(value for value in options if re.fullmatch(r"[a-f0-9]{20}",value)
               and not any(value.startswith(k) for k in [*goldens,"37a511c6"]))
    assert count(fresh)==0
    cold=switch(fresh,fresh)
    switch(original,"37a511c6")
    warm=switch(fresh,fresh)
    assert cold["source"]=="cold" and warm["source"]=="memory" and cold["uuid"]==warm["uuid"] and count(fresh)==1
    return {"first":first,"cached":revisited,"prefetched_switch":prefetched,"return_glb_requests":count("37a511c6")-before,
            "paired_task_switch":{"cold":cold,"memory":warm,"total_glb_requests":count(fresh)},
            "prefetch_request_counts":{k:count(k) for k in goldens}}


def verify(page,url,out,report,requests,release):
    b=page.get_by_test_id
    page.goto(url+"/?lang=en",wait_until="domcontentloaded")
    scenes=report["scenes"]={}
    names=["en_s1_p1_process_evidence.png","en_s2_p2_or_recovery.png","en_s3_p2_and_clearing.png"]
    for index,name in enumerate(names,1):
        scenes[index]=scene(page,index)
        if index==3:
            b("sql-toggle").click()
            expect(b("sql-code")).to_contain_text("AND")
        else:
            expect(b("sql-code")).not_to_be_visible()
            expect(b("strategy-summary_pruned")).not_to_be_visible()
        capture(page,out,name,report,release)
    b("sql-toggle").click()
    selected=scene(page,2)["episode_id"]
    with page.expect_response(lambda r:r.request.method=="POST" and r.url.endswith("/api/curation/decisions")) as saved:
        b("decision-keep").click()
    assert saved.value.ok and any(row["episode_id"]==selected and row["is_override"] for row in saved.value.json()["decisions"])
    b("export-open").click()
    preview=b("manifest-preview")
    expect(preview).to_contain_text("clause_results")
    expect(preview).to_contain_text("safetraj-reference-curation/v3")
    sample=json.loads(preview.inner_text())
    assert sample["is_override"] and [c["status"] for c in sample["clause_results"]]==["T","?"]
    assert preview.evaluate("p=>p.scrollHeight<=p.clientHeight+1 && p.scrollWidth<=p.clientWidth+1")
    capture(page,out,"en_s4_curation_export.png",report)
    with page.expect_download() as dl:
        b("manifest-download").click()
    manifest_file=out/"downloaded-manifest.json"
    dl.value.save_as(str(manifest_file))
    manifest=json.loads(manifest_file.read_text(encoding="utf-8"))
    assert manifest["schema_version"]=="safetraj-reference-curation/v3" and manifest["combinator"]=="OR"
    assert {k:manifest["naive_baseline_summary"][k] for k in "HUS"}==dict(H=0,U=36,S=0)
    assert manifest["p2_recovery"]["recovered_hits"]==17 and len(manifest["decisions"])==36
    row=next(d for d in manifest["decisions"] if d["episode_id"]==selected)
    assert row["is_override"] is True and row["human_decision"]=="keep" and row["rule_verdict"]=="H"
    assert all(len(d["clause_results"])==2 for d in manifest["decisions"])
    assert {c["status"] for c in row["clause_results"]}=={"T","?"}
    assert all(d["human_decision"]=="pending" for d in manifest["decisions"] if d["rule_verdict"]=="U")
    report["download"]={"bytes":manifest_file.stat().st_size,"filename":dl.value.suggested_filename,
                        "sha256":hashlib.sha256(manifest_file.read_bytes()).hexdigest(),"override_episode":selected}
    page.keyboard.press("Escape")
    start=int(b("step-readout").get_attribute("data-step"))
    b("play-toggle").click()
    page.wait_for_function("s=>+document.querySelector('[data-testid=step-readout]').dataset.step>=s+3",arg=start)
    b("play-toggle").click()
    expect(b("play-toggle")).to_have_attribute("aria-pressed","false")
    report["playback"]={"start_step":start,"paused_at_step":int(b("step-readout").get_attribute("data-step"))}
    # Exercise secondary controls too: scan their copy with the drawer open.
    b("advanced-toggle").click()
    expect(b("strategy-summary_pruned")).to_be_visible()
    report["en_advanced"]=check_page(page,"en")
    b("advanced-toggle").click()
    report["cache"]=cache_check(page,requests)
    b("lang-zh").click()
    report["zh_scans"]=[]
    for index in range(1,4):
        scene(page,index,"zh")
        report["zh_scans"].append(check_page(page,"zh"))
    b("advanced-toggle").click()
    report["zh_scans"].append(check_page(page,"zh"))
    b("advanced-toggle").click()
    b("sql-toggle").click()
    report["zh_scans"].append(check_page(page,"zh"))
    b("sql-toggle").click()
    b("export-open").click()
    expect(b("manifest-preview")).to_contain_text("clause_results")
    report["zh_scans"].append(check_page(page,"zh"))


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--release",type=Path,required=True)
    parser.add_argument("--out",type=Path,required=True)
    args=parser.parse_args()
    out=args.out.resolve()
    out.mkdir(exist_ok=True,parents=True)
    report={"status":"running","job":os.getenv("SAFETRAJ_RUN_ID"),"errors":[],"screenshots":{}}
    requests=[]
    try:
        with tempfile.TemporaryDirectory() as directory:
            scratch=Path(directory)
            with http_service(args.release.resolve(),scratch) as client, sync_playwright() as pw, chrome(pw,scratch,report) as browser:
                report["browser"]=browser.version
                page=browser.new_page(viewport={"width":1920,"height":1080},device_scale_factor=1,accept_downloads=True)
                page.set_default_timeout(30000)
                page.add_init_script("("+READY_SCRIPT+")()")
                page.on("console",lambda m:report["errors"].append(m.text) if m.type=="error" or re.search(r'WebGL.*(?:INVALID_|CONTEXT_LOST|error)',m.text,re.I) else None)
                page.on("pageerror",lambda error:report["errors"].append(str(error)))
                page.on("crash",lambda *_:report["errors"].append("Renderer crashed"))
                page.on("response",lambda r:report["errors"].append(f"{r.status} {r.url}") if r.status>=400 else None)
                page.on("request",lambda r:requests.append(r.url) if urlsplit(r.url).path.endswith("/model.glb") else None)
                try:
                    verify(page,str(client.base_url).rstrip("/"),out,report,requests,args.release.resolve())
                except BaseException:
                    report["page_at_failure"]=page.locator("body").inner_text(timeout=3000)[:5000]
                    raise
        assert not report["errors"],report["errors"]
        report["status"]="passed"
    except BaseException as error:
        report.update(status="failed",error=repr(error))
        raise
    finally:
        report["tabletop_requests"]=requests
        (out/"browser.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")


if __name__=="__main__":
    main()
