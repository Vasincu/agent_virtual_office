from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import re
import threading

WORKSPACE_DIR = (Path(__file__).resolve().parent.parent / "workspace").resolve()
WORKSPACE_DIR.mkdir(parents=True, exist_ok=True)
MEMORY_FILE = WORKSPACE_DIR / "memory.json"

AGENT_IDS = ("brainstorm", "ideas", "planner", "coder", "reviewer", "messenger")
SPECIALIZATION_DOMAINS = ("c", "python", "web", "exe", "game")
XP_PER_LEVEL = 100

_MEMORY_LOCK = threading.Lock()

# XP de bază acordat fiecărui agent la finalizarea unui proiect
BASE_XP_REWARDS: dict[str, int] = {
    "brainstorm": 30,
    "ideas": 30,
    "planner": 35,
    "coder": 45,
    "reviewer": 40,
    "messenger": 30,
}

# Bonus XP acordat atunci când echipa prinde și rezolvă o problemă în bucla de retry
RETRY_BONUS_XP: dict[str, int] = {
    "brainstorm": 5,
    "ideas": 5,
    "planner": 10,
    "coder": 25,
    "reviewer": 25,
    "messenger": 5,
}

# Praguri de deblocare a specializărilor pe domenii în funcție de numărul de proiecte din acel domeniu
DOMAIN_SKILL_TREES: dict[str, list[tuple[int, str]]] = {
    "c": [
        (1, "C: Pointeri & Matrici"),
        (3, "C: Gestiune Memorie C99"),
        (6, "C: Arhitect Sisteme"),
    ],
    "python": [
        (1, "Python: CLI & Structuri"),
        (3, "Python: Arhitectură Modulară"),
        (6, "Python: Senior Automatizări"),
    ],
    "web": [
        (1, "Web: UI/UX Interactiv"),
        (3, "Web: State & Persistență"),
        (6, "Web: Full-Frontend Master"),
    ],
    "exe": [
        (1, "EXE: Desktop & PyInstaller"),
        (3, "EXE: Distribuție Windows"),
        (6, "EXE: Arhitect Standalone"),
    ],
    "game": [
        (1, "Game: 2D Canvas Loop"),
        (3, "Game: Fizică & Coliziuni"),
        (6, "Game: Arcade Director"),
    ],
}

ROLE_RETRY_SKILLS: dict[str, tuple[int, str]] = {
    "reviewer": (1, "Ochi de Șoim (Code Audit)"),
    "coder": (1, "Debugger Rapid (Auto-Fix)"),
    "planner": (2, "Prevenție Edge-Cases"),
}

FALLBACK_DOMAIN_LESSONS: dict[str, str] = {
    "c": "Verifică limitele matricilor, valoarea returnată de `scanf`/`calloc` și eliberează memoria cu `free()`.",
    "python": "Validează argumentele de intrare, folosește adnotări de tip și tratează excepțiile de I/O.",
    "web": "Leagă corect `index.html`, `style.css` și `app.js`, validează formularele și păstrează starea în `localStorage`.",
    "exe": "Evită dependențele externe fragile în codul sursă și verifică generarea în `dist/` prin `build_exe.bat`.",
    "game": "Asigură un loop `requestAnimationFrame` cu `dt` plafonat, controale fluide, scor vizibil și restart rapid.",
    "general": "Structurează proiectul modular și include mereu `README.md` cu pașii exacți de rulare.",
}


