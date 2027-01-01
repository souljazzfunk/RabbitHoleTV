"""Browser smoke test: python3 tests/test_site.py (needs playwright and Google Chrome).

YouTube is replaced by a stub, so results don't depend on the network. Pages get the CSP from public/_headers.
"""
import pathlib, re, socket, subprocess, sys

from playwright.sync_api import expect, sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
CSP = re.search(r"Content-Security-Policy: (.+)", (ROOT / "public/_headers").read_text())[1]
CSP = CSP.replace("; upgrade-insecure-requests", "")  # the test server is plain http
YT_STUB = """
window.YT = { PlayerState: { ENDED: 0, PLAYING: 1, PAUSED: 2 }, Player: class {
  constructor(id, o) { this.s = 1; this.v = 50; this.o = o; window.player = this; setTimeout(() => o.events.onReady({ target: this })); }
  emit(s) { this.s = s; this.o.events.onStateChange({ target: this, data: s }); }
  playVideo() { this.emit(1); } pauseVideo() { this.emit(2); } loadVideoById(v) { this.loaded = v; this.emit(1); }
  getPlayerState() { return this.s; } getCurrentTime() { return 30; } getDuration() { return 600; }
  getVolume() { return this.v; } setVolume(v) { this.v = v; } isMuted() { return false; } mute() {} unMute() {}
  loadModule() {} unloadModule() {} setOption() {} getOptions() { return []; } seekTo() {} destroy() {}
  getIframe() { return document.querySelector("#player"); }
} };
window.onYouTubeIframeAPIReady();
"""


def wait_for(page, expression):
    """page.wait_for_function needs eval, which the CSP blocks."""
    for _ in range(50):
        if page.evaluate(expression):
            return
        page.wait_for_timeout(100)
    raise AssertionError(f"timed out: {expression}")


def run(page, base, errors):
    def handle(route):
        url = route.request.url
        if url.startswith(base):
            if route.request.resource_type == "document":
                r = route.fetch()
                route.fulfill(response=r, headers={**r.headers, "content-security-policy": CSP})
            else:
                route.continue_()
        elif url == "https://www.youtube.com/iframe_api":
            route.fulfill(body=YT_STUB, content_type="text/javascript")
        else:
            route.fulfill(status=204)  # thumbnails

    page.route("**/*", handle)
    page.on("pageerror", lambda e: errors.append(f"{page.url}: {e}"))
    page.on("console", lambda m: errors.append(f"{page.url}: {m.text}") if "Content Security Policy" in m.text else None)

    page.goto(base + "/")
    expect(page.locator(".vcard").first).to_be_visible()
    first = page.evaluate("({ vid: V[0].vid, cat: V[0].cats[0], area: AREAS[0].id, list: PLAYLISTS[0].slug })")
    page.locator("#q").fill("python")
    page.locator("#q").press("Enter")
    expect(page.locator(".srow").first).to_be_visible()
    for path in (f"/c/{first['cat']}", f"/a/{first['area']}", f"/p/{first['list']}", "/categories", "/playlists", "/about", "/settings"):
        page.goto(base + path)
        expect(page.locator("#view .status")).to_have_count(0)
        expect(page.locator("#view")).not_to_be_empty()

    page.goto(f"{base}/watch/{first['vid']}")
    expect(page.locator("#upnext .next").first).to_be_visible()
    page.keyboard.press("c")
    expect(page.locator("#toast")).to_have_text("Captions on")

    # TV mode: only I may show the bottom panel, because it covers captions
    page.goto(base + "/?tv=1")
    panel, strip = page.locator("#tv .osd"), page.locator("#tv .tvtop")
    wait_for(page, "tv.ready")
    expect(strip).to_have_css("opacity", "1")
    title = page.locator("#tvMiniTitle").text_content()
    assert title
    for key in ("c", "ArrowUp", "ArrowRight", " ", " "):
        page.keyboard.press(key)
        page.wait_for_timeout(500)  # longer than the fade
        expect(panel).to_have_css("opacity", "0")
    page.keyboard.press("i")
    expect(panel).to_have_css("opacity", "1")
    page.keyboard.press("i")
    expect(panel).to_have_css("opacity", "0")
    page.keyboard.press("i")
    expect(panel).to_have_css("opacity", "1")
    page.keyboard.press("n")
    expect(panel).to_have_css("opacity", "0")
    expect(page.locator("#tvMiniTitle")).not_to_have_text(title)
    page.evaluate("player.emit(YT.PlayerState.ENDED)")
    wait_for(page, "tv.pos === 2")
    page.keyboard.press("Escape")
    expect(page.locator("#tv")).to_be_hidden()


with socket.socket() as s:
    s.bind(("", 0))
    port = s.getsockname()[1]
server = subprocess.Popen([sys.executable, ROOT / "scripts/serve.py", str(port)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        page, errors = browser.new_page(), []
        for _ in range(50):
            try:
                socket.create_connection(("localhost", port), 1).close()
                break
            except OSError:
                page.wait_for_timeout(100)
        run(page, f"http://localhost:{port}", errors)
        browser.close()
    if errors:
        sys.exit("\n".join(errors))
    print("OK")
finally:
    server.terminate()
