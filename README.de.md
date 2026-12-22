# Heidelberg Wallbox für Home Assistant

[English](https://github.com/anwa/ha-heidelberg-wallbox/blob/main/README.md) | **Deutsch**

Liest eine Wallbox Heidelberg Energy Control über einen Modbus-TCP-Wandler aus.
Eingerichtet wird alles in der Oberfläche. Gibt es in der YAML-Konfiguration
schon einen Modbus-Hub für denselben Wandler, nutzt die Integration dessen
Verbindung. So können beide nebeneinander laufen.

**Diese Version liest nur.** Sie kann das Laden weder starten noch stoppen noch
begrenzen.

Dies ist ein inoffizielles Projekt ohne Verbindung zu Heidelberg oder Amperfied.

## Voraussetzungen

- Home Assistant 2026.12 oder neuer
- Eine Heidelberg Energy Control mit eigener Modbus-Adresse. Getestet mit
  Registerstand 1.0.8. Ältere Stände sollten ohne die Steuerwerte funktionieren,
  sind aber nicht an einer echten Wallbox erprobt. Die Connect-Reihe wird nicht
  unterstützt.
- Ein Wandler von RS485 auf Modbus TCP (z. B. von Waveshare). Baudrate und
  Parität werden am Wandler eingestellt und müssen zur Wallbox passen.

## Installation

**Marketplace:** *Einstellungen → Marketplace* öffnen, oben rechts das
Hinzufügen per Link wählen (englisch *Add from link*) und
`https://github.com/anwa/ha-heidelberg-wallbox` eintragen. Danach das Projekt in
der Liste öffnen und installieren.

**Von Hand:** Den Ordner `custom_components/heidelberg_wallbox` nach
`<config>/custom_components/` kopieren und Home Assistant neu starten.

## Einrichtung

*Einstellungen → Geräte & Dienste → Integration hinzufügen → Heidelberg Wallbox*

Einzugeben sind ein Name, Host und Port des Wandlers und die Modbus-Adresse.

- **Neu konfigurieren** ändert Host, Port oder Modbus-Adresse.
- **Konfigurieren** ändert das Abfrageintervall (10 s, möglich sind 5 bis 300 s).

## Betrieb neben einer YAML-Konfiguration

Manche Wandler vertauschen die Antworten, wenn zwei Verbindungen gleichzeitig
fragen. Die Integration sucht deshalb in der YAML-Konfiguration nach einem
Modbus-Hub mit demselben Host und Port:

- **Es gibt einen:** Alle Anfragen laufen nacheinander über diesen Hub. Eine
  zweite Verbindung wird nicht geöffnet. Den Host genau wie in der YAML-Datei
  eintragen; eine IP-Adresse an der einen und ein Hostname an der anderen Stelle
  werden nicht als derselbe Wandler erkannt.
- **Es gibt keinen:** Die Integration nutzt die gemeinsamen Modbus-Verbindungen
  von Home Assistant.

Wurde der Hub aus der YAML-Datei entfernt und Home Assistant neu gestartet,
stellt sich die Integration von selbst um. Home Assistant beendet den Zugriff auf
YAML-Hubs mit Version 2027.10. Der Parallelbetrieb ist für die Zeit der
Umstellung gedacht.

## Entitäten

| Entität | Ab Werk eingeschaltet |
|---|---|
| Ladezustand, Fahrzeug angeschlossen, Laden | ja |
| Scheinleistung, Energie gesamt | ja |
| Energie seit dem Einschalten | nein |
| Strom und Spannung von L1, L2 und L3, aktive Phasen | ja |
| Ladevorgang: Energie, Beginn, Ladedauer, Höchstleistung | ja |
| Letzter Ladevorgang: Energie, Beginn, Ende, Ladedauer, Höchstleistung | ja |
| Ereignis: angesteckt, Laden begonnen, Laden beendet, abgesteckt, Fehler | ja |
| Stromgrenze, Rückfallstrom, Watchdog-Zeit | ja |
| Kleinster und größter in der Wallbox eingestellter Strom | ja |
| Externe Sperre, Fernsperre, Standby erlaubt, Temperatur | ja |

Die Wallbox misst Scheinleistung und Scheinenergie (VA und VAh). Für die Energie
kennt Home Assistant diese Einheit nicht, deshalb steht dort kWh. Die wirkliche
Energie kann etwas niedriger sein.

## Ladevorgänge

Ein Ladevorgang dauert vom Anstecken bis zum Abstecken. Pausen gehören dazu,
zählen aber nicht zur Ladedauer. Die Energie kommt aus dem Gesamtzähler der
Wallbox und stimmt deshalb auch, wenn Home Assistant zwischendurch neu startet.
Ist beim Hinzufügen der Integration schon ein Fahrzeug angesteckt, beginnt der
Ladevorgang in diesem Moment. Anstecken ohne Laden ersetzt den letzten
Ladevorgang nicht.

Die Ereignis-Entität kann Automationen auslösen. „Laden beendet“ und
„abgesteckt“ enthalten die Energie des Ladevorgangs im Attribut `energy`. Bei
„Laden beendet“ nennt das Attribut `reason`, wer beendet hat:

- `vehicle`: Das Fahrzeug fordert nichts mehr an, zum Beispiel weil es voll ist.
  Manche Fahrzeuge laden ab und zu nach, dann kommt das mehrmals vor.
- `wallbox`: Das Laden ist nicht mehr erlaubt, zum Beispiel weil der Strom auf
  0 A gestellt wurde.
- `other`: Alles andere, zum Beispiel ein Fehler.

## Verhalten bei Störungen

- Schlagen Abfragen fehl, bleiben die letzten Werte bis zu zwei Abfragen lang
  stehen. Ab der dritten sind die Entitäten nicht verfügbar.
- **Watchdog:** Die Wallbox geht auf ihren Rückfallstrom, wenn niemand mehr über
  Modbus mit ihr spricht. Auch Lesen zählt dabei. Solange diese Integration
  abfragt, bemerkt die Wallbox nicht, wenn die Automation ausfällt, die den Strom
  vorgibt.

- Für eine Fehlermeldung bitte die Datei aus *Diagnose herunterladen* im Menü der
  Wallbox anhängen. Der Host steht nicht darin.

## Entwicklung

Die Tests starten einen echten Home-Assistant-Kern mit einem nachgebildeten
Modbus-Wandler und brauchen Python 3.14:

```
pip install -r requirements-test.txt
pytest
```

## Lizenz

[MIT](https://github.com/anwa/ha-heidelberg-wallbox/blob/main/LICENSE)
