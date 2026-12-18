# Nora: Analyse und Verbesserungsvorschläge

Übergabe an eine KI, die den Code bearbeiten soll. Enthalten sind Probleme, Fundstellen und Zielzustände, aber keine fertigen Patches.

## 1. Kontext

- **Projekt:** Nora, ein Sprach-Avatar für Windows mit NVIDIA-Grafikkarte (ab 8 GB VRAM). Gesprochen wird Deutsch.
- **Repository:** https://github.com/rainman74/nora
- **Geprüfter Stand:** Build 258, Commit `5453fe7` vom 17.12.2026. Alle Zeilennummern gelten für diesen Stand.
- **Ablauf live:** Browser-Mikrofon → WebSocket → Spracherkennung (Groq, Ersatz: lokales Whisper) → Sprachmodell (DeepSeek) → Sprachausgabe (Piper) → Lippenbilder (Wav2Lip und HDTR) → Browser
- **Wichtige Dateien:** `server/app.py` (Server), `server/lipsync_worker.py` (Lippenbilder), `server/sadtalker_worker.py` und `server/latentsync_worker.py` (Videos), `web/app.js` (Audio und Gespräch), `web/avatar.js` (Darstellung), `config/nora.json`
- **Ziel des Nutzers:** Nora soll sicher, schneller und lebensechter werden.

### Wie belastbar sind die Befunde?

- Der Code wurde gelesen, Nora selbst lief nicht. Es gab keinen Test unter Windows oder mit GPU.
- Zwei Modelle haben geprüft: Claude Opus 5.5 und als Zweitprüfer Claude Fable.
- **„Vermutung“** heißt: aus dem Code abgeleitet, aber nicht belegt. **„Schätzung“** heißt: nicht gemessen.
- Nicht geprüft wurden die 133 Python-Pakete, der nachgeladene SadTalker- und LatentSync-Code und der Inhalt der Modelldateien.

### Regeln für die Umsetzung

1. Jede Fundstelle vor der Änderung im aktuellen Code nachprüfen.
2. Vor Tempo-Änderungen messen (siehe F7), sonst ist kein Vergleich möglich.
3. Kleine, einzeln testbare Änderungen. Bestehende Funktionen müssen erhalten bleiben: Handy im WLAN, Android-Sonderfall ohne Echounterdrückung, Video-Modus, Rückfall auf lokales Whisper.
4. Keine Schlüssel, Zertifikate oder `.env`-Dateien einchecken. Nichts ohne Zustimmung des Nutzers veröffentlichen.
5. Lizenzen beachten: Nora, Wav2Lip und CodeFormer sind nur nicht-kommerziell nutzbar. HDTR-Net hat keine Lizenz. Piper steht unter GPL und läuft bisher als getrennter Prozess.

## 2. Das Wichtigste zuerst

1. **S1:** Jeder, der den Server erreicht, kann unter Windows beliebige Dateien lesen.
2. **S2 und S3:** Es gibt keinen Login, und fremde Webseiten können sich mit dem lokalen Server verbinden.
3. **F1:** Die Erstinstallation bricht auf einem frischen Klon ab.
4. **T1, T2 und T15:** Sie bestimmen, wie schnell Nora zu sprechen beginnt.
5. **L1 bis L5:** Sie machen Nora mit wenig Aufwand deutlich lebendiger, ohne neues Modell.

## 3. Sicherheit

