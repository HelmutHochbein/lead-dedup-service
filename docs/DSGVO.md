# DSGVO / Datenschutz & Design-Risiken

Dieser Service hält eine **personenbezogene Datenhaltung außerhalb HubSpot** (die Tabelle
`lead_hashes`). Dieses Dokument fasst Verarbeitung, Löschkonzept, Schlüssel-Handling und
die Design-Annahmen zusammen.

## Verarbeitungsverzeichnis (Kurzform)

| Punkt | Beschreibung |
|---|---|
| **Zweck** | Dubletten-Erkennung vor dem Ankauf von Sales-Leads (AcmeCo, Energielösungen) von DAA. |
| **Betroffene** | Personen, deren Kontaktdaten als Leads bei DAA bzw. in HubSpot vorliegen. |
| **Datenkategorien** | Telefonnummer und E-Mail-Adresse — gespeichert als **SHA1-Hash** (Lookup) und als **Fernet-verschlüsselter** Klartext (nur für die 409-Rückgabe). Zusätzlich: HubSpot-Kontakt-ID, Quelle, Zeitstempel. |
| **Kein Klartext** | Roher Klartext wird **nicht** persistiert. Klartext existiert nur transient zur Normalisierung und liegt sonst ausschließlich Fernet-verschlüsselt vor. |
| **Empfänger** | DAA erhält im 409-Fall die entschlüsselten Originalwerte der matchenden Felder (Telefon/E-Mail) zurück — diese Daten hatte DAA bereits (sie haben den Lead). |
| **Speicherort** | Eigene Postgres-DB (Railway, Instanz „AcmeCo"). |
| **Rechtsgrundlage** | Berechtigtes Interesse (Vermeidung von Doppelankäufen) — durch DPO/Recht final zu bewerten. |

## Löschkonzept

- Die Tabelle wird über das HubSpot-Webhook-Event **`contact.deletion`** mit Löschungen in
  HubSpot synchron gehalten: Wird ein Kontakt in HubSpot gelöscht, entfernt
  `/hubspot/contact-sync` den zugehörigen Eintrag (`delete_by_hubspot_id`).
- HubSpot bleibt **Single Source of Truth**; die Lookup-Tabelle ist abgeleitet und folgt
  HubSpot. Ein Betroffenenrechte-Löschauftrag in HubSpot propagiert damit automatisch.
- Es gibt keinen eigenen Aufbewahrungs-Zeitraum über HubSpot hinaus — der Datenbestand
  spiegelt den aktuellen HubSpot-Kontaktbestand.

## Fernet-Key-Handling & -Risiko

- Der `FERNET_KEY` liegt **ausschließlich in der ENV** — nie in DB, Repo oder Logs.
- **Key-Verlust:** Alle `_enc`-Werte werden unbrauchbar. Der Hash-Lookup (200/409)
  funktioniert weiter, aber der 409-Body kann keine entschlüsselten Originalwerte mehr
  liefern. Abhilfe nur durch erneuten Backfill aus HubSpot (überschreibt die `_enc`-Werte
  mit dem neuen Key).
- **Key-Rotation** erfordert daher einen erneuten Backfill (Re-Encrypt aller Werte).
- Fernet ist **nicht-deterministisch** (zufälliges IV pro Verschlüsselung) → über die
  `_enc`-Spalten kann nicht gesucht werden. Gesucht wird **immer** über die Hash-Spalten.

## Logging

- Geloggt werden Ergebnis (match/no-match, welches Feld) und Antwortlatenz des DAA-Checks;
  Fälle nahe der 40-Sekunden-Grenze separat als WARNING.
- **Niemals** geloggt: Klartext, PII-Hashes oder Secrets.

## Design-Annahmen (wichtig)

1. **Erkennung nur bei HubSpot-Existenz:** Eine Dublette wird nur erkannt, wenn der Lead
   als Kontakt **in HubSpot existiert** und über Backfill/Sync in `lead_hashes` gelandet
   ist. **Konsequenz:** Alle Lead-Quellen müssen zuverlässig in HubSpot landen, sonst ist
   die Erkennung unvollständig (ein nicht in HubSpot vorhandener Lead gilt als „unbekannt"
   → DAA verkauft ihn).
2. **Identische Normalisierung wie DAA (verifiziert):** Der Hash matcht nur, wenn DAA
   Telefon nach E.164 (Region DE) und E-Mail per trim+lowercase normalisiert, bevor SHA1
   gebildet wird. Gegen die offiziellen Beispielwerte der DAA-Doku **V1.1** ist das
   bestätigt (`+4917612345678` → `12d4…5e1b`, `example@daa.net` → `5365…a3ff`, HMAC mit
   Beispiel-Secret → `bd69…ddc1`) und als Golden-Vector-Tests fixiert. Bei DAA-seitigen
   Änderungen der Normalisierung muss [`app/normalize.py`](../app/normalize.py) nachgezogen
   werden.

5. **Signatur optional, aber PII-relevant:** Das DAA-Secret ist laut Doku optional. Ohne
   Secret (`DAA_WEBHOOK_SECRET` leer) prüft der Service keine Signatur und der Endpoint ist
   ungeschützt. Da der **409-Body Klartext-PII** zurückgibt, ist ein Secret dringend
   empfohlen — sonst kann ein Dritter mit URL + gültigem Hash Telefon/E-Mail bekannter
   Kontakte auslesen. Unsignierte Requests werden als WARNING geloggt.
3. **SHA1** ist hier ein Abgleichs-Hash (Interoperabilität mit DAA), keine
   Passwort-/Sicherheits-Hashfunktion. Der Vertraulichkeitsschutz der Klartextwerte beruht
   auf der Fernet-Verschlüsselung, nicht auf SHA1.
4. **Eventual Consistency beim Sync:** `/hubspot/contact-sync` antwortet sofort mit `200`
   und verarbeitet im Hintergrund. Bei einem Enrichment-Fehler kann ein Event verloren
   gehen (HubSpot retryt nach `200` nicht); abgefedert durch Logging + internen Retry. Ein
   erneuter Backfill stellt Konsistenz wieder her.
