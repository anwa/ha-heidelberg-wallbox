# Heidelberg Wallbox für Home Assistant

[English](https://github.com/anwa/ha-heidelberg-wallbox/blob/main/README.md) | **Deutsch**

Liest und steuert eine Wallbox Heidelberg Energy Control über einen
Modbus-TCP-Wandler.
Eingerichtet wird alles in der Oberfläche. Gibt es in der YAML-Konfiguration
schon einen Modbus-Hub für denselben Wandler, nutzt die Integration dessen
Verbindung. So können beide nebeneinander laufen.

**Die Steuerung ist ab Werk aus.** Bis sie in den Optionen eingeschaltet wird,
liest die Integration nur. Die Steuerung wurde an einer echten Wallbox mit
Registerlayout 1.0.8 getestet.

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
- **Konfigurieren** ändert das Abfrageintervall (10 s, möglich sind 5 bis 300 s)
  und schaltet die Steuerung ein.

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

Mit eingeschalteter Steuerung kommen hinzu:

| Entität | Zweck |
|---|---|
| Schalter *Laden* | Startet und stoppt das Laden. Nach jedem Neustart aus |
| Auswahl *Ladestrom* | 6, 10, 12 oder 16 A je Phase, die Stufen der Wallbox. Bleibt über Neustarts erhalten |
| Schalter *Energiemenge begrenzen* | Beendet das Laden nach der gewählten Menge und schaltet sich dann selbst aus |
| Zahl *Energiemenge* | Die Menge dafür in kWh. Bleibt über Neustarts erhalten |
| Sensor *Verbleibende Energie* | Was noch geladen wird, ohne Grenze unbekannt |
| Sensor *Ladesteuerung* | Warum das Fahrzeug lädt oder nicht |

## Steuerung

Es gibt eine Regel: Die Wallbox bekommt den gewählten Strom, wenn der Schalter an
**und** das Laden freigegeben ist. In jedem anderen Fall bekommt sie 0 A.

- **Freigabe** (optional): ein `binary_sensor` oder `input_boolean` mit eigenen
  Bedingungen, zum Beispiel dem Ladestand eines Hausakkus. Nur `on` ist eine
  Freigabe. Aus, unbekannt, nicht verfügbar oder eine fehlende Entität bedeuten
  0 A. Der Schalter kann das nicht umgehen. Ohne Freigabe-Entität entscheidet
  allein der Schalter.
- **Freigabe läuft ab nach** (optional): schützt vor einer Freigabe, die auf `on`
  hängen bleibt. Die Entität muss dann regelmäßig geschrieben werden, der gleiche
  Zustand genügt. Ein Template-Sensor mit Auslöser jede Minute leistet das.
- Ist der Schalter an und kommt die Freigabe zurück, geht das Laden von selbst
  weiter.
- Die Energiemenge zählt ab dem Einschalten von *Energiemenge begrenzen*, auch über
  Pausen hinweg. Die Grenze schaltet sich aus, wenn die Menge geladen ist, das
  Fahrzeug abgesteckt wird oder Home Assistant neu startet. Danach wird ohne Grenze
  geladen, auch wenn eine Automation startet. Geprüft wird bei jeder Abfrage, es
  kann also etwas mehr geladen werden.
- Jeder Befehl wird zurückgelesen und wiederholt, bis die Wallbox ihn übernimmt.
- Wenn Home Assistant stoppt oder der Eintrag neu geladen wird, wird die Grenze
  auf 0 A gesetzt, und der Schalter ist aus.
- Die Wallbox wird mindestens alle 30 s abgefragt, damit ihr Watchdog nicht
  abläuft.

Geschrieben wird nur die Stromgrenze (Register 261). **Nichts anderes darf sie
gleichzeitig setzen**, zum Beispiel eine Automation: Fremde Werte korrigiert die
Integration bei der nächsten Abfrage.

Fällt Home Assistant ganz aus, kann nur die Wallbox selbst das Laden beenden.
Dafür muss ihr Rückfallstrom 0 A sein und ihr Watchdog eingeschaltet. Ist das
nicht so, erscheint eine Meldung unter *Einstellungen → Reparaturen*.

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
  abfragt, bemerkt die Wallbox nicht, wenn eine Automation ausfällt, die den Strom
  vorgibt. Steuert diese Integration, deckt *Freigabe läuft ab nach* diesen Fall
  ab.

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
