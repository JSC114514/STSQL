"""生产工作台的 1920×1080 真实 Chrome 验收。请求、时钟、几何证据均来自实际服务。"""
import json
import math
import os
from pathlib import Path
import shutil
import tempfile
from urllib.parse import urlsplit

from check_stage3_locale import EN_SHOTS, english_screen, check_locale_controls
from PIL import Image
from playwright.sync_api import expect, sync_playwright

from check_stage2_interaction import (
    after_query, aligned, chip_seek, drag_selected_zone, need, numeric_flow, pick_episode, video_flow,
)


SHOTS = (
    "01_default_workbench.png", "02_multi_zone_violation_review.png",
    "03_unknown_and_sql_drawer.png", "04_numeric_only_virtual_clock.png",
)


def stage(report, label):
    report["stage"] = label
    print(f"[Stage 2] {label}", flush=True)


def wait_counts(page, result):
    f = result["funnel"]
    wanted = {f"stat-{k}":f[k] for k in ("E","S","H","U","S_fast","C")}
    wanted["stat-FP"] = f["fp_eliminated_count"]
    page.wait_for_function(r"""values=>Object.entries(values).every(([id,n])=>{
      const t=document.querySelector('[data-testid="'+id+'"]');
      const numbers=t?.textContent.replaceAll(',','').match(/\d+/g);
      return numbers && Number(numbers[numbers.length-1])===n;
    })""", arg=wanted)
    need(f["S"]+f["H"]+f["U"] == f["E"], "task conservation failed")
    return {k:f[k] for k in ("E","S","H","U","S_fast","C","hit_frames","fp_eliminated_count",
                             "review_frame_reduction_ratio")}


def layout(page):
    result=page.evaluate(r"""()=>{
      const doc=document.documentElement, body=document.body, box=id=>{
        const r=document.querySelector('[data-testid="'+id+'"]').getBoundingClientRect();
        return {x:r.x,y:r.y,width:r.width,height:r.height,right:r.right,bottom:r.bottom};
      };
      const all=[...body.querySelectorAll('*')].filter(n=>n.getClientRects().length);
      const gradients=[],blur=[],visibleEmoji=body.innerText.match(/\p{Extended_Pictographic}|\p{Regional_Indicator}/gu)||[];
      for(const n of all) {
        const s=getComputedStyle(n);
        if(s.backgroundImage.includes('gradient(')) gradients.push(n.tagName+'.'+n.className);
        if(s.backdropFilter && s.backdropFilter!=='none') blur.push(n.tagName+'.'+n.className);
      }
      return {client:[doc.clientWidth,doc.clientHeight], scroll:[doc.scrollWidth,doc.scrollHeight],
        toolbar:box('toolbar'), sidebar:box('console'), workspace:box('main-workspace'),
        canvas:box('world-canvas'), chart:box('motion-chart'), upper_panel:box('scene-viewport'),
        lower_panel:box('evidence-deck'), evidence_left:document.querySelector('.ed-media').getBoundingClientRect().toJSON(),
        evidence_right:document.querySelector('.ed-analysis').getBoundingClientRect().toJSON(),
        gradients, backdrop_filters:blur,
        visible_emoji:visibleEmoji,body_background:getComputedStyle(body).backgroundColor,
        transform_canvases:document.querySelectorAll('[data-testid=world-canvas]').length};
    }""")
    width,height=result["client"]
    need([width,height] == [1920,1080] and result["scroll"]==result["client"], f"page overflow: {result}")
    result["workspace_width_ratio"]=result["workspace"]["width"]/width
    result["upper_height_ratio"]=result["upper_panel"]["height"]/result["workspace"]["height"]
    result["lower_height_ratio"]=result["lower_panel"]["height"]/result["workspace"]["height"]
    left,right=(result[key]["width"] for key in ("evidence_left","evidence_right"))
    result["video_width_ratio"]=left/(left+right)
    need(result["workspace_width_ratio"]>=.75, f"primary workspace too small: {result}")
    need(abs(result["toolbar"]["height"]-44)<=1 and 280<=result["sidebar"]["width"]<=290,
         f"toolbar/sidebar size: {result}")
    need(.54<=result["upper_height_ratio"]<=.62 and .44<=result["video_width_ratio"]<=.52,
         f"unexpected scene/evidence hierarchy: {result}")
    need(not any(result[k] for k in ("gradients","backdrop_filters","visible_emoji")),f"unexpected visual styles: {result}")
    need(result["transform_canvases"]==1,"unexpected number of 3D workbenches")
    return result


