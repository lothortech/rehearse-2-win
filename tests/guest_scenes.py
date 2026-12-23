"""Run with Playwright and CHROMIUM_PATH to check the guest and owner scene filters."""
import json
import os
from pathlib import Path
from playwright.sync_api import sync_playwright

static = Path(__file__).resolve().parents[1] / "static"
turns = [(None, "Enter."), ("B", "Cue."), (None, "Turn."),
         ("A", "Hello (quietly) there."), ("B", "Cut (waves) this."),
         ("B", "Next cue."), ("A", "Answer."), ("A", "Again."),
         ("B", "After."), (None, "Exit.")]
show = dict(script=dict(id=1, title="Test"), scenes=[dict(id=1, title="Scene")],
            characters=[dict(name=n, is_me=n=="A") for n in "AB"],
            lines=[dict(id=i, scene_id=1, character=n, text=t,
                        kind="dialogue" if n else "direction")
                   for i,(n,t) in enumerate(turns)])
def serve(route):
    path = route.request.url.split("test.local/")[1].split("?")[0]
    if path == "api/scripts":
        return route.fulfill(json=[show["script"]])
    if path.startswith("api/scripts/"):
        return route.fulfill(json=show)
    if path == "role-groups.json":
        return route.fulfill(json={})
    if path in ("scenes.html","scenes.css","scenes.js","roles.mjs","music-link.mjs"):
        return route.fulfill(path=static/path, **({"content_type":"text/javascript"} if path.endswith("mjs") else {}))
    route.fulfill(status=404)

with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH"))
    page = browser.new_page(viewport={"width":412,"height":892})
    page.route("**/*",serve)
    page.set_default_timeout(5000)
    for guest in (True,False):
        show["guest"]=guest
        page.goto("https://test.local/scenes.html")
        page.wait_for_selector(".mine")
        assert page.locator(".turn").count()==(5 if guest else 7)
        if guest:
            assert page.locator(".direction").all_text_contents()==["Enter.","Turn.","(waves)","Exit."]
            assert page.locator("em").inner_text()=="(quietly)"
            assert page.locator(".turn b").all_text_contents()==list("BABAA")
            assert page.locator(".direction").first.evaluate("el=>getComputedStyle(el).fontStyle")=="italic"
            page.select_option("#role","")
            assert page.locator(".turn").count()==7
            assert page.locator(".direction").count()==3
        else:
            assert page.locator(".direction").count()==0
    browser.close()
