"""Stage 2 的原生鼠标与统一时钟验收。测试通过浏览器事件操作真实控件。"""
import json
import math
from urllib.parse import quote, urlsplit

from playwright.sync_api import expect


def need(condition, message):
    if not condition:
        raise AssertionError(message)


def is_query(response):
    return response.request.method == "POST" and urlsplit(response.url).path == "/api/query"


def after_query(page, action):
    with page.expect_response(is_query) as event:
        action()
    response = event.value
    need(response.ok, f"query HTTP {response.status}: {response.text()[:500]}")
    return response.json()


def row_for(page, eid):
    return page.locator(f'[data-testid="episode-row"][data-id={json.dumps(eid)}]')


def pick_episode(page, base_url, eid):
    """同时核对列表来源键和实际加载的视频 URL 或数值面板。"""
    detail = page.request.get(f"{base_url}/api/episode/{quote(eid, safe='/')}").json()
    row = row_for(page, eid)
    row.click()
    expect(row).to_have_attribute("data-selected", "true")
    if detail["video_url"]:
        page.wait_for_function("""url => {
          const v = document.querySelector('[data-testid="episode-video"]');
          return v && v.readyState >= 2 && v.videoWidth === 512 && v.videoHeight === 256
            && v.currentSrc && new URL(v.currentSrc).pathname === url;
        }""", arg=detail["video_url"])
    else:
        expect(page.get_by_test_id("numeric-panel")).to_be_visible()
        expect(page.get_by_test_id("episode-video")).to_have_count(0)
    return detail


# 同一浏览器调用中取样，避免四个 Playwright 操作间刚好跨过一帧。
CLOCK = """() => {
  const get=id=>document.querySelector('[data-testid="'+id+'"]');
  const n=v=>(v==null || v==='')?null:Number(v);
  const v=get('episode-video');
  return {now:performance.now(), step:n(get('step-range')?.value), last:n(get('step-range')?.max),
    world:n(get('world-canvas')?.dataset.step), chart:n(get('motion-chart')?.dataset.step),
    telemetry:n(get('numeric-panel')?.dataset.step),
    time:v?.currentTime??null, paused:v?.paused??null, seeking:v?.seeking??false};
}"""


def aligned(page, *, exact=None, minimum=0, video=True, running=None):
    """静止/跳帧要求精确相等；视频播放期间允许同步的媒体时钟到下一帧的过渡。"""
    expr = """arg => {
      const s=(CLOCK)();
      if (s.step===null || s.world!==s.step || s.chart!==s.step || s.step<arg.minimum) return false;
      const exact=Number.isInteger(arg.exact);
      if (exact && s.step!==arg.exact) return false;
      if (arg.video) {
        if (s.time===null || s.seeking || (typeof arg.running==='boolean' && s.paused===arg.running)) return false;
        if (exact && Math.abs(s.time-arg.exact/20)>0.002) return false;
        if (Math.abs(s.step-Math.min(s.last,Math.round(s.time*20)))>1) return false;
      } else if (s.time!==null || s.telemetry!==s.step) return false;
      return s;
    }""".replace("CLOCK", CLOCK)
    # Playwright Python 的 Page 层会递归删去值为 None 的参数。缺省表示允许步号前进。
    args={"minimum":minimum,"video":video}
    if exact is not None:
        args["exact"]=exact
    if running is not None:
        args["running"]=running
    try:
        return page.wait_for_function(expr,arg=args).json_value()
    except Exception as error:
        raise AssertionError(f"clock mismatch: expected {args}, observed {page.evaluate(CLOCK)}") from error


