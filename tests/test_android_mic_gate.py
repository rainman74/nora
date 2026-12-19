"""Android raw-microphone input must pass the voice gate at levels the processed PC mic uses."""
from playwright.sync_api import sync_playwright

ANDROID_UA = (
    "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
)


def check(browser, user_agent, rms):
    page = browser.new_context(user_agent=user_agent, viewport={"width": 390, "height": 844}).new_page()
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))

    def route_app(route):
        resp = route.fetch()
        body = resp.body().decode("utf-8")
        marker = "  function send(obj) {"
        assert marker in body
        body = body.replace(marker, "  window.__noraTest = { STATE, handleMicBlock };\n" + marker, 1)
        route.fulfill(response=resp, body=body, headers={**resp.headers, "cache-control": "no-store"})

    page.route("**/web/app.js*", route_app)
    page.goto("http://127.0.0.1:8765/", wait_until="domcontentloaded")
    page.wait_for_function("window.__noraTest", timeout=15000)
    page.wait_for_timeout(700)
    result = page.evaluate(
        """(rms) => {
          const T = window.__noraTest, S = T.STATE;
          S.alwaysOn = true; S.speaking = false; S.videoMode = true; S.videoPlaying = false;
          S.micStream = {}; S.micCtx = {sampleRate: 16000}; S.micRate = 16000;
          S.recorder = null; S.speechStarted = 0; S.lastVoice = 0; S.visionOn = false;
          S.micRing = []; S.micRingSamples = 0;
          T.handleMicBlock(new Float32Array(1024).fill(rms), rms);
          return {recorder: !!S.recorder, speechStarted: !!S.speechStarted,
                  voiced: S.recorder ? S.recorder._voicedSamples : 0};
        }""",
        rms,
    )
    page.context.close()
    assert not errors, errors
    return result


with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, channel="msedge",
                                args=["--autoplay-policy=no-user-gesture-required"])
    android = check(browser, ANDROID_UA, 0.03)
    desktop = check(browser, None, 0.03)
    desktop_loud = check(browser, None, 0.06)
    browser.close()

print("Android gate:", android)
print("Desktop quiet:", desktop, "desktop loud:", desktop_loud)
assert android["recorder"] is True and android["voiced"] == 1024, android
assert desktop["recorder"] is False, desktop
assert desktop_loud["recorder"] is True, desktop_loud
print("Android raw-mic gate accepts quiet first speech while desktop gate stays unchanged")
