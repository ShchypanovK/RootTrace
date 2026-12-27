# RootTrace

**Local-first Windows genealogy workbench for Ukrainian, Polish, Jewish, Austro-Hungarian & ex-USSR archival research.**

[English](#english) · [Українська](#українська) · [Releases](https://github.com/ShchypanovK/RootTrace/releases) · [Посібник (UA)](https://github.com/ShchypanovK/RootTrace/blob/main/RootTraceUserGuideUA.pdf) · [Guide (EN)](https://github.com/ShchypanovK/RootTrace/blob/main/RootTraceUserGuideEN.pdf) · [Poradnik (PL)](https://github.com/ShchypanovK/RootTrace/blob/main/RootTraceUserGuidePL.pdf)

---

## English

RootTrace gathers everything typically scattered across dozens of browser tabs, scan folders, and notes into one calm local desktop window — powered by your local CLI AI agent (`agy`, `codex`, `claude`, or custom CLI).

> **User Guides (PDF):** [English (EN)](https://github.com/ShchypanovK/RootTrace/blob/main/RootTraceUserGuideEN.pdf) · [Українська (UA)](https://github.com/ShchypanovK/RootTrace/blob/main/RootTraceUserGuideUA.pdf) · [Polski (PL)](https://github.com/ShchypanovK/RootTrace/blob/main/RootTraceUserGuidePL.pdf)

### Key Features
- **Local-First & Private:** All GEDCOM trees, standalone person dossiers, scans, OCR transcripts, and SQLite databases live strictly on your PC inside `data/`. Multiple trees and standalone persons are completely isolated. Potentially living relatives are masked in agent prompts by default.
- **Multi-GEDCOM & Standalone Persons:** Import/update multiple `.ged` trees (with automatic rolling backups — last 5 snapshots) or create standalone research cards with attached images and PDFs.
- **One-Click CLI Setup & Prompt-Only Mode:** Built-in presets for Antigravity (`agy`), ChatGPT / Codex (`codex`), Claude Code (`claude`), and custom commands — with one-click install & login for Codex/Claude, plus a **Prompt** copy button for working without any CLI installed.
- **Smart Geo-Routing & Multilingual Surname Variants:** Automatically generates Cyrillic, Polish, German, and Latin spelling variants and routes each person to relevant archives by geography and era.
- **One-Click Quick Search Across 32 Archives (36 buttons):** Prefilled links for FamilySearch (Latin & Cyrillic indexes, Catalog, Images), MyHeritage, JewishGen (auto-copies Latin surname), Ukrainian archives (PRA.in.ua, Ridni, UARoots, Archival.name), Polish & European military/tracing archives (Geneteka, Szukaj w Archiwach, BaSIA, JRI-Poland, Arolsen Archives, Verlustlisten Österreich-Ungarn 1. WK, ICRC WWI POWs, Yad Vashem, Partizany.by, RIA 1914), and ex-USSR databases.
- **Original-Language Document OCR & Auto-OCR Pipeline:** Split-screen scan/PDF + editable text verifier. Transcriptions are strictly kept in the **original language of the document**. Unrecognized `document` scans are automatically transcribed before running the main archival search.
- **Export & Sharing:** Save reports to **Word (`.docx`)** or **PDF (`.pdf`)** with a native Windows "Save As" dialog, and share them directly via **WhatsApp**, **Telegram**, or **Viber** (toggle **Word | PDF**).
- **Research Hygiene:** Live CLI logs with one-click **Copy**, clickable HTML/Markdown reports, checked-archive log, "What to add to tree" checklist (for safely updating MyHeritage without breaking Smart Matches or DNA), and archival inquiry letter drafts.
- **Bilingual UI:** Ukrainian (`UA`, default) and English (`EN`).
- **Silent In-App Auto-Updater:** Checks GitHub Releases on startup and updates the Windows app in the background while keeping `data/` untouched.

### Quick Start (Windows)
1. Download `RootTrace_Setup.exe` from [Releases](https://github.com/ShchypanovK/RootTrace/releases).
   - *First run note:* Because this is an unsigned open-source installer, Windows SmartScreen may show a blue warning — click **More info → Run anyway**. Future updates run silently inside the app.
   - Or run from source with Python 3.10+:
   ```powershell
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   python desktop.py
   ```
2. Open **Settings (⚙)** to choose your CLI preset (`agy`, `codex`, `claude`, or custom), verify the bundled [`ex-ussr-kinship-research`](https://github.com/DenisSergeevitch/ex-ussr-kinship-research) skill, and set privacy and FamilySearch / MyHeritage / JewishGen account checkboxes.

### License & Attribution
- **RootTrace:** MIT License — © 2026 **Shchypanov K.**
- **Research Skill:** Bundled with [`ex-ussr-kinship-research`](https://github.com/DenisSergeevitch/ex-ussr-kinship-research) (MIT License — © 2026 **Denis Shiryaev**). See `NOTICE` for details.

---

## Українська

**RootTrace** — локальна настільна програма для архівної генеалогії (Україна, Галичина, Польща, єврейські фонди, Австро-Угорщина та колишня РІ/СРСР).

> **Детальна інструкція для нових користувачів:** [Посібник користувача RootTrace (PDF)](https://github.com/ShchypanovK/RootTrace/blob/main/RootTraceUserGuideUA.pdf)

### Основні можливості
- **Повна приватність (Local-First):** усі дерева, фото, PDF, розшифровки та бази даних SQLite зберігаються виключно у вашій папці `data/`. Кілька GEDCOM-дерев і окремі персони повністю ізольовані. Потенційно живі родичі автоматично маскуються в запитах до агента.
- **Мульти-GEDCOM та окремі персони:** завантажуйте й оновлюйте кілька `.ged`-файлів (автоматичні бекапи — останні 5 копій) або створюйте окремі картки людей і одразу додавайте туди скани чи PDF.
- **Підключення ШІ-агента в 1 клік:** готові пресети для Antigravity (`agy`), ChatGPT / Codex (`codex`), Claude Code (`claude`) або власної команди — зі встановленням і входом у 1 клік, а також кнопкою **«Промпт»** для роботи через веб-чат без CLI.
- **Варіанти прізвищ і «Швидкий пошук» по 32 базах (36 кнопок):** автоматичні кириличні, польські та латинські варіанти прізвищ і готові посилання на FamilySearch (латиниця й кирилиця), MyHeritage, JewishGen (автокопіювання прізвища), PRA.in.ua, Ridni, UARoots, Archival.name, Geneteka, Szukaj w Archiwach, BaSIA, JRI-Poland, Arolsen Archives, Verlustlisten Österreich-Ungarn (1-ша світова), ICRC (військовополонені ПМВ), Яд Вашем, Партизани Білорусі, РІА 1914 та інші бази.
- **Розпізнавання сканів і PDF мовою оригіналу:** вікно «фото поруч із текстом» для перевірки й редагування розшифровки. Текст зберігається **строго мовою документа**. Нерозпізнані скани типу `document` автоматично розпізнаються перед основним пошуком.
- **Експорт та відправка:** збереження звітів у **Word (`.docx`)** і **PDF (`.pdf`)** із вибором папки («Зберегти як…») та відправка в **WhatsApp**, **Telegram** і **Viber** (перемикач **Word | PDF**).
- **Тихе автооновлення та зручні логи:** програма сама перевіряє й встановлює оновлення з GitHub (папка `data/` не зачіпається), а лог агента копіюється в буфер обміну однією кнопкою.
- **Інтерфейс:** українська (`UA`, за замовчуванням) та англійська (`EN`).

### Швидкий старт (Windows)
1. Завантажте `RootTrace_Setup.exe` зі сторінки [Releases](https://github.com/ShchypanovK/RootTrace/releases). Під час першого запуску Windows SmartScreen може показати попередження — натисніть **«Докладніше» → «Виконати в будь-якому разі»**.
2. Відкрийте детальний [Посібник користувача (PDF)](https://github.com/ShchypanovK/RootTrace/blob/main/RootTraceUserGuideUA.pdf) для покрокового налаштування.

### Ліцензія та подяки
- **RootTrace:** ліцензія MIT — © 2026 **Shchypanov K.**
- **Методика пошуку:** інтеграція зі скілом [`ex-ussr-kinship-research`](https://github.com/DenisSergeevitch/ex-ussr-kinship-research) (MIT License — © 2026 **Denis Shiryaev**).