| Nr. | Schwere | Fundstelle | Problem | Zielzustand |
|---|---|---|---|---|
| S1 | Kritisch | `server/app.py` 1495–1501 | `/video/{name}` prüft den Namen nicht. Unter Windows führen `%5C` (Backslash), absolute Pfade und Netzwerkpfade aus dem Ordner heraus. Lesbar sind etwa die `.env` mit API-Keys und `certs\ca.key`. Ein Netzwerkpfad kann zudem den Windows-Anmelde-Hash verraten. | Nur einfache Dateinamen mit Endung `.mp4`. Alles andere ergibt 404. |
| S2 | Hoch | `config/nora.json` (`server.host`), `scripts/open_firewall.cmd` | Kein Login, Server auf `0.0.0.0`, Firewall auch für öffentliche Netze offen. Die README beschreibt zusätzlich eine Portfreigabe ins Internet. | Standard `127.0.0.1`. Netzwerkzugriff nur bewusst und mit Zugangstoken. Firewall nur für private Netze. |
| S3 | Hoch | `server/app.py` 1627–1629, 1576 | WebSocket und HTTP-Routen prüfen die Herkunft nicht. Eine fremde Webseite im Browser des Nutzers kann Nora Fragen stellen, Antworten lesen und über `/api/stt` Kontingent verbrauchen. | `Origin` muss zum `Host` passen. Erlaubt sind IP-Adressen und eine Liste eigener Hostnamen. Handys im WLAN müssen weiter funktionieren. |
| S4 | Hoch, solange S1 offen ist | `scripts/install_env.ps1` 204, 258–260; `scripts/make_certs.sh` 41–45 | Der private CA-Schlüssel bleibt unverschlüsselt liegen. Die CA gilt 10 Jahre, ist nicht auf Namen begrenzt und wird als vertrauenswürdige Stammstelle eingetragen. | Schlüssel nach dem Signieren löschen oder CA auf eigene Namen begrenzen. |
| S5 | Mittel | `server/app.py` 184 | Alle Nutzer teilen sich einen Gesprächsverlauf. | Verlauf je Verbindung oder Nutzer. |
| S6 | Mittel bis niedrig | `config/nora.json` 40; `server/app.py` 794 | Die Standarddomain `demo.synology.me` ist fremd. Die Setup-Seite schickt Nutzer dorthin, und sie steht im Zertifikat. | Standard leer. |
| S7 | Mittel | `server/sadtalker_worker.py` 207 ff.; `server/latentsync_worker.py` 176 ff.; `server/lipsync_worker.py` 1290 ff. | Die lokalen Worker nehmen Anfragen fremder Webseiten an. SadTalker läuft standardmäßig und schreibt an frei wählbare Orte. | Nur `application/json`, kein fremder `Origin`, internes Token, Pfade auf den Auftragsordner begrenzt. |
| S8 | Mittel | `server/app.py` 1387, 1576 | Keine Grenzen für Audio-Uploads, Textlänge und Zahl der Videoaufträge. `VIDEO_JOBS` wird nie bereinigt. | Größenlimits, kurze Warteschlange, alte Aufträge entfernen. |
| S9 | Mittel | `scripts/model_sources.json`; `scripts/install_models.py` 143–163 | Modelle, SadTalker-Code (`main.zip`) und ein Google-Drive-Ordner werden ohne Prüfsumme geladen. | Feste Versionen und SHA-256 je Datei. |
| S10 | Mittel | `server/lipsync_worker.py` 433, 888; `scripts/install_models.py` 184 | `torch.load(weights_only=False)` kann Code aus Modelldateien ausführen. `weights_only=True` genügt bei PyTorch 2.5.1 nicht (CVE-2025-32434, behoben in 2.6.0). Das HDTR-`.pth` wird nur geladen, wenn die ONNX-Fassung fehlt oder ausfällt. | `safetensors` oder ONNX nutzen. PyTorch samt Paketquelle aktualisieren. |
| S11 | Niedrig | `server/app.py` 1492 | Die Statusabfrage eines Videos verrät lokale Pfade. | Nur Status, Fortschritt, Antwort und Video-URL ausgeben. |
| S12 | Niedrig | `server/app.py` 356 | `ffmpeg` errät das Format hochgeladener Dateien. | Format und Protokolle fest vorgeben. |
| S13 | Mittel | `server/app.py` 819–834 | Das CA-Zertifikat für Handys ist über unverschlüsseltes HTTP abrufbar und im WLAN austauschbar. | Fingerabdruck am PC anzeigen, damit man ihn vergleichen kann. |
| S14 | Niedrig | `config/nora.json` 20 | Nora liest die API-Keys aus der `.env` eines anderen Programms (Hermes). | Eigene `.env` mit nur zwei Keys. |

## 4. Fehler

