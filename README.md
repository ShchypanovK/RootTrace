# RootTrace

**Local-first Windows genealogy workbench for Ukrainian, Polish, Jewish, Austro-Hungarian & ex-USSR archival research.**

[English](#english) · [Українська](#українська) · [Releases](https://github.com/ShchypanovK/RootTrace/releases/latest)


---

## English

RootTrace gathers everything typically scattered across dozens of browser tabs, scan folders, and notes into one calm local desktop window — powered by your local CLI AI agent (`agy` or custom CLI).

You can siample download a latest  version of RootTrace by clicking [Version 1.0.3](https://github.com/ShchypanovK/RootTrace/releases/download/v1.0.3/RootTrace_Setup.exe)

### Key Features
- **Local-First & Private:** All GEDCOM trees, standalone person dossiers, scans, OCR transcripts, and SQLite databases live strictly on your PC inside `data/`. Multiple trees and standalone persons are completely isolated. Potentially living relatives are masked in agent prompts by default.
- **Multi-GEDCOM & Standalone Persons:** Import/update multiple `.ged` trees (with automatic rolling backups — last 5 snapshots) or create standalone research cards with attached images and PDFs.
- **Smart Geo-Routing & Multilingual Surname Variants:** Automatically generates Cyrillic, Polish, German, and Latin spelling variants and routes each person to relevant archives by geography and era.
- **One-Click Quick Search Across 30+ Archives:** Prefilled links for FamilySearch (Latin & Cyrillic indexes, Catalog, Images), MyHeritage, JewishGen (auto-copies Latin surname), Ukrainian archives (PRA.in.ua, Ridni, UARoots, Archival.name), Polish & European military/tracing archives (Geneteka, Szukaj w Archiwach, BaSIA, JRI-Poland, Arolsen Archives, Verlustlisten Österreich-Ungarn 1. WK, ICRC WWI POWs), and ex-USSR databases.
- **Original-Language Document OCR & Auto-OCR Pipeline:** Split-screen scan/PDF + editable text verifier. Transcriptions are strictly kept in the **original language of the document**. Unrecognized `document` scans are automatically transcribed before running the main archival search.
- **Export & Sharing:** Export reports to **Word (`.docx`)** or **PDF (`.pdf`)** and share them directly via **WhatsApp**, **Telegram**, or **Viber** (toggle **Word | PDF**).
- **Research Hygiene:** Live CLI logs, clickable HTML/Markdown reports, checked-archive log, "What to add to tree" checklist (for safely updating MyHeritage without breaking Smart Matches or DNA), and archival inquiry letter drafts.
- **Bilingual UI:** Ukrainian (`UA`, default) and English (`EN`).
- **Two-Channel Update Checker:** Check for new RootTrace releases and `ex-ussr-kinship-research` skill updates right inside **Settings**.

### Quick Start (Windows)
1. Download `RootTrace_Setup.exe` from [Releases](https://github.com/ShchypanovK/RootTrace/releases) (or run from source with Python 3.10+):
   ```powershell
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   python desktop.py
   ```
2. Open **Settings (⚙)** to configure your CLI agent command, optional path to [`ex-ussr-kinship-research`](https://github.com/DenisSergeevitch/ex-ussr-kinship-research), privacy toggle, and FamilySearch / MyHeritage / JewishGen account checkboxes.

### License & Attribution
- **RootTrace:** MIT License — © 2026 **Shchypanov K.**
- **Research Skill:** Built to work seamlessly with [`ex-ussr-kinship-research`](https://github.com/DenisSergeevitch/ex-ussr-kinship-research) (MIT License — © 2026 **Denis Shiryaev**). See `NOTICE` for details.

---

## Українська

**RootTrace** — локальна настільна програма для архівної генеалогії (Україна, Галичина, Польща, єврейські фонди, Австро-Угорщина та колишня РІ/СРСР).

Ви маєте мождивість просто скачати останню версії RootTrace за посиланням [Version 1.0.3](https://github.com/ShchypanovK/RootTrace/releases/download/v1.0.3/RootTrace_Setup.exe)

### Основні можливості
- **Повна приватність (Local-First):** усі дерева, фото, PDF, розшифровки та бази даних SQLite зберігаються виключно у вашій папці `data/`. Кілька GEDCOM-дерев і окремі персони повністю ізольовані. Потенційно живі родичі автоматично маскуються в запитах до агента.
- **Мульти-GEDCOM та окремі персони:** завантажуйте й оновлюйте кілька `.ged`-файлів (автоматичні бекапи — останні 5 копій) або створюйте окремі картки людей і одразу додавайте туди скани чи PDF.
- **Варіанти прізвищ і «Швидкий пошук» по 30+ базах:** автоматичні кириличні, польські та латинські варіанти прізвищ і готові посилання на FamilySearch (латиниця й кирилиця), MyHeritage, JewishGen (автокопіювання прізвища), PRA.in.ua, Ridni, UARoots, Archival.name, Geneteka, Szukaj w Archiwach, BaSIA, JRI-Poland, Arolsen Archives, Verlustlisten Österreich-Ungarn (1-ша світова), ICRC (військовополонені ПМВ) та інші бази.
- **Розпізнавання сканів і PDF мовою оригіналу:** вікно «фото поруч із текстом» для перевірки й редагування розшифровки. Текст зберігається **строго мовою документа**. Нерозпізнані скани типу `document` автоматично розшифровуються перед основним пошуком.
- **Експорт та відправка:** вивантаження звітів у **Word (`.docx`)** і **PDF (`.pdf`)** та відправка в **WhatsApp**, **Telegram** і **Viber** (перемикач **Word | PDF**).
- **Вікно «Налаштування» (⚙):** вибір пресету й команди CLI-агента, шлях до скіла `ex-ussr-kinship-research`, прапорці приватності та акаунтів FamilySearch / MyHeritage / JewishGen, резервні копії `data/` (останні 5), експорт дерева в `.ged` (із попередженням щодо MyHeritage) та перевірка оновлень із GitHub.
- **Інтерфейс:** українська (`UA`, за замовчуванням) та англійська (`EN`).

### Ліцензія та подяки
- **RootTrace:** ліцензія MIT — © 2026 **Shchypanov K.**
- **Методика пошуку:** інтеграція зі скілом [`ex-ussr-kinship-research`](https://github.com/DenisSergeevitch/ex-ussr-kinship-research) (MIT License — © 2026 **Denis Shiryaev**).
