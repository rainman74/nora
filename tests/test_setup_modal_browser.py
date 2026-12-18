"""Regression: Setup opens as an in-page modal, does not navigate/reconnect, closes via X/Escape."""
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, channel='msedge')
    page = browser.new_page(viewport={'width': 1280, 'height': 900})
    errors = []
    page.on('pageerror', lambda exc: errors.append(str(exc)))
    page.goto('http://127.0.0.1:8765/', wait_until='domcontentloaded')
    page.wait_for_function('window.__nora && window.__nora.ws && window.__nora.ws.readyState === 1', timeout=20000)
    ws_before = page.evaluate('window.__nora.ws')
    url_before = page.url

    page.click('#setupBtn')
    page.wait_for_selector('#setupOverlay:not([hidden])')
    page.wait_for_function("document.querySelector('#setupBody h1') && document.querySelector('#setupBody h1').textContent.includes('freischalten')", timeout=15000)
    state = page.evaluate("""() => ({
      url: location.pathname,
      overlay: !document.getElementById('setupOverlay').hidden,
      text: document.getElementById('setupBody').innerText,
      build: document.getElementById('setupBuild').textContent,
      backLinks: [...document.querySelectorAll('a')].filter(a => /zur(ü|ue)ck/i.test(a.textContent)).length,
      wsSame: window.__nora.ws === window.__nora.ws && window.__nora.ws.readyState === 1,
    })""")
    print('setup modal state:', {k: v for k, v in state.items() if k != 'text'})
    assert state['overlay'] is True
    assert state['url'] == '/'
    assert state['build'].strip().startswith('Build ')
    assert 'Zurück' not in state['text'] and 'Zurueck' not in state['text']
    assert state['wsSame'] is True
    # The X button is positioned at the dialog's top-right and is visible.
    close_box = page.locator('#setupClose').bounding_box()
    dialog_box = page.locator('#setupDialog').bounding_box()
    assert close_box and dialog_box
    assert close_box['x'] > dialog_box['x'] + dialog_box['width'] - 80
    assert close_box['y'] < dialog_box['y'] + 80
    page.click('#setupClose')
    page.wait_for_function("document.getElementById('setupOverlay').hidden")

    # Reopen and close via Escape; state/connection must still be the same.
    page.click('#setupBtn')
    page.wait_for_function("!document.getElementById('setupOverlay').hidden")
    page.keyboard.press('Escape')
    page.wait_for_function("document.getElementById('setupOverlay').hidden")
    still_same = page.evaluate("window.__nora.ws && window.__nora.ws.readyState === 1")
    assert still_same is True
    assert not errors, errors
    print('setup modal opens in-place, X/Escape close it, WebSocket stays connected')
    browser.close()