| Nr. | Fundstelle | Problem und Auslöser | Zielzustand |
|---|---|---|---|
| F1 | `scripts/install_models.py` 132 | Der temporäre Ordner wird in `logs` angelegt. Diesen Ordner gibt es auf einem frischen Klon nicht, die Installation bricht ab. | `logs` vorher anlegen. |
| F2 | `scripts/install_env.ps1` 234, 244, 262; `scripts/make_certs.sh` 10 | Die IP `192.168.178.20` ist im Zertifikat fest eingetragen. | Eigene LAN-IP ermitteln. |
| F3 | `server/app.py` 740–759 | Nach einer Unterbrechung fehlen Frage und Teilantwort im Gedächtnis. | Frage und tatsächlich gesprochenen Teil mit Vermerk „unterbrochen“ speichern. |
| F4 | `server/app.py` 856, 873–890 | `_START_LOCK` wird nie benutzt. SadTalker öffnet seinen Port erst nach dem Laden, ein früher Videoauftrag startet ihn deshalb doppelt. Nach 120 s lädt der Ersatzweg eine dritte Kopie. | Sperre nutzen, Prozess merken, Ersatzweg nur bei beendetem Prozess. |
| F5 | `server/app.py` 1704 | Während der Spracherkennung wartet die Empfangsschleife. Neue Nachrichten und „Stopp“ kommen verspätet an, bei Groq bis zu 60 s. | Erkennung in die abbrechbare Aufgabe verschieben. |
| F6 | `web/app.js` 988–989 | Fehlt WebM mit Opus, wird wieder WebM gewählt. Ältere iPhones können dann nicht aufnehmen. | Weitere Formate wie `audio/mp4` prüfen, Typ und Endung mitsenden. |
| F7 | `server/app.py` 751 | `llm_ms` behält den ersten Wert und misst die ganze Runde. | Zeiten je Schritt messen: Ende der Sprache, Text erkannt, erstes Token, erster Ton, erstes Bild. |
| F8 | `server/lipsync_worker.py` 866 | Fehler in der Konfiguration werden verschluckt, es gelten still Standardwerte. | Fehler melden und Start abbrechen. |
| F9 | `scripts/install_models.py` 372 | `not` wird auf einen Generator angewendet und ist immer falsch. Der FP32-Cache wird nie ergänzt. | Auf vorhandene Dateien prüfen. |
| F10 | `server/lipsync_worker.py` 661 ff. | Bei geändertem `a_alpha` überschreibt der Worker alle skalaren Konstanten des Modells, der Installer nur die erste. | Eine gemeinsame Funktion, die nur die richtige Konstante ändert. |
| F11 | `scripts/install_env.ps1` 96 | Verlangt wird genau die Datei von CUDA 13.5, die Doku nennt 13.x. | Passende 13.x-Datei suchen. |
| F12 | `scripts/stop_all.ps1` 1–28; `server/app.py` 946–953 | Beendet alles, was auf sechs Ports lauscht, und jedes Python-Programm mit `server\app.py` im Startbefehl. | Vor dem Beenden den Programmpfad prüfen. |
| F13 | `web/app.js` 340; `web/avatar.js` 116 | Ein fehlerhaftes Bild gilt als bereit. Beim Zeichnen kann die Animationsschleife abbrechen. | Fehlerhafte Bilder überspringen. |
| F14 | `scripts/start_all.cmd` 7–8 | Beim Start wird `logs` geleert, darin liegen auch fertige Videos. | Eigener Ordner für Videos. |
| F15 | `server/app.py` 494, 655 | Pipers Fehlerausgabe wird verworfen, leerer Ton übersprungen. Nora bleibt ohne Meldung stumm. | Protokollieren und im Browser melden. |
| F16 | `server/app.py` 1702 | Ungültiges Base64 oder JSON ohne Objekt trennt die Verbindung. | Nur die fehlerhafte Nachricht verwerfen. |
| F17 | `web/app.js` 982–1040 | **Wichtig:** Bei dauerhaft aktivem Mikrofon beginnt die Aufnahme sofort, nicht erst beim Sprechen. Lange Stille wird mit hochgeladen: 10 Minuten sind etwa 4,8 MB. Ab grob 25 Minuten scheitert die Nachricht vermutlich am Größenlimit. | Nur Sprache senden, mit kurzem Vorlauf von etwa 300 ms. |
| F18 | `server/lipsync_worker.py` 1096–1099 | Die Mundöffnung wird je Satzblock neu normiert. Auch ein kaum geöffneter Mund erhält dadurch den Wert „weit offen“. | Feste Kalibrierung. Voraussetzung für T2. |
| F19 | `web/app.js` 934–980 | Die Sprecherkennung hängt an der Bildwiederholung. Im Hintergrund-Tab stockt sie (Vermutung). | Auswertung im AudioWorklet. |
| F20 | `server/app.py` 404–419, 1716 | Ein Transkript, das nur aus einem Vermerk wie „[MUSIK]“ besteht, löst eine Antwort aus. | Als leer behandeln. |
| F21 | `server/app.py` 462–477 | `finish_reason` wird nicht ausgewertet. Bei 220 Tokens bricht die Antwort mitten im Satz ab und wird so gesprochen. | Unvollständigen Restsatz verwerfen. |
| F22 | `web/app.js` 920–931 | Beim Dazwischenreden startet die Aufnahme erst mit dem lauten Bild. Der Wortanfang fehlt (Vermutung). | Vorlaufpuffer, gemeinsam mit F17 lösen. |

