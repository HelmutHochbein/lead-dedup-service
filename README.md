# DAA Dubletten-Prüf-Service (AcmeCo)

Eigenständiger FastAPI-Service, der als **synchroner Dubletten-Prüf-Endpoint** für
unseren Lead-Lieferanten **DAA** dient. Der Service pflegt eine eigene, ausschließlich
dem schnellen Lookup dienende Tabelle und hält sie über HubSpot-Backfill und Echtzeit-
Webhooks mit HubSpot (System of Record) konsistent.

## Was macht der Service?

DAA schickt **vor** dem Lead-Verkauf einen synchronen Webhook mit SHA1-Hashes von
Telefon und E-Mail. Wir antworten:

- **200 OK** = Lead unbekannt → DAA verkauft ihn an uns.
- **409 Conflict** = Lead bereits bekannt → DAA storniert (+ wir geben die
  entschlüsselten Originalwerte der matchenden Felder zurück).

Die Antwort muss in **unter 40 Sekunden** erfolgen, sonst Timeout → DAA verkauft
trotzdem. Der DAA-Check ist daher ein reiner lokaler DB-Lookup ohne externe Aufrufe.

> **Signatur (X-DAA-Signature):** DAA signiert den Request per HMAC-SHA1 über den
> rohen Body — **nur wenn** im DAA-Kundenadminbereich ein Secret hinterlegt ist. Das
> Secret ist bei DAA **optional**: ist `DAA_WEBHOOK_SECRET` leer, akzeptiert der Service
> auch unsignierte Requests (und loggt eine WARNING). **Empfehlung:** ein Secret setzen,
> da der 409-Body Klartext-PII (Telefon/E-Mail) zurückgibt — ohne Signatur könnte ein
> Dritter mit der URL + einem gültigen Hash diese Werte abrufen.
>
> Normalisierung, Hashes und HMAC-Berechnung sind gegen die offiziellen DAA-Beispielwerte
> (Doku V1.1) als Tests abgesichert (`tests/test_normalize.py`, `tests/test_security.py`).

## Architektur (drei Datenflüsse)

1. **DAA-Check** (synchron, latenzkritisch): `POST /daa/check-duplicate` → Lookup in
   `lead_hashes` → 200/409.
2. **Initial-Load** (einmalig): `scripts/backfill.py` lädt alle bestehenden HubSpot-
   Kontakte in die Tabelle.
3. **Laufender Sync** (Echtzeit): HubSpot-Webhook → `POST /hubspot/contact-sync` →
   Tabelle aktualisieren (create/update/delete).

## Datenhaltung & Verschlüsselung

Wir speichern **keinen rohen Klartext** (DSGVO). Pro Eintrag in `lead_hashes`:

- `phone_hash`, `email_hash`: SHA1 (lowercase hex), **indexiert** — ausschließlich für
  den Lookup. Es wird **immer** über diese Spalten gesucht.
- `phone_enc`, `email_enc`: der Klartext **Fernet-verschlüsselt** (`cryptography`,
  Key aus ENV `FERNET_KEY`). Dient **nur** dazu, im 409-Fall den ungehashten
  Originalwert an DAA zurückzugeben.

> **Fernet ist nicht-deterministisch** (zufälliges IV pro Verschlüsselung). Über die
> `_enc`-Spalten kann **nicht** gesucht werden — Suche läuft immer über die Hash-Spalte,
> Entschlüsselung nur zur Ausgabe der matchenden Felder im 409-Body.

> **Key-Risiko:** Der `FERNET_KEY` liegt ausschließlich in der ENV — nie in DB, Repo
> oder Logs. **Key-Verlust = alle `_enc`-Werte unbrauchbar** (der Lookup über Hashes
> funktioniert weiter, aber der 409-Body kann keine Originalwerte mehr liefern).

## Normalisierung (kritisch)

Der Hash matcht nur bei **exakt identischer Normalisierung** wie bei DAA. Es gibt **eine**
zentrale Funktion ([app/normalize.py](app/normalize.py)), die überall verwendet wird:

- Telefon → E.164 (`phonenumbers`, Default-Region `DE`) → SHA1.
- E-Mail → `strip().lower()` → SHA1.

## Lokales Setup

```bash
uv sync                       # venv + Abhängigkeiten
cp .env.example .env          # ENV befüllen
uv run pytest                 # Tests
uv run uvicorn app.main:app --reload
```

`GET /health` muss `200` liefern.

### FERNET_KEY generieren

```bash
uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

### Tests

Tests laufen gegen eine in-memory **SQLite** (kein Postgres/Docker nötig):

```bash
uv run pytest
```

## Backfill (Initial-Load)

```bash
uv run python -m scripts.backfill
```

Idempotent und wiederaufnehmbar (Upsert über `hubspot_contact_id`).

## HubSpot-Integration

Die HubSpot-App wird über die **CLI-/Projekt-Plattform** verwaltet (`hubspot/`-Verzeichnis,
`hs project upload`). Schritt-für-Schritt: [docs/HUBSPOT_SETUP.md](docs/HUBSPOT_SETUP.md).

## Railway-Deploy

1. AcmeCo-Instanz: Postgres-Service anlegen → `DATABASE_URL`.
2. ENV-Variablen setzen (siehe [.env.example](.env.example)), inkl. frisch generiertem
   `FERNET_KEY`.
3. Service deployen (Dockerfile). `GET /health` prüfen.
4. Alembic-Migration ausführen.
5. Erst danach HubSpot-Webhook-`targetUrl` auf die Railway-URL setzen.

## DSGVO

Diese Tabelle ist eine personenbezogene Datenhaltung außerhalb HubSpot. Details,
Löschkonzept und Design-Annahmen: [docs/DSGVO.md](docs/DSGVO.md).
