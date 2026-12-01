"""Assertions for the paper screenshots, English text and stable bilingual controls."""
from playwright.sync_api import expect

from check_stage2_interaction import after_query, pick_episode

EN_SHOTS = ("en_01_default_workbench.png", "en_02_multi_zone_review.png",
            "en_03_unknown_sql_drawer.png", "en_04_numeric_virtual_clock.png")


def english_screen(page, label, report):
    observed = page.evaluate(r"""() => {
      const visible = [...document.querySelectorAll('body *')].filter(e =>
        e.getClientRects().length && getComputedStyle(e).visibility !== 'hidden');
      const han = /\p{Script=Han}/u;
      const strings = [document.body.innerText, document.title];
      for (const e of visible) {
        for (const name of ['title','aria-label','placeholder','alt']) strings.push(e.getAttribute(name)||'');
        if (e.matches('select')) strings.push(...[...e.options].map(o=>o.text));
        if (e instanceof SVGTextElement) strings.push(e.textContent);
      }
      const toolbar=document.querySelector('[data-testid=toolbar]');
      const over=[...toolbar.querySelectorAll('button,select')].some(e => e.getBoundingClientRect().right>innerWidth+1);
      return {lang:document.documentElement.lang, overflow:over, han:strings.filter(s=>han.test(s)).map(s=>s.split('\n').filter(v=>han.test(v)).join(' ').slice(0,180))};
    }""")
    assert observed == {"lang":"en","overflow":False,"han":[]}, (label, observed)
    report.setdefault("english_checks",[]).append({"screen":label,"han_characters":0,"toolbar_overflow":False})


def check_locale_controls(page, url, report):
    b=page.get_by_test_id
    preset=next(o for o in report["case_menu"] if o["value"].startswith("37a511c6"))
    result=after_query(page,lambda:b("preset-select").select_option(preset["value"]))
    b("global-options").click()
    after_query(page,b("global-max_disp").check)
    slider=b("max_disp-slider")
    target=slider.locator("..").get_by_role("button",name="P50",exact=False)
    result=after_query(page,target.click)
    longest=max(result["partitions"]["violating"],key=lambda r:len(r["intervals"]))
    assert len(longest["intervals"]) >= 7
    b("tab-H").click()
    pick_episode(page,url,longest["episode_id"])
    rail=page.locator(".ed-chips").first
    metrics=rail.evaluate("""e=>{const last=e.lastElementChild;e.scrollLeft=e.scrollWidth;
      return {visible:e.clientWidth,total:e.scrollWidth,scroll:e.scrollLeft,count:e.children.length,
      last_inside:last.getBoundingClientRect().right<=e.getBoundingClientRect().right+1,
      last_reachable:last.getBoundingClientRect().bottom<=e.getBoundingClientRect().bottom+1};}""")
    assert metrics["count"]>=7 and metrics["last_inside"] and metrics["last_reachable"],metrics
    assert page.evaluate("document.documentElement.scrollHeight===1080")
    report["interval_rail"]=metrics
    chosen=page.locator('[data-testid=episode-row][data-selected=true]').get_attribute("data-id")
    b("lang-zh").click()
    expect(b("lang-zh")).to_have_attribute("aria-pressed","true")
    assert "lang=zh" in page.url
    b("lang-en").click()
    expect(b("lang-en")).to_have_attribute("aria-pressed","true")
    assert "lang=en" in page.url
    assert page.locator('[data-testid=episode-row][data-selected=true]').get_attribute("data-id")==chosen
    english_screen(page,"switch and extended rules",report)
