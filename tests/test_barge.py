from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    b = p.chromium.launch(headless=True, channel='msedge', args=['--autoplay-policy=no-user-gesture-required'])
    page = b.new_context(viewport={'width': 1280, 'height': 800}).new_page()
    errs = []
    page.on('pageerror', lambda e: errs.append(str(e)))

    def ah(route):
        resp = route.fetch()
        body = resp.body().decode('utf8')
        marker = '  function send(obj) {'
        assert marker in body
        body = body.replace(marker, '  window.__noraTest = { STATE, handleMicBlock };\n' + marker, 1)
        route.fulfill(response=resp, body=body, headers={**resp.headers, 'cache-control': 'no-store'})

    page.route('**/web/app.js*', ah)
    page.goto('http://127.0.0.1:8765/', wait_until='domcontentloaded')
    page.wait_for_function('window.__noraTest', timeout=15000)
    page.wait_for_timeout(600)
    out = page.evaluate("""async () => {
      const T=window.__noraTest,S=T.STATE;
      S.alwaysOn=true; S.speaking=true; S.micStream={}; S.micCtx={sampleRate:16000}; S.micRate=16000;
      S.micRing=[]; S.micRingSamples=0; S.recorder=null; S.bargeLoudSince=0; S.bargeLastLoud=0;
      S.speechStarted=0; S.visionOn=false;
      const sent=[]; S.ws.send=(x)=>sent.push(JSON.parse(x));
      function block(amp){ const a=new Float32Array(1024).fill(amp); T.handleMicBlock(a,amp); }
      block(0.1);
      const afterFirst={speaking:S.speaking, candidate:!!(S.recorder&&S.recorder._candidate), loud:!!S.bargeLoudSince};
      await new Promise(r=>setTimeout(r,150));
      block(0.1);
      return {afterFirst, afterSecond:{speaking:S.speaking,
        candidate:S.recorder?S.recorder._candidate:null, tx:S.recorder?S.recorder._txStarted:null},
        sent:sent.map(m=>m.type)};
    }""")
    print(out)
    print('errors', errs[:3])
    b.close()