def webgl(page):
    data=page.get_by_test_id("world-canvas").evaluate("""c=>{
      const gl=c.getContext('webgl2'), info=gl.getExtension('WEBGL_debug_renderer_info');
      return {renderer:gl.getParameter(info?.UNMASKED_RENDERER_WEBGL || gl.RENDERER),
        error:gl.getError(),lost:gl.isContextLost(),scene:c.dataset.modelState,task:c.dataset.modelTask};
    }""")
    need("swiftshader" in data["renderer"].lower() and data["error"]==0 and not data["lost"],str(data))
    return data


def shot(page, directory, index, report):
    english=report["language"]=="en"
    file=directory/(EN_SHOTS if english else SHOTS)[index]
    if english:
        english_screen(page,file.name,report)
    page.evaluate("()=>document.fonts.ready.then(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))))")
    page.screenshot(path=str(file),full_page=False,animations="disabled")
    with Image.open(file) as im:
        need(im.size==(1920,1080),f"wrong screenshot dimensions {im.size}")
    dimensions=layout(page)
    report["screenshots"][file.name]={"width":1920,"height":1080,"bytes":file.stat().st_size,
            "scroll":dimensions["scroll"],"workspace_width_ratio":dimensions["workspace_width_ratio"]}


def plan_drag(page, requests, selected):
    b=page.get_by_test_id
    b("xy-toggle").click()
    expect(b("xy-drawer")).to_be_visible()
    board=b("xy-board")
    old=b("xy-zone").get_attribute("data-bounds")
    rect=board.bounding_box()
    x,y=rect["x"]+rect["width"]*.25,rect["y"]+rect["height"]*.38
    before=len(requests)
    page.mouse.move(x,y)
    page.mouse.down()
    page.mouse.move(x+rect["width"]*.14,y+rect["height"]*.16,steps=5)
    page.wait_for_function("old=>document.querySelector('[data-testid=xy-zone]').dataset.bounds!==old",arg=old)
    preview=b("xy-zone").get_attribute("data-bounds")
    need(len(requests)==before,"2D preview committed a query during pointer move")
    reply=after_query(page,page.mouse.up)
    page.wait_for_timeout(250)
    need(len(requests)==before+1, "2D drag must commit once")
    bounds=next(z["bounds"] for z in reply["rule_snapshot"]["zones"] if z["zone_id"]==selected)
    written=[bounds[k] for k in ("x_min","x_max","y_min","y_max")]
    read=[float(v) for v in b("xy-zone").get_attribute("data-bounds").split(",")]
    need(all(abs(a-c)<.0011 for a,c in zip(written,read,strict=True)),"2D/3D query bounds mismatch")
    b("xy-toggle").click()
    return {"before":old,"preview":preview,"committed":written,"queries":1}