def video_flow(page, switch, requests):
    button = page.get_by_test_id
    slider = button("step-range")
    slider.focus()
    slider.press("Home")
    aligned(page,exact=0)
    button("rate-select").select_option("0.5")
    page.evaluate("""() => {
        const v=document.querySelector('[data-testid="episode-video"]');
        window.qaPlayingNode=v; window.qaInterruptions=[];
        for (const type of ['pause','emptied','loadstart']) {
          v.addEventListener(type,()=>window.qaInterruptions.push(type));
        }
    }""")
    button("play-toggle").click()
    before = aligned(page,minimum=2,running=True)
    begin_count = len(requests)
    result = after_query(page,switch)
    after = aligned(page,minimum=before["step"]+3,running=True)
    identity, interruptions = page.evaluate("""() => [
        window.qaPlayingNode===document.querySelector('[data-testid="episode-video"]'),
        [...window.qaInterruptions]]""")
    need(identity and not interruptions and after["time"]>before["time"],
         f"interrupted video while rules changed: {before} -> {after}, {interruptions}")
    need(len(requests)==begin_count+1,"rule toggle emitted multiple queries")
    button("play-toggle").click()
    stopped=aligned(page,running=False)
    page.wait_for_timeout(250)
    again=aligned(page,running=False)
    need((stopped["step"],stopped["time"])==(again["step"],again["time"]),"pause leaked steps")
    button("next-step").click()
    aligned(page,exact=stopped["step"]+1)
    button("prev-step").click()
    aligned(page,exact=stopped["step"])
    button("rate-select").select_option("1")
    return result, {"before":before,"after":after,"same_node":identity,"interruptions":interruptions,
                    "pause_stable_step":stopped["step"],"single_step":True}


def chip_seek(page, detail, *, crossing=False):
    selector='[data-testid="hit-interval"]'+('[data-kind="segment_crossing"]' if crossing else "")
    chip=page.locator(selector).first
    expect(chip).to_be_visible()
    target=int(chip.get_attribute("data-target"))
    lo,hi=(int(chip.get_attribute("data-"+key)) for key in ("start","end"))
    if crossing:
        need(target==lo-1 and "[" in chip.inner_text() and ("插值" in chip.inner_text() or "interpolated" in chip.inner_text()),
             f"segment crossing lacks observed endpoints: {chip.inner_text()}")
    else:
        need(lo==target or lo-1==target,"incorrect interval seek target")
    chip.click()
    state=aligned(page,exact=target,video=bool(detail["video_url"]))
    xyz=[float(v) for v in page.get_by_test_id("world-canvas").get_attribute("data-xyz").split(",")]
    frame=detail["frames"][target]
    need(all(math.isclose(xyz[i],frame[f"ee_{axis}"],abs_tol=1e-7) for i,axis in enumerate("xyz")),
         "3D marker position differs from source frame")
    return {"episode_id":detail["episode_id"],"start":lo,"end":hi,"target":target,
            "label":chip.inner_text(),"step":state["step"],"xyz":xyz}


