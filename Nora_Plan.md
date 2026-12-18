# Nora – Umsetzungsplan aus dem Code-Review (offen)

**Grundlage:** `Nora_Analyse.md` (geprüft Build 258, Commit `5453fe7`).  
**Aktueller Stand:** Build 285 (18.12.2026). **AVTR-1:** P0–P3 umgesetzt; P4 Messung/Abnahme morgen.  
**Bereits umgesetzt:** siehe [Nora_Plan_done.md](Nora_Plan_done.md).

Der Bericht ist eine gute Grundlage, aber nicht mehr überall tagesaktuell:

- Die Aussage, `whisper-server.exe` müsse von Hand kopiert werden, ist seit Build 259 überholt: `server\whisper` ist vollständig in Git LFS.
- Vor jeder Änderung wird die Fundstelle am aktuellen Code nachgeprüft; die Zeilennummern aus Build 258 können abweichen.

**Leitsatz:** Lokal First · Low VRAM First · so gut und so schnell wie möglich.  
**Regel:** Keine Tempo-Änderung ohne Messung davor/danach. Keine Funktion darf verloren gehen: Handy im WLAN, Android ohne Echounterdrückung, Video-Modus, lokaler Whisper-Fallback.

### Prioritätsskala

| Stufe | Bedeutung |
|---|---|
| **P0** | Sofort: Sicherheitslücke, Datenverlust oder harte Funktionsblockade |
| **P1** | Bald: störender Fehler, hoher Nutzen, begrenzter Aufwand |
| **P2** | Geplant: deutliche Verbesserung von Tempo, Komfort oder Zuverlässigkeit |
| **P3** | Später: Struktur, Wartbarkeit, größere Umbauten |
| **P4** | Zukunft: Modellwechsel, erst nach solider Basis |

---

## Cluster 1 – Sicherheit & Zugriff (Priorität P0)

**Ziel:** Nora ist standardmäßig nur lokal erreichbar, prüft jede Anfrage und gibt keine Dateien oder internen Pfade preis. Netzwerkzugriff bleibt eine bewusste, dokumentierte Entscheidung.

| Rang | ID | Befund / Ziel | Abhängigkeit |
|---|---|---|---|
| 1 | **S2** | Bindung `0.0.0.0`, kein Login, Firewall in allen Profilen offen. → Standard `127.0.0.1`; LAN nur bewusst freigeben; für Netzwerkzugriff ein Token; Firewall nur private Profile. | Entscheidung/Dokumentation des Betreibers; Handy-Test |
| 2 | **S3** | Keine `Origin`-Prüfung für HTTP/WebSocket. → `Origin` muss zu `Host`/Allowlist passen; eigene Namen und IPs erlaubt, fremde Origins abweisen; Handys im WLAN weiter unterstützen. | S2, Tests mit echtem Handy |
| 3 | **S4** | Unverschlüsselter CA-Schlüssel mit 10-Jahres-CA, nicht auf Namen begrenzt, wird als Root vertraut. → nach dem Signieren löschen bzw. CA auf eigene Namen/Verwendungszwecke beschränken; Neuausstellung dokumentieren. | S2; Zertifikatserneuerung |
| 4 | **S7** | Lokale Worker (SadTalker, LatentSync, Wav2Lip) akzeptieren Anfragen fremder Webseiten; SadTalker schreibt an frei wählbare Orte. → nur `application/json`, Origin prüfen, internes Token, Pfade auf den Auftragsordner begrenzen. | S3; Worker-Start/Whitelist |
| 5 | **S6** | Standarddomain `demo.synology.me` ist fremd und landet in Setup/Zertifikat. → Standard leer; Betreiber setzt eigene Domain nur bei Bedarf. | Zertifikatslogik |
| 6 | **S8** | Keine Grenzen für Audio-Upload, Textlänge und Videojobs; `VIDEO_JOBS` wächst unbegrenzt. → Größenlimits, kurze Warteschlange, alte Aufträge bereinigen. | Auftragsverwaltung |
| 7 | **S9** | Modelle, SadTalker-Code und Google-Drive-Ordner werden ohne Prüfsummen geladen. → feste Versionen/Commits und SHA-256 je Download. | Installer-Tests |
| 8 | **S10** | `torch.load(weights_only=False)` kann Code aus Modelldateien ausführen; PyTorch 2.5.1 ist für CVE-2025-32434 zu alt. → ONNX/safetensors verwenden, PyTorch/Paketquellen aktualisieren, .pth nur noch als Fallback. | Verifikation der Modellexporte; kein QuickWin |
| 9 | **S5** | Alle Nutzer teilen sich einen Gesprächsverlauf. → Verlauf je Verbindung/Nutzer; Speicherbegrenzung. | ggf. nach S2/S3 |
| 10 | **S13** | CA-Zertifikat für Handys wird über unverschlüsseltes HTTP verteilt und ist dort austauschbar. → SHA-Fingerprint am PC sichtbar machen; Abgleich auf dem Handy. | Setup-Seite |
| 11 | **S11** | Video-Statusabfrage verrät lokale Pfade. → nur Status, Fortschritt, Antwort, Video-URL ausgeben. | – |
| 12 | **S12** | `ffmpeg` errät Format und Protokolle hochgeladener Dateien. → Format und Protokolle fest vorgeben. | Audio-/Video-Tests |
| 13 | **S14** | Nora liest API-Keys aus der `.env` eines anderen Programms (Hermes). → eigene `.env` mit nur den benötigten Keys; Hermes-Kompatibilität nur als optionaler Alias/Fallback. | Konfigurationsmigration |

