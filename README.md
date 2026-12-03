# EduPage → Google Calendar

*[Česká verze níže ↓](#česky)*

Get your child's **EduPage timetable — including cancellations, substitutions, school events and holidays — into Google Calendar** (or Apple Calendar, Outlook, any app that can subscribe to an `.ics` URL).

A small Python script logs in to EduPage with your parent account, reads the timetable for the next few weeks and writes a standard `timetable.ics` file. Put that file in a Google Drive–synced folder, subscribe to it once in Google Calendar, and from then on the calendar keeps itself up to date.

> ⚠️ **Unofficial.** This project is not affiliated with EduPage / aSc Applied Software Consultants. It uses the community library [`edupage-api`](https://github.com/EdupageAPI/edupage-api), which can break when EduPage changes its system.

## Features

- **Cancelled lessons** are marked `ZRUŠENO: …`, **substitutions** `Suplováno: …`.
- **School holidays and days off** from a simple CSV file, shown as all-day events. Lessons are never shown on those days.
- **Only-changes mode** (`FILTER_ROUTINE_LESSONS=true`): hides the regular weekly lessons, so the calendar shows only what's different from the usual week.
- **Named after-school clubs**: generic "Kroužek" slots can get their real names (Robotics, Art club…) via a CSV file.
- **Pickup window**: an optional daily event from the end of the last lesson until the after-school club closes.
- **On-demand refresh** from an iPhone Shortcut over your home WiFi (`trigger_server.py`).
- Your password stays on your computer: credentials are read from a local `.env` file that is never committed.

## Requirements

- Python **3.10+**
- An EduPage **parent account** without two-factor authentication (2FA isn't supported yet)
- A computer that is on when the sync should run (the script runs locally, not in the cloud)
- For Google Calendar: the [Google Drive desktop app](https://www.google.com/drive/download/)

## Setup

### 1. Install

```bash
git clone https://github.com/<your-account>/<this-repo>.git edupage-sync
cd edupage-sync
python3 -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Configure

```bash
cp .env.example .env
```

Open `.env` and fill in at least:

| Variable | What it is |
|---|---|
| `EDUPAGE_SUBDOMAIN` | the part before `.edupage.org` in your school's EduPage address |
| `EDUPAGE_USERNAME` / `EDUPAGE_PASSWORD` | your parent login |
| `EDUPAGE_CHILD_ID` | *(optional)* if you have more children: the number from `…view.php?student=-12345` → `12345` |

All other options are explained in `.env.example`.

Optionally copy the example CSVs and edit them for your school:

```bash
cp school_holidays.example.csv school_holidays.csv     # start,end,name (dates inclusive)
cp named_activities.example.csv named_activities.csv   # weekday (Po/Út/St/Čt/Pá),start (HH:MM),name
```

Your own `.env` and CSV files are listed in `.gitignore`, so they never end up in git.

### 3. Test run

```bash
python edupage_to_ics.py
```

You should see something like `Wrote 42 events to timetable.ics`.

### 4. Publish the file via Google Drive

1. Set `OUTPUT_PATH` in `.env` to a file inside your Google Drive sync folder, e.g.
   `OUTPUT_PATH=/Users/you/Google Drive/My Drive/timetable.ics`, and run the script again.
2. On [drive.google.com](https://drive.google.com): right-click the file → **Share** → **Anyone with the link** → **Viewer** → copy the link.
3. Take the file ID (the part between `/d/` and `/view`) and build a direct link:
   `https://drive.google.com/uc?export=download&id=FILE_ID`

> 🔒 **Treat this link like a password.** Anyone who has it can see your child's timetable. Don't post it anywhere, don't put it in an issue or a screenshot.

From now on, only let the script **overwrite** the file. If you rename it or upload it again by hand, its ID changes and the calendar link stops working.

### 5. Subscribe in Google Calendar

Google Calendar on the web → **+** next to *Other calendars* → **From URL** → paste the link → **Add calendar**.

Note: Google Calendar refreshes subscribed calendars on its own schedule (usually every few hours to a day). The script can't make that faster.

### 6. Run it automatically

**macOS (launchd, recommended):** copy the templates from `launchd/`, replace `YOUR_USERNAME` and the paths, and load them:

```bash
cp launchd/com.edupage.sync.plist.template ~/Library/LaunchAgents/com.edupage.sync.plist
# edit the paths in the copied file, then:
launchctl load ~/Library/LaunchAgents/com.edupage.sync.plist
```

This runs the sync at login and then every 4 hours (`StartInterval` 14400 s).

**Linux / macOS (cron):**

```
0 */4 * * * cd /path/to/edupage-sync && /path/to/edupage-sync/venv/bin/python edupage_to_ics.py >> sync.log 2>&1
```

**Windows:** Task Scheduler → *Create Basic Task* → repeat every 4 hours → program: `venv\Scripts\python.exe`, argument: `edupage_to_ics.py`, start in: the project folder.

### 7. Optional: refresh on demand from your iPhone

`trigger_server.py` is a tiny HTTP server on your home network that runs the sync when called.

1. Set `TRIGGER_SECRET` in `.env` to a long random string:
   `python3 -c "import secrets; print(secrets.token_urlsafe(24))"`
   (the server refuses to start without it).
2. Run `python trigger_server.py`, or load `launchd/com.edupage.trigger.plist.template` the same way as above.
3. In the iPhone **Shortcuts** app, create a shortcut with **Get Contents of URL**:
   `http://your-computer-name.local:5005/sync?secret=YOUR_SECRET`

It only works when the iPhone is on the same WiFi as the computer.

## Troubleshooting

- **`Read timed out`**: EduPage sometimes answers slowly. The script retries automatically; if it keeps failing, just wait for the next run.
- **2FA error**: accounts with two-factor authentication aren't supported yet.
- **A day looks wrong** (generic title, missing lessons): run `python diagnose_day.py YYYY-MM-DD` to see the raw data EduPage returns.
- `diagnose_timetable.py` helps when fetching the timetable fails completely.

The diagnostic output contains names (children, teachers). Remove them before sharing it publicly, e.g. in an issue.

## License

[MIT](LICENSE)

---

<a id="česky"></a>

# EduPage → Google Kalendář (česky)

Dostaňte **rozvrh dítěte z EduPage včetně zrušených hodin, suplování, školních akcí a prázdnin do Google Kalendáře** (nebo do Apple Kalendáře, Outlooku či jakékoli aplikace, která umí odebírat kalendář z `.ics` adresy).

Malý skript v Pythonu se přihlásí do EduPage vaším rodičovským účtem, načte rozvrh na několik týdnů dopředu a uloží ho jako standardní soubor `timetable.ics`. Soubor uložíte do složky synchronizované s Diskem Google, jednou ho přidáte do Google Kalendáře a od té doby se kalendář aktualizuje sám.

> ⚠️ **Neoficiální řešení.** Projekt nemá nic společného s firmou EduPage / aSc. Používá komunitní knihovnu [`edupage-api`](https://github.com/EdupageAPI/edupage-api), která se může rozbít, když EduPage něco změní.

## Co umí

- **Zrušené hodiny** označí `ZRUŠENO: …`, **suplování** `Suplováno: …`.
- **Prázdniny a volné dny** z jednoduchého CSV souboru zobrazí jako celodenní události. V tyto dny nezobrazuje žádné hodiny.
- **Režim „jen změny“** (`FILTER_ROUTINE_LESSONS=true`): skryje běžné týdenní hodiny, takže v kalendáři uvidíte jen to, co se liší od obvyklého týdne.
- **Pojmenované kroužky**: obecným slotům „Kroužek“ můžete v CSV souboru přiřadit skutečné názvy (Robotika, Výtvarka…).
- **Okno pro vyzvednutí**: volitelná denní událost od konce poslední hodiny do zavření družiny.
- **Aktualizace na vyžádání** zkratkou z iPhonu přes domácí WiFi (`trigger_server.py`).
- Heslo zůstává ve vašem počítači: přihlašovací údaje se čtou z lokálního souboru `.env`, který se nikdy necommituje.

## Co potřebujete

- Python **3.10+**
- **Rodičovský účet** v EduPage bez dvoufázového ověření (2FA zatím není podporované)
- Počítač, který je v době synchronizace zapnutý (skript běží lokálně, ne v cloudu)
- Pro Google Kalendář: [aplikaci Disk Google pro počítač](https://www.google.com/drive/download/)

## Nastavení

### 1. Instalace

```bash
git clone https://github.com/<vas-ucet>/<tento-repozitar>.git edupage-sync
cd edupage-sync
python3 -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Konfigurace

```bash
cp .env.example .env
```

Otevřete `.env` a vyplňte aspoň:

| Proměnná | Co to je |
|---|---|
| `EDUPAGE_SUBDOMAIN` | část adresy vaší školy před `.edupage.org` |
| `EDUPAGE_USERNAME` / `EDUPAGE_PASSWORD` | vaše rodičovské přihlášení |
| `EDUPAGE_CHILD_ID` | *(volitelné)* když máte víc dětí: číslo z `…view.php?student=-12345` → `12345` |

Ostatní možnosti jsou popsané přímo v `.env.example`.

Volitelně si zkopírujte vzorová CSV a upravte je podle své školy:

```bash
cp school_holidays.example.csv school_holidays.csv     # start,end,name (data včetně)
cp named_activities.example.csv named_activities.csv   # den (Po/Út/St/Čt/Pá),začátek (HH:MM),název
```

Váš `.env` i vlastní CSV jsou v `.gitignore`, takže se do gitu nikdy nedostanou.

### 3. Zkušební spuštění

```bash
python edupage_to_ics.py
```

Mělo by se vypsat něco jako `Wrote 42 events to timetable.ics`.

### 4. Zveřejnění souboru přes Disk Google

1. V `.env` nastavte `OUTPUT_PATH` na soubor ve složce synchronizované Diskem Google, např.
   `OUTPUT_PATH=/Users/vy/Google Drive/Můj disk/timetable.ics`, a skript spusťte znovu.
2. Na [drive.google.com](https://drive.google.com): pravým tlačítkem na soubor → **Sdílet** → **Kdokoli s odkazem** → **Čtenář** → zkopírujte odkaz.
3. Vezměte ID souboru (část mezi `/d/` a `/view`) a sestavte přímý odkaz:
   `https://drive.google.com/uc?export=download&id=ID_SOUBORU`

> 🔒 **S odkazem zacházejte jako s heslem.** Kdo ho má, vidí rozvrh vašeho dítěte. Nikam ho nevkládejte, ani do issue nebo na screenshot.

Soubor pak už jen nechte **přepisovat** skriptem. Když ho přejmenujete nebo ručně nahrajete znovu, změní se jeho ID a odkaz v kalendáři přestane fungovat.

### 5. Přidání do Google Kalendáře

Google Kalendář na webu → **+** vedle *Další kalendáře* → **Z adresy URL** → vložte odkaz → **Přidat kalendář**.

Pozor: Google Kalendář si odebírané kalendáře obnovuje podle svého (obvykle jednou za několik hodin až za den). Skript to nedokáže urychlit.

### 6. Automatické spouštění

**macOS (launchd, doporučeno):** zkopírujte šablony ze složky `launchd/`, nahraďte `YOUR_USERNAME` a cesty a načtěte je:

```bash
cp launchd/com.edupage.sync.plist.template ~/Library/LaunchAgents/com.edupage.sync.plist
# upravte cesty ve zkopírovaném souboru, pak:
launchctl load ~/Library/LaunchAgents/com.edupage.sync.plist
```

Synchronizace pak poběží po přihlášení a dál každé 4 hodiny (`StartInterval` 14400 s).

**Linux / macOS (cron):**

```
0 */4 * * * cd /cesta/k/edupage-sync && /cesta/k/edupage-sync/venv/bin/python edupage_to_ics.py >> sync.log 2>&1
```

**Windows:** Plánovač úloh → *Vytvořit základní úlohu* → opakovat každé 4 hodiny → program: `venv\Scripts\python.exe`, argument: `edupage_to_ics.py`, spustit v: složka projektu.

### 7. Volitelně: aktualizace na vyžádání z iPhonu

`trigger_server.py` je malý HTTP server v domácí síti, který po zavolání spustí synchronizaci.

1. V `.env` nastavte `TRIGGER_SECRET` na dlouhý náhodný řetězec:
   `python3 -c "import secrets; print(secrets.token_urlsafe(24))"`
   (bez něj se server nespustí).
2. Spusťte `python trigger_server.py`, nebo načtěte `launchd/com.edupage.trigger.plist.template` stejně jako výše.
3. V aplikaci **Zkratky** na iPhonu vytvořte zkratku s akcí **Získat obsah URL**:
   `http://nazev-pocitace.local:5005/sync?secret=VAS_SECRET`

Funguje jen tehdy, když je iPhone na stejné WiFi jako počítač.

## Řešení problémů

- **`Read timed out`**: EduPage občas odpovídá pomalu. Skript to sám zkusí znovu. Když to nepomůže, počkejte na další běh.
- **Chyba 2FA**: účty s dvoufázovým ověřením zatím nejsou podporované.
- **Nějaký den vypadá špatně** (obecný název, chybějící hodiny): spusťte `python diagnose_day.py RRRR-MM-DD` a uvidíte surová data z EduPage.
- `diagnose_timetable.py` pomůže, když se rozvrh nenačte vůbec.

Výstup diagnostiky obsahuje jména (dětí, učitelů). Než ho někde zveřejníte, třeba v issue, jména odstraňte.

## Licence

[MIT](LICENSE)
