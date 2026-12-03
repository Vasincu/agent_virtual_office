import ast
from pathlib import Path
import re
import subprocess

WORKSPACE_DIR = (Path(__file__).resolve().parent.parent / "workspace").resolve()
WORKSPACE_DIR.mkdir(parents=True, exist_ok=True)


def sanitize_project_name(project_name: str) -> str:
    cleaned = "".join(c for c in (project_name or "") if c.isalnum() or c in ("-", "_"))
    return cleaned or "proiect_ai"


def _safe_path(relative_path: str) -> Path:
    if "\x00" in relative_path:
        raise ValueError("Cale invalidă!")
    target = (WORKSPACE_DIR / relative_path).resolve()
    if not target.is_relative_to(WORKSPACE_DIR):
        raise ValueError("Acces interzis în afara folderului workspace!")
    return target


def _sanitize_rel_file(file_path: str) -> str:
    raw = (file_path or "").strip().strip("`\"'").replace("\\", "/")
    raw = raw.lstrip("/")
    if not raw or ":" in raw:
        raise ValueError(f"Nume de fișier invalid: {file_path!r}")
    parts = [p for p in raw.split("/") if p and p != "."]
    if not parts or any(p == ".." for p in parts):
        raise ValueError(f"Cale relativă nepermisă: {file_path!r}")
    return "/".join(parts)


def strip_code_fences(text: str) -> str:
    """Elimină gardurile markdown ```lang ... ``` dacă întregul conținut este împachetat în ele."""
    cleaned = text.strip()
    fence_match = re.match(r"^```[a-zA-Z0-9_+-]*\r?\n([\s\S]*?)\r?\n```\s*$", cleaned)
    if fence_match:
        return fence_match.group(1).rstrip() + "\n"
    return cleaned + ("\n" if cleaned and not cleaned.endswith("\n") else "")


def write_project_file(project_name: str, file_path: str, content: str) -> str:
    safe_project = sanitize_project_name(project_name)
    safe_rel = _sanitize_rel_file(file_path)
    target = _safe_path(f"{safe_project}/{safe_rel}")
    target.parent.mkdir(parents=True, exist_ok=True)

    clean_content = strip_code_fences(content)
    if safe_rel.lower().endswith(".bat"):
        newline_mode = "\r\n"
        clean_content = clean_content.replace("\r\n", "\n")
    else:
        newline_mode = "\n"

    with target.open("w", encoding="utf-8", newline=newline_mode) as f:
        f.write(clean_content)

    return f"Scris în workspace/{safe_project}/{safe_rel}"


def write_project_files(project_name: str, files_map: dict[str, str]) -> list[str]:
    written: list[str] = []
    for rel_path, file_content in files_map.items():
        written.append(write_project_file(project_name, rel_path, file_content))
    return written


def list_project_files(project_name: str) -> list[str]:
    safe_project = sanitize_project_name(project_name)
    proj_dir = _safe_path(safe_project)
    if not proj_dir.exists():
        return []
    files = []
    for p in sorted(proj_dir.rglob("*")):
        if p.is_file():
            files.append(p.relative_to(proj_dir).as_posix())
    return files


def read_project_files_bundle(project_name: str, max_chars_per_file: int = 6000) -> str:
    safe_project = sanitize_project_name(project_name)
    proj_dir = _safe_path(safe_project)
    if not proj_dir.exists():
        return ""
    chunks = []
    for rel in list_project_files(project_name):
        full = _safe_path(f"{safe_project}/{rel}")
        try:
            txt = full.read_text(encoding="utf-8", errors="replace")
        except Exception as exc:
            txt = f"[Eroare citire: {exc}]"
        if len(txt) > max_chars_per_file:
            txt = txt[:max_chars_per_file] + "\n... [trunchiat]"
        chunks.append(f"=== FILE: {rel} ===\n{txt}\n=== END FILE ===")
    return "\n\n".join(chunks)