def actual_crossing(page, base, result):
    """优先取当前任务已有的真实穿越；必要时以实测相邻两点设置一面 2 mm 薄墙。"""
    b=page.get_by_test_id
    def crossings(reply):
        return [row for row in reply["partitions"]["violating"] if
                any(i["match_kind"]=="segment_crossing" for i in row["intervals"])]
    candidates=crossings(result)
    if candidates:
        row=min(candidates,key=lambda r:not r["has_video"])
        b("tab-H").click()
        detail=pick_episode(page,base,row["episode_id"])
        return result,detail,{"source":"current rule","episode_id":row["episode_id"]}

    row=next(r for r in result["partitions"]["violating"] if r["has_video"])
    b("tab-H").click()
    detail=pick_episode(page,base,row["episode_id"])
    frames=detail["frames"]
    axes=("x","y","z")
    choices=((abs(frames[i]["ee_"+a]-frames[i-1]["ee_"+a]),i,a)
             for i in range(1,len(frames)) for a in axes)
    distance,step,axis=max(choices)
    need(distance>.004,f"no usable thin-wall crossing in {row['episode_id']}")
    prev,cur=frames[step-1],frames[step]
    desired={}
    for a in axes:
        low,high=sorted((prev["ee_"+a],cur["ee_"+a]))
        if a==axis:
            center=round((low+high)/2,3)
            desired[a]=(round(center-.001,3),round(center+.001,3))
            need(low<desired[a][0]<=desired[a][1]<high,"thin-wall endpoints must be strictly outside")
        else:
            desired[a]=(math.floor((low-.005)*1000)/1000,math.ceil((high+.005)*1000)/1000)
    result=after_query(page,b("add-keep").click)
    before={z["zone_id"] for z in result["rule_snapshot"]["zones"]}
    zid=page.get_by_test_id("world-canvas").get_attribute("data-selected-zone")
    need(zid in before,"new zone should own the transform")
    for a in axes:
        low,high=desired[a]
        current_high=float(b(f"zone-{a}_max").input_value())
        ordered=(("max",high),("min",low)) if low>=current_high else (("min",low),("max",high))
        for side,value in ordered:
            field=b(f"zone-{a}_{side}")
            if abs(float(field.input_value())-value)<.000001:
                continue
            def enter():
                field.fill(str(value))
                field.press("Tab")
            result=after_query(page,enter)
    intervals=next(r["intervals"] for r in result["partitions"]["violating"] if r["episode_id"]==row["episode_id"])
    need(any(i["zone_id"]==zid and i["match_kind"]=="segment_crossing" and
             i["start_step"]<=step<=i["end_step"] for i in intervals),f"no expected thin-wall evidence: {desired}")
    detail=pick_episode(page,base,row["episode_id"])
    return result,detail,{"source":"2 mm box drawn via six input fields","axis":axis,"bounds":desired,
                          "episode_id":row["episode_id"],"steps":[step-1,step]}


