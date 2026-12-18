"""Regression: desktop Video mode ignores its own audio tail; mic tap starts a clean take."""
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, channel='msedge',
                                args=['--autoplay-policy=no-user-gesture-required'])
    page = browser.new_page(viewport={'width': 1000, 'height': 800})
    errors = []
    page.on('pageerror', lambda exc: errors.append(str(exc)))

    def app_handler(route):
        resp = route.fetch()
        body = resp.body().decode('utf-8')
        marker = '  function send(obj) {'
        assert marker in body
        body = body.replace(marker,
                            '  window.__noraTest = { STATE, handleMicBlock, interruptVideoForMic };\n' + marker, 1)
        route.fulfill(response=resp, body=body,
                      headers={**resp.headers, 'cache-control': 'no-store'})

    page.route('**/web/app.js*', app_handler)
    page.goto('http://127.0.0.1:8765/', wait_until='domcontentloaded')
    page.wait_for_function('window.__noraTest', timeout=15000)
    page.wait_for_timeout(500)

    result = page.evaluate("""async () => {
      const T=window.__noraTest, S=T.STATE;
      S.alwaysOn=true; S.speaking=false; S.micStream={}; S.micCtx={sampleRate:16000}; S.micRate=16000;
      S.videoMode=true; S.videoPlaying=true; S.recorder=null; S.speechStarted=0; S.lastVoice=0;
      S.micRing=[]; S.micRingSamples=0; S.visionOn=false;
      const sent=[]; S.ws.send=(x)=>sent.push(JSON.parse(x));
      for (let i=0; i<10; i++) {
        await new Promise(r=>setTimeout(r,30));
        T.handleMicBlock(new Float32Array(1024).fill(0.3), 0.3);
      }
      const echoResult={recorder:!!S.recorder, sent:sent.map(m=>m.type), ring:S.micRingSamples};
      // Simulate a fresh camera frame after the tap; captureVisionFrame() uses
      // the real hidden video + a canvas, so stub only its output path.
      const v=document.getElementById('visionVideo');
      Object.defineProperty(v,'videoWidth',{value:640, configurable:true});
      Object.defineProperty(v,'videoHeight',{value:480, configurable:true});
      const origDraw=CanvasRenderingContext2D.prototype.drawImage;
      CanvasRenderingContext2D.prototype.drawImage=function(){};
      HTMLCanvasElement.prototype.toDataURL=function(){return 'data:image/jpeg;base64,FRESHFRAME';};
      S.visionOn=true; S.visionStream={}; S.visionFrameAtSpeech=null;
      const interrupted=await T.interruptVideoForMic();
      const recorderBeforeSpeech=!!S.recorder;
      T.handleMicBlock(new Float32Array(1024).fill(0.3), 0.3);
      const afterTap={interrupted, videoPlaying:S.videoPlaying, recorderBeforeSpeech,
                      recorder:!!S.recorder, micStarted:!!(S.recorder && !S.recorder._candidate), sent:sent.map(m=>m.type)};
      const afterSpeech={visionFrame:S.visionFrameAtSpeech, speechStarted:!!S.speechStarted};
      CanvasRenderingContext2D.prototype.drawImage=origDraw;
      return {echoResult, afterTap, afterSpeech};
    }""")
    print('desktop video mic guard:', result)
    assert result['echoResult'] == {'recorder': False, 'sent': [], 'ring': 0}, result
    assert result['afterTap']['videoPlaying'] is False, result
    assert result['afterTap']['interrupted'] is True, result
    assert result['afterTap']['recorderBeforeSpeech'] is False, result
    assert result['afterTap']['micStarted'] is True, result
    assert result['afterTap']['recorder'] is True, result
    assert result['afterSpeech']['visionFrame'] == 'data:image/jpeg;base64,FRESHFRAME', result
    assert 'interrupt' in result['afterTap']['sent'], result
    assert not errors, errors
    print('desktop video echo is ignored; mic tap interrupts and starts a clean take')
    browser.close()