---

## Cluster 3 – Spracheingabe, Mikrofon & Gespräch (Priorität P1–P2)

**Status: vollständig erledigt (Build 269/270/271).** F17, F5, F6, F19, F22, F3 und der §5 Zusatz sind umgesetzt und im [Done-Plan](Nora_Plan_done.md) dokumentiert.

---

## Cluster 4 – Antwortzeit, GPU & VRAM (Priorität P2)

**Hinweis:** Cluster 4 ist bis auf die ausdrücklich zurückgestellten Punkte T7, T6 und T14 sowie das separate HDTR-Batching in T9 erledigt.

**Ziel:** Schnellerer erster Ton, flüssigere Wiedergabe, weniger Leerlauf und weniger VRAM-Verbrauch – ohne neue Abhängigkeit und ohne Cloud-Zwang. **F7-Baseline ist vorhanden; F18 ist Voraussetzung für T2.**

| Rang | ID | Befund / Ziel | Abhängigkeit |
|---|---|---|---|
| 1 | **T7** | SadTalker lädt beim Start und wird nie beendet (VRAM bei 8–10 GB). → erst bei Bedarf laden, nach Video beenden; Neuladen akzeptieren. | Sadtalker-Lifecycle |
| 2 | **T6** | Nach Unterbrechung rechnet GPU alten Block fertig; gleichzeitige Aufträge nicht gesperrt. → Abbruch je Auftrag, immer nur ein Auftrag. | Worker-API |
| 3 | **T9** | **Teilweise erledigt:** Wav2Lip-96 auf Batch 24 umgestellt, neue TensorRT-Engine gebaut/geladen und HDTR-Masken gecacht. **Offen bleibt nur das separate HDTR-Batching:** Das HDTR-Modell ist als ONNX mit festem Batch 1 exportiert und wird daher weiterhin pro Bild ausgeführt. Dafür müsste das HDTR-ONNX auf eine dynamische Batch-Dimension umgestellt, eine passende TensorRT-Engine gebaut und die Frame-Verarbeitung im Worker auf echte HDTR-Batches umgestellt werden. Das ist kein Masken-Caching-Problem mehr und nicht als erledigt deklariert. | Neuer HDTR-ONNX-Export + TensorRT-Engine + geblockte Worker-Verarbeitung |
| 4 | **T14** | 2,2 von 5,7 GB Repository sind TRT-Caches nur für sm86. → lokal bauen; Repo verschlanken. | niedrige Priorität; Low-VRAM-Ziel im Blick behalten |

---

## Cluster 5 – Natürlichkeit & Gesprächsfluss (Priorität P2–P3)