## 5. Tempo

### Wo die Wartezeit entsteht

Schon 1 050 ms sind fest eingebaut, bevor irgendetwas berechnet wird: 750 ms Stille-Erkennung und 300 ms Puffer vor der Wiedergabe.

| Schritt | Wartet auf | Fundstelle | Dauer |
|---|---|---|---|
| Sprechende | 750 ms Stille | `config/nora.json` 79; `web/app.js` 974 | fest |
| Upload | ganze Aufnahme als Base64 | `web/app.js` 996–1036 | 20–100 ms (Schätzung) |
| Spracherkennung | eine Anfrage für alles | `server/app.py` 336, 1704 | 200–600 ms (Schätzung) |
| Sprachmodell | erstes Token | `server/app.py` 461 | 300–900 ms (Schätzung) |
| Erster Satzblock | ganzer Satz und mindestens 30 Zeichen | `server/app.py` 687–699 | 300–1 000 ms (Schätzung) |
| Sprachausgabe | neuer Piper-Prozess je Block | `server/app.py` 480 ff., 653 | 1–3 s (Schätzung) |
| Lippenbilder | alle Bilder des Blocks | `server/lipsync_worker.py` 1056–1240 | laut README rund 16 ms je Bild, laut älterem Kommentar 43 ms |
| Wiedergabe | Puffer | `web/app.js` 64, 319 | 300 ms fest |

### Maßnahmen

