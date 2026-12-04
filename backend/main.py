import asyncio
import os
import uuid
from pathlib import Path
from dotenv import load_dotenv
import httpx
from fastapi import Body, FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")
load_dotenv()

from evolution import (
    build_memory_context,
    get_evolution_state,
    record_project_run,
)
from notifiers import (
    is_webhook_configured,
    notification_service,
)
from tools import (
    WORKSPACE_DIR,
    clear_project_folder,
    detect_project_type,
    executor_router,
    generate_fallback_files,
    get_project_files_with_content,
    infer_project_type_from_files,
    list_project_files,
    next_available_project_name,
    open_in_vscode,
    parse_llm_files,
    read_project_files_bundle,
    remove_legacy_draft,
    run_project_safely,
    run_safe_project_verification,
    sanitize_project_name,
    validate_project_files,
    write_project_file,
)

app = FastAPI(title="AI Virtual Office - Isometric Multi-Agent Builder")

FRONTEND_DIR = ROOT_DIR / "frontend"
FRONTEND_DIR.mkdir(parents=True, exist_ok=True)
WORKSPACE_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")
app.mount("/workspace", StaticFiles(directory=WORKSPACE_DIR), name="workspace")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434/api/generate")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5-coder:7b")

# Limităm concurența pe laptop pentru a păstra sistemul fluid și responsiv
LLM_SEMAPHORE = asyncio.Semaphore(2)

AGENT_IDS = ["brainstorm", "ideas", "planner", "coder", "reviewer", "messenger"]

PROJECT_SPECS: dict[str, dict] = {
    "c": {
        "label": "Limbajul C (Algoritmi / Matrici / Pointeri)",
        "required_files": ["main.c", "README.md"],
        "primary_file": "main.c",
        "tech_focus": (
            "Propune 3 variante clare în limbajul C (C99/C11): structuri de date, parcurgere de matrici/pointeri, "
            "alocare sigură a memoriei și complexitate timp/spațiu."
        ),
        "ux_focus": (
            "Propune modul de citire/afișare în consolă, validarea datelor de intrare, un mod `--demo` rapid "
            "și cazuri limită de testat."
        ),
        "coder_rules": (
            "Generează obligatoriu fișierele `main.c` (cod C complet, compilabil cu `gcc -Wall -Wextra`, fără erori) "
            "și `README.md` (instrucțiuni clare de compilare cu gcc și minimum 2 cazuri de test Input/Output)."
        ),
        "run_hint": "Compilează cu `gcc -Wall -Wextra main.c -o main.exe` și rulează `./main.exe`.",
    },
    "python": {
        "label": "Aplicație Python",
        "required_files": ["main.py", "README.md"],
        "primary_file": "main.py",
        "tech_focus": (
            "Propune 3 idei de arhitectură Python 3 curată (dataclass/module standard, tipizare, separarea logicii de I/O)."
        ),
        "ux_focus": (
            "Propune 3 funcționalități practice pentru utilizator: interfață CLI/meniu clar, validări și exemple de utilizare."
        ),
        "coder_rules": (
            "Generează obligatoriu `main.py` (cod Python 3 complet, rulabil direct, fără erori de sintaxă) "
            "și `README.md` (cerințe și comenzi exacte de rulare)."
        ),
        "run_hint": "Rulează cu `python main.py` din folderul proiectului.",
    },
    "web": {
        "label": "Aplicație Web (HTML + CSS + JS)",
        "required_files": ["index.html", "style.css", "app.js"],
        "primary_file": "index.html",
        "tech_focus": (
            "Propune 3 idei tehnice pentru o aplicație web modernă în HTML5, CSS3 (Grid/Flexbox) și Vanilla JavaScript modular."
        ),
        "ux_focus": (
            "Propune 3 funcționalități de interfață, feedback vizual instant, design responsive întunecat și persistență în `localStorage`."
        ),
        "coder_rules": (
            "Generează obligatoriu fișierele `index.html`, `style.css` și `app.js` (legate corect între ele, complet funcționale în browser), "
            "plus opțional `README.md`."
        ),
        "run_hint": "Deschide `index.html` direct în browser (sau cu Live Server din VS Code).",
    },
    "exe": {
        "label": "Aplicație Desktop Windows (.exe)",
        "required_files": ["app.py", "build_exe.bat", "README.md"],
        "primary_file": "app.py",
        "tech_focus": (
            "Propune arhitectura unei aplicații desktop Windows standalone (ex. Python Tkinter în `app.py` sau C în `main.c`) "
            "ușor de împachetat într-un singur `.exe` fără dependențe externe problematice."
        ),
        "ux_focus": (
            "Propune interfața aplicației, validările și un flux simplu de construire automată printr-un script `build_exe.bat`."
        ),
        "coder_rules": (
            "Generează obligatoriu codul sursă complet (`app.py` sau `main.c`), scriptul `build_exe.bat` "
            "(ex. cu `python -m PyInstaller --noconfirm --onefile ...` sau `gcc main.c -o app.exe`) și `README.md`."
        ),
        "run_hint": "Rulează `build_exe.bat` pentru a construi executabilul `.exe` (sau `python app.py` pentru test direct).",
    },
    "game": {
        "label": "Joc 2D Complet și Jucabil",
        "required_files": ["index.html", "style.css", "game.js", "README.md"],
        "primary_file": "index.html",
        "tech_focus": (
            "Propune arhitectura unui joc 2D complet în HTML5 Canvas (`index.html` + `game.js`): game loop la 60 FPS "
            "cu `requestAnimationFrame`, coliziuni, dificultate progresivă și stare de joc."
        ),
        "ux_focus": (
            "Propune mecanicile distractive de gameplay: controale fluide (WASD/Săgeți/Mouse), scor live + record, "
            "ecran de Game Over și buton/tastă de Restart instant."
        ),
        "coder_rules": (
            "Generează obligatoriu un joc 2D 100% jucabil și complet (`index.html`, `style.css`, `game.js`, `README.md`) "
            "cu loop de joc (`requestAnimationFrame`), controale din tastatură/mouse, scor vizibil, coliziuni și funcție de Restart."
        ),
        "run_hint": "Deschide `index.html` în browser și folosește tastele WASD / Săgeți (R pentru Restart).",
    },
    "general": {
        "label": "Proiect Software General",
        "required_files": ["main.py", "README.md"],
        "primary_file": "main.py",
        "tech_focus": (
            "Propune 3 variante concrete de arhitectură modulară, ușor de rulat local pe laptop fără configurări greoaie."
        ),
        "ux_focus": (
            "Propune 3 funcționalități esențiale, clare și practice pentru utilizatorul final."
        ),
        "coder_rules": (
            "Generează fișierele complete ale soluției (cel puțin `main.py` funcțional și `README.md` cu instrucțiuni clare de utilizare)."
        ),
        "run_hint": "Consultă `README.md` și rulează `python main.py` din folderul proiectului.",
    },
}

