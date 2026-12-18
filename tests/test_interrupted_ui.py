from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    b = p.chromium.launch(headless=True, channel='msedge')
    page = b.new_context(viewport={'width': 1280, 'height': 800}).new_page()
    def ah(route):
        resp = route.fetch()
        body = resp.body().decode('utf8')
        marker = '  function send(obj) {'
        assert marker in body
        body = body.replace(marker, '  window.__noraTest = { STATE, interruptSpeech };\n' + marker, 1)
        route.fulfill(response=resp, body=body, headers={**resp.headers, 'cache-control': 'no-store'})
    page.route('**/web/app.js*', ah)
    page.goto('http://127.0.0.1:8765/', wait_until='domcontentloaded')
    page.wait_for_function('window.__noraTest', timeout=15000)
    page.wait_for_timeout(700)
    out = page.evaluate("""() => {
      const T=window.__noraTest,S=T.STATE;
      S.ctx={currentTime:5}; S.gain=null; S.sources.clear();
      S.speaking=true; S.alwaysOn=false; S.recorder=null;
      S.replyText='Das ist die halbe Antwort und noch mehr';
      S.segments=[{startAt:4,endsAt:6,text:'Das ist die halbe Antwort',frames:[],openness:null}];
      S.ws={readyState:1,send:()=>{}};
      T.interruptSpeech();
      return document.querySelector('#log').innerText.split('\\n').slice(0,3);
    }""")
    print(out)
    b.close()
