# Umzug vom bisherigen Add-on „MOVA Local“ zu diesem Fork

Für alle, die `JustAnotherPU/mova-local-ha` installiert haben. Der Fork ist für Home Assistant ein eigenes Add-on mit leerem Datenordner. Der Umzug holt Einstellungen, Roboter, Karten und Sicherungen aus dem bisherigen Add-on. Dieses wird nur gelesen und bleibt installiert, bis du es selbst entfernst.

## Vorher

Eine Sicherung von Home Assistant anlegen (Einstellungen → System → Backups).

## Schritte

1. Einstellungen → Add-ons → Add-on-Store → Menü oben rechts → Repositories: `https://github.com/hubelbubel/ha-mova-local` hinzufügen.
2. „MOVA Local (Fork)“ installieren, aber noch nicht starten. Home Assistant baut es auf deinem Gerät, das dauert einige Minuten.
3. Im bisherigen „MOVA Local“ „Beim Booten starten“ und „Watchdog“ ausschalten und es stoppen. Beide brauchen dieselben Anschlüsse und dürfen nie zugleich laufen.
4. „MOVA Local (Fork)“ starten und die Benutzeroberfläche öffnen. Unter „Roboter“ steht „Umzug vom bisherigen Add-on“.
5. „Alles übernehmen“ antippen und warten, danach „Jetzt neu starten“.
6. Unter „Roboter“ prüfen, ob alle Roboter „Verbunden“ sind. Das kann einige Minuten dauern.
7. Im Fork „Beim Booten starten“ und „Watchdog“ einschalten.

Das bisherige Add-on erst nach ein paar Tagen ohne Auffälligkeiten deinstallieren.

## Was bleibt gleich

| Was | Warum |
|---|---|
| Entitäten, Automationen, Verlauf | Die Kennungen hängen an der Seriennummer des Roboters, nicht am Add-on. |
| Zertifikat | Liegt unter `/ssl`, der Pfad wird mit übernommen. |
| DNS und Internetsperre im Router | Adresse und Anschlüsse sind dieselben. |

Neu ist die Adresse der Benutzeroberfläche. Eigene Links auf die alte Seite müssen angepasst werden.

## Zurück

Den Fork stoppen, seinen Autostart ausschalten und das bisherige Add-on starten. Es hat seine Daten noch. Änderungen aus der Zwischenzeit an den Listen des Add-ons (etwa Kartensicherungen) fehlen dort, die Karte selbst liegt im Roboter.

## Wenn der Knopf nicht hilft

Der Knopf kann eine verschlüsselte Sicherung nicht lesen. Dann von Hand:

1. Im bisherigen Add-on unter „Konfiguration“ → Menü → „Als YAML bearbeiten“ alles kopieren und im Fork an derselben Stelle einfügen. Auch `device_*` und `extra_robots` gelten dort, solange auf der Seite „Roboter“ noch nichts gespeichert wurde.
2. Den Fork starten. Die Roboter verbinden sich neu und schicken ihre Karten. Es fehlen dann nur die Kartensicherungen, der Ereignisverlauf und die Fotos im Zwischenspeicher des alten Add-ons.