MULTI_FILE_FORMAT_GUIDE = (
    "IMPORTANT — Format obligatoriu de răspuns multi-fișier:\n"
    "Scrie FIECARE fișier complet folosind exact delimitatorii de mai jos (fără cod trunchiat și fără `TODO`):\n\n"
    "=== FILE: nume_fisier.ext ===\n"
    "<conținutul complet al fișierului>\n"
    "=== END FILE ===\n"
)


class ConnectionManager:
    def __init__(self):
        self.active_connections: list[WebSocket] = []
        self.handoff_waiters: dict[str, asyncio.Event] = {}
        self.agent_states: dict[str, dict] = {
            ag: {"status": "idle", "output": ""} for ag in AGENT_IDS
        }

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)
        try:
            await websocket.send_json({"type": "evolution", "data": get_evolution_state()})
        except Exception:
            pass
        for ag_id, info in self.agent_states.items():
            if info["status"] != "idle" or info["output"]:
                try:
                    await websocket.send_json({
                        "type": "status",
                        "agent": ag_id,
                        "status": info["status"],
                        "output": info["output"],
                    })
                except Exception:
                    pass

    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

    async def broadcast(self, message: dict):
        if message.get("type") == "status":
            ag = message.get("agent")
            if ag in self.agent_states:
                self.agent_states[ag]["status"] = message.get("status", "idle")
                if "output" in message and message["output"] is not None:
                    self.agent_states[ag]["output"] = message["output"]

        for conn in list(self.active_connections):
            try:
                await conn.send_json(message)
            except Exception:
                self.disconnect(conn)

    def create_handoff_waiter(self, handoff_id: str) -> asyncio.Event:
        ev = asyncio.Event()
        self.handoff_waiters[handoff_id] = ev
        return ev

    def resolve_handoff(self, handoff_id: str):
        ev = self.handoff_waiters.pop(handoff_id, None)
        if ev and not ev.is_set():
            ev.set()


manager = ConnectionManager()


class StartRequest(BaseModel):
    prompt: str
    project_name: str = "proiect_nou"
    provider: str = "auto"  # auto | gemini | ollama | demo
    target_node: str | None = None  # laptop-local | desktop-pc | raspberry-pi
    reset_project: bool = False  # dacă e True, șterge folderul vechi și începe de la zero


class RunProjectRequest(BaseModel):
    stdin: str = ""


async def _call_gemini(system_prompt: str, user_prompt: str) -> str:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent?key={GEMINI_API_KEY}"
    payload = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"parts": [{"text": user_prompt}]}],
    }
    async with httpx.AsyncClient(timeout=75.0) as client:
        resp = await client.post(url, json=payload)
        resp.raise_for_status()
        data = resp.json()
        candidates = data.get("candidates", [])
        parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
        return "".join(p.get("text", "") for p in parts).strip()


async def _call_ollama(system_prompt: str, user_prompt: str) -> str:
    full_prompt = f"System: {system_prompt}\n\nUser: {user_prompt}\n\nAssistant:"
    async with httpx.AsyncClient(timeout=150.0) as client:
        resp = await client.post(
            OLLAMA_URL,
            json={"model": OLLAMA_MODEL, "prompt": full_prompt, "stream": False},
        )
        resp.raise_for_status()
        return resp.json().get("response", "").strip()


