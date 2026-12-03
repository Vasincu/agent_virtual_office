import asyncio
import os
import uuid
from pathlib import Path
import httpx
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from tools import open_in_vscode, write_project_file

app = FastAPI(title="AI Virtual Office - Isometric Pixel Simulation")

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"
FRONTEND_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434/api/generate")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5-coder:7b")

# Limităm concurența pe laptop pentru a păstra sistemul responsiv
LLM_SEMAPHORE = asyncio.Semaphore(2)

AGENT_IDS = ["brainstorm", "ideas", "planner", "coder", "reviewer", "messenger"]


class ConnectionManager:
    def __init__(self):
        self.active_connections: list[WebSocket] = []
        self.handoff_Waiters: dict[str, asyncio.Event] = {}
        self.agent_states: dict[str, dict] = {
            ag: {"status": "idle", "output": ""} for ag in AGENT_IDS
        }

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)
        # Trimitem starea curentă clientului nou conectat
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
        self.handoff_Waiters[handoff_id] = ev
        return ev

    def resolve_handoff(self, handoff_id: str):
        ev = self.handoff_Waiters.pop(handoff_id, None)
        if ev and not ev.is_set():
            ev.set()


manager = ConnectionManager()


class StartRequest(BaseModel):
    prompt: str
    project_name: str = "proiect_nou"
    provider: str = "auto"  # auto | gemini | ollama | demo


async def _call_gemini(system_prompt: str, user_prompt: str) -> str:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent?key={GEMINI_API_KEY}"
    payload = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"parts": [{"text": user_prompt}]}],
    }
    async with httpx.AsyncClient(timeout=60.0) as client:
        resp = await client.post(url, json=payload)
        resp.raise_for_status()
        data = resp.json()
        candidates = data.get("candidates", [])
        parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
        return "".join(p.get("text", "") for p in parts).strip()


async def _call_ollama(system_prompt: str, user_prompt: str) -> str:
    full_prompt = f"System: {system_prompt}\n\nUser: {user_prompt}\n\nAssistant:"
    async with httpx.AsyncClient(timeout=120.0) as client:
        resp = await client.post(
            OLLAMA_URL,
            json={"model": OLLAMA_MODEL, "prompt": full_prompt, "stream": False},
        )
        resp.raise_for_status()
        return resp.json().get("response", "").strip()


def _demo_response(role: str, user_prompt: str, project_name: str = "proiect_laptop") -> str:
    raw_first = user_prompt.strip().splitlines()[0] if user_prompt.strip() else ""
    if raw_first.lower().startswith("cerere:"):
        raw_first = raw_first.split(":", 1)[1].strip()
    topic = raw_first[:110] or "Aplicație inteligentă"
    if role == "brainstorm_tech":
        return (
            f"1. Stack Modular FastAPI + Frontend Reactiv pentru «{topic}»\n"
            f"2. Stocare locală SQLite + cache în memorie pentru latență sub 10ms\n"
            f"3. Arhitectură bazată pe evenimente WebSocket în timp real"
        )
    if role == "brainstorm_ux":
        return (
            f"1. Dashboard vizual clar cu feedback instant pentru «{topic}»\n"
            f"2. Comenzi rapide din tastatură și mod întunecat confortabil\n"
            f"3. Export rapid al rezultatelor și istoric de rulări"
        )
    if role == "ideas":
        return (
            f"CONCEPT SELECTAT: {project_name}\n"
            f"Obiectiv: Realizarea unei soluții complete pentru «{topic}».\n"
            f"Avantaj cheie: Ușor de rulat local pe laptop, interfață intuitivă și arhitectură curată în 3 module."
        )
    if role == "planner":
        return (
            f"PLAN DE IMPLEMENTARE ({project_name}):\n"
            f"1. Definire modele de date și configurare proiect\n"
            f"2. Implementare logică principală și validări de input\n"
            f"3. Creare interfață și conectare flux de date\n\n"
            f"Fișiere planificate:\n"
            f"- main_draft.txt (prototip funcțional complet)\n"
            f"- config.json (opțional pentru setări)"
        )
    if role == "coder_v1":
        return (
            f"# {project_name} - Versiunea 1 (Draft inițial)\n"
            f"# Generat pentru: {topic}\n\n"
            f"def run_app(user_input: str):\n"
            f"    # TODO: lipsește validarea pentru string gol\n"
            f"    result = user_input.strip().upper()\n"
            f"    return {{'status': 'ok', 'topic': '{topic}', 'processed': result}}\n\n"
            f"if __name__ == '__main__':\n"
            f"    print(run_app('test'))\n"
        )
    if role == "coder_v2":
        return (
            f"# {project_name} - Versiunea 2 (Verificat & Reparat)\n"
            f"# Generat pentru: {topic}\n\n"
            f"from datetime import datetime\n\n"
            f"def run_app(user_input: str) -> dict:\n"
            f"    if not user_input or not user_input.strip():\n"
            f"        raise ValueError('Input-ul nu poate fi gol!')\n"
            f"    cleaned = user_input.strip()\n"
            f"    return {{\n"
            f"        'status': 'ok',\n"
            f"        'project': '{project_name}',\n"
            f"        'processed': cleaned,\n"
            f"        'timestamp': datetime.now().isoformat(),\n"
            f"    }}\n\n"
            f"if __name__ == '__main__':\n"
            f"    print(run_app('Salut din {project_name}!'))\n"
        )
    if role == "reviewer_issue":
        return (
            "[RETRY] Am verificat codul v1 și am găsit o problemă:\n"
            "- Funcția `run_app` nu validează input-ul gol (`None` sau spații).\n"
            "- Lipsește marcajul temporal în răspuns.\n"
            "Acțiune: Returnat la Coding pentru remediere rapidă."
        )
    if role == "reviewer_ok":
        return (
            "[OK] Review Final Aprobat ✅\n"
            "- Validarea pentru input gol funcționează corect.\n"
            "- Structura dicționarului returnat este curată și tipizată.\n"
            "- Codul este salvat în workspace și pregătit de deschidere în VS Code."
        )
    return (
        f"✅ Salut! Echipa AI a finalizat proiectul «{project_name}»!\n"
        f"📌 Cerință: {topic}\n"
        f"🛠️ Status: Planificat, implementat, verificat la code-review și salvat în workspace/{project_name}."
    )