| Nr. | Nutzen | Aufwand | Fundstelle | Bremse | Zielzustand |
|---|---|---|---|---|---|
| T1 | Sehr hoch | M | `server/app.py` 480 | Piper startet je Satzblock neu und lädt jedes Mal das Modell. | Dauerhafter eigener Prozess. Er braucht ein Ende-Signal je Satz, Auftragsnummern zum Abbrechen, den Sprecher aus der Konfiguration und den Pfad zu `venv\cuda`. |
| T2 | Sehr hoch | M | `server/app.py` 659; `server/lipsync_worker.py` 1056–1240 | Der Ton wartet auf alle Bilder des Blocks. | Bilder in Blöcken von 16 bis 32 liefern und mit dem ersten Block starten. Vorher F18 lösen. |
| T15 | Sehr hoch | S | `server/app.py` 687–737 | Der erste Block wartet auf mindestens 30 Zeichen. Die Logik für einen kurzen Anfang (ab 719) wird bei `group_chars > 0` nie erreicht. | Ersten Block am ersten Satzende oder an einer Sinngrenze senden, erst danach gruppieren. |
| T3 | Hoch | S | `server/app.py` 1174, 1612 | Der Video-Modus berechnet Ton und Lippenbilder und verwirft sie. `/api/chat` verwirft die Bilder. | Nur den Text erzeugen. Der Verlauf muss weiter gespeichert werden. |
| T4 | Hoch | S | `scripts/start_all.cmd` 7; `server/lipsync_worker.py` 124 | `boxes.json` wird bei jedem Start gelöscht. Laut Kommentar kostet der Neuaufbau etwa 30 s. | Datei beim Löschen ausnehmen. Sie ist an das Bild gebunden und kann nicht veralten. |
| T5 | Hoch | M | `server/app.py` 647–677 | Ton und Lippenbilder aufeinanderfolgender Blöcke laufen nacheinander. | Zwei Stufen mit Warteschlange. |
| T6 | Hoch | M | `server/lipsync_worker.py` 1290 ff. | Nach einer Unterbrechung rechnet die GPU den alten Block fertig. Gleichzeitige Aufträge sind nicht gesperrt. | Abbruch je Auftrag, immer nur ein Auftrag. |
| T7 | Hoch bei 8–10 GB | S | `config/nora.json` 320; `server/app.py` 893, 946 | SadTalker lädt beim Start und wird nie beendet. | Erst bei Bedarf laden, nach dem Video beenden. Nachteil: Neuladen beim nächsten Video. |
| T8 | Mittel | S | `server/app.py` 338, 379 | Bei einem Ausfall wartet jede Runde wieder bis zu 60 s auf Groq. | Kurzes Zeitlimit, danach einige Minuten direkt lokal. |
| T9 | Mittel | M | `server/lipsync_worker.py` 870, 1059–1062, 467 | Wav2Lip füllt immer auf 64 Bilder auf, auch bei 25. HDTR rechnet jedes Bild einzeln. | Kleinere Blockgrößen, HDTR in Blöcken. Neue TensorRT-Engines nötig. |
| T10 | Mittel | S | `server/lipsync_worker.py` 589, 1201–1218, 487–517 | Mundverzerrung, Masken und skaliertes Originalbild werden je Bild neu berechnet. | Einmal berechnen. Allein die Verzerrung: 0,7 statt 2,0 ms je Aufruf (CPU-Messung). |
| T11 | Mittel | M | `server/app.py` 660–676; `web/app.js` 332–344 | Bilder laufen als Base64 in JSON und werden im Server nochmals zerlegt. | Binär übertragen. Gemessen: 5,8 statt 7,7 Mbit/s bei JPEG-Qualität 95, mit Qualität 85 nur 3,0. |
| T16 | Mittel | S | `web/app.js` 319 | Kommt ein Block minimal zu spät, entsteht erneut 300 ms Pause. | Voller Puffer nur am Anfang, danach etwa 50 ms. |
| T17 | Mittel | S | `server/app.py` 93–101 | Verbindungen zu Groq und DeepSeek verfallen nach 60 s. | Länger halten und beim Sprechbeginn vorab öffnen. |
| T18 | Hoch, aber aufwendig | L | `web/app.js` 982–1040 | Die Aufnahme geht erst nach der Stille hoch. | Ton laufend senden. Grundlage für laufende Erkennung und bessere Sprecherwechsel (M3). |
| T12 | Klein | S | `server/app.py` 175; `web/avatar.js` 245 ff. | 1,3 MB Avatarbilder werden bei jedem Aufruf neu geladen. | Dateien mit Versionsnummer dauerhaft cachen. |
| T14 | Klein | S | `models/trt/` | 2,2 von 5,7 GB im Repository sind Caches nur für RTX-30-Karten (`sm86`). | Lokal bauen. |
| T13 | Sehr klein | S | `server/app.py` 428–429 | Die Uhrzeit steht vor dem Verlauf und stört den Cache des Sprachmodells. | Uhrzeit ans Ende. |

Zusätzlich filtert die Umrechnung auf 16 kHz nicht (`server/lipsync_worker.py` 1000). Im Test erschien ein Ton von 9 500 Hz fälschlich bei 6 500 Hz. Das Paket `soxr` ist schon in den Anforderungen enthalten.

## 6. Lebensechter

Sortiert nach Wirkung im Verhältnis zum Aufwand. L1 bis L8 brauchen kein neues Modell.

