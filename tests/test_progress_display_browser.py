"""Browser test: progress modes dots, percent and none render as intended."""
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, channel='msedge')
    page = browser.new_page()
    errors = []
    page.on('pageerror', lambda exc: errors.append(str(exc)))

    def app_handler(route):
        resp = route.fetch()
        body = resp.body().decode('utf-8')
        marker = '  function send(obj) {'
        assert marker in body
        body = body.replace(
            marker,
            '  window.__noraTest = { STATE, showThinking };\n' + marker,
            1,
        )
        route.fulfill(response=resp, body=body,
                      headers={**resp.headers, 'cache-control': 'no-store'})

    page.route('**/web/app.js*', app_handler)
    page.goto('http://127.0.0.1:8765/', wait_until='domcontentloaded')
    page.wait_for_function('window.__noraTest', timeout=15000)

    result = page.evaluate("""() => {
      const T=window.__noraTest;
      const panel=document.getElementById('thinking');
      const pct=document.getElementById('progressText');
      const read=()=>({display:getComputedStyle(panel).display, pct:getComputedStyle(pct).display,
                       on:panel.classList.contains('on'), percent:panel.classList.contains('percent'),
                       none:panel.classList.contains('none')});
      T.showThinking(true,'none');  const none=read();
      T.showThinking(false,'none'); const noneOff=read();
      T.showThinking(true,'dots');  const dots=read();
      T.showThinking(false,'dots'); const dotsOff=read();
      T.showThinking(true,'percent'); const percent=read();
      T.showThinking(false,'percent'); const percentOff=read();
      return {none,noneOff,dots,dotsOff,percent,percentOff};
    }""")
    print('progress render states:', result)
    assert result['none']['display'] == 'none' and result['none']['none'] is True
    assert result['noneOff']['display'] == 'none'
    assert result['dots']['display'] == 'flex' and result['dots']['on'] is True
    assert result['dotsOff']['display'] == 'none'
    assert result['percent']['display'] == 'flex' and result['percent']['percent'] is True
    assert result['percent']['pct'] == 'block'
    assert result['percentOff']['display'] == 'none'
    assert not errors, errors
    print('progress rendering dots/percent/none passes')
    browser.close()