async def shout(agent: str, text: str, target: str | None = None):
    payload = {"type": "shout", "agent": agent, "text": text}
    if target:
        payload["target"] = target
    await manager.broadcast(payload)


async def trigger_angry_retry(agent: str, reason_shout: str, detail_output: str | None = None):
    msg = {"type": "status", "agent": agent, "status": "angry"}
    if detail_output:
        msg["output"] = detail_output
    await manager.broadcast(msg)
    await shout(agent, reason_shout)
    await asyncio.sleep(2.6)


async def call_llm(
    system_prompt: str,
    user_prompt: str,
    provider: str = "auto",
    agent_id: str | None = None,
    demo_role: str = "generic",
    project_name: str = "proiect_laptop",
) -> tuple[str, bool]:
    """Returnează (răspuns, este_mod_demo)."""
    async with LLM_SEMAPHORE:
        if provider == "demo":
            await asyncio.sleep(1.8)
            return _demo_response(demo_role, user_prompt, project_name), True

        if provider in ("auto", "gemini") and GEMINI_API_KEY:
            for attempt in range(2):
                try:
                    return await _call_gemini(system_prompt, user_prompt), False
                except Exception as exc:
                    if attempt == 0 and agent_id:
                        await trigger_angry_retry(
                            agent_id,
                            "Nu răspunde Gemini din prima! 💢 Mai încerc o dată!",
                            f"[Avertisment Gemini tentativa 1]: {exc}",
                        )
                        await manager.broadcast({"type": "status", "agent": agent_id, "status": "working"})
                        continue
                    if provider == "gemini":
                        if agent_id:
                            await trigger_angry_retry(
                                agent_id,
                                "Eroare la Gemini API! Verifică cheia API! 💢",
                                f"[Eroare Gemini]: {exc}",
                            )
                        raise

        if provider in ("auto", "ollama"):
            for attempt in range(2):
                try:
                    return await _call_ollama(system_prompt, user_prompt), False
                except Exception as exc:
                    if provider == "ollama" and attempt == 0 and agent_id:
                        await trigger_angry_retry(
                            agent_id,
                            "Ollama nu răspunde! 💢 Mai încerc conexiunea!",
                            f"[Avertisment Ollama tentativa 1]: {exc}",
                        )
                        await manager.broadcast({"type": "status", "agent": agent_id, "status": "working"})
                        continue
                    if provider == "ollama":
                        if agent_id:
                            await trigger_angry_retry(
                                agent_id,
                                "Nu merge Ollama local! 💢 Pornește serverul Ollama!",
                                f"[Eroare Ollama]: {exc}",
                            )
                        raise
                    break

        await asyncio.sleep(1.7)
        return _demo_response(demo_role, user_prompt, project_name), True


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
            # Așteptăm ca personajul să meargă fizic până la biroul colegului și să predea mapa
            await asyncio.wait_for(waiter.wait(), timeout=6.0)
        except asyncio.TimeoutError:
            manager.handoff_Waiters.pop(handoff_id, None)
    else:
        await asyncio.sleep(1.8)


