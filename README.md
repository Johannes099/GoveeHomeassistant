# Govee Lights BLE für Home Assistant

Steuert Govee-Leuchten lokal über Bluetooth, auch **jedes Segment einzeln**, und bringt ein Effect Lab für eigene Effekte
mit:

| Modell | Segmente | Effect Lab |
| --- | --- | --- |
| H60A1 (Deckenlampe) | 13 im Ring, dazu das Panel | Szenen, Farbeffekte |
| H617E, H617A, H617C, H617F, H618A (LED-Strips) | 15 | Szenen, Farbeffekte, Malen, Ebenen, Musik |
| H619A (LED-Strip) | 10 | Szenen, Farbeffekte, Malen, Musik |
| H6042, H6072, H607C, H60B2 (Lampen und Lichtleisten) | 5, 8, 13, 3 | Szenen |
| H70C2 (Lichterkette) | 10 | Szenen |
| H605C, H6097, H6099, H66A0, H8604 (TV-Beleuchtung) | 14 | Szenen |
| H6006, H6008, H600A, H600B, H601C (Glühbirnen, Einbaustrahler) | keine | Szenen |

> **Stand 0.4.0:** Die H60A1 läuft über Bluetooth am echten Gerät. Alle anderen Modelle, die Szenen und das Effect Lab
> sind bisher nur mit simulierten Geräten getestet.

Alle Modelle außer der H60A1 laufen nur über Bluetooth. Bei der TV-Beleuchtung teilen sich die Segmente einer
Bildschirmseite die Helligkeit; Kamera- und Videomodus stellst du weiter in der Govee-App ein. Bei der H607C fehlen die
Szenen, die ein eigenes Format haben.

## Warum es mit govee2mqtt so lange dauert

Die H60A1 nimmt über die LAN-Schnittstelle nur Befehle für die ganze Lampe an, Segmentbefehle ignoriert sie dort.
govee2mqtt schickt Segmente deshalb einzeln durch Govees Cloud. Diese Integration nimmt den schnellsten Weg, der gerade
geht:

| Weg | Ganze Lampe | Segmente | Deckenpanel einzeln |
| --- | --- | --- | --- |
| Bluetooth (dauerhaft verbunden) | ja | ja, lokal | ja |
| LAN | ja, lokal | nein | nein |
| Cloud (API-Key) | ja | ja, gleiche Farben in einer Anfrage | nein |

Änderungen, die fast gleichzeitig kommen, etwa aus einer Szene, werden zusammengefasst: Es gibt einen Befehl pro Farbe
statt einen pro Segment. Beim Ziehen am Farbregler wird nur der neueste Wert gesendet.

## Voraussetzungen

