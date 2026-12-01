"""Browser checks for real transform handles, software WebGL and the shared video clock."""
import json
import math


def verify_workbench(page, base_url, require_scenes, out_dir):
    control = page.get_by_test_id
    canvas = control("world-canvas")
    media = control("media")
    interval = control("hit-interval").filter(has_text="20–26")
    meta = page.request.get(base_url + "/api/meta").json()
    layouts = []
    for scene in meta["scenes"]:
        url = base_url + "/api/scene/" + scene["suite"] + "/" + scene["task_id"]
        response = page.request.get(url)
        assert response.ok
        layout = response.json()
        assert layout["task_prompt"] == scene["task_prompt"]
        if layout["available"]:
            assert math.isfinite(layout["table_z"]) and layout["units"] == "m"
            assert layout["objects"] and layout["source"]["kind"] == "task_reference"
            for obj in layout["objects"]:
                assert obj["name"] and len(obj["size"]) == len(obj["center"]) == 3
                assert min(obj["size"]) > 0 and all(map(math.isfinite, obj["size"] + obj["center"]))
        layouts.append(dict(suite=scene["suite"], task_id=scene["task_id"], available=layout["available"],
                           table_z=layout["table_z"], objects=len(layout["objects"])))
    if require_scenes:
        assert all(x["available"] for x in layouts), layouts
    assert page.request.get(base_url + "/api/scene/spatial/missing").status == 404
    canvas.wait_for()
    page.wait_for_function("()=>document.querySelector('[data-testid=world-canvas]')?.dataset.gizmoX")
    if require_scenes:
        page.wait_for_function("()=>document.querySelectorAll('.world-host .object-tag').length>0")
    gl = canvas.evaluate("""c=>{const gl=c.getContext('webgl2'),info=gl.getExtension('WEBGL_debug_renderer_info');
        return {renderer:gl.getParameter(info?.UNMASKED_RENDERER_WEBGL || gl.RENDERER),error:gl.getError(),lost:gl.isContextLost()}}""")
    assert "swiftshader" in gl["renderer"].lower() and gl["error"] == 0 and not gl["lost"], gl
    page.evaluate("window.qaInitialVideo=document.querySelector('video')")
    def label_count():
        # 在真实屏幕坐标中核对所有可见物体名，覆盖默认、俯视和侧视。
        positions=page.locator(".object-tag:visible").evaluate_all("""tags=>tags.map(t=>{
          const r=t.getBoundingClientRect();return {name:t.textContent,x:r.x,y:r.y,w:r.width,h:r.height}})""")
        for i,a in enumerate(positions):
            for b in positions[:i]:
                assert (a['x']+a['w']<=b['x']+.2 or b['x']+b['w']<=a['x']+.2 or
                        a['y']+a['h']<=b['y']+.2 or b['y']+b['h']<=a['y']+.2), (a,b)
        if require_scenes: assert len(positions)==7, positions
        return len(positions)
    viewport = page.locator(".world-viewport")
    viewport.screenshot(path=str(out_dir / "scene-3d.png"))
    visible_labels={"default":label_count()}

    def settle(step):
        page.wait_for_function("""k=>{const v=document.querySelector('video'), q=id=>document.querySelector('[data-testid='+id+']');
            return v && !v.seeking && v.readyState>=2 && Math.abs(v.currentTime-k/20)<.001 &&
                Number(q('world-canvas').dataset.step)===k && Number(q('xy-marker')?.dataset.step)===k &&
                Number(q('chart-cursor').dataset.step)===k && Number(q('playhead').textContent)===k}""", arg=step)

    def camera(name):
        old = canvas.get_attribute("data-camera")
        control("view-" + name).click()
        page.wait_for_function("old=>document.querySelector('[data-testid=world-canvas]').dataset.camera!==old",arg=old)

    def orbit_gesture(button):
        canvas.scroll_into_view_if_needed()
        bounds=canvas.bounding_box()
        x=bounds["x"]+.18*bounds["width"]; y=bounds["y"]+.28*bounds["height"]
        old=canvas.get_attribute("data-camera")
        page.mouse.move(x,y)
        if button=="wheel":
            page.mouse.wheel(0,-80)
        else:
            page.mouse.down(button=button)
            page.mouse.move(x+18,y+9,steps=3)
            page.mouse.up(button=button)
        page.wait_for_function("old=>document.querySelector('[data-testid=world-canvas]').dataset.camera!==old",arg=old)
    for gesture in ["left","right","wheel"]:
        orbit_gesture(gesture)
    camera("top")
    visible_labels["top"]=label_count()
    camera("side")
    visible_labels["side"]=label_count()
    camera("reset")
    camera("top")

    query_requests = []
    def remember(req):
        if req.method == "POST" and req.url.endswith("/api/query"):
            query_requests.append(req.post_data_json)
    def is_query(resp):
        return resp.request.method == "POST" and resp.url.endswith("/api/query")
    page.on("request", remember)

    def drag(axis, direction, pixels):
        # 用真实光标悬停拾取由 Three.js 渲染的轴；只在原生控件报告对应轴后按下。
        canvas.scroll_into_view_if_needed()
        bounds = canvas.bounding_box()
        x0 = bounds["x"] + float(canvas.get_attribute("data-gizmo-x")) * bounds["width"]
        y0 = bounds["y"] + float(canvas.get_attribute("data-gizmo-y")) * bounds["height"]
        found = None
        for offset in (24,32,18,40,48,12,55,64,8):
            x, y = x0 + direction[0]*offset, y0 + direction[1]*offset
            page.mouse.move(x,y)
            if canvas.get_attribute("data-axis")==axis:
                found = (x,y)
                break
        assert found, (axis, bounds, x0, y0, canvas.get_attribute("data-axis"))
        count=len(query_requests)
        sql=control("safety-sql").inner_text()
        old_xy=control("xy-zone").get_attribute("data-bounds")
        old_z=float(control("z-max").input_value())
        page.mouse.down()
        assert canvas.get_attribute("data-orbit") == "false"
        page.mouse.move(found[0]+direction[0]*pixels,found[1]+direction[1]*pixels,steps=5)
        page.wait_for_function("s=>document.querySelector('[data-testid=safety-sql]').textContent!==s",arg=sql)
        xy = control("xy-zone").get_attribute("data-bounds")
        z = float(control("z-max").input_value())
        assert (xy!=old_xy if axis=="X" else abs(z-old_z)>1e-6), (old_xy,xy,old_z,z)
        assert len(query_requests)==count
        with page.expect_response(is_query) as reply:
            page.mouse.up()
        assert reply.value.ok and len(query_requests)==count+1
        assert canvas.get_attribute("data-orbit")=="true"
        assert page.evaluate("window.qaInitialVideo===document.querySelector('video')")
        return reply.value.request.post_data_json["zone"]

    translate=drag("X",(1,0),5)
    camera("side")
    canvas.focus()
    page.keyboard.press("s")
    assert control("mode-scale").get_attribute("aria-pressed")=="true"
    scaled=drag("Z",(0,-1),6)
    canvas.focus()
    page.keyboard.press("t")
    assert control("mode-translate").get_attribute("aria-pressed")=="true"
    control("preset").click()
    interval.click()
    settle(20)
    classic_id=meta["preset"]["episode_id"]
    clip=page.request.get(base_url+"/api/episode/"+classic_id).json()
    xyz=list(map(float,canvas.get_attribute("data-xyz").split(',')))
    assert xyz==[clip["frames"][20][k] for k in ("ee_x","ee_y","ee_z")]
    assert control("zone-state").get_attribute("data-inside")=="true"
    assert canvas.get_attribute("data-hit-steps")=="7"

    # 修改一个仍包含经典轨迹的框，检查已暂停的视频仍停在原帧。
    page.get_by_text("精确设置 XY 边界",exact=True).click()
    xmin=page.get_by_label("X 下界",exact=True)
    apply=page.get_by_role("button",name="应用边界")
    def set_xmin(value):
        xmin.fill(str(value))
        with page.expect_response(is_query) as reply: apply.click()
        assert reply.value.ok
    set_xmin(-.251)
    settle(20)
    assert media.evaluate("v=>v.paused && v===window.qaInitialVideo")
    def snapshot():
        return page.evaluate("""()=>{const q=id=>document.querySelector('[data-testid='+id+']'),v=q('media');
          return {time:v.currentTime, paused:v.paused, step:Number(q('playhead').textContent),
            world:Number(q('world-canvas').dataset.step), xy:Number(q('xy-marker').dataset.step),
            chart:Number(q('chart-cursor').dataset.step)}}""")
    def advance(k):
        # 在符合条件的同一个浏览器动画帧采样，避免跨进程读取时视频已经播到片尾。
        state=page.wait_for_function("""k=>{
          const q=id=>document.querySelector('[data-testid='+id+']'),v=q('media');
          const step=Number(q('playhead').textContent),world=Number(q('world-canvas').dataset.step),
            xy=Number(q('xy-marker').dataset.step),chart=Number(q('chart-cursor').dataset.step);
          const steps=[step,world,xy,chart];
          return !v.paused && Math.min(...steps)>=k && Math.max(...steps)-Math.min(...steps)<=1 &&
            v.currentTime>=k/20-.03 && {time:v.currentTime,paused:v.paused,step,world,xy,chart};
        }""",arg=k)
        return state.json_value()
    # 这条校准视频仅 5.5 秒。从首帧以半速验证真实鼠标操作期间的连续播放，
    # 并提前填写新参数，使本用例只计入“提交规则”这一次用户操作。
    control("play-rate").select_option("0.5")
    control("step-slider").focus()
    page.keyboard.press("Home")
    settle(0)
    xmin.fill("-0.252")
    control("play-toggle").click()
    playing=advance(3)
    # 观察查询刷新期间有没有销毁媒体、重置 src 或隐式暂停。
    page.evaluate("""()=>{window.qaEvents=[];for(const e of ['emptied','pause']) window.qaInitialVideo.addEventListener(e,()=>window.qaEvents.push(e),{once:true})}""")
    with page.expect_response(is_query) as refreshed:
        apply.click()
    assert refreshed.value.ok
    after=advance(playing["step"]+2)
    assert after["time"]>playing["time"]
    assert page.evaluate("window.qaInitialVideo===document.querySelector('video') && !window.qaEvents.length")
    control("play-toggle").click()
    page.wait_for_function("()=>document.querySelector('video').paused")
    page.evaluate("()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
    paused=snapshot()
    page.wait_for_timeout(240)
    assert paused==snapshot(),(paused,snapshot())
    control("next-step").click()
    settle(paused["step"]+1)
    control("previous-step").click()
    settle(paused["step"])
    interval.click()
    settle(20)
    control("play-rate").select_option("2")
    assert media.evaluate("v=>v.playbackRate")==2
    canvas.focus()
    page.keyboard.press("Space")
    replay=advance(24)
    page.keyboard.press("Space")
    assert media.evaluate("v=>v.paused")

    # 无命中时保留同一媒体、暂停并给出提示；重新载入预设后可继续定位。
    control("play-toggle").click()
    page.get_by_label("X 上界",exact=True).fill("10")
    set_xmin(9)
    page.wait_for_function("()=>document.querySelector('video').paused && document.querySelector('[data-testid=play-toggle]').disabled")
    assert media.evaluate("v=>v===window.qaInitialVideo")
    assert page.get_by_text("当前轨迹已移出命中结果，播放已暂停。",exact=True).is_visible()
    control("preset").click()
    interval.click()
    settle(20)
    control("play-rate").select_option("0.5")
    assert media.evaluate("v=>v.playbackRate")==.5
    control("play-loop").check()
    assert media.evaluate("v=>v.loop")
    control("step-slider").focus()
    page.keyboard.press("End")
    settle(109)
    control("play-toggle").click()
    page.wait_for_function("()=>!document.querySelector('video').paused && document.querySelector('video').currentTime<.8")
    control("play-toggle").click()
    control("play-rate").select_option("1")
    control("play-loop").uncheck()
    interval.click(); settle(20)
    control("world-toggle").click()
    assert canvas.count()==0 and media.evaluate("v=>v===window.qaInitialVideo")
    control("world-toggle").click()
    canvas.wait_for(); settle(20)

    # 仅在这一条回退用例屏蔽布局；数值查询和视频仍用实际后端。
    page.route("**/api/scene/**",lambda route:route.fulfill(status=200,json={"available":False,"objects":[],"table_z":None}))
    page.reload()
    interval.click(); settle(20)
    page.wait_for_function("()=>document.querySelector('[data-testid=scene-source]')?.textContent.includes('未标定')")
    assert page.locator(".object-tag").count()==0
    control("play-toggle").click(); advance(23); control("play-toggle").click()
    page.unroute("**/api/scene/**")
    page.reload()
    interval.click(); settle(20)
    if require_scenes: page.wait_for_selector(".world-host .object-tag")
    page.remove_listener("request",remember)
    log=dict(webgl=gl,layouts=layouts,nonoverlapping_labels=visible_labels,orbit_gestures=["rotate","pan","zoom"],views=["top","side","default"],translate_box=translate,
             scaled_box=scaled,hit_steps=7,playing=playing,while_requery=after,paused=paused,
             resumed=replay,interval_seek_step=20,step_forward_backward=True,loop_wrapped=True,
             same_video_while_requery=True,zero_hits_paused=True,missing_layout_fallback=True)
    (out_dir/"workbench-v1.json").write_text(json.dumps(log,indent=2,ensure_ascii=False)+"\n", encoding="utf-8")
    return log