async def run_pipeline(user_prompt: str, project_name: str, provider: str):
    try:
        for ag in AGENT_IDS:
            await manager.broadcast({"type": "status", "agent": ag, "status": "idle"})

        # 1. BRAINSTORMING (2 ramuri în paralel)
        await manager.broadcast({"type": "status", "agent": "brainstorm", "status": "working"})
        await shout("brainstorm", "Caut cele mai bune idei tehnice și de UX! 💡")
        (b_tech, _), (b_ux, is_demo) = await asyncio.gather(
            call_llm(
                "Ești un agent de brainstorming tehnic. Dă 3 idei concrete de arhitectură/stack în română.",
                user_prompt,
                provider,
                agent_id="brainstorm",
                demo_role="brainstorm_tech",
                project_name=project_name,
            ),
            call_llm(
                "Ești un agent de brainstorming produs & UX. Dă 3 funcționalități utile pentru utilizator în română.",
                user_prompt,
                provider,
                agent_id=None,
                demo_role="brainstorm_ux",
                project_name=project_name,
            ),
        )
        brainstorm_out = f"=== TEHNIC ===\n{b_tech}\n\n=== FUNCȚIONALITĂȚI / UX ===\n{b_ux}"
        await manager.broadcast({"type": "status", "agent": "brainstorm", "status": "done", "output": brainstorm_out})
        await handoff(
            "brainstorm",
            "ideas",
            "Dosar idei brute",
            "Am scos ideile! Idei Proiect, alege direcția câștigătoare!",
        )

        # 2. IDEI DE PROIECT
        await manager.broadcast({"type": "status", "agent": "ideas", "status": "working"})
        await shout("ideas", "Filtrez propunerile și conturez conceptul! 🎯")
        ideas_out, _ = await call_llm(
            "Ești un agent care alege și structurează cea mai bună idee de proiect pe baza cererii și a brainstorming-ului.",
            f"Cerere: {user_prompt}\n\nBrainstorming:\n{brainstorm_out}",
            provider,
            agent_id="ideas",
            demo_role="ideas",
            project_name=project_name,
        )
        await manager.broadcast({"type": "status", "agent": "ideas", "status": "done", "output": ideas_out})
        await handoff(
            "ideas",
            "planner",
            "Concept aprobat",
            "Avem conceptul! Planificare, împarte-l în pași clari!",
        )

        # 3. PLANIFICARE
        await manager.broadcast({"type": "status", "agent": "planner", "status": "working"})
        await shout("planner", "Construiesc harta arhitecturii și pașii! 📐")
        plan_out, _ = await call_llm(
            "Ești un agent de planificare. Creează un plan scurt în pași numerotați și lista fișierelor de creat.",
            ideas_out,
            provider,
            agent_id="planner",
            demo_role="planner",
            project_name=project_name,
        )
        await manager.broadcast({"type": "status", "agent": "planner", "status": "done", "output": plan_out})
        await handoff(
            "planner",
            "coder",
            "Plan de lucru",
            "Gata planul, Coding, e rândul tău!",
        )

        # 4. CODING (scrie fișierul în workspace/)
        await manager.broadcast({"type": "status", "agent": "coder", "status": "working"})
        await shout("coder", "Scriu codul sursă în workspace! ⌨️")
        code_out, used_demo = await call_llm(
            "Ești un agent de coding. Scrie codul inițial curat și comentat pentru proiect pe baza planului.",
            f"Proiect: {project_name}\nPlan:\n{plan_out}",
            provider,
            agent_id="coder",
            demo_role="coder_v1",
            project_name=project_name,
        )
        saved_info = write_project_file(project_name, "main_draft.txt", code_out)
        await manager.broadcast({
            "type": "status",
            "agent": "coder",
            "status": "done",
            "output": f"{saved_info}\n\n{code_out}",
        })
        await handoff(
            "coder",
            "reviewer",
            "Cod sursă v1",
            "Am scris codul! Reviewer, verifică dacă totul e ok!",
        )

        # 5. REVIEWER (poate cere o refacere dacă găsește probleme -> declanșează starea angry/retry)
        await manager.broadcast({"type": "status", "agent": "reviewer", "status": "working"})
        await shout("reviewer", "Analizez codul și caut edge-case-uri... 🔍")
        review_out, _ = await call_llm(
            (
                "Ești un agent exigent de code review. Dacă găsești o lipsă importantă sau un bug clar, "
                "începe răspunsul exact cu '[RETRY]' și explică pe scurt ce trebuie reparat. "
                "Altfel începe cu '[OK]' și notează observațiile și pașii următori."
            ),
            code_out,
            provider,
            agent_id="reviewer",
            demo_role="reviewer_issue",
            project_name=project_name,
        )

        needs_retry = used_demo or review_out.lstrip().upper().startswith("[RETRY]")
        if needs_retry:
            await manager.broadcast({"type": "status", "agent": "reviewer", "status": "done", "output": review_out})
            await handoff(
                "reviewer",
                "coder",
                "Raport bug-uri",
                "Stai! Am găsit o problemă în cod, Coding, trebuie refăcut!",
            )

            # Coding se enervează scurt (angry / retry), apoi repară codul
            await trigger_angry_retry(
                "coder",
                "Uf, nu merge validarea! 💢 Mai încerc o dată!",
                f"=== FEEDBACK DE LA REVIEWER ===\n{review_out}\n\n=== COD ANTERIOR ===\n{code_out}",
            )

            await manager.broadcast({"type": "status", "agent": "coder", "status": "working"})
            await shout("coder", "Repar bug-ul semnalat de Reviewer acum! 🔧")
            code_out, _ = await call_llm(
                "Ești un agent de coding. Corectează codul conform observațiilor primite de la Reviewer.",
                f"Cod inițial:\n{code_out}\n\nObservații Reviewer:\n{review_out}",
                provider,
                agent_id="coder",
                demo_role="coder_v2",
                project_name=project_name,
            )
            saved_info = write_project_file(project_name, "main_draft.txt", code_out)
            await manager.broadcast({
                "type": "status",
                "agent": "coder",
                "status": "done",
                "output": f"{saved_info} (revizia 2)\n\n{code_out}",
            })
            await handoff(
                "coder",
                "reviewer",
                "Cod reparat v2",
                "Gata fix-ul! Reviewer, verifică versiunea nouă!",
            )

            await manager.broadcast({"type": "status", "agent": "reviewer", "status": "working"})
            await shout("reviewer", "Re-verific versiunea reparată... 🧐")
            review_out, _ = await call_llm(
                "Ești un agent de review. Confirmă că problemele au fost rezolvate și rezumă calitatea codului.",
                code_out,
                provider,
                agent_id="reviewer",
                demo_role="reviewer_ok",
                project_name=project_name,
            )

        await manager.broadcast({"type": "status", "agent": "reviewer", "status": "done", "output": review_out})
        await handoff(
            "reviewer",
            "messenger",
            "Review aprobat",
            "Cod aprobat! Mesaje, pregătește anunțul final!",
        )

        # 6. MESAJE
        await manager.broadcast({"type": "status", "agent": "messenger", "status": "working"})
        await shout("messenger", "Beep-boop! Redactez mesajul final! 🤖📱")
        msg_out, _ = await call_llm(
            "Ești un agent de mesaje. Redactează un mesaj scurt și clar cu statusul proiectului (gata de trimis pe WhatsApp).",
            f"Proiect: {project_name}\nRezumat: {ideas_out[:300]}\nReview: {review_out[:300]}",
            provider,
            agent_id="messenger",
            demo_role="messenger",
            project_name=project_name,
        )
        await manager.broadcast({"type": "status", "agent": "messenger", "status": "done", "output": msg_out})
        await shout("messenger", "Gata! Raportul proiectului este pregătit! 🎉")
        if not os.getenv("SKIP_VSCODE_OPEN"):
            open_in_vscode(project_name)

        # După câteva secunde, agenții revin treptat la viața autonomă din birou (păstrând output-ul în Inspector)
        await asyncio.sleep(5.0)
        for ag in AGENT_IDS:
            await manager.broadcast({
                "type": "status",
                "agent": ag,
                "status": "idle",
                "output": manager.agent_states[ag]["output"],
            })

    except Exception as exc:
        await shout("messenger", f"Pipeline oprit din cauza unei erori: {str(exc)[:60]} 💢")


@app.get("/")
async def index():
    return FileResponse(FRONTEND_DIR / "index.html")


@app.post("/api/start")
async def start_pipeline(req: StartRequest):
    asyncio.create_task(run_pipeline(req.prompt, req.project_name, req.provider))
    return {"status": "started", "project_name": req.project_name}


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
                            trigger_angry_retry(ag, "Nu merge bucata asta, mai încerc o dată! 💢")
                        )
    except WebSocketDisconnect:
        manager.disconnect(websocket)
    except Exception:
        manager.disconnect(websocket)