def parse_llm_files(raw_output: str) -> dict[str, str]:
    """
    Extrage mai multe fișiere din răspunsul agentului `coder`.
    Suportă atât formatul canonic:
      === FILE: cale/fisier.ext ===
      ...conținut...
      === END FILE ===
    cât și blocuri markdown precedate de nume de fișier (ex. ### `main.c` + ```c ... ```).
    """
    files: dict[str, str] = {}
    if not raw_output or not raw_output.strip():
        return files

    # 1. Formatul canonic === FILE: filename ===
    canonical_pattern = re.compile(
        r"===\s*FILE:\s*([^\r\n=]+?)\s*===\r?\n([\s\S]*?)(?=(?:\r?\n===\s*END\s*FILE\s*===)|(?:\r?\n===\s*FILE:)|\Z)",
        re.IGNORECASE,
    )
    for match in canonical_pattern.finditer(raw_output):
        fname = match.group(1).strip().strip("`\"'*")
        body = strip_code_fences(match.group(2))
        try:
            safe_rel = _sanitize_rel_file(fname)
            if body.strip():
                files[safe_rel] = body
        except ValueError:
            continue

    if files:
        return files

    # 2. Fallback: titlu / etichetă de fișier urmată de bloc ```lang ... ```
    md_pattern = re.compile(
        r"(?:^|\n)[#*>\-\s]*(?:Fișier|Fisier|File)?[:\s]*[`*\"']?([a-zA-Z0-9_./\-]+\.[a-zA-Z0-9]{1,6})[`*\"']?\s*:?\s*\r?\n```[a-zA-Z0-9_+-]*\r?\n([\s\S]*?)\r?\n```",
        re.IGNORECASE,
    )
    for match in md_pattern.finditer(raw_output):
        fname = match.group(1).strip()
        body = match.group(2).rstrip() + "\n"
        try:
            safe_rel = _sanitize_rel_file(fname)
            if body.strip():
                files[safe_rel] = body
        except ValueError:
            continue

    return files


def validate_project_files(project_name: str, project_type: str) -> list[str]:
    """Verifică existența fișierelor obligatorii și validitatea sintactică de bază."""
    safe_project = sanitize_project_name(project_name)
    existing = list_project_files(safe_project)
    lower_map = {f.lower(): f for f in existing}
    issues: list[str] = []

    if not existing:
        return ["Nu a fost generat niciun fișier în folderul proiectului."]

    if project_type == "c":
        c_files = [f for f in existing if f.lower().endswith(".c")]
        if not c_files:
            issues.append("Lipsește fișierul sursă C (`main.c`).")
        else:
            src = _safe_path(f"{safe_project}/{c_files[0]}").read_text(encoding="utf-8", errors="replace")
            if "main" not in src:
                issues.append(f"Fișierul `{c_files[0]}` nu conține funcția `main`.")
        if "readme.md" not in lower_map:
            issues.append("Lipsește `README.md` cu instrucțiunile de compilare și cazurile de test.")

    elif project_type == "python":
        py_files = [f for f in existing if f.lower().endswith(".py")]
        if not py_files:
            issues.append("Lipsește fișierul principal Python (`main.py`).")
        if "readme.md" not in lower_map:
            issues.append("Lipsește `README.md` cu instrucțiunile de rulare.")

    elif project_type == "web":
        for req in ("index.html", "style.css", "app.js"):
            if req not in lower_map:
                issues.append(f"Lipsește fișierul web obligatoriu `{req}`.")

    elif project_type == "exe":
        has_src = any(f.lower().endswith((".py", ".c")) for f in existing)
        if not has_src:
            issues.append("Lipsește codul sursă al aplicației (`app.py` sau `main.c`).")
        if "build_exe.bat" not in lower_map:
            issues.append("Lipsește scriptul de împachetare `build_exe.bat`.")

    elif project_type == "game":
        has_html_game = "index.html" in lower_map and any(f.lower().endswith(".js") for f in existing)
        has_py_game = any(f.lower().endswith(".py") for f in existing)
        if not (has_html_game or has_py_game):
            issues.append("Jocul trebuie să conțină fie `index.html` + `game.js` (Canvas), fie un script Python jucabil.")

    else:  # general
        if len(existing) < 2 and "readme.md" not in lower_map:
            issues.append("Proiectul general ar trebui să includă cel puțin fișierul principal și `README.md`.")

    # Verificare sintaxă AST pentru orice fișier Python generat
    for f in existing:
        if f.lower().endswith(".py"):
            src = _safe_path(f"{safe_project}/{f}").read_text(encoding="utf-8", errors="replace")
            try:
                ast.parse(src, filename=f)
            except SyntaxError as exc:
                issues.append(f"Eroare de sintaxă Python în `{f}` la linia {exc.lineno}: {exc.msg}")

    return issues


def open_in_vscode(project_name: str) -> str:
    safe_project = sanitize_project_name(project_name)
    target = _safe_path(safe_project)
    try:
        subprocess.Popen(["code", str(target)], shell=True)
        return f"Deschis în VS Code: {safe_project}"
    except Exception as e:
        return f"Nu s-a putut deschide VS Code: {e}"