def _demo_stage_text(
    stage: str,
    project_type: str,
    user_prompt: str,
    project_name: str,
    extra_files: list[str] | None = None,
) -> str:
    spec = PROJECT_SPECS[project_type]
    raw_first = user_prompt.strip().splitlines()[0] if user_prompt.strip() else ""
    if raw_first.lower().startswith("cerere:"):
        raw_first = raw_first.split(":", 1)[1].strip()
    topic = raw_first[:110] or "Proiect AI"
    req_list = ", ".join(spec["required_files"])

    if stage == "brainstorm_tech":
        return (
            f"[Tip detectat: {spec['label']}]\n"
            f"1. Arhitectură dedicată pentru «{topic}» bazată pe {req_list}\n"
            f"2. Separare curată între logica de bază, validarea datelor și afișare\n"
            f"3. Execuție rapidă locală, fără dependențe externe inutile"
        )
    if stage == "brainstorm_ux":
        return (
            f"1. Interacțiune intuitivă și feedback clar pentru «{topic}»\n"
            f"2. Tratarea cazurilor limită și mod demonstrativ gata de test\n"
            f"3. Documentație scurtă cu pașii exacți de compilare / rulare"
        )
    if stage == "ideas":
        return (
            f"CONCEPT ALES: {project_name} [{project_type.upper()}]\n"
            f"Categorie: {spec['label']}\n"
            f"Obiectiv: Implementare completă și funcțională pentru «{topic}».\n"
            f"Livrabile principale: {req_list}."
        )
    if stage == "planner":
        steps_files = "\n".join(f"  - {fn}" for fn in spec["required_files"])
        return (
            f"PLAN DE LUCRU ({spec['label']}):\n"
            f"1. Inițializare structură proiect în `workspace/{project_name}/`\n"
            f"2. Implementare completă a logicii principale și a controalelor/validărilor\n"
            f"3. Scriere documentație și instrucțiuni de rulare\n\n"
            f"Fișiere planificate:\n{steps_files}"
        )
    if stage == "reviewer_ok":
        files_str = ", ".join(extra_files or spec["required_files"])
        return (
            f"[OK] Review Final Aprobat ({spec['label']}) ✅\n"
            f"- Fișiere prezente și verificate în workspace/{project_name}/: {files_str}\n"
            f"- Structura codului și cazurile de utilizare respectă planul stabilit.\n"
            f"- Pregătit pentru rulare și deschidere în VS Code."
        )
    files_bullets = "\n".join(f"  • workspace/{project_name}/{fn}" for fn in (extra_files or spec["required_files"]))
    return (
        f"✅ Proiectul «{project_name}» ({spec['label']}) este gata!\n\n"
        f"📂 Fișiere create:\n{files_bullets}\n\n"
        f"▶️ Mod de rulare:\n  {spec['run_hint']}"
    )


async def shout(agent: str, text: str, target: str | None = None):
    payload = {"type": "shout", "agent": agent, "text": text}
    if target:
        payload["target"] = target
    await manager.broadcast(payload)


async def trigger_angry_state(agent: str, reason_shout: str, detail_output: str | None = None):
    msg: dict = {"type": "status", "agent": agent, "status": "angry"}
    if detail_output is not None:
        msg["output"] = detail_output
    await manager.broadcast(msg)
    await shout(agent, reason_shout)
    await asyncio.sleep(2.3)


async def call_llm(
    system_prompt: str,
    user_prompt: str,
    provider: str = "auto",
    agent_id: str | None = None,
    demo_stage: str = "generic",
    project_type: str = "general",
    project_name: str = "proiect_laptop",
) -> tuple[str, bool]:
    """Returnează `(răspuns_text, a_folosit_fallback_demo)`."""
    async with LLM_SEMAPHORE:
        if provider == "demo":
            await asyncio.sleep(1.4)
            return _demo_stage_text(demo_stage, project_type, user_prompt, project_name), True

        if provider in ("auto", "gemini") and GEMINI_API_KEY:
            for attempt in range(2):
                try:
                    return await _call_gemini(system_prompt, user_prompt), False
                except Exception as exc:
                    if attempt == 0 and agent_id:
                        await trigger_angry_state(
                            agent_id,
                            "Gemini nu a răspuns din prima! 💢 Mai încerc o dată!",
                            f"[Avertisment Gemini tentativa 1]: {exc}",
                        )
                        await manager.broadcast({"type": "status", "agent": agent_id, "status": "working"})
                        continue
                    if provider == "gemini":
                        if agent_id:
                            await trigger_angry_state(
                                agent_id,
                                "Eroare la Gemini API! Verifică cheia! 💢",
                                f"[Eroare Gemini]: {exc}",
                            )
                        raise

        if provider in ("auto", "ollama"):
            for attempt in range(2):
                try:
                    return await _call_ollama(system_prompt, user_prompt), False
                except Exception as exc:
                    if provider == "ollama" and attempt == 0 and agent_id:
                        await trigger_angry_state(
                            agent_id,
                            "Ollama întârzie răspunsul! 💢 Reîncerc conexiunea!",
                            f"[Avertisment Ollama tentativa 1]: {exc}",
                        )
                        await manager.broadcast({"type": "status", "agent": agent_id, "status": "working"})
                        continue
                    if provider == "ollama":
                        if agent_id:
                            await trigger_angry_state(
                                agent_id,
                                "Nu răspunde Ollama local! 💢 Pornește serverul Ollama!",
                                f"[Eroare Ollama]: {exc}",
                            )
                        raise
                    break

        await asyncio.sleep(1.4)
        return _demo_stage_text(demo_stage, project_type, user_prompt, project_name), True


