# Nora – umgesetzter Plan (done)

**Stand:** Build 290, Build-Commit `fef9a85` (18.12.2026); Doku-/Plan-Commits danach.  
**Offener Plan:** [Nora_Plan.md](Nora_Plan.md)

Dieses Dokument enthält die bereits umgesetzten Punkte aus dem Code-Review.

---

## Build 264 – F1 (frischer Installer)

- **F1:** `1st_install_all.cmd` und `install_models.py` legen `logs` jetzt rechtzeitig an. Erledigt in Build 264.
- Die Aussage, `whisper-server.exe` müsse von Hand kopiert werden, ist seit Build 259 überholt: `server\whisper` ist vollständig in Git LFS.

---

## Build 265 – QuickWins

Kleine, isolierte, gut testbare Änderungen mit hohem Verhältnis von Nutzen zu Risiko. Die IDs verweisen auf die Fundstellen im Code-Review. **Alle elf QuickWins sind in Build 265, Commit `9b1c686`, umgesetzt, geprüft und veröffentlicht. F1 war bereits mit Build 264 geschlossen.**

| Nr. | ID | Maßnahme | Nutzen | Aufwand | Abnahme |
|---|---|---|---|---|---|
| QW1 | S1 | `/video/{name}` nur auf einfache Dateinamen mit Endung `.mp4` zulassen; `\`, `/`, `..`, absolute Pfade, Laufwerks- und UNC-Pfade ergeben 404 | Schließt die kritische Datei-Leselücke | S | Requests mit `%5C`, `..`, `C:`, `admin$` liefern 404; legitime MP4s funktionieren |
| QW2 | F7 | Messpunkte zuerst: Sprechende, Text erkannt, erstes Token, erster Ton, erstes Bild; getrennte Zeiten statt einer Rundensumme | Macht alle Tempo-Änderungen vergleichbar | S | Vor jedem Speed-Task liegen Baseline-Werte für Desktop und Handy vor |
| QW3 | F9 | `not (trt_cache / "hdtr_fp32").glob("*.engine")` durch eine echte Prüfung auf vorhandene Dateien ersetzen (`any(...)`) | FP32-HDTR-Cache wird bei Bedarf wirklich gebaut | S | Frischer Lauf mit fehlendem FP32-Cache erzeugt ihn; zweiter Lauf bleibt idempotent |
| QW4 | T4 | `boxes.json` beim Aufräumen von `logs` in `start_all.cmd` ausnehmen | Vermeidet den ca. 30 s teuren Neuaufbau bei jedem Start | S | Nach Start bleibt `logs\boxes.json` erhalten; Worker nutzt sie weiter |
| QW5 | T13 | Zeitstempel im LLM-Prompt ans Ende verschieben statt vor den Gesprächsverlauf | Bessere Prompt-Cache-Nutzung ohne Funktionsänderung | S | Prompt-Inhalt fachlich gleich; Token-/Cache-Metrik verbessert sich oder bleibt gleich |
| QW6 | F20 | Transkripte, die nur aus einem Vermerk wie `[MUSIK]` bestehen, als leer behandeln | Verhindert sinnlose LLM-Antworten auf Halluzinationen/VAD-Reste | S | `[MUSIK]`, `[APPLAUS]` allein lösen keine Antwort aus; Text mit Inhalt bleibt erhalten |
| QW7 | F21 | `finish_reason` auswerten; bei Token-Limit den unvollständigen Restsatz verwerfen, vollständige Sätze stehen lassen | Keine abgehackten halben Sätze mehr | S | Absichtlich kleines Token-Limit: Antwort endet an Satzgrenze; vollständige Sätze bleiben |
| QW8 | F16 | Ungültiges Base64 oder JSON ohne Objekt nur für diese Nachricht verwerfen, Verbindung nicht trennen | Robustere WebSocket-Verbindung | S | Kaputte Einzelnachricht erzeugt Fehler/Log; nächste gültige Nachricht funktioniert weiter |
| QW9 | F13 | Fehlerhafte Bilder als „nicht bereit“ behandeln und in der Animationsschleife überspringen | Kein Absturz der Animationsschleife durch ein einzelnes fehlendes/defektes Bild | S | Ein absichtlich fehlerhaftes Bild lässt Vorschau und Audio weiterlaufen |
| QW10 | T12 | Avatar-/Asset-Dateien mit Versionsparameter und passenden Cache-Headern ausliefern | 1,3 MB Bilder werden nicht bei jedem Aufruf neu geladen | S | Browser lädt Assets einmal; nach Versionwechsel neuer Abruf |
| QW11 | L3 | Beim Unterbrechen den Ton in ca. 30 ms ausblenden und den Mund weich schließen | Weniger abruptes, natürlicheres Stoppen | S | Unterbrechen klingt nicht mehr hart abgehackt; `Stopp` funktioniert weiterhin |

**Ergebnis der QuickWin-Prüfung (Build 265):**

- S1: Traversal-URLs liefern live 404; die legitime MP4-Route bleibt erhalten.
- F7: Echter WebSocket-Turn liefert `llm_first_token_ms=586`, `llm_ms=777`, `tts_first_chunk_ms=9081`, `tts_ms=9470`, `first_frame_ms=15154`, `first_audio_segment_ms=15154`.
- F9: Kompletter TensorRT-Lauf in `nora-test` (260,8 s) baute die zuvor entfernte FP32-HDTR-Engine erfolgreich neu.
- T4: `logs\boxes.json` behielt über `start_all.cmd` denselben SHA-256-Hash.
- F20/F21/F16/F13/T12/T13: Unit- und Live-Prüfungen bestanden; Details im Build-265-Commit.
- L3: Edge/WebAudio-Test misst die Gain-Rampe 1 → 0 über ca. 30 ms; die alte Quelle endet nach 68 ms, der Mundpegel klingt über mehr als 300 ms ab.
- F7 ist als Baseline vorhanden; Vorher-/Nachher folgt mit dem nächsten Tempo-Schritt.

---

## Build 266 – Cluster 2: Frischinstallation, Laufzeit & Datenintegrität

**Ziel:** Frische Installation läuft ohne Handgriff durch; Fehler werden sichtbar; Daten gehen nicht durch Aufräumen verloren.

| Rang | ID | Befund / Ziel | Status |
|---|---|---|---|
| – | **F1** | Temporärordner in fehlendem `logs` → scheitert auf frischem Klon. | **Erledigt Build 264** |
| 1 | **F4** | `_START_LOCK` ungenutzt; SadTalker kann doppelt starten und nach 120 s ein drittes Mal geladen werden. → Sperre/Prozess merken; Ersatzweg nur bei beendetem Prozess. | ✅ erledigt (Build 266) |
| 2 | **F12** | `stop_all.ps1` beendet alles auf sechs Ports und jedes Python mit `server\app.py` im Befehl. → Programm- und Pfadprüfung auf Nora, nicht nur Port/Name. | ✅ erledigt (Build 266) |
| 3 | **F14** | `start_all.cmd` leert `logs` inklusive fertiger Videos. → eigener Ordner für Videos bzw. `video_jobs` beim Löschen ausnehmen. | ✅ erledigt (Build 266) |
| 4 | **F15** | Piper-Fehlerausgabe wird verworfen; leerer Ton wird übersprungen; Nora bleibt stumm. → stderr protokollieren und Fehler bis in die Browser-UI melden. | ✅ erledigt (Build 266) |
| 5 | **F8** | Fehler in der Konfiguration werden verschluckt, still gelten Standardwerte. → Fehler melden und Start abbrechen (oder klar sichtbarer Diagnosemodus). | ✅ erledigt (Build 266) |
| 6 | **F10** | Bei geändertem `a_alpha` überschreibt Worker alle skalaren Konstanten, Installer nur die erste. → gemeinsame Funktion für genau die Zielkonstante. | ✅ erledigt (Build 266) |
| 7 | **F11** | `install_env.ps1` verlangt akkurat die CUDA-13.5-DLL-Namen; Doku sagt 13.x. → passende Dateien in der installierten 13.x-Version suchen. | ✅ erledigt (Build 266) |
| 8 | **F2** | LAN-IP `192.168.178.20` ist im Zertifikat fest eingetragen. → eigene LAN-IP ermitteln/abfragen; Doku- und Script-Defaults anpassen. | ✅ erledigt (Build 266) |
| 9 | **F21** | `finish_reason` wird nicht ausgewertet; abgehackte Restsätze werden gesprochen. | ✅ erledigt (QW7, Build 265) |
| 10 | **F20** | Nur-Marker-Transkripte lösen LLM-Antwort aus. | ✅ erledigt (QW6, Build 265) |
| 11 | **F16** | Ungültiges Base64/JSON trennt die WebSocket-Verbindung. | ✅ erledigt (QW8, Build 265) |
| 12 | **F9** | `not` auf Generator ist immer falsch; FP32-Cache wird nie ergänzt. | ✅ erledigt (QW3, Build 265) |
| 13 | **F13** | Fehlerhafte Bilder gelten als bereit; Animationsschleife kann abbrechen. | ✅ erledigt (QW9, Build 265) |

---

### Prüfung Build 266

- F2: Zertifikatstest in isolierten Roots; Auto-Erkennung `192.168.178.20`, Override `10.20.30.40`, jeweils CN und SAN korrekt – PowerShell und WSL-Shell.
- F4: Drei parallele Startaufrufe → ein SadTalker-Prozess; nach simuliertem Prozessende genau ein Neustart.
- F8: Ungültige Konfiguration bricht den Lipsync-Worker sichtbar mit `RuntimeError` ab.
- F10: Gemeinsamer `a_alpha`-Helfer; echtes Wav2Lip256-Modell und synthetisches Modell mit mehreren skalaren Konstanten geprüft.
- F11: Idempotenter Lauf `install_env.ps1 -SkipCerts` mit CUDA 13.5: Exit 0.
- F12: `stop_all.ps1` beendete 7 Nora-Prozesse; fremder Listener auf Port 8765 mit Nora-ähnlicher Kommandozeile überlebte.
- F14: Testdatei in `videos/` überstand `start_all.cmd`.
- F15: Fehlercode, leerer Ton und erfolgreicher Audiostream getestet; echter Piper lieferte 158.208 Bytes in 46 Chunks.

---

## Build 267 – Cluster 5: Natürlichkeit & Gesprächsfluss

Umgesetzt wurden die sieben beauftragten Punkte; L1, L7, L10 und L9 bleiben ausdrücklich zurückgestellt.

| Rang | ID | Befund / Ziel | Aufwand |
|---|---|---|---|
| 1 | **L2** | Mund springt beim Ein-/Ausblenden, Ersatzbilder blitzen auf. → 80–120 ms weich überblenden, letztes Bild über kurze Lücken halten. | S |
| 2 | **L6** | Sätze stoßen ohne Pause aneinander oder haben zufällige Lücken. → ca. 200 ms nach Satz, 80 ms nach Teilsatz. | S |
| 3 | **L8** | Blinzeln zufällig/gleichmäßig, Blick starr. → schneller Schluss, langsameres Öffnen, Blinzeln beim Sprecherwechsel, seltener beim Zuhören; Blickbewegungen später mit neuen Augenbildern. | S–M |
| 4 | **L4** | Zuhörhaltung hängt an der Aufnahme, bei Dauer-Mikrofon also ständig. → nur bei echter Sprache vorbeugen, in Pausen gelegentlich nicken. | S |
| 5 | **L5** | Ein lauter Moment (Husten/„mhm“) lässt Nora verstummen. → erst nach 120–200 ms reagieren, zunächst leiser werden, bei sehr kurzem Laut weitersprechen. | S–M |
| 6 | **L11** | Roh­text an Stimme; Satztrennung scheitert an „Dr.“/„17. Dezember“. → deutsche Normalisierung, Zahlen/Zeiten/Einheiten/Abkürzungen, Markdown/Emojis entfernen. | S |
| 7 | **L12** | Kamerabild entsteht erst nach der Sprechpause und geht bei jeder Runde mit. → Bild vom Sprechzeitpunkt; nur bei Sichtbezug senden. | S–M |

### Prüfung Build 267

- L2: Browser-Test bestätigt Ein-/Ausblenden mit Halten und anschließendem Fade des letzten Mundbilds; keine Konsolenfehler.
- L6: Browser-Messung: 0,20 s nach Satzende, 0,08 s nach Teilsatz; erster Ton bleibt bei 0,30 s Lead.
- L8: Blinzeln asymmetrisch, Sprecherwechsel-Blinzeln und Blickwechsel unter geschlossenem Lid; Blick-Layer gebaut und Screenshot geprüft.
- L4: Zuhörhaltung wird erst bei erkanntem Sprachsignal gesetzt; synthetische Mikrofonanalyse im Browser.
- L5: Erste laute Frames dämpfen nur; nach 220 ms anhaltendem Laut erfolgt Unterbrechung; kurzer Laut stellt die Wiedergabe wieder her.
- L11: Satztrennung bei Dr./Datum, Markdown/Emoji, Abkürzungen, Zahlen, Zeitangaben und Einheiten getestet; echter Piper-Test lieferte 338.432 Bytes in 99 Chunks (10,98 s).
- L12: Sichtbezug-Erkennung client- und serverseitig getestet; Bildaufnahme beim ersten Sprachframe im Mikrofonpfad.

---

## Build 269–271 – Cluster 3, Cluster 4 und Korrekturen

- **Build 268:** Avatar-Sprung durch synthetische Blickverschiebung entfernt; Whisper-Halluzinationsschutz über `verbose_json`/`no_speech_prob`.
- **Build 269:** Cluster 3 vollständig: F17, F5, F6, F19, F22, F3, §5 Zusatz (`soxr`). AudioWorklet/PCM-Streaming, abbrechbares STT, laufende Audioübertragung. Außerdem F18, T15, T16, T3, T8, T17, T1, T2, T5, T18, T10, T11.
- **Build 270:** PC-Unterbrechung wieder empfindlich (Schwelle 0,04, Sustain 120 ms); Wav2Lip-96 auf Batch 24 umgestellt und neue TensorRT-Engine gebaut/gepusht; HDTR-Masken-Cache.
- **Build 271:** Beim Unterbrechen wird der bis dahin gesprochene Text als `Nora (unterbrochen): …` im Chatverlauf angezeigt; bei noch nicht gesprochenem Text entsprechend markiert.
- **Build 272:** SadTalker-80%-Hänger behoben: `_stop_nora_listener` nutzt unter Windows korrekt `conn.laddr.port` statt `conn.lport`; Wav2Lip-Worker wird vor dem SadTalker-Render tatsächlich beendet (Live-Test Port 8790 frei).
- **Build 273:** Echte Renderfortschrittsanzeige: Der Video-Progress liest die von SadTalker geschriebenen tqdm-Prozente aus dem Worker-Log; die Anzeige bleibt nicht mehr minutenlang bei 80 % stehen.
- **Build 274:** AVTR-1 als zusätzliches Video-Profil per WSL2-Bridge (`server/avtr1_bridge`, Port 8798) mit dynamischer Browser-Referenz, nativem Viewport-Format, `start_wsl.cmd`/`stop_wsl.cmd`, optionalem `1st_install_all.cmd avtr1`; P0–P3 abgeschlossen, P4 morgen.
- **Build 275:** `start_all.cmd` startet die AVTR-1-WSL-Bridge automatisch mit; `stop_all.ps1` stoppt sie. README/Installationsanleitung synchronisiert, `licenses/README.md` um AVTR-1/pixi ergänzt. Video-Progress in der lokalen Config auf `dots` gesetzt (Benutzereinstellung).


## Build 276–290 – UI, AVTR-1-Ausbau, Android, Fortschritt und Tests

- **Build 276:** Statusmeldungen und Platzhalter im Textfeld vereinfacht.
- **Build 277:** Statusmeldungen und zustandsabhängige Tooltips verfeinert.
- **Build 278:** Audio-/Vision-Ein-/Aus-Status im Chatlog ergänzt.
- **Build 279:** Mikrofon- und Stumm-Audio-Texte angeglichen.
- **Build 280:** statischen Avatar-Blur deutlich reduziert.
- **Build 281:** Chat-Statusinfos auf einheitliches „ein/aus“ umgestellt.
- **Build 282:** Engine-Info auf die Setup-Seite verschoben, Audio-Statistiken im Hauptheader sichtbar.
- **Build 283:** Video-Crossfade auf 500 ms gesetzt.
- **Build 284:** WebSocket-Statusmeldungen vereinheitlicht.
- **Build 285:** AVTR-1-Installerpfad und Installationsanleitung vervollständigt (`1st_install_all.cmd avtr1`, `--help`/`-h`, `--dry-run`); Plan-/Review-Dokumente ins Repo übernommen.
- **Build 286:** AVTR-1-Installer prüft nach Build/Skip alle sieben Engine-Dateien, den Normalizer und lädt die AVTR-1-Pipeline als Smoke-Test.
- **Build 287:** Android-Echo-Schutz und frische Mikrofonaufnahme beim Tippen (erste Fassung); durch Build 288/289 präzisiert.
- **Build 288:** Android-Auto-Barge-in wird nur im Video-Modus ausgesetzt; Live bleibt aktiv.
- **Build 289:** Android-Mikrofon wird während der Wiedergabe des Video-Elements ignoriert (`STATE.videoPlaying`), da das Video-Audio nicht über die WebAudio-Echo-Kalibrierung läuft. Regressionstest dazu.
- **Build 290:** Fortschrittsmodi `dots`, `percent`, **`none`**; Konfiguration `progress.video`/`progress.wad2lip` auf `none`/`none`; README-Abschnitt zu den Fortschrittsoptionen; AVTR-1-Windows-Nativ-Plan erstellt.
- **Nach Build 290 (Doku/Plan):** Testskripte repo-relativ nach `tests\` übernommen und sprechend benannt; öffentliches Vorbereitungs-Repo <https://github.com/rainman74/avtr-1-win> angelegt und mit `rainman74/avtr-1-custom` (`main`, `eb1e5a8`) gespiegelt; Windows-Plan auf öffentliches, Nora-unabhängiges Repo, eigenes Profil `avtr1-win` und gemeinsamen-venv-Vorrang aktualisiert (Plugin-DLL + Warp-TRT zwingend für maximale Geschwindigkeit).

**Weiterhin offen (nicht Teil dieses Abschlusses):** T7, T6, T14 sowie das separate HDTR-Batching in T9: HDTR-ONNX hat Batch 1; nötig sind dynamische Batch-Dimension, passende TensorRT-Engine und geblockte Frame-Verarbeitung im Worker.