**Hinweis:** L1, L7, L10 und L9 sind vom Betreiber vorerst zurückgestellt.

**Ziel:** Nora wirkt weniger mechanisch, ohne ein neues Modell und ohne die bisherigen Abläufe zu brechen. Die Reihenfolge folgt Wirkung/Aufwand aus dem Bericht, angepasst an das Lokal-First-Ziel.

| Rang | ID | Befund / Ziel | Aufwand |
|---|---|---|---|
| 1 | **L1** | Beim Nachdenken nur Punkte, Gesicht reglos. → sofort Denkhaltung (Blick zur Seite, Kopf leicht geneigt, Blinzeln); nach >400 ms kurzes „Hm“/Einatmen. | S–M |
| 2 | **L7** | Kopf schwingt gleichmäßig ohne Bezug zum Gesagten. → kleine Bewegungen an Betonung/Satzanfängen aus dem Ton. | S–M |
| 3 | **L9** | Nur 12 Nachrichten, nach Neustart alles vergessen. → laufende Zusammenfassung je Nutzer, einsehbar/löschbar. | M |
| 4 | **L10** | Stimme/Gesicht immer gleich. → LLM-Stimmung (nicht sprechen!) steuert Tempo, Variation, Bewegung, Blinzeln. | M |

---

## Cluster 6 – Lokal First, Struktur & Tests (Priorität P3)

**Ziel:** Der Leitsatz wird überprüfbar, und größere Änderungen bleiben wartbar. Diese Arbeiten laufen begleitend zu den obigen Clustern.

| ID | Thema | Ziel / erster Schritt | Aufwand |
|---|---|---|---|
| **A1** | Keine automatisierten Tests | Kleines Testpaket für reine Logik: Dateinamenprüfung (S1), Origin-Prüfung (S3), Satztrennung (L11/F21), Verlauf bei Abbruch (F3), Installer-Frischtest (F1). Kein GPU-Zwang. | M |
| **A2** | `server/app.py` ca. 1.750 Zeilen | Schrittweise trennen: Konfiguration, STT, LLM, TTS, Video, Routen; zuerst reine Funktionen verschieben, keine Verhaltensänderung. | M |
| **A3** | `lipsync_worker.py` ca. 85 Globals; `load()`/`sync()` >500 Zeilen | Zustandsobjekt/Serviceklasse einführen; nur langsam und testgestützt. | M–L |
| **A4** | 63 breite `except`-Blöcke, 19 ohne Meldung | Sichtbare Fehlerprotokolle; nur erwartete Fehler abfangen; keine stillen Defaults (überschneidet F8/F15). | M |
| **A5** | Toter Code: `speak`, `stop_sadtalker`, `sadtalker_watchdog` | Entweder für T1/T7/F4 aktivieren oder nach Prüfung entfernen; nicht vorher löschen. | S |
| **A6** | „Lokal“ ist nur teilweise lokal | Klar dokumentieren und ein **vollständig lokales Profil** anbieten (STT=whisper, konfigurierbarer lokaler LLM-Endpunkt, keine Kamera-Uploads ohne Sichtbezug); Status in UI/Health sichtbar. Keine neue Abhängigkeit ohne Machbarkeitstest. | M |
| **A7** | Lizenz-/Betriebsstatus | Nichtkommerzielle Bestandteile und HDTR-Status bleiben sichtbar; keine stillschweigende Umdeutung. | S |
| **A8** | Konfigurations- und Sicherheitsdoku | Standardbindung, Firewall, Token/Origin, Zertifikatswarnungen und Backup-Hinweise an einer Stelle dokumentieren. | S |

---

## Cluster 7 – Modellprüfung / Zukunft (Priorität P4)

Erst starten, wenn Messbasis, Sicherheit und die lokalen Latenzgewinne stehen. Alle Angaben sind Hersteller-/Drittanbieterangaben und müssen auf Noras GPU gemessen werden.