| Nr. | Aufwand | Fundstelle | Was heute unnatürlich wirkt | Zielzustand |
|---|---|---|---|---|
| L1 | S–M | `web/app.js` 515–520 | Beim Nachdenken erscheinen nur Punkte, und das erst nach der Spracherkennung. Das Gesicht reagiert nicht. | Sofort nach dem Sprechende eine Denkhaltung: Blick zur Seite, Kopf leicht geneigt, ein Blinzeln. Dauert es länger als etwa 400 ms, ein kurzes „Hm“ oder Einatmen. |
| L2 | S | `web/avatar.js` 104–126, 401–406, 427; `web/app.js` 389–391 | Der Mund springt beim Ein- und Ausblenden, zwischen Blöcken blitzen Ersatzbilder auf. | 80–120 ms weich überblenden, letztes Bild über kurze Lücken halten. |
| L3 | S | `web/app.js` 262–271 | Beim Unterbrechen bricht der Ton hart ab, der Mund schnappt zu. | Ton in etwa 30 ms ausblenden, Mund weich schließen. |
| L4 | S | `web/app.js` 984, 1002; `web/avatar.js` 380–389 | Die Zuhörhaltung hängt an der Aufnahme, bei dauerhaftem Mikrofon also ständig. | Nur bei echter Sprache vorbeugen, in Pausen gelegentlich nicken. |
| L5 | S–M | `web/app.js` 965–972 | Am PC genügt ein einziger lauter Moment, und Nora verstummt, auch bei Husten oder „mhm“. | Erst nach 120–200 ms reagieren, zunächst leiser werden, bei sehr kurzem Laut weitersprechen. |
| L6 | S | `web/app.js` 319–322 | Sätze stoßen ohne Pause aneinander oder haben zufällige Lücken. | Etwa 200 ms nach einem Satz, 80 ms nach einem Teilsatz. |
| L7 | S–M | `web/avatar.js` 380–389 | Der Kopf schwingt gleichmäßig, ohne Bezug zum Gesagten. | Kleine Bewegungen an Betonungen und Satzanfängen, abgeleitet aus dem Ton. |
| L8 | S | `web/avatar.js` 14–16, 165 | Blinzeln ist zufällig und gleichmäßig, der Blick bewegt sich nie. | Schnell schließen, langsamer öffnen, beim Sprecherwechsel blinzeln, beim Zuhören seltener. Blickbewegungen brauchen neue Augenbilder (Aufwand M). |
| L9 | M | `server/app.py` 184, 437, 740–759 | Nora merkt sich 12 Nachrichten und vergisst nach dem Neustart alles. | Laufende Zusammenfassung je Nutzer, einsehbar und löschbar. |
| L10 | M | `config/nora.json` (`llm.persona`), `server/app.py` 480 | Stimme und Gesicht klingen und wirken immer gleich. | Das Sprachmodell liefert eine Stimmung, die Tempo, Stimmvariation, Bewegung und Blinzeln steuert. Das Kennzeichen darf nicht gesprochen werden. |
| L11 | S | `server/app.py` 70, 697 | Text geht roh an die Stimme. Die Satztrennung scheitert an „Dr.“ und „17. Dezember“. | Deutsche Satztrennung, Zahlen, Zeiten, Einheiten und Abkürzungen ausschreiben, Markdown und Emojis entfernen. |
| L12 | S–M | `web/app.js` 1015; `server/app.py` 755 | Ein Kamerabild entsteht erst nach der Sprechpause und geht bei jeder Runde mit, auch ohne Bezug. | Bild vom Zeitpunkt des Sprechens, nur senden, wenn es um Sichtbares geht. |

## 7. Modelle, die man austauschen könnte

Stand Dezember 2026. Die Leistungsangaben stammen von Herstellern oder Dritten und sind nicht auf Noras Hardware gemessen. Erst die Punkte oben umsetzen, dann Modelle testen.

### M1: Natürlichere Stimme