async def handoff(from_agent: str, to_agent: str, summary: str, shout_text: str | None = None):
    if shout_text:
        await shout(from_agent, shout_text, target=to_agent)

    handoff_id = uuid.uuid4().hex[:10]
    waiter = manager.create_handoff_waiter(handoff_id)

    await manager.broadcast({
        "type": "handoff",
        "from": from_agent,
        "to": to_agent,
        "summary": summary,
        "handoff_id": handoff_id,
    })

    if manager.active_connections:
        try:
            await asyncio.wait_for(waiter.wait(), timeout=6.0)
        except asyncio.TimeoutError:
            manager.handoff_waiters.pop(handoff_id, None)
    else:
        await asyncio.sleep(1.5)


def _save_coder_files(
    safe_project: str,
    project_type: str,
    user_prompt: str,
    llm_raw_code: str,
    use_demo_files: bool,
    fill_missing_fallbacks: bool = False,
    is_edit_mode: bool = False,
) -> list[str]:
    """Scrie fișierele reale ale proiectului în `workspace/<project_name>/` folosind `write_project_file`."""
    remove_legacy_draft(safe_project)
    spec = PROJECT_SPECS[project_type]

    if use_demo_files:
        if is_edit_mode and list_project_files(safe_project):
            # În modul Demo pe un proiect existent, păstrăm fișierele existente și notăm iterația în README.md
            readme_existing = ""
            readme_path = WORKSPACE_DIR / safe_project / "README.md"
            if readme_path.exists():
                readme_existing = readme_path.read_text(encoding="utf-8", errors="replace").rstrip() + "\n\n"
            else:
                readme_existing = f"# {safe_project}\n\n"
            updated_readme = readme_existing + f"## Actualizare iterativă\n- Cerință aplicată: {user_prompt.strip()}\n"
            return [write_project_file(safe_project, "README.md", updated_readme)]

        files_map = generate_fallback_files(project_type, user_prompt, safe_project)
        saved_messages = [write_project_file(safe_project, rel, body) for rel, body in files_map.items()]
        return saved_messages

    fallback_primary = None if is_edit_mode else spec["primary_file"]
    files_map = parse_llm_files(llm_raw_code, default_primary_file=fallback_primary)
    if not files_map and llm_raw_code.strip():
        # Dacă în edit mode LLM-ul a returnat un singur fișier fără antet, deducem ținta în siguranță
        existing = list_project_files(safe_project)
        if len(existing) == 1:
            files_map = parse_llm_files(llm_raw_code, default_primary_file=existing[0])
        else:
            files_map = parse_llm_files(llm_raw_code, default_primary_file=spec["primary_file"])

    saved_messages: list[str] = []
    for rel_path, content in files_map.items():
        saved_messages.append(write_project_file(safe_project, rel_path, content))

    if fill_missing_fallbacks and validate_project_files(safe_project, project_type):
        fallback_map = generate_fallback_files(project_type, user_prompt, safe_project)
        existing_lower = {f.lower() for f in list_project_files(safe_project)}
        has_c_src = any(f.endswith(".c") for f in existing_lower)
        has_py_src = any(f.endswith(".py") for f in existing_lower)
        for req_file, fb_content in fallback_map.items():
            rl = req_file.lower()
            if rl in existing_lower:
                continue
            if project_type == "exe" and rl == "app.py" and has_c_src:
                continue
            if project_type == "game" and rl in ("index.html", "style.css", "game.js") and has_py_src:
                continue
            saved_messages.append(write_project_file(safe_project, req_file, fb_content))

    return saved_messages


