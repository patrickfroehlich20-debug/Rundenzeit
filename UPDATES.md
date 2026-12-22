# Rundenzeit für Windows

Über **Code → Download ZIP** das Projekt herunterladen, vollständig entpacken und **Start.cmd** öffnen. Python ab 3.9 mit Tk und SQLite wird vorausgesetzt. Details stehen in [Anleitung.txt](Anleitung.txt).

Ab Version 0.9 sucht die App beim Start nach Updates. Installiert wird per Klick in der Fahrerauswahl. Ohne Netzwerk funktioniert die lokale Zeitnahme weiter.

## Neue Version bereitstellen

1. Programmversion in Rundenzeit.py und Tests anpassen. Die Schnittstelle Rundenzeit-Windows-1 aktualisiert nur Rundenzeit.py. Keine neuen Abhängigkeiten über diesen Weg einführen.
2. Tests mit `python -m unittest -v` ausführen und die geprüfte Programmdatei auf main übernehmen.
3. Den vollständigen Commit-Hash und den SHA-256-Wert der exakten Bytes von Rundenzeit.py aus diesem Commit ermitteln. Auf Windows können lokale Zeilenenden abweichen.
4. Erst danach die Felder version, commit und sha256 in update.json auf main aktualisieren. Die Versionsnummer besteht aus zwei durch einen Punkt getrennten Zahlen. Vorherige Versionen werden nicht automatisch installiert.

Die App vertraut Schreibberechtigten dieses Repositorys. Die Prüfsumme schützt vor Übertragungsfehlern, sie ersetzt keine eigenständige Signatur. Keine Nutzerdaten hochladen.
