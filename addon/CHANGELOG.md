# Änderungen

## 0.5.0

- Klare Trennung: MOVA Hub kümmert sich um Einrichtung und Verbindung der Roboter, bedient wird alles im MOVA Cockpit. Die Seite des Add-ons öffnet jetzt direkt die Roboter und führt mit einem Knopf ins Cockpit.
- Der Karteneditor auf der Seite des Add-ons entfällt. Karte ansehen und bearbeiten, Räume, Sicherungen und Fahrspur gibt es im MOVA Cockpit ab 1.5.0 unter „Karte“, die Reihenfolge der Räume unter „Einstellungen“.
- Was das Cockpit nicht kann, bleibt unter „Seltene Kartenfunktionen“: neu kartieren, Karte löschen, Etagen, Wände verschieben, Kurzbefehle und weitere Ruhezeiten (englisch).
- Entitäten, Karten, Sicherungen und Einstellungen bleiben gleich.

## 0.4.7

- Live-Video: Die Kamera bleibt nach dem Schließen oder einem Fehlstart noch 20 Sekunden bereit, damit der nächste Aufruf schneller ein Bild bekommt.
- Live-Video: Scheitern mehrere Starts hintereinander, startet sich das Add-on selbst neu, höchstens alle 30 Minuten und 3-mal am Tag, nie während jemand zusieht.
- Live-Video: Die Fehlermeldung nennt die Ruhezeit nur noch, wenn sie gerade gilt.
- Neuer Sensor „Antiscalant Time Left“: Restzeit des Entkalkers in Stunden, sofern der Roboter sie zählt.

## 0.4.6

- Aufgeräumte Karte: Mit der neuen Option `map_clean` gibt es je Roboter eine zweite Karte ohne die falschen Flächen, die der Laser hinter Spiegeln und Fenstern sieht. Die bisherige Karte bleibt unverändert. Ab Werk aus.
- Neuer Sensor „Washing What“: unterscheidet die Stationsreinigung (`station`) von der Moppwäsche (`mops`). Erkannt wird nur eine Stationsreinigung, die über Home Assistant gestartet wurde.

## 0.4.5

- iPhone: Die Seite reicht jetzt bis zum unteren Bildschirmrand, und die Navigationsleiste sitzt tiefer.
- iPhone: Der leere Streifen unter der Kopfzeile von Home Assistant ist weg.
- E30 Ultra: Meldet er sich als „dreame.vacuum.r2427a“, wird er jetzt erkannt. Der Hinweis dazu entfällt, und die Routen „Intensiv“ und „Tief“ stehen beim Wischen zur Wahl.

## 0.4.4

- DNS-Prüfung in der Einrichtung: Ist die Umleitung im Router nur für die Roboter eingetragen, meldet die Prüfung keinen Fehler mehr. Sind alle Roboter verbunden, gilt sie als bestanden, vorher steht dort „UNCLEAR“ (unklar).

## 0.4.3

- Behoben: Beim Umzug vom bisherigen Add-on MOVA Local kamen die Einstellungen nicht mit. Danach stand nur ein Roboter mit dem Namen „MOVA V50 Ultra“ da, und weitere Roboter und das Zertifikat fehlten.
- Schon umgezogen? Das bisherige Add-on stoppen, unter „Roboter“ auf „Noch einmal übernehmen“ tippen, danach auf „Jetzt neu starten“.
- Fehlen die Einstellungen in der Sicherung, bricht der Umzug jetzt mit einer Meldung ab.

## 0.4.2

- Das Add-on heißt jetzt MOVA Hub. Entitäten, Einstellungen und Daten bleiben gleich.

## 0.4.1

- Ruhezeit und Laden zu günstigen Zeiten: Beginn und Ende kommen auch dann beide am Roboter an, wenn du sie direkt nacheinander änderst.
- Fahrspur bei „Erst saugen, dann wischen“: Die Spur vom Saugen bleibt beim Wischen erhalten.
- Fahrspur: Gerade Strecken werden nicht mehr verschoben gezeichnet.
- Frühere Reinigungen werden der richtigen Karte zugeordnet.
- Bei einigen Modellen erschienen Teppiche auf der gespeicherten Karte als Wände. Das ist behoben.

## 0.4.0

- Neue Oberfläche auf Deutsch, gemacht für das Handy: Sperrzonen, Wände, Teppiche und Möbel auf der Karte antippen, verschieben, in der Größe ändern und löschen, mit Rückgängig und einem Speichern-Knopf.
- Räume auf der Karte umbenennen, einstellen, teilen und verbinden.
- Karte, Räume, Sicherungen und Fahrspur für jeden Roboter, nicht nur für den ersten.
- Mehrere Roboter unter „Roboter“ anlegen und ändern, ohne JSON.
- Genaue Fahrspur der laufenden und früherer Reinigungen, auch für MOVA Cockpit.
- Routen „Intensiv“ und „Tief“ beim Wischen für E40 Ultra und E30 Ultra.
- Umzug vom bisherigen Add-on MOVA Local mit einem Knopf.
