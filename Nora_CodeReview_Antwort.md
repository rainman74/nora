# Nora – Antwort auf das Code-Review und Bitte um finale Bewertung

**Stand:** Build 272, Commit `6445a7b` (18.12.2026)  
**Grundlage:** ausschließlich `Nora_Analyse_fuer_KI.md`; der Umsetzungsstatus wurde am aktuellen Build `6445a7b` geprüft.

---

## 1. Prämissen dieses Voice-Agenten

Nora ist **kein** Versuch, einen kommerziellen Cloud-Dienst oder ein Multi-User-SaaS nachzubauen. Die Idee und das Vorbild kommen von **Nora und Emma auf [Nuance Labs](https://app.nuancelabs.ai/)**. Nora ist eine eigenständige lokale Umsetzung dieser Idee – kein Koprodukt, kein Rebranding und keine Übernahme von deren Code oder Modellen.

Die entscheidenden Vorgaben waren von Anfang an:

- **Normale Hardware:** Nora muss auf einem gewöhnlichen Windows-PC mit **nur 10 GB VRAM** laufen.
- **Lokal First / Low VRAM First:** Sprachausgabe, Lippenanimation und Video laufen auf dem eigenen Rechner. Cloud ist nur dort vorhanden, wo sie für Qualität/Tempo sinnvoll ist (DeepSeek für das LLM, Groq für STT mit lokalem Whisper-Fallback).
- **So gut und so schnell wie möglich:** innerhalb dieser finanziellen und hardwaremäßigen Grenzen.
- **Ein persönlicher Assistent im LAN:** keine Öffentlichkeitsplattform, keine vielen gleichzeitigen Nutzer, kein 24/7-Betrieb mit Redundanz.
- **Abstriche ausdrücklich gewünscht:** Wo ein Cloud-Dienst schneller, natürlicher oder sicherer wäre, wurde bewusst eine lokale, sparsamere Lösung gewählt. Das sind keine unentdeckten Fehler, sondern bewusste Designentscheidungen.

Diese Prämissen sollen bei der Bewertung ausdrücklich zugrunde gelegt werden. Es wäre nicht fair, Nora an den Anforderungen eines öffentlichen SaaS oder eines unbegrenzten GPU-Budgets zu messen.

---

## 2. Sicherheits-Härtung: aktuell bewusst keine Priorität

**Die Härtung für einen öffentlichen oder feindlichen Netzwerkzugriff hat derzeit ausdrücklich keine Priorität.** Nora wird nur im LAN betrieben und ist dort für den Betreiber/internen Gebrauch bestimmt. Deshalb wurden S2–S14 aus dem Review **nicht** umgesetzt. Das ist eine bewusste Betreiberentscheidung und kein Versehen.

Trotzdem wurde **S1** behoben, weil die Pfad-Ausbruch-Lücke mit geringem Aufwand zu schließen war. Zusätzlich wurde bei F12 die Prozessbeendigung auf die eigene Nora-Installation begrenzt.

Wenn Nora jemals aus dem Internet oder aus nicht vertrauenswürdigen Netzen erreichbar sein soll, müssen S2–S14 vorher neu bewertet und umgesetzt werden. Für den aktuellen LAN-Betrieb gilt die Härtung ausdrücklich als nachrangig.

---

## 2.1 Installation: behoben und vollständig lokal nach Anleitung möglich

Der im Review beschriebene **Installationsfehler ist behoben**. Insbesondere F1 (fehlendes `logs`-Verzeichnis bei einem frischen Klon, wodurch der Start vor dem Logger scheiterte) ist in Build 264 korrigiert: Das Verzeichnis wird vor der ersten Logausgabe angelegt. Die übrigen Installer- und Einrichtungsfindings (u. a. F2, F9–F11, F14) wurden in Build 266 ebenfalls erledigt.

Damit lässt sich Nora nach der Anleitung auf einem frischen Rechner **vollständig lokal einrichten, bauen bzw. installieren**: Git LFS, `scripts\1st_install_all.cmd`, `install_env`, `install_models`, Zertifikats- und Firewall-Schritt. Die Modelle und Laufzeitumgebung liegen lokal unter `D:\Apps\nora`; es ist keine gehostete Nora-Installation nötig. Für die Cloud-Pfade (DeepSeek/Groq) sind lediglich die vorgesehenen API-Schlüssel zu hinterlegen; lokales Whisper bleibt als STT-Fallback verfügbar.

---

## 3. Was aus dem Code-Review umgesetzt wurde

### Fehler (F1–F22): vollständig umgesetzt – 22/22

| Build | Findings |
|---|---|
| **Build 264** | F1 – `logs`-Verzeichnis auf frischen Klons rechtzeitig anlegen |
| **Build 265 (QuickWins)** | F7, F9, F13, F16, F20, F21 |
| **Build 266 (Cluster 2)** | F2, F4, F8, F10, F11, F12, F14, F15 |
| **Build 269 (Cluster 3/4)** | F3, F5, F6, F17, F18, F19, F22 |

Damit sind alle 22 Fehler-Findings aus dem Review erledigt: Installerfehler, Konfigurationsverschlucken, Prozess-Pfadprüfung, Zertifikats-IP, Video-Aufräumen, Piper-Fehlerpfade, mehrzeilige WebSocket-Fehler, Sprecherkennung, VAD, Abbruch, Textnormalisierung und die übrigen Punkte.

### Tempo (T1–T18): 14 erledigt, 1 teilweise, 3 absichtlich offen

**Umgesetzt:**

- **Build 265:** T4 (`boxes.json` erhalten), T12 (Asset-Cache), T13 (Prompt-Zeitstempel ans Ende)
- **Build 269:** T1 (persistenter Piper-Worker), T2/T5 (Lippenbilder in 24er-Blöcken, erste Audio-/Bildblock-Streaming, `frames_more`), T3 (Video nur Text; `/api/chat` ohne Lippenbilder), T8 (Groq-Timeout 20 s und 5 Minuten lokaler Fallback), T10 (Vorberechnung von Originalbild, HF-Bild und Shift-Geometrie; HDTR-Masken später zusätzlich gecacht), T11 (binäre Lippenbildübertragung), T15 (erster Block sofort), T16 (300 ms nur am Anfang, danach ~50 ms), T17 (HTTP-Keepalive 600 s und Vorwärmen beim Sprechbeginn), T18 (Audio wird während des Sprechens laufend gesendet)
- **Build 270:** Wav2Lip-96 auf **Batch 24** umgestellt, neue TensorRT-Engine gebaut und mit LFS veröffentlicht; HDTR-Masken-/Feather-Cache und gecachte Shift-Geometrie

**Teilweise umgesetzt:**

- **T9:** Die kleineren 24er-Blöcke sind aktiv, die Wav2Lip-96-TensorRT-Engine wurde neu für Batch 24 gebaut. **Nicht umgesetzt bleibt das separate HDTR-Batching:** Das HDTR-ONNX ist mit festem Batch 1 exportiert und wird weiterhin pro Bild ausgeführt. Für den Rest wären eine dynamische Batch-Dimension im HDTR-ONNX, eine passende TensorRT-Engine und eine geblockte HDTR-Verarbeitung im Worker nötig. Das ist kein Masken-Caching-Problem mehr.

**Absichtlich nicht umgesetzt (zurückgestellt):**

- **T6:** GPU-Abbruch je Auftrag / nur ein Auftrag
- **T7:** SadTalker nur bei Bedarf laden und danach beenden
- **T14:** TensorRT-Caches für `sm86` verkleinern/außerhalb des Repos lagern

### Natürlichkeit & Gesprächsfluss (L1–L12): 8 umgesetzt, 4 zurückgestellt, 1 teilweise

**Umgesetzt:**

- **Build 265:** L3 – 30-ms-Ausblendung beim Unterbrechen, weicher Mundschluss
- **Build 267:** L2 (Mund-Crossfade/Halten), L4 (Zuhörhaltung nur bei Sprache), L5 (PC-Unterbrechung mit Sustain; in Build 270 für die neue AudioWorklet-Messung nachjustiert), L6 (Satzpausen), L8-Timing (asymmetrisches Blinzeln, Blinzeln beim Sprecherwechsel, seltener beim Zuhören), L11 (deutsche Textnormalisierung, Abkürzungen, Zahlen, Zeiten, Einheiten, Markdown/Emojis), L12 (Bild beim Sprechbeginn, Sichtbezug-Gating)
- **Build 271:** Unterbrochener Antworttext wird im Chatverlauf als `Nora (unterbrochen): …` angezeigt

**Teilweise:**

- **L8-Blickbewegung:** nicht umgesetzt. Ein synthetischer Blickwechsel durch Verschieben der Augenregion wurde in Build 268 wieder entfernt, weil er als sichtbarer Sprung wahrgenommen wurde. Für echte Blickbewegungen wären neue Augenbilder/Assets nötig; das Blinzel-Timing bleibt umgesetzt.

**Ausdrücklich zurückgestellt:**

- **L1:** Denkhaltung mit Blick/Neigung + „Hm“
- **L7:** Kopfbewegung passend zur Betonung
- **L9:** persistentes Gedächtnis / Zusammenfassung je Nutzer
- **L10:** LLM-gesteuerte Stimmung/Tempo/Variation

### Sicherheit (S1–S14)

- **S1 erledigt** (Build 265): `/video/{name}` nur noch einfache `.mp4`-Dateinamen; Traversal-/Laufwerks-/UNC-Pfade liefern 404.
- **S2–S14 nicht umgesetzt** – wegen der ausdrücklichen LAN-only-Entscheidung hat Härtung derzeit keine Priorität. Dazu zählen Bindung/Login/Firewall, Origin-Prüfung, CA-Schlüssel, Worker-Absicherung, Standarddomain, Upload-/Job-Grenzen, Download-Prüfsummen, PyTorch-CVE, gemeinsamer Verlauf, Status-Pfadleck, FFmpeg-Protokolle, CA-Fingerprint und separate API-Key-.env.

### Zusatz aus dem Review

- **§5 Zusatz umgesetzt** (Build 269): 16-kHz-Resampling nutzt `soxr`; ein 9,5-kHz-Testton wird sauber gefiltert (Alias-RMS ca. 0,0014).

### Weitere Punkte aus dem Review (nicht als F/T/L nummeriert)

- **Automatisierte Tests:** inzwischen umfangreiche manuelle/isolierte Prüfungen, aber noch keine feste Testsuite im Repository.
- **Struktur:** `server/app.py` und `lipsync_worker.py` wurden nicht in Module aufgeteilt; die großen Dateien bleiben technische Schuld.
- **Breite `except`-Blöcke:** einzelne stille Fehler wurden sichtbar gemacht (u. a. F8, F15, Piper, STT); keine systematische Bereinigung aller Blöcke.
- **Toter Code:** nicht vollständig bereinigt.
- **Vollständig lokales Profil:** nicht eingeführt; DeepSeek und Groq bleiben die Standardpfade, lokale Whisper ist Fallback. Das entspricht der bisherigen Konfiguration und ist ein bewusster Kompromiss.
- **M1–M3 (Modellwechsel):** nicht umgesetzt; bleiben Zukunftsideen.

---

## 4. Zusätzliche Korrekturen nach dem Review

- **Build 268:** Whisper liefert jetzt `verbose_json`; Segmente mit hohem `no_speech_prob`/sehr schlechtem `avg_logprob` werden verworfen. Dadurch löst Lachen/Husten nicht mehr so leicht ein halluziniertes „Vielen Dank.“ aus. Außerdem wurde der synthetische Blick-Sprung entfernt.
- **Build 268:** Health-Status wird bei „offline“ automatisch alle 4 s aktualisiert, statt nach einem Neustart dauerhaft falsch stehen zu bleiben.
- **Build 269/270:** AudioWorklet statt `requestAnimationFrame` für die Mikrofonerkennung, PCM-Streaming mit Vorlauf und abbrechbares STT; Desktop-Unterbrechungsschwelle an die neue RMS-Messung angepasst (0,04 RMS, 120 ms Sustain).
- **Build 272:** SadTalker blieb bei 80 % hängen, weil `stop_lipsync_worker()` auf Windows `conn.lport` verwendete, psutil dort aber `conn.laddr.port` liefert. Dadurch blieb der Wav2Lip-Worker auf der GPU und SadTalker renderte extrem langsam (bis ~37 s/Bild). Die Portabfrage ist korrigiert; live getestet: `_stop_nora_listener(8790)` beendet den Worker und Port 8790 ist frei. Bei einem erneuten Videoauftrag sollte der Render nun normal durchlaufen.

---

## 5. Verifikation am aktuellen Build

- Dienste laufen auf **Build 272**, `/api/health`: `stt_ready=True`, `lipsync=wav2lip`, `enhancer=hdtr-rt`.
- F18 mit echter Sprache: Mundöffnung **0,011–0,972** (feste Kalibrierung, kein Aufblähen jedes Blocks auf 1).
- Persistenter Piper-Worker: erster Aufruf nach Laden ~4,4 s, zweiter Aufruf ~0,1 s.
- Streamed-PCM-Test: `audio_start` → `audio_chunk` → `audio_end` → `user_text` → binäre Lippenbildblöcke → `done` erfolgreich.
- Unterbrechung PC: synthetischer Browser-Test sendet `interrupt`, `audio_start`, `audio_chunk`; `speaking=False`; keine Browserfehler.
- Unterbrochener Text: Browser-Test zeigt `Nora (unterbrochen): …` im Chatverlauf.
- HDTR-Masken werden je Öffnungswert gecacht; HDTR-Batching bleibt offen (siehe T9).

---

## 6. Bitte um finale Bewertung

**An den Reviewer:** Bitte gib auf Basis des aktuellen Builds 272 (`6445a7b`) eine **finale Bewertung** ab.

Bitte bewerte ausdrücklich **nicht** gegen die Anforderungen eines öffentlichen SaaS, sondern unter den oben genannten Prämissen:

1. **Agent und Funktionen:** Wie gut erfüllt Nora ihre Aufgabe als persönlicher lokaler Voice-Avatar auf einem normalen PC mit 10 GB VRAM?
2. **Natürlichkeit und Bedienung:** Wie stimmig sind Sprache, Lippenbilder, Blinzeln, Pausen, Unterbrechung und Verlauf?
3. **Tempo und Stabilität:** Wie gut ist die Latenz vom Sprechende bis zum ersten Ton/Bild? Wo bleiben die größten Engpässe?
4. **Codequalität:** Wie wartbar, nachvollziehbar und robust ist der Code? Wo ist technische Schuld akzeptabel, wo nicht mehr?
5. **Bewusste Abstriche:** Welche Kompromisse (LAN-only, kein Multi-User, Cloud-STT/LLM, HDTR pro Bild, TTS-Qualität, ausstehende Härtung) sind unter den Prämissen vertretbar – und welche würden bei einer Erweiterung zuerst wehtun?
6. **Gesamturteil:** Eine klare Einschätzung mit Stärken, verbleibenden Risiken und einer Empfehlung, ob Nora für den vorgesehenen privaten LAN-Betrieb „gut genug“ ist – und was für eine nächste Version Priorität hätte.

Die Bewertung soll auch klar benennen, welche Findings bewusst nicht umgesetzt wurden und ob diese Entscheidungen unter den genannten Prämissen tragfähig sind.