| Rang | ID | Kandidat / Ziel | Risiko / Vorbedingung |
|---|---|---|---|
| 1 | **M3** | Smart Turn v3.2 + Silero VAD: natürlichere Sprecherwechsel, weniger feste Wartezeiten | benötigt laufenden Ton (T18/AudioWorklet), Android-Sonderfall, dann zuerst testen |
| 2 | **M1** | Qwen3-TTS (lokal, Deutsch, 0,6/1,7 Mrd.) als möglicher Piper-Ersatz | VRAM/Tempo vorab getrennt messen; Streaming-Eignung prüfen; T1-Design nicht vorher unnötig bauen |
| 3 | **M2** | AVTR-1: ganzes Gesicht/Reaktion statt nur Mund | großer Umbau; Windows derzeit vermutlich nur WSL2; eigene Lizenz; erst zuletzt |

---

## Implementierungsreihenfolge

1. **Nächster Schritt – Cluster 1 Sicherheit:** S2, S3, S4, S7, S6, dann Härtung S8–S14.
2. **Cluster 3 – Sprache/Mikrofon:** ✅ erledigt in Build 269/270.
3. **Cluster 4 – Tempo/VRAM:** erledigt bis auf T7, T6, T14 und das separate HDTR-Batching in T9.
4. **Cluster 5 – Natürlichkeit:** nur noch zurückgestellt: L1, L7, L10, L9.
5. **Cluster 6 – Struktur/Tests** begleitend; **Cluster 7 – Modelle** erst danach.
6. **Cloud wäre schneller:** nur nach ausdrücklicher Betreiberentscheidung; nicht Teil der lokalen Roadmap.

### Definition of Done je Änderung

- Fundstelle am aktuellen Code geprüft.
- Kleine, isolierte Änderung mit klarem Rückfallpfad.
- Handy im WLAN, Android, Video-Modus und lokaler Whisper-Rückfall geprüft, soweit betroffen.
- Bei Tempo: Vorher-/Nachher-Messung mit F7.
- Bei Sicherheit: Negativtests (Pfadausbruch, fremder Origin, unautorisierter Netzwerkzugriff).
- Doku/CLAUDE aktualisiert; Build-Nummer, Tag und Push wie im Projekt üblich.

---

## Cloud wäre schneller

**Nur Optionen – nicht Teil der Cluster oder der lokalen Umsetzungsreihenfolge.** Sie verlagern Funktionen aus Nora bzw. vom lokalen Rechner in externe Dienste und verstoßen damit bewusst gegen „Lokal First“. Erst nach ausdrücklicher Entscheidung prüfen; Datenschutz, Betriebskosten, Abhängigkeit und Verfügbarkeit sind dann neu zu bewerten.

| Option | Was würde schneller / einfacher? | Preis / Nachteil |
|---|---|---|
| **Cloud-TTS mit Streaming** | Text an einen TTS-Dienst, erste Audiodaten sehr früh; lokaler Piper-Prozess und seine Latenz entfallen | laufende Internetverbindung, Kosten, Text geht an Dritte, keine Offline-Fähigkeit |
| **Cloud-Streaming-STT** | Mikrofon läuft kontinuierlich in die Cloud; kein langes Warten auf Stille/Upload, natürlichere Gesprächswechsel möglich | dauerhafte Übertragung von Mikrofon-Audio, Datenschutz, Netzlast; aktuelle Groq-Nutzung wäre dann eher Regel als Fallback |
| **Cloud-Video-Rendering** | SadTalker/LatentSync und TensorRT-Caches laufen auf Cloud-GPUs; lokaler VRAM-Bedarf und lokale Engine-Wartung sinken | Video und Referenzbild werden hochgeladen, Kosten, Wartezeit für Upload/Download, keine lokale Verarbeitung |
| **Cloud-Avatar / Echtzeit-Virtualisierung** | Gesichts- und Lippenrendering komplett extern; lokale GPU nur für Browser | höchste Abhängigkeit, dauerhafte Video-/Audioübertragung, laufende Kosten |

**Bereits vorhanden, aber kein Umzugsvorschlag:** Groq wird standardmäßig für STT genutzt (lokales Whisper ist Fallback), DeepSeek für das LLM. Diese bestehende Aufteilung bleibt im lokalen Plan erhalten und wird durch das lokale Profil (A6) transparenter gemacht.

