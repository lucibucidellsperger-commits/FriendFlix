# FriendFlix

FriendFlix ist eine private Foto- und Videomediathek für einen Freundeskreis. Du kannst sie lokal ausprobieren oder später auf einem eigenen Server bereitstellen. Dieses Paket wurde lokal erstellt. Es wurde keine Website veröffentlicht und kein Hosting-Konto eingerichtet.

## Unter Windows ausprobieren

1. Installiere [Python 3.13](https://www.python.org/downloads/) und aktiviere bei einem klassischen Installer die Option **Add Python to PATH**. Entpacke das ZIP vollständig.
2. Öffne den Ordner **FriendFlix** im Explorer. Klicke in die Adressleiste, tippe `powershell` und drücke Enter. Führe dort aus:

   ```powershell
   python server.py admin
   python server.py serve
   ```

   Der erste Befehl fragt deinen Admin-Namen und ein Passwort mit mindestens zwölf Zeichen ab. Bei der Passworteingabe bleiben die Zeichen unsichtbar. Den ersten Befehl brauchst du einmal pro Admin-Konto. Wenn Windows Python über den Launcher eingerichtet hat, kannst du in beiden Befehlen `python` durch `py -3.13` ersetzen.

3. Öffne [FriendFlix auf diesem PC](http://127.0.0.1:8765) und melde dich an. Lass das PowerShell-Fenster geöffnet. Mit **Strg+C** beendest du den lokalen Server.
4. Erstelle unter **Verwaltung → Einladungen** einen Code. Öffne dieselbe Adresse in einem privaten Browserfenster und wähle **Mit Einladung registrieren**, um ein zweites Konto zu testen. Die Adresse mit `127.0.0.1` ist ausschließlich auf deinem PC erreichbar.

## Auf dem Handy im eigenen WLAN testen

1. Verbinde PC und Handy mit demselben vertrauenswürdigen Heim-WLAN. Beende den bisherigen FriendFlix-Server in PowerShell mit **Strg+C**.
2. Gib in PowerShell `ipconfig` ein. Suche unter deinem verbundenen WLAN-Adapter die **IPv4-Adresse**. Gib sie beim Neustart an. Ersetze die Beispieladresse durch die Adresse deines PCs:

   ```powershell
   python server.py serve --lan 192.168.1.25
   ```

3. Lass PowerShell offen. Öffne die angezeigte Adresse mit `http://` und dem Port `8765` in Safari oder Chrome auf dem Handy. Melde dich mit deinem bestehenden Konto an.
4. Wenn das Handy die Seite nicht erreicht, prüfe zuerst, ob beide Geräte im selben WLAN sind und das Handy im Hauptnetz statt im Gastnetz angemeldet ist. Falls Windows beim Start nach Firewall-Zugriff für Python fragt, erlaube den Zugriff höchstens für **private Netzwerke**.

Der WLAN-Modus ist für den kurzen Test im Heimnetz gedacht. Er verwendet unverschlüsseltes HTTP. Beende ihn danach mit **Strg+C**. Für regelmäßige Nutzung und Zugriff von außerhalb des Heimnetzes verwende die HTTPS-Anleitung weiter unten.

## FriendFlix benutzen

- **Mediathek** zeigt Fotos und Videos aller freigeschalteten Mitglieder. Die Suche berücksichtigt Titel, Profilnamen und Albumnamen.
- **Alben** lassen sich gemeinsam nutzen. Beim Upload oder später in der Detailansicht kannst du ein Medium einem Album zuordnen. Wenn du ein Album löschst, bleiben seine Medien in der Mediathek.
- **Upload** erlaubt JPEG, PNG, WebP, MP4 und WebM bis 100 MiB pro Datei. Der Server prüft Größe, Inhaltssignatur und Formatangabe. Der Browser spielt die Originaldatei ab. Für breite Kompatibilität eignet sich MP4 mit H.264-Video und AAC-Ton. Dateien werden nicht umgewandelt.
- **Profile** zeigen Anzeigenamen und freiwillige Kurzbeschreibungen. Eigene Medien, Alben und Kommentare kannst du löschen. Die Verwaltung kann auch Inhalte anderer Mitglieder löschen.
- **Verwaltung** erstellt oder widerruft Einladungscodes und sperrt oder entsperrt Mitglieder. Beim Sperren werden ihre Sitzungen beendet. Bereits geteilte Inhalte bleiben in der Gruppe sichtbar, bis sie gelöscht werden.
- Teile Medien, auf denen andere Personen erkennbar sind, nur mit deren Einverständnis. Angemeldete Mitglieder können Medien auf ihrem Gerät speichern. Bereits gespeicherte Kopien lassen sich durch späteres Löschen in FriendFlix nicht zurückholen.

## Später online bereitstellen

### Ohne eigenen Server und ohne eigene Domain

Das Paket enthält eine Render-Konfiguration. Render stellt eine HTTPS-Adresse bereit. Der Blueprint legt einen kostenpflichtigen Starter-Webdienst mit 5 GB dauerhaftem Speicher in Frankfurt an. Prüfe den Preis vor dem Bestätigen. [Render-Preise](https://render.com/pricing)

1. Lege ein privates Git-Repository an und lade den **Inhalt** des FriendFlix-Ordners hoch. Die Datei `render.yaml` gehört ins Hauptverzeichnis. Lade keine Datenbank, Medien, Sicherungen oder Zugangsdaten hoch.
2. Melde dich im Render-Dashboard an und wähle **New → Blueprint**. Verbinde das Repository, prüfe Dienst und Speicher und bestätige die Bereitstellung, wenn du mit den Kosten einverstanden bist. [Render Blueprints](https://render.com/docs/blueprint-spec)
3. Öffne nach dem Start im Render-Dienst **Shell** und führe `python server.py admin` aus. Lege dort dein Online-Admin-Konto an. Deine lokalen Konten und Medien verbleiben auf deinem PC.
4. Öffne die von Render angezeigte HTTPS-Adresse. Melde dich an, teste einen Upload und gib die Adresse und je einen Einladungscode an deine Freunde weiter.

### Auf einem eigenen Linux-Server

Du brauchst einen Linux-Server mit Docker Engine und dem Compose-Plugin, Zugang zum Server und eine Domain oder Subdomain, deren DNS-Einträge du ändern darfst. Kläre mögliche Kosten und wer das Hosting-Konto verwaltet, bevor du etwas buchst. Die Dateien im Paket enthalten eine Konfiguration mit Caddy für HTTPS und Waitress für die Python-App.

1. Richte auf deinem Server [Docker Engine und das Compose-Plugin](https://docs.docker.com/engine/install/) ein. Lass eingehende Verbindungen auf TCP 80 und 443 zu. Der interne App-Port 8080 wird von Compose nicht veröffentlicht.
2. Lege bei deiner Domainverwaltung einen A-Eintrag mit der öffentlichen IPv4-Adresse des Servers an. Nutze zusätzlich einen AAAA-Eintrag, wenn der Server unter der zugehörigen IPv6-Adresse erreichbar ist.
3. Übertrage den entpackten Ordner auf den Server und öffne dort ein Terminal in diesem Ordner. Kopiere die Domainvorlage:

   ```sh
   cp .env.example .env
   nano .env
   ```

   Ersetze `friendflix.example.net` durch deine Domain, ohne `https://` und ohne abschließenden Schrägstrich. Speichere die Datei.

4. Baue die App und lege das erste Admin-Konto an. So gibt es beim Online-Start bereits ein Konto für dich.

   ```sh
   docker compose build
   docker compose run --rm --no-deps app python server.py admin
   docker compose up -d
   docker compose ps
   ```

5. Rufe deine Domain mit `https://` auf und melde dich an. Caddy holt das Zertifikat, wenn die Domain auf den Server zeigt und die Ports erreichbar sind. Falls HTTPS noch nicht funktioniert, sieh mit `docker compose logs --tail=50 caddy app` in die Meldungen. [Caddy-Dokumentation zu automatischem HTTPS](https://caddyserver.com/docs/automatic-https)
6. Sobald du mit dem Betrieb einverstanden bist, teile die HTTPS-Adresse und je einen eigenen Einladungscode direkt mit deinen Freunden. Die Anmeldeseite ist unter der Domain erreichbar. Mediathek und Dateien erfordern eine gültige Sitzung. Ein kopierter Dateipfad allein gibt keinen Zugriff.

Das Online-System startet mit einer eigenen leeren Mediathek. Für eine Übernahme lokaler Daten müssen Datenbank und Medienordner gemeinsam in das private Datenvolume kopiert werden, während beide Instanzen gestoppt sind. Für den Einstieg kannst du online einfach erneut hochladen.

## Daten, Wartung und Löschung

- Lokal liegen die Daten standardmäßig im Ordner **FriendFlix-Daten** neben dem App-Ordner. Online liegen sie im Docker-Volume **private_data** mit einem von Compose vorangestellten Projektnamen. Sichere die gesamte Datenablage inklusive Medien und möglicher SQLite-Begleitdateien gemeinsam bei gestopptem App-Dienst. Bewahre Sicherungen geschützt auf.
- Es gibt keine veröffentlichten Speicherpfade. Der Dateidienst prüft auch bei Teilabrufen für Videos die Anmeldung. Die Upload-Prüfung erkennt Formate anhand der Signatur und umfasst keinen Virenscan. Gib Einladungen an Personen, denen du vertraust.
- Nach dem Löschen eines Mediums sind neue Abrufe sofort gesperrt. Falls eine Datei wegen eines laufenden Abrufs oder eines Dateisystemfehlers liegen bleibt, stoppe lokal den Server und führe `python server.py cleanup` aus. Online verwende bei gestopptem App-Dienst `docker compose run --rm --no-deps app python server.py cleanup` und starte danach den App-Dienst wieder. Frühere Sicherungen können gelöschte Medien weiterhin enthalten.
- Das Paket ist für einen kleinen Freundeskreis und eine App-Instanz ausgelegt. Plane Speicher für Uploads und Sicherungen ein und aktualisiere Server, Docker-Images und Python-Abhängigkeiten regelmäßig. Für Updates zuerst sichern und anschließend `docker compose pull caddy`, `docker compose build --pull` und `docker compose up -d` ausführen. Die festgelegte Waitress-Version steht im Dockerfile. [Waitress-Dokumentation](https://docs.pylonsproject.org/projects/waitress/en/stable/runner.html)
- Zum vorübergehenden Stoppen nutze `docker compose stop`. Beim Entfernen von Volumes gehen die dort gespeicherten Daten verloren.