async def run_pipeline(
    user_prompt: str,
    project_name: str,
    provider: str,
    target_node: str | None = None,
    reset_project: bool = False,
):
    safe_project = sanitize_project_name(project_name)

    if reset_project:
        clear_project_folder(safe_project)

    existing_files = [f for f in list_project_files(safe_project) if f.lower() != "main_draft.txt"]
    is_edit_mode = len(existing_files) > 0
    existing_bundle = (
        read_project_files_bundle(safe_project, max_chars_per_file=14000)
        if is_edit_mode
        else ""
    )

    project_type = (
        infer_project_type_from_files(safe_project, fallback_prompt=user_prompt)
        if is_edit_mode
        else detect_project_type(user_prompt)
    )
    spec = PROJECT_SPECS[project_type]
    memory_ctx = build_memory_context(project_type)
    had_retry = False

    edit_header_note = (
        f"MOD EDITARE / ÎMBUNĂTĂȚIRE PROIECT EXISTENT (`workspace/{safe_project}/`):\n"
        f"Proiectul există deja și conține fișierele: {', '.join(existing_files)}.\n"
        f"REGULĂ CRITICĂ: Modifică și extinde codul existent conform noii cereri («{user_prompt}»), "
        f"PĂSTRÂND tot ce funcționează deja în proiect (fără a șterge funcționalități existente)!\n"
        if is_edit_mode
        else ""
    )

    try:
        for ag in AGENT_IDS:
            await manager.broadcast({"type": "status", "agent": ag, "status": "idle"})

        # 1. BRAINSTORMING (2 ramuri în paralel adaptate tipului detectat și modului nou / editare)
        await manager.broadcast({"type": "status", "agent": "brainstorm", "status": "working"})
        if reset_project:
            await shout("brainstorm", f"Am resetat {safe_project}! Pornim de la zero pe {project_type.upper()}! 🧹💡")
        elif is_edit_mode:
            await shout("brainstorm", f"Extindem proiectul existent {safe_project} ({project_type.upper()})! ✏️💡")
        else:
            await shout("brainstorm", f"Tip detectat: {project_type.upper()}! Scot idei tehnice și de UX! 💡")

        brainstorm_input = (
            f"Cerere de modificare/extindere: {user_prompt}\nFișiere existente în proiect: {', '.join(existing_files)}"
            if is_edit_mode
            else user_prompt
        )
        (b_tech, _), (b_ux, _) = await asyncio.gather(
            call_llm(
                f"Ești agentul de brainstorming tehnic pentru un proiect de tip {spec['label']}. "
                f"{edit_header_note}{spec['tech_focus']} Răspunde concis în română.",
                brainstorm_input,
                provider,
                agent_id="brainstorm",
                demo_stage="brainstorm_tech",
                project_type=project_type,
                project_name=safe_project,
            ),
            call_llm(
                f"Ești agentul de brainstorming UX & funcționalități pentru {spec['label']}. "
                f"{edit_header_note}{spec['ux_focus']} Răspunde concis în română.",
                brainstorm_input,
                provider,
                agent_id=None,
                demo_stage="brainstorm_ux",
                project_type=project_type,
                project_name=safe_project,
            ),
        )
        mode_tag = "EDITARE PROIECT EXISTENT" if is_edit_mode else "PROIECT NOU"
        brainstorm_out = (
            f"=== MOD: {mode_tag} | TIP: {project_type.upper()} ({spec['label']}) ===\n\n"
            f"=== TEHNIC ===\n{b_tech}\n\n"
            f"=== FUNCȚIONALITĂȚI & CAZURI DE TEST ===\n{b_ux}"
        )
        await manager.broadcast({"type": "status", "agent": "brainstorm", "status": "done", "output": brainstorm_out})
        await handoff(
            "brainstorm",
            "ideas",
            f"Idei ({project_type.upper()})",
            "Am scos ideile! Idei Proiect, definește direcția actualizării!" if is_edit_mode else "Am scos ideile! Idei Proiect, definește conceptul optim!",
        )

        # 2. IDEI DE PROIECT
        await manager.broadcast({"type": "status", "agent": "ideas", "status": "working"})
        await shout("ideas", f"Structurez {'îmbunătățirile' if is_edit_mode else 'conceptul'} pentru {safe_project}! 🎯")
        ideas_out, _ = await call_llm(
            (
                f"Ești agentul Idei Proiect specializat pe {spec['label']}. "
                f"{edit_header_note}"
                f"Sintetizează clar modificările/funcționalitățile ce vor fi implementate în română."
            ),
            f"Cerere utilizator: {user_prompt}\n\nBrainstorming:\n{brainstorm_out}",
            provider,
            agent_id="ideas",
            demo_stage="ideas",
            project_type=project_type,
            project_name=safe_project,
        )
        await manager.broadcast({"type": "status", "agent": "ideas", "status": "done", "output": ideas_out})
        await handoff(
            "ideas",
            "planner",
            "Specificație actualizare" if is_edit_mode else "Concept structurat",
            "Avem specificația! Planificare, stabilește modificările pe fișiere!",
        )

        # 3. PLANIFICARE (primește codul existent + memoria pe termen lung a echipei)
        req_files_str = ", ".join(existing_files if is_edit_mode else spec["required_files"])
        await manager.broadcast({"type": "status", "agent": "planner", "status": "working"})
        await shout("planner", f"Analizez structura și planific pașii pe ({req_files_str})! 📐")
        planner_user_input = (
            f"Cerere nouă de aplicat pe proiectul existent: {user_prompt}\n\n"
            f"Specificație:\n{ideas_out}\n\n"
            f"Conținutul actual al fișierelor din workspace/{safe_project}/:\n{existing_bundle}"
            if is_edit_mode
            else f"Cerere: {user_prompt}\n\nConcept:\n{ideas_out}"
        )
        plan_raw, used_demo_plan = await call_llm(
            (
                f"Ești agentul de Planificare pentru {spec['label']}.\n"
                f"{edit_header_note}"
                f"Creează un plan clar în pași numerotați cu modificările exacte pe fișierele din workspace/{safe_project}/ "
                f"(asigurând prezența: {', '.join(spec['required_files'])}).\n\n"
                f"{memory_ctx}"
            ),
            planner_user_input,
            provider,
            agent_id="planner",
            demo_stage="planner",
            project_type=project_type,
            project_name=safe_project,
        )
        plan_out = f"{plan_raw}\n\n=== MEMORIE APLICATĂ ===\n{memory_ctx}" if used_demo_plan else plan_raw
        await manager.broadcast({"type": "status", "agent": "planner", "status": "done", "output": plan_out})
        await handoff(
            "planner",
            "coder",
            "Plan modificare cod" if is_edit_mode else "Plan multi-fișier",
            "Gata planul, Coding, actualizează fișierele din workspace!" if is_edit_mode else "Gata planul, Coding, scrie fișierele reale în workspace!",
        )

        # 4. CODING (modifică/extinde fișierele existente sau scrie proiectul nou în workspace/<project_name>/)
        await manager.broadcast({"type": "status", "agent": "coder", "status": "working"})
        await shout(
            "coder",
            f"Actualizez și extind fișierele existente în {safe_project}! ⌨️"
            if is_edit_mode
            else f"Generez fișierele reale ({req_files_str}) în workspace! ⌨️",
        )

        if provider == "demo":
            await asyncio.sleep(1.6)
            code_raw = ""
            used_demo_coder = True
        else:
            coder_edit_rules = (
                f"{edit_header_note}"
                f"Re-emite conținutul COMPLET și actualizat pentru fiecare fișier pe care îl modifici sau îl adaugi "
                f"(nu folosi niciodată comentarii de tipul '// restul codului rămâne la fel').\n"
                if is_edit_mode
                else ""
            )
            coder_user_input = (
                f"Proiect existent: {safe_project}\n"
                f"Noua cerință a utilizatorului: {user_prompt}\n\n"
                f"Plan de modificare:\n{plan_out}\n\n"
                f"FIȘIERE EXISTENTE ÎN WORKSPACE (modifică/extinde păstrând ce funcționează deja):\n{existing_bundle}"
                if is_edit_mode
                else f"Proiect: {safe_project}\nCerere inițială: {user_prompt}\n\nPlan de implementare:\n{plan_out}"
            )
            code_raw, used_demo_coder = await call_llm(
                (
                    f"Ești agentul de Coding expert în {spec['label']}.\n"
                    f"{coder_edit_rules}"
                    f"{spec['coder_rules']}\n\n"
                    f"{memory_ctx}\n\n"
                    f"{MULTI_FILE_FORMAT_GUIDE}"
                ),
                coder_user_input,
                provider,
                agent_id="coder",
                demo_stage="coder",
                project_type=project_type,
                project_name=safe_project,
            )

        saved_logs = _save_coder_files(
            safe_project=safe_project,
            project_type=project_type,
            user_prompt=user_prompt,
            llm_raw_code=code_raw,
            use_demo_files=used_demo_coder,
            fill_missing_fallbacks=False,
            is_edit_mode=is_edit_mode,
        )
        exec_check = await run_safe_project_verification(
            safe_project, project_type, target_node=target_node
        )
        bundle_preview = read_project_files_bundle(safe_project, max_chars_per_file=16000)
        all_saved_files = list_project_files(safe_project)
        coder_report = (
            f"Tip proiect: {project_type.upper()} ({spec['label']})\n"
            f"Folder: workspace/{safe_project}/\n"
            + "\n".join(f"• workspace/{safe_project}/{fn}" for fn in all_saved_files)
            + f"\n\n{exec_check.format_report()}\n\n{bundle_preview}"
        )
        await manager.broadcast({"type": "status", "agent": "coder", "status": "done", "output": coder_report})
        await handoff(
            "coder",
            "reviewer",
            f"Fișiere {project_type.upper()}",
            "Am scris fișierele în workspace! Reviewer, verifică proiectul!",
        )

        # 5. REVIEWER (verifică fișierele reale + rezultatul compilării/py_compile; în afară de `demo`, la erori emite `angry` + handoff la `coder`)
        await manager.broadcast({"type": "status", "agent": "reviewer", "status": "working"})
        await shout("reviewer", "Verific fișierele generate, compilarea/sintaxa și cerințele... 🔍")

        static_issues = validate_project_files(safe_project, project_type)
        if exec_check.has_error:
            static_issues.append(f"{exec_check.summary}\n{exec_check.details}")
        created_now = list_project_files(safe_project)

        if provider == "demo" or used_demo_coder:
            await asyncio.sleep(1.3)
            base_review = _demo_stage_text("reviewer_ok", project_type, user_prompt, safe_project, extra_files=created_now)
            review_out = f"{base_review}\n\n{exec_check.format_report()}"
            needs_correction = False
        else:
            issues_note = (
                "Probleme detectate automat la verificarea fișierelor / compilării:\n- " + "\n- ".join(static_issues)
                if static_issues
                else "Toate fișierele obligatorii există și au trecut validarea locală de sintaxă/compilare."
            )
            before_snapshot = (
                f"\n\n=== SNAPSHOT COD ANTERIOR (pentru verificarea păstrării funcționalităților existente) ===\n{existing_bundle[:5500]}"
                if is_edit_mode
                else ""
            )
            llm_review, _ = await call_llm(
                (
                    f"Ești agentul exigent de Code Review pentru un proiect de tip {spec['label']}.\n"
                    f"{edit_header_note}"
                    f"Verifică dacă fișierele acoperă complet cerința utilizatorului și regulile ({spec['coder_rules']}).\n"
                    f"Dacă există erori de compilare/execuție, funcționalități lipsă, regresie față de codul existent sau fișiere lipsă, "
                    f"începe răspunsul EXACT cu '[RETRY]' și listează clar ce trebuie corectat de `coder`.\n"
                    f"Dacă totul este complet și funcțional, începe răspunsul EXACT cu '[OK]' și rezumă calitatea soluției "
                    f"(incluzând o regulă practică de reținut pentru proiectele viitoare).\n\n"
                    f"{memory_ctx}"
                ),
                (
                    f"Cerere utilizator: {user_prompt}\n\n"
                    f"{issues_note}\n\n"
                    f"{exec_check.format_report()}\n\n"
                    f"Fișierele curente din workspace/{safe_project}/:\n{bundle_preview}"
                    f"{before_snapshot}"
                ),
                provider,
                agent_id="reviewer",
                demo_stage="reviewer_ok",
                project_type=project_type,
                project_name=safe_project,
            )
            review_out = f"{llm_review}\n\n{exec_check.format_report()}"
            needs_correction = bool(static_issues) or llm_review.lstrip().upper().startswith("[RETRY]")

        if needs_correction and provider != "demo":
            had_retry = True
            full_issue_report = review_out
            if static_issues:
                full_issue_report = (
                    "=== LIPSURI / ERORI DETECTATE ===\n- "
                    + "\n- ".join(static_issues)
                    + f"\n\n=== ANALIZĂ REVIEWER ===\n{review_out}"
                )

            # Reviewer emite status `angry` pe WebSocket și trimite înapoi la `coder`!
            await trigger_angry_state(
                "reviewer",
                "Am găsit erori la verificare/compilare! 💢 Coding, refă ce nu merge!",
                full_issue_report,
            )
            await handoff(
                "reviewer",
                "coder",
                "Observații bug / compilare",
                "Coding, corectează erorile de compilare/sintaxă și actualizează fișierele!",
            )

            # Runda de corectare la `coder`
            await manager.broadcast({"type": "status", "agent": "coder", "status": "working"})
            await shout("coder", "Repar problemele semnalate și re-verific compilarea! 🔧")
            fixed_raw, used_demo_fix = await call_llm(
                (
                    f"Ești agentul de Coding pentru {spec['label']}. "
                    f"Corectează toate problemele semnalate de Reviewer și re-emite fișierele complete și corecte.\n"
                    f"{spec['coder_rules']}\n\n"
                    f"{memory_ctx}\n\n"
                    f"{MULTI_FILE_FORMAT_GUIDE}"
                ),
                (
                    f"Cerere inițială: {user_prompt}\n\n"
                    f"Feedback Reviewer & Erori de rezolvat:\n{full_issue_report}\n\n"
                    f"Fișiere existente:\n{bundle_preview}"
                ),
                provider,
                agent_id="coder",
                demo_stage="coder",
                project_type=project_type,
                project_name=safe_project,
            )

            updated_logs = _save_coder_files(
                safe_project=safe_project,
                project_type=project_type,
                user_prompt=user_prompt,
                llm_raw_code=fixed_raw,
                use_demo_files=used_demo_fix,
                fill_missing_fallbacks=True,
                is_edit_mode=is_edit_mode,
            )
            exec_check = await run_safe_project_verification(
                safe_project, project_type, target_node=target_node
            )
            bundle_preview = read_project_files_bundle(safe_project, max_chars_per_file=16000)
            all_saved_v2 = list_project_files(safe_project)
            coder_v2_report = (
                f"=== FIȘIERE ACTUALIZATE (RUNDA DE CORECTARE) ===\n"
                f"Folder: workspace/{safe_project}/\n"
                + "\n".join(f"• workspace/{safe_project}/{fn}" for fn in all_saved_v2)
                + f"\n\n{exec_check.format_report()}\n\n{bundle_preview}"
            )
            await manager.broadcast({"type": "status", "agent": "coder", "status": "done", "output": coder_v2_report})
            await handoff(
                "coder",
                "reviewer",
                "Fișiere corectate v2",
                "Gata corectura! Reviewer, verifică versiunea actualizată!",
            )

            await manager.broadcast({"type": "status", "agent": "reviewer", "status": "working"})
            await shout("reviewer", "Re-verific fișierele și compilarea actualizată... 🧐")
            created_now = list_project_files(safe_project)
            llm_review_v2, _ = await call_llm(
                f"Ești agentul de Code Review pentru {spec['label']}. Confirmă rezolvarea problemelor și notează concluzia finală în română.",
                f"Cerere: {user_prompt}\n{exec_check.format_report()}\nFișiere finale ({', '.join(created_now)}):\n{bundle_preview}",
                provider,
                agent_id="reviewer",
                demo_stage="reviewer_ok",
                project_type=project_type,
                project_name=safe_project,
            )
            review_out = f"{llm_review_v2}\n\n{exec_check.format_report()}"

        await manager.broadcast({"type": "status", "agent": "reviewer", "status": "done", "output": review_out})
        await handoff(
            "reviewer",
            "messenger",
            "Proiect validat",
            "Totul e verificat și complet! Mesaje, pregătește rezumatul de lansare!",
        )

        # 6. MESAJE (rezumat cu toate fișierele create și modul de rulare + deschidere VS Code)
        await manager.broadcast({"type": "status", "agent": "messenger", "status": "working"})
        await shout("messenger", "Beep-boop! Pregătesc lista fișierelor și ghidul de rulare! 🤖📱")
        final_files = list_project_files(safe_project)

        if provider == "demo" or used_demo_coder:
            await asyncio.sleep(1.2)
            msg_out = _demo_stage_text("messenger", project_type, user_prompt, safe_project, extra_files=final_files)
        else:
            msg_out, _ = await call_llm(
                (
                    "Ești agentul de Mesaje. Redactează în română un rezumat final scurt, clar și structurat care include obligatoriu:\n"
                    "1. Tipul proiectului și scopul pe scurt\n"
                    "2. Lista exactă a fișierelor create în `workspace/<project_name>/`\n"
                    "3. Comenzile sau pașii clari de compilare / rulare."
                ),
                (
                    f"Folder proiect: workspace/{safe_project}/\n"
                    f"Tip detectat: {project_type.upper()} ({spec['label']})\n"
                    f"Fișiere create pe disc: {', '.join(final_files)}\n"
                    f"Recomandare rulare: {spec['run_hint']}\n"
                    f"Concluzie Review: {review_out[:350]}"
                ),
                provider,
                agent_id="messenger",
                demo_stage="messenger",
                project_type=project_type,
                project_name=safe_project,
            )

        # Înregistrăm evoluția echipei (XP, niveluri, specializări și lecția extrasă din review)
        evo_state = record_project_run(
            project_name=safe_project,
            kind=project_type,
            files=final_files,
            had_retry=had_retry,
            review_notes=review_out,
        )
        await manager.broadcast({"type": "evolution", "data": evo_state})

        last_ev = evo_state.get("last_run_event", {})
        lesson_saved = last_ev.get("lesson_added", "")
        evo_summary_line = (
            f"⭐ Evoluție salvată în workspace/memory.json "
            f"(Proiecte totale: {evo_state['total_projects']} • Lecție nouă: „{lesson_saved}”)"
        )

        dispatch_results = await notification_service.notify_project_done(
            project_name=safe_project,
            language=project_type,
            review_notes=review_out,
            files=final_files,
            summary_text=msg_out,
            had_retry=had_retry,
        )
        dispatch_lines = "\n".join(r.status_line for r in dispatch_results)
        vscode_status = open_in_vscode(safe_project)
        final_messenger_output = f"{msg_out}\n\n{evo_summary_line}\n{dispatch_lines}\n💻 {vscode_status}"
        await manager.broadcast({"type": "status", "agent": "messenger", "status": "done", "output": final_messenger_output})
        await shout("messenger", f"Proiectul {safe_project} ({project_type.upper()}) este gata! 🎉")

        await asyncio.sleep(5.0)
        for ag in AGENT_IDS:
            await manager.broadcast({
                "type": "status",
                "agent": ag,
                "status": "idle",
                "output": manager.agent_states[ag]["output"],
            })

    except Exception as exc:
        await shout("messenger", f"Eroare în pipeline: {str(exc)[:65]} 💢")


