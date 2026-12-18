from playwright.sync_api import sync_playwright
import json

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, channel='msedge', args=[
        '--autoplay-policy=no-user-gesture-required',
        '--use-fake-ui-for-media-stream',
        '--use-fake-device-for-media-stream',
    ])
    page = browser.new_context().new_page()
    console_errors = []
    page.on('console', lambda m: console_errors.append(m.text) if m.type == 'error' else None)

    def app_handler(route):
        resp = route.fetch()
        body = resp.body().decode('utf-8')
        marker = '  function send(obj) {'
        assert marker in body
        body = body.replace(marker,
            '  window.__noraTest = { STATE, handleSegment, interruptSpeech, stopPlayback };\n' + marker, 1)
        route.fulfill(response=resp, body=body,
                      headers={**resp.headers, 'cache-control': 'no-store'})

    def avatar_handler(route):
        resp = route.fetch()
        body = resp.body().decode('utf-8')
        marker = '  window.noraAvatar = {'
        assert marker in body
        body = body.replace(marker, '  window.__noraAvatarState = state;\n' + marker, 1)
        route.fulfill(response=resp, body=body,
                      headers={**resp.headers, 'cache-control': 'no-store'})

    page.route('**/web/app.js*', app_handler)
    page.route('**/web/avatar.js*', avatar_handler)
    page.goto('http://127.0.0.1:8765/', wait_until='domcontentloaded')
    page.wait_for_function('window.__noraTest && window.__noraAvatarState', timeout=15000)
    page.wait_for_timeout(1200)

    before = page.evaluate("""() => {
      const T = window.__noraTest.STATE;
      T.turnStart = performance.now();
      T.firstAudio = 0;
      T.timeline = {start: T.turnStart};
      const rate = 22050, n = Math.floor(rate * 0.8);
      const i16 = new Int16Array(n);
      for (let i = 0; i < n; i++) i16[i] = Math.round(Math.sin(2 * Math.PI * 440 * i / rate) * 0.35 * 32767);
      const bytes = new Uint8Array(i16.buffer);
      let bin = '';
      for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
      window.__noraTest.handleSegment({type: 'segment', audio_b64: btoa(bin), rate, frames: [], fps: 25});
      return {ctx: T.ctx && T.ctx.state, sources: T.sources.size, speaking: T.speaking};
    }""")
    print('after handleSegment:', before)
    page.wait_for_timeout(520)
    tone = page.evaluate("""() => {
      const T=window.__noraTest.STATE, A=window.__noraAvatarState;
      return {ctx:T.ctx && T.ctx.state, level:A.level, target:A.target, sources:T.sources.size, speaking:T.speaking, hasFrame:!!A.faceFrame};
    }""")
    print('tone playing:', tone)

    result = page.evaluate("""async () => {
      const T=window.__noraTest.STATE, A=window.__noraAvatarState;
      const src=[...T.sources][0];
      let endedAt = null;
      if (src) src.addEventListener('ended', () => { endedAt = performance.now(); });
      const before = {level:Number(A.level.toFixed(3)), target:A.target, speaking:T.speaking, gain: src ? Number(src._fadeGain.gain.value.toFixed(3)) : null};
      const t0 = performance.now();
      window.__noraTest.interruptSpeech();
      const rows=[];
      for (const dt of [0,10,20,30,45,60,80,120,200,300]) {
        const wait = t0 + dt - performance.now();
        if (wait > 0) await new Promise(r => setTimeout(r, wait));
        rows.push({dt: Math.round(performance.now()-t0), gain: src ? Number(src._fadeGain.gain.value.toFixed(3)) : null,
                   level:Number(A.level.toFixed(3)), target:A.target, sources:T.sources.size,
                   speaking:T.speaking, hasFrame:!!A.faceFrame, ended: src ? endedAt !== null : null});
      }
      await new Promise(r => setTimeout(r,100));
      return {before, rows, endedAt: endedAt === null ? null : Math.round(endedAt - t0)};
    }""")
    print(json.dumps(result, indent=2, ensure_ascii=False))
    print('console errors:', console_errors[:5])
    browser.close()
