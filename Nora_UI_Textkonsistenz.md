# Nora – Übersicht: Button-Zustand, Tooltip und Info-Text

**Stand:** Build 281, Commit `16f111f` (18.12.2026)

**Grundsatz:** Tooltips beschreiben die **nächste Aktion** (z. B. „Mikrofon aus“ = Klick schaltet Mikrofon aus). Info-Texte im Chat beschreiben den **neuen Zustand nach dem Klick** – einheitlich in der Kurzform `ein` / `aus` ohne „ist“.

| Control | Ausgangszustand | Tooltip / `aria-label` | Klick → neuer Zustand | Info-Text im Chat |
|---|---|---|---|---|
| **Mikrofon** | aus (Seite geladen) | `Mikrofon ein` | Klick schaltet ein | `Info: Mikrofon ein.` |
| **Mikrofon** | ein | `Mikrofon aus` | Klick schaltet aus | `Info: Mikrofon aus.` |
| **Audio / Stumm** | ein (Button hat Klasse `on`) | `Audio aus` | Klick schaltet stumm | `Info: Audio aus.` |
| **Audio / Stumm** | aus (stumm, ohne `on`) | `Audio ein` | Klick hebt Stummschaltung auf | `Info: Audio ein.` |
| **Video-Modus** | aus | `Video-Modus ein` | Klick schaltet ein | `Info: Video-Modus ein.` |
| **Video-Modus** | ein | `Video-Modus aus` | Klick schaltet aus | `Info: Video-Modus aus.` |
| **Vision (Webcam)** | aus | `Vision ein` | Klick schaltet Vision erfolgreich ein | `Info: Vision ein.` |
| **Vision (Webcam)** | ein | `Vision aus` | Klick schaltet Vision aus | `Info: Vision aus.` |
| **Senden** | jederzeit | `Senden` | Text absenden; kein Toggle | keiner |
| **Texteingabefeld** | jederzeit | Platzhalter `Schreibe mir etwas` | – | keiner |

## Durchgehende Regeln

- **Zustände:** Einheitlich `ein` und `aus` in allen Spalten (kein `aktiv`, `inaktiv` oder `an`).
- **Tooltips / `aria-label`:** `<Name> ein` bzw. `<Name> aus` (beschreibt die nächste Aktion).
- **Info-Texte:** `Info: <Name> ein.` bzw. `Info: <Name> aus.` (identisch zum geklickten Tooltip, durchgehend ohne „ist“ und mit Punkt am Ende).
- **Sonderfälle:** `Info: Antwort unterbrochen.` endet zur Satzzeichen-Konsistenz ebenfalls mit einem Punkt.

## Umsetzungsstand

- **Build 281:** Alle Info-Texte auf die Kurzform `ein` / `aus` umgestellt; `Info: Antwort unterbrochen.` mit Punkt ergänzt. Tooltips und `aria-label` unverändert aus Build 279/280.
