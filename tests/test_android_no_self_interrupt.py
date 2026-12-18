"""Regression test: Android must not interrupt itself on its own TTS echo."""
from playwright.sync_api import sync_playwright

ANDROID_UA = (
    "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
)

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, channel='msedge',
                                args=['--autoplay-policy=no-user-gesture-required'])
    page = browser.new_context(user_agent=ANDROID_UA,
                               viewport={'width': 390, 'height': 844}).new_page()
    errors = []
    page.on('pageerror', lambda exc: errors.append(str(exc)))

    def app_handler(route):
        resp = route.fetch()
        body = resp.body().decode('utf-8')
        marker = '  function send(obj) {'
        assert marker in body
        body = body.replace(marker, '  window.__noraTest = { STATE, handleMicBlock };\n' + marker, 1)
        route.fulfill(response=resp, body=body,
                      headers={**resp.headers, 'cache-control': 'no-store'})

    page.route('**/web/app.js*', app_handler)
    page.goto('http://127.0.0.1:8765/', wait_until='domcontentloaded')
    page.wait_for_function('window.__noraTest', timeout=15000)
    page.wait_for_timeout(1000)  # let /api/health apply android_voice_interrupt=false

    result = page.evaluate("""async () => {
      const T=window.__noraTest, S=T.STATE;
      S.alwaysOn=true; S.speaking=true; S.micStream={}; S.micCtx={sampleRate:16000}; S.micRate=16000;
      S.micRing=[]; S.micRingSamples=0; S.recorder=null; S.speechStarted=0; S.visionOn=false;
      S.androidEcho=null; S.androidEchoSamples=[]; S.androidLoudSince=0; S.androidTtsSince=0;
      const sent=[]; S.ws.send=(x)=>sent.push(JSON.parse(x));
      for (let i=0; i<10; i++) {
        await new Promise(r=>setTimeout(r,50));
        const a=new Float32Array(1024).fill(0.3);
        T.handleMicBlock(a, 0.3);
      }
      return {speaking:S.speaking, sent:sent.map(m=>m.type), recorder:!!S.recorder};
    }""")
    print('Android echo simulation:', result)
    assert result['speaking'] is True, result
    assert result['sent'] == [], result
    assert result['recorder'] is False, result
    print('Android did not self-interrupt on echo-like input')
    print('console/page errors:', errors[:5])
    assert not errors, errors
    browser.close()