def numeric_flow(page):
    button=page.get_by_test_id
    text=button("numeric-panel").inner_text()
    need((("仅数值回放" in text and "夹爪" in text) or ("Numeric playback" in text and "Gripper width" in text)) and "MP4" in text,"missing numerical-only telemetry")
    button("step-range").press("Home")
    aligned(page,exact=0,video=False)
    button("rate-select").select_option("1")
    button("play-toggle").click()
    start=aligned(page,minimum=2,video=False)
    finish=aligned(page,minimum=start["step"]+14,video=False)
    seconds=(finish["now"]-start["now"])/1000
    rate=(finish["step"]-start["step"])/seconds
    # 误差包含 DOM 刷新及 SwiftShader 绘制等待；比较两次同钟快照的真实墙钟。
    need(abs((finish["step"]-start["step"])-20*seconds) <= max(2.5, seconds*3),
         f"virtual clock drift: {rate:.2f} fps")
    button("play-toggle").click()
    page.wait_for_timeout(100)
    paused=aligned(page,video=False)
    page.wait_for_timeout(260)
    need(aligned(page,video=False)["step"]==paused["step"],"virtual pause leaked a step")
    button("next-step").click()
    aligned(page,exact=paused["step"]+1,video=False)
    button("prev-step").click()
    aligned(page,exact=paused["step"],video=False)
    button("rate-select").select_option("2")
    button("loop-toggle").click()
    button("step-range").press("End")
    aligned(page,exact=paused["last"],video=False)
    for _ in range(2):
        button("prev-step").click()
    aligned(page,exact=paused["last"]-2,video=False)
    button("play-toggle").click()
    wrapped=page.wait_for_function("""() => {
      const s=(CLOCK)();
      const active=document.querySelector('[data-testid=play-toggle]').getAttribute('aria-pressed')==='true';
      return active && s.step>=2 && s.step<s.last/2 && s.step===s.chart && s.step===s.telemetry && s.step===s.world && s;
    }""".replace("CLOCK",CLOCK)).json_value()
    button("play-toggle").click()
    button("loop-toggle").click()
    button("rate-select").select_option("1")
    button("metric-jerk").click()
    chart=button("motion-chart")
    expect(chart).to_have_attribute("data-metric","jerk_step")
    # 在界面实际绘制的中间横轴刻度上方点击，按刻度标签验证真实跳帧结果。
    position=chart.evaluate("""svg=>{
      const ticks=[...svg.querySelectorAll('text[text-anchor=middle]')],t=ticks[Math.floor(ticks.length/2)];
      const xy=new DOMPoint(Number(t.getAttribute('x')),svg.viewBox.baseVal.height/2).matrixTransform(svg.getScreenCTM());
      return {x:xy.x,y:xy.y,step:Number(t.textContent)};
    }""")
    page.mouse.click(position["x"],position["y"])
    aligned(page,exact=position["step"],video=False)
    return {"start":start,"finish":finish,"observed_fps":rate,"configured_fps":20,
            "pause_step":paused["step"],"loop_from":paused["last"]-2,"double_speed_loop_playing":wrapped,
            "curve_metric":"jerk_step","chart_click_step":position["step"]}


def drag_selected_zone(page, requests):
    """拾取 Three TransformControls 报告的实际 X 轴，不用脚本修改场景。"""
    button=page.get_by_test_id
    canvas=button("world-canvas")
    button("view-top").click()
    button("mode-translate").click()
    page.evaluate("()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
    rect=canvas.bounding_box()
    start_x=rect["x"]+rect["width"]*float(canvas.get_attribute("data-gizmo-x"))
    start_y=rect["y"]+rect["height"]*float(canvas.get_attribute("data-gizmo-y"))
    unit=[float(v) for v in canvas.evaluate("c=>c.dataset.axisXDirection || '1,0'").split(",")]
    found=None
    for dx,dy in [(n*unit[0],n*unit[1]) for n in (24,32,18,40,48,12,55,64,8,74,90,105)] + [
            (d*n,j) for d in (1,-1) for n in (16,32,48,64) for j in (-3,3)]:
        page.mouse.move(start_x+dx,start_y+dy)
        if canvas.get_attribute("data-axis")=="X":
            found=(start_x+dx,start_y+dy)
            break
    need(found, f"could not pick the X transform handle at {start_x:.0f}, {start_y:.0f}")
    xmin=float(button("zone-x_min").input_value())
    initial=len(requests)
    page.mouse.down()
    expect(canvas).to_have_attribute("data-orbit","false")
    page.mouse.move(found[0]+12*unit[0],found[1]+12*unit[1],steps=6)
    page.wait_for_function("""v=>
       Math.abs(Number(document.querySelector('[data-testid="zone-x_min"]').value)-v)>0.00001""",arg=xmin)
    need(len(requests)==initial,"dragging issued a query before pointerup")
    changed=after_query(page,page.mouse.up)
    page.wait_for_timeout(350)
    need(len(requests)==initial+1, "pointerup should commit exactly one request")
    expect(canvas).to_have_attribute("data-orbit","true")
    final=float(button("zone-x_min").input_value())
    button("view-reset").click()
    return changed, {"axis":"X","mode":"translate","before_x_min":xmin,"after_x_min":final,
                     "queries_during_drag":0,"queries_after_release":len(requests)-initial,
                     "orbit_restored":True}