@app.get("/")
async def index():
    return FileResponse(FRONTEND_DIR / "index.html")


@app.get("/api/evolution")
async def api_get_evolution():
    return get_evolution_state()


@app.get("/api/nodes")
async def get_registered_nodes():
    return {
        "default_node": os.getenv("EXECUTOR_TARGET", "laptop-local"),
        "available_nodes": executor_router.list_nodes(),
        "gemini_configured": bool(GEMINI_API_KEY),
        "webhook_configured": is_webhook_configured(),
        "whatsapp_configured": is_webhook_configured(),
    }


@app.get("/api/projects/{project_name}/files")
async def api_list_project_files(project_name: str):
    return get_project_files_with_content(project_name)


@app.post("/api/projects/{project_name}/run")
async def api_run_project(
    project_name: str,
    req: RunProjectRequest | None = Body(default=None),
):
    stdin_val = req.stdin if req else ""
    return await run_project_safely(project_name, stdin_text=stdin_val, timeout_sec=5.0)


@app.get("/api/projects-suggest")
async def api_suggest_project_name():
    return {"suggested_name": next_available_project_name("proiect_nou")}


@app.post("/api/projects/{project_name}/reset")
async def api_reset_project(project_name: str):
    msg = clear_project_folder(project_name)
    return {"status": "reset", "project_name": sanitize_project_name(project_name), "message": msg}