def run_flows(page, url, directory, report):
    b=page.get_by_test_id
    requests=[]
    page.on("request",lambda r: requests.append(r.post_data_json) if
            r.method=="POST" and urlsplit(r.url).path=="/api/query" else None)
    stage(report,"默认预设、布局与真实 GLB")
    with page.expect_response(lambda r:r.request.method=="POST" and urlsplit(r.url).path=="/api/query") as initial_event:
        page.goto(url+"/?lang="+report["language"],wait_until="domcontentloaded")
    result=initial_event.value.json()
    require_scope=result["scope"]
    need(require_scope["suite"]=="goal" and require_scope["task_id"].startswith("37a511c6"),str(require_scope))
    zones=requests[0]["zones"]
    need([z["enabled"] for z in zones]==[True,False,False] and
         result["query_meta"]["strategy"]=="full_scan" and result["query_meta"]["geometry_mode"]=="point",
         "default scoped rule must start with the first of three recommended boxes only")
    first=wait_counts(page,result)
    need((first["S"],first["H"],first["fp_eliminated_count"])==(19,17,15),str(first))
    report["golden"]=[first]
    # Accept the initial screen only after SwiftShader has rendered the GLB and the video can play.
    page.wait_for_function("""()=>document.querySelector('[data-testid=world-canvas]')?.dataset.modelState==='real'
      && document.querySelector('[data-testid=episode-video]')?.readyState>=2""",timeout=60000)
    expect(b("zone-row")).to_have_count(3,timeout=30000)
    expect(b("world-canvas")).to_have_attribute("data-zone-count","1")
    expect(b("world-canvas")).to_have_attribute("data-reference-count","0")
    expect(b("sql-drawer")).not_to_be_visible()
    expect(b("xy-drawer")).not_to_be_visible()
    report["layout"]=layout(page)
    report["webgl_default"]=webgl(page)
    expect(b("review-summary")).to_contain_text("0/36")
    if report["language"]=="en":
        expect(b("review-summary")).to_contain_text("S 19")
    shot(page,directory,0,report)
    b("tab-S").click()
    b("filter-fp").click()
    expect(b("episode-row")).to_have_count(15)
    displayed=set(b("episode-row").evaluate_all("rows=>rows.map(r=>r.dataset.id)"))
    need(displayed==set(result["false_positives"]), "FP filter differs from query evidence")
    b("filter-video").click()
    expected_video={r["episode_id"] for r in result["partitions"]["compliant"] if r["has_video"]}&displayed
    expect(b("episode-row")).to_have_count(len(expected_video))
    need(set(b("episode-row").evaluate_all("rows=>rows.map(r=>r.dataset.id)"))==expected_video,
         "video and FP filters must intersect")
    b("filter-video").click()
    b("filter-fp").click()
    b("tab-H").click()
    report["filters"]={"FP":len(displayed),"FP_with_video":len(expected_video)}

    stage(report,"依次点亮推荐框、查看多框违规证据")
    for index,answer in ((1,(8,28)),(2,(6,30))):
        row=page.locator('[data-testid="zone-row"][data-zone-id='+json.dumps(zones[index]["zone_id"])+']')
        result=after_query(page,row.get_by_test_id("zone-enabled").click)
        f=wait_counts(page,result)
        need((f["S"],f["H"])==answer and f["U"]==0,str(f))
        report["golden"].append(f)
    b("tab-H").click()
    eligible=[r for r in result["partitions"]["violating"] if r["has_video"]]
    need(eligible,"expected video-backed hits for wine bottle preset")
    # 优先取有两个以上命中框的真实轨迹，截图中保留多框归因。
    selected=max(eligible,key=lambda r: (min(2,len(r["zone_ids"])),len(r["intervals"])>1))
    detail=pick_episode(page,url,selected["episode_id"])
    report["point_seek"]=chip_seek(page,detail)
    shot(page,directory,1,report)

    stage(report,"单一手柄、框上限、参考线以及双时钟")
    result=after_query(page,b("add-speed").click)
    ids={z["zone_id"] for z in zones}
    fourth=next(z for z in result["rule_snapshot"]["zones"] if z["zone_id"] not in ids)
    need(fourth["type"]=="speed_zone" and fourth["enabled"],"fourth box must be a speed zone")
    expect(b("world-canvas")).to_have_attribute("data-zone-count","4")
    result,report["gizmo"]=drag_selected_zone(page,requests)
    report["xy_drag"]=plan_drag(page,requests,fourth["zone_id"])
    # 加第五框时两个增加按钮同时锁定；删掉后恢复到四框。
    after_query(page,b("add-keep").click)
    expect(b("zone-row")).to_have_count(5)
    expect(b("add-keep")).to_be_disabled()
    expect(b("add-speed")).to_be_disabled()
    fifth=b("zone-row").last
    result=after_query(page,fifth.get_by_test_id("zone-remove").click)
    expect(b("zone-row")).to_have_count(4)
    b("reference-toggle").click()
    page.wait_for_function("()=>Number(document.querySelector('[data-testid=world-canvas]').dataset.referenceCount)>0")
    references=int(b("world-canvas").get_attribute("data-reference-count"))
    need(1<=references<=8, f"{references} references displayed")
    expect(b("world-canvas")).to_have_attribute("data-reference-draws","1")
    b("reference-toggle").click()
    expect(b("world-canvas")).to_have_attribute("data-reference-count","0")
    report["references"]={"default":0,"enabled":references,"disabled":0,"zone_limit":5}
    fourth_row=page.locator('[data-testid="zone-row"][data-zone-id='+json.dumps(fourth["zone_id"])+']')
    result,report["video_clock"]=video_flow(page,fourth_row.get_by_test_id("zone-enabled").click,requests)

    stage(report,"数值轨迹的虚拟 20 fps 及实时遥测")
    b("tab-E").click()
    without=[r for group in result["partitions"].values() for r in group if not r["has_video"]]
    # 选择有命中证据的数值轨迹，保证该证据面板和曲线也可用。
    numeric=min(without,key=lambda r:r["rule_verdict"]!="H")
    pick_episode(page,url,numeric["episode_id"])
    report["numeric_clock"]=numeric_flow(page)
    report["numeric_clock"]["episode_id"]=numeric["episode_id"]
    captured_from=aligned(page,video=False)
    b("play-toggle").click()
    aligned(page,minimum=captured_from["step"]+2,video=False)
    shot(page,directory,3,report)
    b("play-toggle").click()
    report["numeric_clock"]["playing_when_captured"]=True

    stage(report,"缺接触力的 U 分区、声明式 SQL 与两策略")
    b("global-options").click()
    result=after_query(page,b("require-force").check)
    unknown=wait_counts(page,result)
    need((unknown["S"],unknown["H"],unknown["U"])==(0,0,36) and all(
         "contact_force" in r["missing_signals"] for r in result["partitions"]["unknown"]),"missing-signal partition")
    b("tab-U").click()
    expect(b("episode-row")).to_have_count(36)
    b("sql-toggle").click()
    expect(b("sql-drawer")).to_be_visible()
    sql=b("sql-code").inner_text()
    need("contact_force" in sql and "'U'" in sql,sql[:500])
    before=len(requests)
    with page.expect_response(lambda r:r.request.method=="POST" and
                              urlsplit(r.url).path=="/api/query" and
                              r.request.post_data_json.get("strategy")=="summary_pruned") as compared:
        b("compare-strategy").click()
    expect(b("strategy-comparison")).to_be_visible()
    comparison=b("strategy-comparison").inner_text()
    need(compared.value.ok and any(q.get("strategy")=="summary_pruned" for q in requests[before:]),
         "comparison did not execute the other strategy")
    report["missing_force"]={**unknown,"missing_signals":result["query_meta"]["missing_signals"],
                             "comparison":comparison}
    shot(page,directory,2,report)
    b("sql-toggle").click()
    result=after_query(page,b("require-force").uncheck)
    wait_counts(page,result)
    old_parts=result["partitions"]
    limits=after_query(page,b("global-max_jerk").check)
    need(limits["rule_snapshot"]["global_constraints"]["max_jerk"] is not None and
         "jerk" in limits["query_meta"]["required_signals"],"global jerk not in the executed query")
    result=after_query(page,b("global-max_jerk").uncheck)
    need(result["partitions"]==old_parts,"disabling the global jerk limit failed to restore the partitions")
    report["global_jerk"]={"max":limits["rule_snapshot"]["global_constraints"]["max_jerk"],
                           "H":limits["funnel"]["H"],"restored":True}
    before_l2=result["funnel"]
    with_l2=after_query(page,b("l2-toggle").check)
    l2=with_l2["l2_candidates"]
    need(all(with_l2["funnel"][k]==before_l2[k] for k in ("S","H","U")), "L2 changed automatic verdicts")
    if l2:
        target=l2[0]
        b("tab-E").click()
        evidence=pick_episode(page,url,target["episode_id"])
        chip=b("l2-chip").first
        chip.click()
        aligned(page,exact=target["step"],video=bool(evidence["video_url"]))
    result=after_query(page,b("l2-toggle").uncheck)
    report["l2_review"]={"candidates":len(l2),"automatic_verdicts_unchanged":True}

    stage(report,"同任务薄墙线段、人工覆判与实际下载")
    b("tab-H").click()
    result=after_query(page,b("geometry-segment").click)
    result,detail,wall=actual_crossing(page,url,result)
    report["thin_wall"]={**wall,"seek":chip_seek(page,detail,crossing=True)}
    # 先按当前版本采纳整任务，再覆盖其中一条 H，以验证审核历史和人工保留率。
    with page.expect_response(lambda r:urlsplit(r.url).path=="/api/curation/adopt" and r.request.method=="POST") as adopted:
        b("adopt-rules").click()
    need(adopted.value.ok, f"bulk adopt {adopted.value.status}")
    note="Retain after reviewing the recorded evidence." if report["language"]=="en" else "人工复核后保留该示范"
    b("decision-note").fill(note)
    with page.expect_response(lambda r:urlsplit(r.url).path=="/api/curation/decisions" and r.request.method=="POST") as saved:
        b("decide-keep").click()
    need(saved.value.ok,f"manual decision {saved.value.status}")
    expect(b("override-badge")).to_be_visible()
    b("history-button").click()
    expect(b("history-modal")).to_be_visible()
    expect(b("history-modal")).to_contain_text(note)
    if report["language"]=="en": english_screen(page,"decision history",report)
    b("history-modal").get_by_test_id("modal-close").click()
    b("sql-toggle").click()
    expect(b("sql-code")).to_contain_text("SEGMENT")
    b("sql-toggle").click()
    b("export-open").click()
    expect(b("export-modal")).to_be_visible()
    expect(b("manifest-preview")).to_contain_text("rule_version_hash")
    if report["language"]=="en":
        english_screen(page,"export manifest",report)
        expect(b("review-summary")).to_contain_text("7/36")
    with page.expect_download() as download:
        b("manifest-download").click()
    out=directory/"checked-manifest.json"
    download.value.save_as(out)
    manifest=json.loads(out.read_text(encoding="utf-8"))
    record=next(r for r in manifest["decisions"] if r["episode_id"]==detail["episode_id"])
    need(record["rule_verdict"]=="H" and record["human_decision"]=="keep" and record["is_override"]
         and record["note"]==note and record["evidence_intervals"] and
         record["rule_version_hash"] in manifest["rule_snapshots"],"download lost the bound human override")
    need(record["rule_version_hash"]==result["query_meta"]["rule_version_hash"] and
         manifest["source_dataset"]["media_lifecycle_note"],"wrong exported rule or media boundary")
    report["manifest"]={"episode_id":record["episode_id"],"verdict":"H","decision":"keep","override":True,
                        "rule_version_hash":record["rule_version_hash"],"summary":manifest["curation_summary"],
                        "bytes":out.stat().st_size,"source_dataset":manifest["source_dataset"]}
    b("export-modal").get_by_test_id("modal-close").click()
    alt=after_query(page,b("strategy-summary_pruned").click)
    need(alt["partitions"]==result["partitions"] and
         alt["query_meta"]["rule_version_hash"]==record["rule_version_hash"], "strategy toggle changed decisions")
    after_query(page,b("strategy-full_scan").click)
    options=b("preset-select").locator("option").evaluate_all(
        "opts=>opts.map(o=>({value:o.value,label:o.textContent,disabled:o.disabled}))")
    named=[o for o in options if o["value"] and not o["disabled"]]
    need(len(named)>=5,"four golden tasks plus classic Spatial preset required")
    historic=next(o for o in named if "经典" in o["label"] or "classic" in o["value"].lower())
    classic=after_query(page,lambda:b("preset-select").select_option(historic["value"]))
    need(classic["scope"]["suite"]=="spatial" and
         any(i["start_step"]==20 and i["end_step"]==26 for r in classic["partitions"]["violating"]
             if r["episode_id"]=="spatial/1.0.0/train/libero_spatial-train.tfrecord-00000-of-00016/0"
             for i in r["intervals"]), "classic Spatial 20–26 missing")
    report["case_menu"]=named
    page.wait_for_function("""id=>{
      const c=document.querySelector('[data-testid=world-canvas]');
      return c?.dataset.modelState==='real' && c.dataset.modelTask===id;
    }""",arg=classic["scope"]["task_id"])
    report["webgl_final"]=webgl(page)


