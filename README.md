# 🕹️ AI Virtual Office — Birou Izometric Multi-Agent Interactiv

![Python](https://img.shields.io/badge/Python-3.12+-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-WebSockets-009688?logo=fastapi&logoColor=white)
![Canvas](https://img.shields.io/badge/HTML5_Canvas-Isometric_2D-E34F26?logo=html5&logoColor=white)
![LLMs](https://img.shields.io/badge/AI-Gemini_%7C_Ollama_%7C_Demo-8E75B2)

> **RO:** O simulare 2D izometrică pixel-art în timp real (inspirată de *Game Dev Tycoon* și *Gather.town*) în care o echipă de **6 agenți AI autonomi** colaborează vizual și conversațional pentru a proiecta, scrie, compila, revizui și livra proiecte software reale în `workspace/`.
>
> **EN:** A live 2D isometric pixel-art multi-agent simulation built with FastAPI, WebSockets, and HTML5 Canvas. Six specialized AI agents move on an `A*` logical grid, drink coffee, chat with colleagues, physically hand off project folders between desks, self-correct compilation/review errors, earn XP & specializations over time, and generate runnable C, Python, Web, Windows `.exe`, and 2D Game projects.

---

## ✨ Funcționalități Cheie / Key Features

- **🎨 Scenă Izometrică 2D Procedurală (Zero Imagini Statice)**:
  - Cameră pixel-art randată complet în HTML5 Canvas pe o grilă logică `18×18` cu `Painter's Algorithm` (depth-sorting dinamic) și pathfinding `A*` (agenții ocolesc toate birourile și obstacolele).
  - Mobilier și detalii animate: podea în carouri calde, cub central de date cu trasee luminoase, ferestre cu oraș nocturn animat, ceas funcțional cu badge **LIVE**, bibliotecă, whiteboard, imprimantă 3D, rack de servere, zonă de **Lounge** cu canapea și colț cu **automat de cafea** aburind.
- **🧑‍💻 6 Agenți Vii cu Stări și Dialoguri Reale**:
  - **Alex (`Brainstorming`)**, **Maya (`Idei Proiect`)**, **Vlad (`Planificare`)**, **Radu (`Coding`)**, **Elena (`Reviewer`)** și **Robo-Msg (`Mesaje` — robot CRT)**.
  - În repaus (`idle`), agenții se ridică autonom, își prepară espresso (ținând ceașca în mână), se relaxează pe canapea sau discută față în față cu colegii.
  - La finalizarea unei etape (`done`), agentul strigă către colegul următor (`shout`), se ridică de pe scaun cu **dosarul în mână**, merge fizic la biroul destinatarului și îi predă ștafeta (`handoff`).
  - La erori sau probleme găsite la code-review (`angry` / `retry`), apare animația de frustrare (`💢`, monitor roșu, tremurat), urmată de predarea fișei de remediere înapoi la `Coding` și rescrierea codului.
- **🛠️ Generare Multi-Fișier, Editare Iterativă & Rulare din Browser**:
  - Detectează automat tipul cererii (`c`, `python`, `web`, `exe`, `game`, `general`) și scrie fișiere reale în `workspace/<project_name>/`.
  - **Mod Editare Proiect Existent**: dacă selectezi un proiect care are deja fișiere, echipa citește codul existent și îl extinde/repară fără a strica ce funcționează deja (sau poate reîncepe de la zero prin opțiunea **De la zero** / **+ Proiect Nou**).
  - **Verificare Locală Sigură & Preview**: compilează automat proiectele C cu `gcc` (într-un director temporar) și validează sintaxa Python cu `py -m py_compile`, fără a bloca execuția dacă o unealtă lipsește. Sub-tab-ul **📂 Fișiere & Preview** permite rularea codului C/Python (timeout 5s) sau deschiderea aplicațiilor web și a jocurilor 2D într-un tab nou.
- **⭐ Sistem de Evoluție, XP & Memorie pe Termen Lung (`workspace/memory.json`)**:
  - Fiecare proiect finalizat acordă **XP** agenților (+ bonus pentru bug-urile prinse și reparate la `retry`), crește nivelul lor (`Lv. X` vizibil pe birouri și în Inspector) și deblochează **specializări pe domenii**.
  - Extrage automat reguli scurte (`lessons_learned`) din observațiile de la review și le re-injectează în prompturile agenților `planner`, `coder` și `reviewer` la proiectele viitoare.
- **🌐 Arhitectură Extensibilă Multi-Device & Webhook Notificări**:
  - Router modular de execuție (`laptop-local`, `desktop-pc`, `raspberry-pi`) cu fallback automat pe laptop.
  - Modul `backend/notifiers.py` compatibil cu **n8n**, **Discord**, **Telegram** și **WhatsApp Local Bridge** prin `WEBHOOK_URL`, plus jurnal local în `workspace/notifications.log`.

---

## 🏗️ Arhitectura Fluxului Multi-Agent

```mermaid
flowchart LR
    U["Prompt Utilizator\n(Nou sau Editare)"] --> B["1. Brainstorming\n(Tehnic + UX paralel)"]
    B -->|Dosar idei| I["2. Idei Proiect\n(Concept & Specificație)"]
    I -->|Concept| P["3. Planificare\n(+ Memorie & Cod Existent)"]
    P -->|Plan fișiere| C["4. Coding\n(Scrie în workspace/ + Check)"]
    C -->|Fișiere generate| R["5. Reviewer\n(Audit + gcc / py_compile)"]
    R -- "Probleme găsite (💢 angry)" --> C
    R -->|Proiect aprobat| M["6. Mesaje (Robo-Msg)\n(Rezumat + Webhook + VS Code)"]
    M --> E["Evoluție & Memorie\n(+XP, Lv.Up, Lecții Învățate)"]
```

### Tipuri de Proiecte Detectate Automat

| Tip Detectat | Exemple de Cereri | Fișiere Generate în `workspace/<proiect>/` | Verificare & Preview |
| :--- | :--- | :--- | :--- |
| **`c`** | Matrici, pointeri, algoritmi în C | `main.c`, `README.md` | Compilare `gcc` + rulare 5s în consolă |
| **`python`** | Scripturi CLI, automatizări, procesare date | `main.py`, `README.md` | `py -m py_compile` + rulare 5s în consolă |
| **`web`** | Dashboard, to-do app, landing page, HTML/CSS/JS | `index.html`, `style.css`, `app.js`, `README.md` | Preview live la `/workspace/<proiect>/index.html` |
| **`exe`** | Aplicație desktop Windows `.exe`, PyInstaller | `app.py` (sau `main.c`), `build_exe.bat`, `README.md` | Verificare sursă + script `PyInstaller --onefile` |
| **`game`** | Joc 2D arcade, snake, shooter, scor & obstacole | `index.html`, `style.css`, `game.js`, `README.md` | Validare game loop/scor + joc deschis în tab nou |
| **`general`** | Orice altă idee software generală | `main.py`, `README.md` (+ module adiționale) | Validare AST/sintaxă + rulare rapidă |

---

## 📂 Structura Repository-ului

```text
ai-virtual-office/
├── backend/
│   ├── main.py            # Server FastAPI, WebSocket /ws, pipeline-ul celor 6 agenți & API-uri
│   ├── tools.py           # Acces securizat workspace/, detecție tip, validări & executori (Local / Remote)
│   ├── evolution.py       # Sistemul de XP, niveluri, specializări și memorie (workspace/memory.json)
│   ├── notifiers.py       # Notificări modulare (WEBHOOK_URL: n8n/Discord/Telegram/WhatsApp + notifications.log)
│   └── requirements.txt   # Dependențe Python (fastapi, uvicorn, httpx, pydantic, python-dotenv)
├── frontend/
│   ├── index.html         # Interfața principală, Inspector, Card Evoluție & Tab Fișiere/Preview
│   ├── style.css          # Stiluri pixel-art dark UI, badge-uri de status și layout responsiv
│   ├── office_map.js      # Motorul izometric 18x18, mobilier procedural & pathfinding A*
│   ├── sprites.js         # Sprite-uri pixel-art procedurale pentru oameni + robot și animații de stare
│   └── app.js             # Autonomie idle, dialoguri, handoff fizic, Test Retry & sincronizare WebSocket
├── workspace/             # Ignorat de Git (workspace/*): proiectele generate, memory.json, notifications.log
├── .env.example           # Model de configurare pentru chei API, Ollama, Webhook și noduri remote
├── .gitignore
└── README.md
```

---

## ⚙️ Instalare și Configurare

### 1. Creare mediu virtual și instalare dependențe

**Windows (PowerShell):**
```powershell
cd ai-virtual-office\backend
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

**Linux / macOS:**
```bash
cd ai-virtual-office/backend
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 2. Configurarea fișierului `.env`

Copiază `.env.example` în `.env` în rădăcina repository-ului (`ai-virtual-office/.env`). Serverul încarcă automat variabilele la pornire prin `python-dotenv`:

```env
# Cheie Google Gemini (recomandat pentru modul Auto / Gemini)
GEMINI_API_KEY=cheia_ta_gemini_aici
GEMINI_MODEL=gemini-2.5-flash

# Alternativă locală gratuită prin Ollama
OLLAMA_URL=http://localhost:11434/api/generate
OLLAMA_MODEL=qwen2.5-coder:7b

# Opțional: Webhook extern pentru agentul Mesaje (n8n, Discord, Telegram, WhatsApp Bridge)
WEBHOOK_URL=

# Opțional: Executori remote pentru PC Desktop sau Raspberry Pi
EXECUTOR_TARGET=laptop-local
DESKTOP_EXECUTOR_URL=
RPI_EXECUTOR_URL=
```

> **Notă:** Aplicația funcționează imediat chiar și **fără nicio cheie API sau Ollama pornit**, folosind **Mod: Demo Animații** (sau fallback-ul automat din modul `Auto`), care generează proiecte demonstrative complete și rulabile pentru toate cele 6 categorii!

---

## 🚀 Pornirea Aplicației

Din folderul `backend/`:

```powershell
# Windows PowerShell
.\venv\Scripts\uvicorn.exe main:app --reload --port 8000
```

```bash
# Linux / macOS
uvicorn main:app --reload --port 8000
```

Deschide în browser: **`http://127.0.0.1:8000`**

### Cum folosești interfața:
1. Alege modul dorit sus (**Auto**, **Demo Animații**, **Gemini API** sau **Ollama Local**).
2. Introdu numele folderului (sau apasă **`+ Proiect Nou`**; dacă folderul există deja, va apărea automat badge-ul **`✏️ Mod editare proiect existent`**).
3. Scrie cerința și apasă **Pornește Echipa** (sau **Actualizează Proiect**).
4. Dă click pe orice personaj, birou sau tab din dreapta pentru a vedea codul, raportul de compilare, **nivelul `Lv. X` / XP-ul** și **lecțiile învățate**.
5. Deschide sub-tab-ul **📂 Fișiere & Preview** și apasă **▶️ Rulează / Deschide Proiect** pentru a executa codul C/Python sau pentru a juca/testa aplicația web într-un tab nou.
6. Apasă oricând **💢 Test Retry** pentru a vedea simularea completă de eroare și auto-remediere (`angry` -> `handoff` -> `working` -> `done`).

---

## 🔌 Endpoint-uri API Principale

| Metodă | Rută | Descriere |
| :--- | :--- | :--- |
| `GET` | `/` | Interfața web izometrică interactivă |
| `WS` | `/ws` | Flux WebSocket în timp real (`status`, `shout`, `handoff`, `evolution`) |
| `POST` | `/api/start` | Pornește sau actualizează un proiect (`prompt`, `project_name`, `provider`, `reset_project`, `target_node`) |
| `GET` | `/api/evolution` | Returnează profilurile agenților (`xp`, `level`, `skills`) și `lessons_learned` |
| `GET` | `/api/projects/{name}/files` | Listează fișierele generate în `workspace/<name>/` și conținutul lor |
| `POST` | `/api/projects/{name}/run` | Rulează proiectul (C/Python cu timeout 5s) sau returnează URL-ul de preview (`/workspace/<name>/index.html`) |
| `POST` | `/api/projects/{name}/reset` | Șterge conținutul folderului `workspace/<name>/` pentru pornirea de la zero |
| `GET` | `/api/nodes` | Returnează nodurile de execuție înregistrate (`laptop-local`, `desktop-pc`, `raspberry-pi`) și starea configurării |
