# HubSpot-Integration einrichten (CLI-/Projekt-Plattform)

Diese Anleitung beschreibt den **neuen** HubSpot-Developer-Weg (`hs project`,
versionierte Konfiguration), nicht die auslaufenden „Legacy Apps". Der FastAPI-Service
läuft extern (Railway); HubSpot ruft ihn per Webhook auf und wird per API gelesen.

> **Warum dieser Weg?** Für eine Integration, die **beides** braucht — Kontakte lesen
> *und* Webhooks empfangen — empfiehlt HubSpot eine **projekt-basierte (private) App**.
> Sie liefert beides aus einer App: ein **statisches Access Token** (Reads) und ein
> **Client Secret** (Webhook-v3-Signatur). *Service Keys* können keine Webhooks; voller
> *OAuth*-Flow lohnt nur für Marketplace-/Multi-Account-Apps.

## 0. Voraussetzungen

- Node.js installiert, dann die HubSpot CLI:
  ```bash
  npm install -g @hubspot/cli@latest
  hs init          # einmalig: verbindet die CLI mit deinem HubSpot-Account
  ```
- Der Service ist deploybar und bekommt eine **öffentliche URL** (Railway).

## 1. Projekt anlegen / dieses Repo nutzen

Das HubSpot-Projekt liegt versioniert in [`hubspot/`](../hubspot/):

```
hubspot/
  hsproject.json                  # Projekt-Metadaten (platformVersion)
  src/app/app.json                # App-Definition + Scope + Auth
  src/app/webhooks/webhooks.json  # targetUrl + Event-Subscriptions
```

Falls du lieber frisch startest: `hs project create` und die Inhalte aus diesem
Ordner übernehmen.

## 2. Scope (begründet)

In [`app.json`](../hubspot/src/app/app.json) ist genau **ein** Scope gesetzt:

| Scope | Warum nötig |
|---|---|
| `crm.objects.contacts.read` | Der Sync lädt bei `creation`/`propertyChange` den Kontakt nach (Webhook-Payload enthält phone/email nicht zuverlässig); der Backfill liest alle Kontakte. **Nur lesen** — wir schreiben/löschen in HubSpot nichts (HubSpot ist System of Record). |

Mehr Scopes sind bewusst nicht gesetzt (Datensparsamkeit).

## 3. Webhook-Subscriptions

In [`webhooks.json`](../hubspot/src/app/webhooks/webhooks.json):

- `targetUrl` → `https://<deine-railway-domain>/hubspot/contact-sync`
- `maxConcurrentRequests` → Throttling (5 ist für ~200 Leads/Monat reichlich).
- Subscriptions:
  - `contact.creation` — neue Kontakte landen in der Tabelle.
  - `contact.propertyChange` **für `phone`** und **für `email`** (je eine Subscription) —
    nur relevante Property-Änderungen lösen einen Sync aus.
  - `contact.deletion` — gelöschte Kontakte werden aus der Tabelle entfernt (Löschkonzept).

**Signatur-Zusammenhang:** HubSpot signiert jeden Webhook-Call mit dem **Client Secret**
(v3 = HMAC-SHA256 über Methode + volle URL + Body + Timestamp). Der Service lehnt jeden
Call ohne gültige Signatur mit `401` ab — `HUBSPOT_CLIENT_SECRET` muss daher korrekt
gesetzt sein, sonst kommt **kein** Event durch. Der Timestamp wird gegen ein 5-Minuten-
Fenster geprüft (Replay-Schutz; HubSpot-Timestamp ist in **Millisekunden**).

## 4. Reihenfolge (wichtig!)

1. **Service auf Railway deployen** → öffentliche URL existiert.
2. In `webhooks.json` die `targetUrl` auf diese URL setzen.
3. **`hs project upload`** — lädt App + Webhook-Subscriptions hoch.
4. **Token + Secret holen und in die Service-ENV eintragen:**
   - **Access Token**: in der App (Auth/Token-Bereich) → `HUBSPOT_ACCESS_TOKEN`.
   - **Client Secret**: in der App unter *Auth* → `HUBSPOT_CLIENT_SECRET`.
   - (Service neu starten/Variablen setzen, damit sie geladen werden.)
5. **Backfill** einmalig laufen lassen (braucht nur das Access Token, keine Webhook-URL):
   ```bash
   uv run python -m scripts.backfill
   ```

## 5. End-to-End-Test

1. **Create:** Testkontakt in HubSpot mit Telefon + E-Mail anlegen → prüfen, dass ein
   Eintrag mit passender `hubspot_contact_id` in der Tabelle erscheint.
   ```sql
   SELECT hubspot_contact_id, phone_hash, email_hash, source FROM lead_hashes
   WHERE hubspot_contact_id = '<ID>';
   ```
2. **Update:** Telefonnummer am Kontakt ändern → `phone_hash` aktualisiert sich.
3. **Delete:** Kontakt löschen → Eintrag verschwindet.

> **Sandbox-Hinweis:** In Sandbox-Projekten feuern Webhooks manchmal nicht zuverlässig.
> Im Zweifel im Produktiv-Account (oder mit erneutem `hs project upload`) testen und die
> Service-Logs auf eingehende `/hubspot/contact-sync`-Calls prüfen.

## 6. Wie der DAA-Check davon abhängt

Der DAA-Dubletten-Check erkennt einen Lead nur dann als Dublette, wenn der zugehörige
Kontakt **in HubSpot existiert** und über Backfill/Sync in `lead_hashes` gelandet ist.
Damit die Erkennung vollständig ist, müssen **alle Lead-Quellen zuverlässig in HubSpot
landen** (siehe [DSGVO.md](DSGVO.md), Abschnitt Annahmen).