- Home Assistant 2026.3 oder neuer
- Für schnelle Segmente: ein Bluetooth-Adapter in Home Assistant oder ein
  [ESPHome-Bluetooth-Proxy](https://esphome.io/projects/?type=bluetooth) in der Nähe der Lampe. Ein Shelly reicht nicht:
  Er leitet nur Bluetooth-Meldungen weiter und
  [kann keine Verbindungen aufbauen](https://www.home-assistant.io/integrations/shelly/#bluetooth-support)
- Für das LAN: in der Govee-Home-App bei der Lampe die **LAN-Steuerung** einschalten und der Lampe im Router eine feste
  IP-Adresse geben
- Als Ersatz ohne Bluetooth: ein Govee-API-Key (derselbe wie bei govee2mqtt)

## Installation

1. In HACS oben rechts auf die drei Punkte, dann **Benutzerdefinierte Repositories**.
2. `https://github.com/Johannes099/GoveeHomeassistant` mit dem Typ **Integration** hinzufügen.
3. **Govee Lights BLE** herunterladen und Home Assistant neu starten.
4. **Einstellungen > Geräte & Dienste > Integration hinzufügen > Govee Lights BLE**. Eine Lampe in Bluetooth-Reichweite wird
   auch von selbst gefunden. Trage alle Wege ein, die du hast.

Über **Neu konfigurieren** lassen sich die Angaben später ändern.

## Snapshots und Seitenleiste

Mit Bluetooth erscheint in der Seitenleiste **Govee** (nur für Administratoren). Dort färbst du Segmente und Panel wie
unter „Subsection“ in der Govee-App, und die Lampe zieht sofort mit.

![Segmentring, Farben und Snapshots](docs/panel.png)

1. Segmente antippen, Farbe und relative Helligkeit wählen. **Aus** macht die Auswahl dunkel, zum Beispiel das Panel.
2. Namen eingeben und speichern.
3. Der Snapshot steht im Dashboard bei der Lampe unter **Effekt** und lässt sich auch in Automationen verwenden:

```yaml
action: light.turn_on
target:
  entity_id: light.deine_lampe
data:
  effect: 1% blue
```

Snapshots liegen in Home Assistant und laufen ohne Cloud. Die Liste aus der Govee-App lässt sich über Bluetooth nicht
abrufen. Du kannst aber einen Snapshot in der App starten und das, was die Lampe zeigt, hier unter einem Namen speichern.

## Effect Lab

Der zweite Reiter der Seitenleiste. Was du dort baust, läuft auf dem Gerät selbst.

![Farbeffekt im Effect Lab](docs/effect-lab.png)

- **Szenen**: Govees Szenen für das Modell, 240 bei der H617E. Sie stehen auch in der Effektliste des Lichts.
- **Farbeffekt**: bis zu vier Effekte kombinieren, mit bis zu acht Farben und Tempo.
- **Malen**: jedes einzelne Licht färben (30 bei der H617E) und das Bild bewegen.
- **Ebenen**: Vorlagen und Szenen Ebene für Ebene ändern.
- **Musik**: vier Modi für das Mikrofon des Strips.

Mit **Live** zeigt das Gerät jede Änderung sofort. Gespeicherte Effekte stehen oben in der Effektliste des Lichts.

## Von „Govee LED BLE“ umsteigen

Ein Strip nimmt nur eine Bluetooth-Verbindung an. Deaktiviere ihn zuerst unter **Geräte & Dienste > Govee LED BLE**, dann
füge ihn hier hinzu. Eigene Effekte aus dem Effect Studio werden nicht übernommen.

## Entitäten

- **Lampe oder Strip**: an/aus, Helligkeit, Farbe, Weißtemperatur, Effekt
- **Panel** (H60A1): das Deckenpanel allein (nur mit Bluetooth)
- **Ring** (H60A1): alle 13 Segmente zusammen
- **Segment 1, 2, 3 …**: Farbe und Helligkeit, relativ zur Helligkeit der Lampe (nicht bei Glühbirnen)

Ein Segment, das bei ausgeschalteter Lampe eingeschaltet wird, leuchtet allein. Geht das letzte leuchtende Segment aus,
geht auch die Lampe aus. Ohne Bluetooth kann das Panel dabei nicht getrennt geschaltet werden.

## Hinweise

- **Neben govee2mqtt:** Beide können laufen. govee2mqtt belegt aber den Port 4002, dann kann diese Integration über das
  LAN nur senden und den Zustand nicht lesen. Mit Bluetooth spielt das keine Rolle.
- **Eine Bluetooth-Verbindung zur Zeit:** Solange Home Assistant verbunden ist, erreicht die Govee-App die Lampe
  vermutlich nur über WLAN. Auch eine zweite Bluetooth-Integration für dieselbe Lampe stört.
- **Lampe bleibt nicht verfügbar:** Der Grund steht in der Seitenleiste unter dem Namen der Lampe. Oft hilft es, die
  Govee-App zu schließen und die Lampe 10 Sekunden vom Strom zu nehmen, weil sie nur eine Verbindung annimmt.
- **Weiß und Farbe zusammen:** Laut Govee-App geht das weiße Hauptlicht aus, sobald Segmente eine Farbe bekommen.

## Fehler melden

Unter **Geräte & Dienste > Govee Lights BLE > Drei Punkte > Diagnose herunterladen** steht, welcher Weg genutzt wurde und wie
lange der letzte Befehl gedauert hat. Adressen und Schlüssel sind darin geschwärzt.

## Entwicklung

```bash
uv venv -p 3.14 && uv pip install -r requirements_test.txt
pytest && ruff check .
```

MIT-Lizenz, siehe [LICENSE](LICENSE) und [NOTICE.md](NOTICE.md). Kein Produkt von Govee.