- **Kandidat:** [Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS), Apache 2.0, Deutsch unterstützt, 0,6 und 1,7 Mrd. Parameter. Der Hersteller nennt bis zu 97 ms bis zum ersten Ton. Stilanweisungen sind beim 1,7B-Modell ausgewiesen, beim 0,6B-Modell nicht.
- **Risiko:** Grafikspeicher und Tempo. Ein [inoffizieller Vergleich](https://qwen3-tts.app/blog/qwen3-tts-performance-benchmarks-hardware-guide-2026) sieht das 0,6B-Modell auf Karten der 3060-Ti-Klasse nur etwa in Echtzeit. Die offiziellen Beispiele zeigen keinen Streaming-Aufruf. Vorab getrennt testen.
- **Nicht passend:** Kokoro kann kein Deutsch, Chatterbox wird [laut Übersicht](https://www.assemblyai.com/blog/free-open-source-text-to-speech) nicht mehr gepflegt.
- **Einbaustelle:** `tts_stream(text)` in `server/app.py` 480. Nötig sind PCM mit 16 Bit in Mono, eine beim Start bekannte Abtastrate, Streaming und Abbruch je Auftrag.

### M2: Ganzes Gesicht statt nur Mund

- **Kandidat:** [AVTR-1](https://huggingface.co/avaturn-live/avtr-1). Es bewegt Kopf und Gesicht und reagiert sichtbar beim Zuhören. Es nutzt ONNX und TensorRT wie Nora.
- **Tempo laut Anbieter:** Echtzeit auf RTX 3070 (181 von 200 ms) und RTX 4060 Ti (166 ms). RTX 3060 Ti und RTX 4060 liegen knapp darunter. Daneben ist kaum Reserve für Stimme und Whisper.
- **Risiko:** Die Anleitung zielt auf Linux, unter Windows vermutlich nur über WSL2. Eigene Lizenz, wegen enthaltener InsightFace-Modelle derzeit nicht kommerziell.
- **Einbaustelle:** Kein einfacher Tausch. `lipsync()` in `server/app.py` 586 und `setMouthFrame` in `web/avatar.js` 530 liefern nur Mundausschnitte. Nötig wären laufendes Video zum Browser und laufender Mikrofonton zum Server (T18). Große Teile von `web/avatar.js`, HDTR und die Verbesserungsprofile entfielen.

### M3: Erkennen, wann jemand fertig gesprochen hat

- **Kandidat:** [Smart Turn v3.2](https://github.com/pipecat-ai/smart-turn) zusammen mit Silero VAD. BSD-Lizenz, Deutsch unterstützt, etwa 8 MB, laut Projekt 10 bis 100 ms auf der CPU.
- **Nutzen:** Ersetzt die festen 750 ms und die Lautstärkeschwelle. Nora antwortet schneller und fällt bei Denkpausen nicht ins Wort.
- **Einbaustelle:** `monitorMic` in `web/app.js` 934–980. Nötig ist laufender Ton mit 16 kHz (AudioWorklet oder T18). Android läuft ohne Echounterdrückung und braucht eine Sonderlösung.
- **Empfehlung:** Zuerst umsetzen. Geringstes Risiko, kaum Grafikspeicher.

## 8. Aufbau und Tests

- Es gibt keine automatischen Tests. Ohne GPU testbar sind Dateinamenprüfung, Herkunftsprüfung, Satztrennung, Verlauf bei Abbruch und Installer auf leerem Ordner.
- `server/app.py` hat 1 756 Zeilen. Sinnvolle Trennung: Konfiguration, Spracherkennung, Sprachmodell, Sprachausgabe, Video, Routen.
- `server/lipsync_worker.py` nutzt rund 85 globale Variablen. `load()` und `sync()` haben zusammen über 500 Zeilen.
- In beiden Dateien stehen 63 breite `except`-Blöcke, 19 davon ohne jede Meldung.
- `speak`, `stop_sadtalker` und `sadtalker_watchdog` werden nie aufgerufen. `stop_sadtalker` wird für T7 gebraucht.
- „Lokal“ stimmt nur teilweise: Sprache geht standardmäßig an Groq, Texte und Kamerabilder an DeepSeek. Ein vollständig lokales Profil fehlt.

## 9. Empfohlene Reihenfolge

1. **Absichern:** S1 bis S4, S6, S7
2. **Lauffähig machen:** F1, F2, F4, F15, F17
3. **Messen:** F7
4. **Schnelle Gewinne:** T3, T4, T7, T15, T16
5. **Lebendiger ohne neues Modell:** L1 bis L8, L11
6. **Antwortzeit:** T1, F18, T2, T5, T6, danach T9 bis T11
7. **Gespräch:** F3, F5, S5, T8, L9, L10
8. **Modelle testen:** M3, dann M1, zuletzt M2
9. **Dauerhaft:** Tests, S8 bis S10, Aufteilung von `server/app.py`

### Woran man Erfolg erkennt

- Anfragen mit `%5C` oder fremdem `Origin` werden abgewiesen, das Handy im WLAN funktioniert weiter.
- Die Installation läuft auf einem frischen Klon ohne Abbruch durch. Vorausgesetzt sind CUDA Toolkit, cuDNN und OpenSSL. `whisper-server.exe` wird laut README von Hand kopiert.
- Die Zeit vom Sprechende bis zum ersten Ton ist vor und nach jeder Änderung gemessen.
- Zehn Minuten Stille bei aktivem Mikrofon erzeugen keinen Upload.
- Husten unterbricht Nora nicht, ein echtes „Stopp“ weiterhin schon.