def calculate_level(xp: int) -> int:
    return max(1, 1 + max(0, int(xp)) // XP_PER_LEVEL)


def _default_agent_profile() -> dict:
    return {
        "xp": 0,
        "level": 1,
        "xp_in_level": 0,
        "xp_for_next_level": XP_PER_LEVEL,
        "tasks_completed": 0,
        "bugs_caught_or_fixed": 0,
        "domain_counts": {d: 0 for d in (*SPECIALIZATION_DOMAINS, "general")},
        "skills": [],
    }


def _default_memory_data() -> dict:
    return {
        "version": 1,
        "total_projects": 0,
        "updated_at": datetime.now().isoformat(timespec="seconds"),
        "agents": {ag: _default_agent_profile() for ag in AGENT_IDS},
        "recent_projects": [],
        "lessons_learned": [],
    }


def _recompute_agent_derived_fields(agent_id: str, profile: dict) -> dict:
    xp = max(0, int(profile.get("xp", 0)))
    profile["xp"] = xp
    profile["level"] = calculate_level(xp)
    profile["xp_in_level"] = xp % XP_PER_LEVEL
    profile["xp_for_next_level"] = XP_PER_LEVEL
    profile["tasks_completed"] = max(0, int(profile.get("tasks_completed", 0)))
    profile["bugs_caught_or_fixed"] = max(0, int(profile.get("bugs_caught_or_fixed", 0)))

    d_counts = profile.get("domain_counts")
    if not isinstance(d_counts, dict):
        d_counts = {}
    normalized_counts = {d: max(0, int(d_counts.get(d, 0))) for d in (*SPECIALIZATION_DOMAINS, "general")}
    profile["domain_counts"] = normalized_counts

    skills: list[str] = list(profile.get("skills") or [])
    for domain in SPECIALIZATION_DOMAINS:
        cnt = normalized_counts.get(domain, 0)
        for threshold, badge_name in DOMAIN_SKILL_TREES.get(domain, []):
            if cnt >= threshold and badge_name not in skills:
                skills.append(badge_name)

    retry_rule = ROLE_RETRY_SKILLS.get(agent_id)
    if retry_rule and profile["bugs_caught_or_fixed"] >= retry_rule[0]:
        if retry_rule[1] not in skills:
            skills.append(retry_rule[1])

    profile["skills"] = skills
    return profile


def _normalize_memory(raw: dict | None) -> dict:
    base = _default_memory_data()
    if not isinstance(raw, dict):
        return base

    base["version"] = int(raw.get("version", 1))
    base["total_projects"] = max(0, int(raw.get("total_projects", 0)))
    base["updated_at"] = str(raw.get("updated_at") or base["updated_at"])

    raw_agents = raw.get("agents") if isinstance(raw.get("agents"), dict) else {}
    for ag in AGENT_IDS:
        merged = _default_agent_profile()
        if isinstance(raw_agents.get(ag), dict):
            merged.update(raw_agents[ag])
        base["agents"][ag] = _recompute_agent_derived_fields(ag, merged)

    if isinstance(raw.get("recent_projects"), list):
        base["recent_projects"] = raw["recent_projects"][:25]

    if isinstance(raw.get("lessons_learned"), list):
        base["lessons_learned"] = raw["lessons_learned"][:30]

    return base


def _load_memory_unlocked() -> dict:
    if not MEMORY_FILE.exists():
        data = _default_memory_data()
        _save_memory_unlocked(data)
        return data
    try:
        raw = json.loads(MEMORY_FILE.read_text(encoding="utf-8"))
        return _normalize_memory(raw)
    except Exception:
        data = _default_memory_data()
        _save_memory_unlocked(data)
        return data


def _save_memory_unlocked(data: dict) -> None:
    WORKSPACE_DIR.mkdir(parents=True, exist_ok=True)
    tmp_path = WORKSPACE_DIR / "memory.json.tmp"
    payload = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    tmp_path.write_text(payload, encoding="utf-8")
    os.replace(tmp_path, MEMORY_FILE)


def extract_lesson_from_review(kind: str, review_notes: str, had_retry: bool) -> str:
    """Extrage o regulă practică și concisă din observațiile agentului `reviewer`."""
    norm_kind = (kind or "general").strip().lower()
    cleaned_block = re.split(r"===\s*VERIFICARE\s+EXECUȚIE", review_notes or "", maxsplit=1)[0]

    candidates: list[str] = []
    for raw_line in cleaned_block.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        line = re.sub(r"^\[(OK|RETRY)\]\s*", "", line, flags=re.IGNORECASE)
        line = line.lstrip("-•*0123456789.) ").strip()
        if len(line) < 22:
            continue
        lower = line.lower()
        if any(
            skip in lower
            for skip in (
                "review final aprobat",
                "fișiere prezente și verificate",
                "pregătit pentru rulare",
                "structura codului și cazurile",
                "analiză reviewer",
                "lipsuri / erori detectate",
            )
        ):
            continue
        candidates.append(line)

    if candidates:
        chosen = candidates[0]
        if len(chosen) > 145:
            chosen = chosen[:142].rstrip() + "..."
        prefix = "Din remediere anterioară: " if had_retry and not chosen.lower().startswith("din ") else ""
        return f"{prefix}{chosen}"

    base_rule = FALLBACK_DOMAIN_LESSONS.get(norm_kind, FALLBACK_DOMAIN_LESSONS["general"])
    if had_retry:
        return f"Verificare strictă la review: {base_rule}"
    return base_rule


def get_evolution_state() -> dict:
    """Returnează starea completă a evoluției echipei, nivelurile, specializările și lecțiile învățate."""
    with _MEMORY_LOCK:
        data = _load_memory_unlocked()
        total_xp = sum(ag_data.get("xp", 0) for ag_data in data["agents"].values())
        avg_level = round(
            sum(ag_data.get("level", 1) for ag_data in data["agents"].values()) / len(AGENT_IDS),
            1,
        )
        return {
            **data,
            "team_summary": {
                "total_xp": total_xp,
                "average_level": avg_level,
                "xp_per_level": XP_PER_LEVEL,
            },
        }


def build_memory_context(kind: str) -> str:
    """
    Construiește un rezumat scurt cu experiența echipei și lecțiile relevante pentru tipul `kind`,
    pregătit pentru injectarea în prompturile agenților `planner`, `coder` și `reviewer`.
    """
    norm_kind = (kind or "general").strip().lower()
    state = get_evolution_state()
    lessons: list[dict] = state.get("lessons_learned") or []
    recent: list[dict] = state.get("recent_projects") or []

    same_kind_lessons = [item for item in lessons if item.get("kind") == norm_kind]
    other_lessons = [item for item in lessons if item.get("kind") != norm_kind]
    selected_lessons = (same_kind_lessons[:4] + other_lessons[:2])[:5]

    same_kind_runs = sum(1 for r in recent if r.get("kind") == norm_kind)
    coder_lvl = state["agents"]["coder"]["level"]
    reviewer_lvl = state["agents"]["reviewer"]["level"]

    if not selected_lessons and state.get("total_projects", 0) == 0:
        return (
            f"MEMORIE ECHIPĂ: Primul proiect de tip `{norm_kind.upper()}` din istoric "
            f"(Coding Lv.{coder_lvl}, Reviewer Lv.{reviewer_lvl}). Respectă toate regulile de calitate din prima încercare."
        )

    lines = [
        f"MEMORIE & EXPERIENȚĂ ECHIPĂ (Total proiecte: {state['total_projects']}, "
        f"Experiență `{norm_kind.upper()}`: {same_kind_runs} rulări, Coding Lv.{coder_lvl}, Reviewer Lv.{reviewer_lvl}):",
        "Ține cont obligatoriu de următoarele lecții învățate din proiectele și review-urile anterioare pentru a nu repeta greșeli:",
    ]
    for idx, item in enumerate(selected_lessons, start=1):
        tag = str(item.get("kind", "general")).upper()
        rule = str(item.get("rule", "")).strip()
        lines.append(f"  {idx}. [{tag}] {rule}")

    return "\n".join(lines)


def record_project_run(
    project_name: str,
    kind: str,
    files: list[str],
    had_retry: bool,
    review_notes: str,
) -> dict:
    """
    Actualizează `workspace/memory.json` după finalizarea unui proiect:
    acordă XP (+ bonus de retry), recalculează nivelurile și specializările,
    salvează proiectul în istoric și extrage o lecție nouă din `review_notes`.
    """
    norm_kind = (kind or "general").strip().lower()
    now_iso = datetime.now().isoformat(timespec="seconds")

    with _MEMORY_LOCK:
        data = _load_memory_unlocked()
        data["total_projects"] = int(data.get("total_projects", 0)) + 1
        data["updated_at"] = now_iso

        level_ups: list[dict] = []
        xp_gains: dict[str, int] = {}

        for ag in AGENT_IDS:
            prof = data["agents"][ag]
            prev_level = int(prof.get("level", 1))

            gained = BASE_XP_REWARDS.get(ag, 30)
            if had_retry:
                gained += RETRY_BONUS_XP.get(ag, 0)
            xp_gains[ag] = gained

            prof["xp"] = int(prof.get("xp", 0)) + gained
            prof["tasks_completed"] = int(prof.get("tasks_completed", 0)) + 1
            if had_retry and ag in ("coder", "reviewer"):
                prof["bugs_caught_or_fixed"] = int(prof.get("bugs_caught_or_fixed", 0)) + 1

            d_counts = prof.setdefault("domain_counts", {})
            d_counts[norm_kind] = int(d_counts.get(norm_kind, 0)) + 1

            _recompute_agent_derived_fields(ag, prof)
            if prof["level"] > prev_level:
                level_ups.append({
                    "agent": ag,
                    "old_level": prev_level,
                    "new_level": prof["level"],
                })

        # Extragem și deduplicăm lecția nouă din review_notes
        lesson_rule = extract_lesson_from_review(norm_kind, review_notes, had_retry)
        existing_lessons: list[dict] = data.get("lessons_learned") or []
        norm_rule_lower = lesson_rule.strip().lower()
        already_exists = any(
            str(item.get("rule", "")).strip().lower() == norm_rule_lower
            and item.get("kind") == norm_kind
            for item in existing_lessons
        )
        if not already_exists and lesson_rule.strip():
            existing_lessons.insert(
                0,
                {
                    "kind": norm_kind,
                    "rule": lesson_rule,
                    "project": project_name,
                    "had_retry": bool(had_retry),
                    "created_at": now_iso,
                },
            )
        data["lessons_learned"] = existing_lessons[:30]

        # Actualizăm istoricul ultimelor proiecte rulate
        recent_list: list[dict] = data.get("recent_projects") or []
        recent_list.insert(
            0,
            {
                "project_name": project_name,
                "kind": norm_kind,
                "files": list(files or []),
                "had_retry": bool(had_retry),
                "xp_gains": xp_gains,
                "completed_at": now_iso,
            },
        )
        data["recent_projects"] = recent_list[:25]

        _save_memory_unlocked(data)

        total_xp = sum(ag_data.get("xp", 0) for ag_data in data["agents"].values())
        avg_level = round(
            sum(ag_data.get("level", 1) for ag_data in data["agents"].values()) / len(AGENT_IDS),
            1,
        )
        return {
            **data,
            "last_run_event": {
                "project_name": project_name,
                "kind": norm_kind,
                "had_retry": bool(had_retry),
                "xp_gains": xp_gains,
                "level_ups": level_ups,
                "lesson_added": lesson_rule,
            },
            "team_summary": {
                "total_xp": total_xp,
                "average_level": avg_level,
                "xp_per_level": XP_PER_LEVEL,
            },
        }