def run_stage2(url, out_dir, language="zh"):
    out_dir=Path(out_dir)
    out_dir.mkdir(parents=True,exist_ok=True)
    report={"language":language,"run_id":os.environ.get("SAFETRAJ_RUN_ID"),"status":"running","viewport":[1920,1080],"screenshots":{},"page_errors":[],
            "console_errors":[],"webgl_warnings":[],"http_errors":[]}
    with tempfile.TemporaryDirectory(prefix=".stage2-",dir=out_dir) as temp, sync_playwright() as pw:
        target=Path(temp)
        chrome=os.environ.get("CHROME_BIN") or shutil.which("google-chrome") or shutil.which("chromium")
        browser=pw.chromium.launch(executable_path=chrome,args=[
            "--use-gl=angle","--use-angle=swiftshader","--enable-unsafe-swiftshader",
            "--disable-dev-shm-usage","--no-sandbox","--no-proxy-server"])
        try:
            page=browser.new_page(viewport={"width":1920,"height":1080},device_scale_factor=1,
                                  accept_downloads=True,locale="en-US" if language=="en" else "zh-CN")
            page.set_default_timeout(30000)
            page.on("pageerror",lambda err: report["page_errors"].append(str(err)))
            page.on("crash",lambda *_: report["page_errors"].append("Chromium renderer crashed"))
            def console(msg):
                if msg.type=="error":
                    report["console_errors"].append(msg.text)
                elif msg.type=="warning" and any(s in msg.text.lower() for s in ("webgl","swiftshader","gl_")):
                    report["webgl_warnings"].append(msg.text[:700])
            page.on("console",console)
            page.on("response",lambda r:report["http_errors"].append([r.status,r.url])
                    if r.status>=400 else None)
            report["browser"]=browser.version
            run_flows(page,url.rstrip("/"),target,report)
            need(not report["console_errors"] and not report["page_errors"] and not report["http_errors"],
                 f"browser errors: {report['console_errors']}, {report['page_errors']}, {report['http_errors']}")
            need(len(report["screenshots"])==4,"missing screenshots")
            if language=="en":
                check_locale_controls(page,url.rstrip("/"),report)
                need(not any(report[k] for k in ("page_errors","console_errors","http_errors","webgl_warnings")),str(report["webgl_warnings"]))
            for name in (*(EN_SHOTS if language=="en" else SHOTS),"checked-manifest.json"):
                (target/name).replace(out_dir/name)
            report.update(status="passed",stage="complete")
        except Exception as error:
            report["status"]="failed"
            report["failure"]=str(error)
            if "page" in locals() and not page.is_closed():
                try:
                    image=out_dir.parent/("stage2-failure-"+os.environ.get("SAFETRAJ_RUN_ID","local")+".png")
                    page.screenshot(path=str(image),timeout=10000)
                    report["diagnostic_image"]=str(image)
                    report["visible_text_at_failure"]=page.locator("body").inner_text(timeout=2000)[:2500]
                except Exception:
                    pass
            diagnostic=out_dir.parent/f"stage3-{language}-failure-{os.environ.get('SAFETRAJ_RUN_ID','local')}.json"
            diagnostic.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n", encoding="utf-8")
            raise
        finally:
            browser.close()
            published=out_dir/("stage3-ui-report.json" if language=="en" else "stage2-report.json")
            # A failed attempt has its own diagnostic; preserve the last accepted screenshot set and report.
            if report["status"]=="passed" or not published.exists():
                published.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n", encoding="utf-8")
    print(json.dumps({"status":report["status"],"browser":report["browser"],"layout":report["layout"],
                      "screenshot_dir":str(out_dir)},ensure_ascii=False))
