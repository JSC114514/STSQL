"""Drive the real React app in Chrome, including H.264 seek and a downloaded manifest."""
import argparse
import base64
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import sys

from PIL import Image, ImageChops, ImageStat
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from safetraj.rlds import read_episodes
from check_workbench import verify_workbench
from check_scene_models import verify_models, wait_model

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    ap.add_argument("--out-dir",type=Path)
    ap.add_argument("--stage2",action="store_true",help="Validate the production workstation in CPU Chrome at 1920×1080")
    ap.add_argument("--require-scenes", action="store_true", help="Require a real LIBERO layout for every task in the catalog")
    ap.add_argument("--require-models", action="store_true", help="Open every GLB in Chrome and compare decoded world vertices")
    ap.add_argument("--scene-dir",type=Path,default=os.environ.get("SAFETRAJ_SCENES_DIR",ROOT/"data/scenes"))
    ap.add_argument("--rlds-dir","--source-root",dest="source_root",type=Path,
                    default=os.environ.get("SAFETRAJ_RLDS_DIR"),help="Source root for the eight-episode calibration check")
    args=ap.parse_args()
    if args.out_dir is None:
        args.out_dir=ROOT / "logs" / ("stage2-screenshots" if args.stage2 else "browser")
    if args.stage2:
        from check_stage2 import run_stage2
        run_stage2(args.url,args.out_dir)
        return
    if args.source_root is None:
        ap.error("the calibration check requires --rlds-dir or SAFETRAJ_RLDS_DIR")
    args.out_dir.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as pw:
        launch={"args":["--use-gl=angle","--use-angle=swiftshader","--enable-unsafe-swiftshader",
                        "--disable-dev-shm-usage","--no-sandbox","--no-proxy-server"]}
        chrome=shutil.which("google-chrome") or shutil.which("chromium")
        if chrome: launch["executable_path"]=chrome
        browser=pw.chromium.launch(**launch)
        page=browser.new_page(viewport={"width":1440,"height":1160},accept_downloads=True)
        errors=[]
        page.on("pageerror",lambda error: errors.append(str(error)))
        page.on("console", lambda msg: errors.append(msg.text) if msg.type=="error" and
                ("webgl" in msg.text.lower() or "three.webgl" in msg.text.lower()) else None)
        page.add_init_script("window.addEventListener('safetraj:modelready',e=>{window.qaRenderedModel=e.detail;})")
        page.set_default_timeout(30000)
        page.goto(args.url)
        button=page.get_by_test_id
        interval=button("hit-interval").filter(has_text="20–26")
        models=verify_models(page,args.url,args.scene_dir,args.out_dir) if args.require_models else []
        interval.wait_for()
        if args.require_models:
            metadata=page.request.get(args.url+"/api/meta").json()
            rule=metadata["preset"]["rule"]
            classic=next(row for row in metadata["scenes"] if row["suite"]==rule["suite"] and row["task_prompt"]==rule["task_prompt"])
            wait_model(page,classic["task_id"])
        button("preset").click()
        interval.click()
        def await_frame(step):
            page.wait_for_function("(t)=>{const v=document.querySelector('video');return v && !v.seeking && v.readyState>=2 && Math.abs(v.currentTime-t)<.001}",arg=step/20)
            page.evaluate("()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))")
            return page.locator("video").evaluate("v=>({width:v.videoWidth,height:v.videoHeight,time:v.currentTime})")
        info=await_frame(20)
        assert info["width"]==512 and info["height"]==256
        encoded=page.locator("video").evaluate("""v=>{const c=document.createElement('canvas');c.width=v.videoWidth;c.height=v.videoHeight;c.getContext('2d').drawImage(v,0,0);return c.toDataURL('image/png').split(',')[1]}""")
        screenshot_frame=Image.open(BytesIO(base64.b64decode(encoded))).convert("RGB")
        camera_errors={}
        for _,episode in read_episodes(args.source_root,"spatial",1):
            for view,crop in [("image",(0,0,256,256)),("wrist_image",(256,0,512,256))]:
                jpeg=next(im for i,im in enumerate(episode.images(view)) if i==20)
                with Image.open(BytesIO(jpeg)) as reference:
                    mae=ImageStat.Stat(ImageChops.difference(reference,screenshot_frame.crop(crop))).mean
                camera_errors[view]=round(sum(mae)/3,3)
                assert camera_errors[view]<15, (view,mae)
        chart=button("disp-chart")
        chart.scroll_into_view_if_needed()
        bounds=chart.bounding_box()
        chart.click(position={"x":(6+24/109*708)/720*bounds["width"],"y":bounds["height"]/2})
        chart_info=await_frame(24)
        world=verify_workbench(page,args.url,args.require_scenes or args.require_models,args.out_dir)
        button("mode").uncheck()
        interval.wait_for()
        button("decide-exclude").click()
        assert page.locator(".remaining strong").inner_text()=="7"
        with page.expect_download() as download:
            button("export").click()
        path=args.out_dir/"downloaded-manifest.json"
        download.value.save_as(path)
        manifest=json.loads(path.read_text(encoding="utf-8"))
        assert manifest["counts"]["remaining"]==7 and manifest["counts"]["excluded"]==1
        assert manifest["exclude"]==["spatial/1.0.0/train/libero_spatial-train.tfrecord-00000-of-00016/0"]
        assert manifest["rule"]["use_pruning"] is False
        button("decide-keep").click()
        assert page.locator(".remaining strong").inner_text()=="8"
        with page.expect_response(lambda r:r.url.endswith("/api/query") and r.request.method=="POST") as resp:
            button("suite-select").select_option("object")
        assert resp.value.ok
        page.wait_for_function("()=>document.querySelector('.metrics strong').textContent !== '—'")
        board=button("xy-board")
        board.scroll_into_view_if_needed()
        bounds=board.bounding_box()
        counts=[]
        page.on("request", lambda req: counts.append(req.post_data_json) if req.method=="POST" and req.url.endswith("/api/query") else None)
        page.mouse.move(bounds["x"]+bounds["width"]*.18,bounds["y"]+bounds["height"]*.24)
        page.mouse.down()
        page.mouse.move(bounds["x"]+bounds["width"]*.58,bounds["y"]+bounds["height"]*.76,steps=4)
        assert not counts
        with page.expect_response(lambda r:r.url.endswith("/api/query") and r.request.method=="POST") as resp:
            page.mouse.up()
        assert resp.value.ok
        drag_rule=resp.value.request.post_data_json
        slider=button("disp-slider")
        slider.scroll_into_view_if_needed()
        rect=slider.bounding_box()
        with page.expect_response(lambda r:r.url.endswith("/api/query") and r.request.method=="POST") as resp:
            page.mouse.click(rect["x"]+.8*rect["width"],rect["y"]+rect["height"]/2)
        assert resp.value.ok and resp.value.request.post_data_json["min_step_disp"]!=drag_rule["min_step_disp"]
        button("preset").click()
        interval.click()
        await_frame(20)
        page.evaluate("window.scrollTo(0,0)")
        page.screenshot(path=str(args.out_dir/"workbench.png"),full_page=True)
        assert not errors, errors
        log={"browser":browser.version,"webgl_renderer":world["webgl"]["renderer"],"classic_interval":[20,26],"interval_seek":info,
            "chart_seek":chart_info,"jpeg_rgb_mean_absolute_error_at_step20":camera_errors,
            "downloaded_remaining":manifest["counts"]["remaining"],"switch_suite":"object",
            "drag_query_on_release":True,"slider_query_on_release":True,"page_errors":errors}
        (args.out_dir/"acceptance.json").write_text(json.dumps(log,indent=2)+"\n", encoding="utf-8")
        if models:
            log.update(real_models=len(models),missing_glb_fallback=True,
                       max_probe_mm=max(m["max_probe_mm"] for m in models),
                       max_bounds_mm=max(m["max_bounds_mm"] for m in models))
            (args.out_dir/"acceptance.json").write_text(json.dumps(log,indent=2)+"\n", encoding="utf-8")
        print(json.dumps(log))
        browser.close()

if __name__=="__main__":
    main()