@app.post("/api/start")
async def start_pipeline(req: StartRequest):
    safe_proj = sanitize_project_name(req.project_name)
    existing_before = [] if req.reset_project else [f for f in list_project_files(safe_proj) if f.lower() != "main_draft.txt"]
    is_editing = len(existing_before) > 0
    detected = (
        infer_project_type_from_files(safe_proj, fallback_prompt=req.prompt)
        if is_editing
        else detect_project_type(req.prompt)
    )
    asyncio.create_task(
        run_pipeline(
            req.prompt,
            req.project_name,
            req.provider,
            target_node=req.target_node,
            reset_project=req.reset_project,
        )
    )
    return {
        "status": "started",
        "project_name": safe_proj,
        "detected_type": detected,
        "edit_mode": is_editing,
        "reset_project": req.reset_project,
        "target_node": req.target_node or os.getenv("EXECUTOR_TARGET", "laptop-local"),
    }


@app.websocket("/ws")
async def ws_endpoint(websocket: WebSocket):
    await manager.connect(websocket)
    try:
        while True:
            raw = await websocket.receive_json()
            if isinstance(raw, dict):
                msg_type = raw.get("type")
                if msg_type == "handoff_complete":
                    hid = raw.get("handoff_id", "")
                    if hid:
                        manager.resolve_handoff(hid)
                elif msg_type == "trigger_angry":
                    ag = raw.get("agent", "coder")
                    if ag in AGENT_IDS:
                        asyncio.create_task(
                            trigger_angry_state(ag, "Nu merge bucata asta, mai încerc o dată! 💢")
                        )
    except WebSocketDisconnect:
        manager.disconnect(websocket)
    except Exception:
        manager.disconnect(websocket)
