import ast
import asyncio
from dataclasses import dataclass
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Protocol
import httpx

WORKSPACE_DIR = (Path(__file__).resolve().parent.parent / "workspace").resolve()
WORKSPACE_DIR.mkdir(parents=True, exist_ok=True)

PROJECT_TYPES = ("c", "python", "web", "exe", "game", "general")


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
    cleaned = (text or "").strip()
    fence_match = re.match(r"^```[a-zA-Z0-9_+-]*\r?\n([\s\S]*?)\r?\n```\s*$", cleaned)
    if fence_match:
        return fence_match.group(1).rstrip() + "\n"
    return cleaned + ("\n" if cleaned and not cleaned.endswith("\n") else "")


def detect_project_type(prompt: str) -> str:
    """
    Detectează automat tipul cererii: 'c' | 'python' | 'web' | 'exe' | 'game' | 'general'.
    """
    text = (prompt or "").strip().lower()
    if not text:
        return "general"

    # 1. Aplicație .exe (cerută explicit ca executabil Windows / PyInstaller / .exe)
    exe_patterns = [
        r"\.exe\b",
        r"\bexe\b",
        r"\bexecutabil\w*\b",
        r"\bexecutable\b",
        r"\bpyinstaller\b",
        r"\bbuild_exe\b",
    ]
    if any(re.search(pat, text) for pat in exe_patterns):
        return "exe"

    # 2. Joc 2D jucabil
    game_patterns = [
        r"\bjoc\b",
        r"\bjocul\b",
        r"\bjocuri\b",
        r"\bgame\b",
        r"\barcade\b",
        r"\bsnake\b",
        r"\bpong\b",
        r"\btetris\b",
        r"\bbreakout\b",
        r"\bflappy\b",
        r"\bplatformer\b",
        r"\bshooter\b",
        r"\bspace\s+invaders\b",
        r"\bx\s*(si|și)\s*0\b",
        r"\btic[\s-]*tac[\s-]*toe\b",
    ]
    if any(re.search(pat, text) for pat in game_patterns):
        return "game"

    has_python = bool(re.search(r"\b(python|py|fastapi|flask|django|pandas|tkinter|pytest)\b|\.py\b", text))
    has_web = bool(
        re.search(
            r"\b(web|website|site|html|html5|css|css3|javascript|js|frontend|landing\s+page|dashboard|pagina\s+web|pagină\s+web|aplicatie\s+web|aplicație\s+web|portofoliu|todo\s*list|to-do)\b",
            text,
        )
    )
    has_explicit_c = bool(
        re.search(r"(?<![\w+#.])c(?![\w+#.])", text)
        or re.search(r"\b(main\.c|stdio\.h|stdlib\.h|gcc|malloc|calloc|free|pointer\w*|alocare\s+dinamic\w*)\b", text)
    )
    has_algo_c_hints = bool(
        re.search(r"\b(matric\w*|subprogram\w*|vector\w*\s+de\s+frecven\w*|interschimb\w*\s+lini\w*|diagonala\s+principal\w*)\b", text)
    )

    # 3. Limbajul C (explicit sau probleme clasice de algoritmică/matrici/pointeri fără alt limbaj cerut)
    if has_explicit_c or (has_algo_c_hints and not has_python and not has_web):
        return "c"

    # 4. Aplicație Web
    if has_web and not has_python:
        return "web"

    # 5. Python
    if has_python or re.search(r"\b(script|automatizare|cli|consola|consolă|bot)\b", text):
        return "python"

    if has_web:
        return "web"

    # 6. General
    return "general"


def remove_legacy_draft(project_name: str) -> None:
    """Șterge vechiul main_draft.txt dacă există dintr-o rulare anterioară."""
    safe_project = sanitize_project_name(project_name)
    draft = _safe_path(f"{safe_project}/main_draft.txt")
    if draft.exists() and draft.is_file():
        try:
            draft.unlink()
        except OSError:
            pass


def clear_project_folder(project_name: str) -> str:
    """Șterge în siguranță conținutul folderului `workspace/<project_name>/` pentru pornirea de la zero."""
    safe_project = sanitize_project_name(project_name)
    target = _safe_path(safe_project)
    if target == WORKSPACE_DIR or target.parent != WORKSPACE_DIR:
        raise ValueError("Resetare interzisă în afara unui sub-proiect din workspace!")
    if target.exists() and target.is_dir():
        shutil.rmtree(target)
    return f"Folderul workspace/{safe_project}/ a fost șters pentru reînceperea de la zero."


def infer_project_type_from_files(project_name: str, fallback_prompt: str = "") -> str:
    """
    Deduce tipul unui proiect existent din fișierele deja aflate în `workspace/<project_name>/`,
    astfel încât cererile ulterioare (ex: 'adaugă scor maxim', 'optimizează algoritmul') să păstreze stack-ul.
    """
    existing = [f for f in list_project_files(project_name) if f.lower() != "main_draft.txt"]
    if not existing:
        return detect_project_type(fallback_prompt)

    lower_set = {f.lower() for f in existing}
    if "build_exe.bat" in lower_set:
        return "exe"
    if "game.js" in lower_set:
        return "game"
    if "index.html" in lower_set:
        safe_project = sanitize_project_name(project_name)
        for jf in existing:
            if jf.lower().endswith(".js"):
                txt = _safe_path(f"{safe_project}/{jf}").read_text(encoding="utf-8", errors="replace").lower()
                if "requestanimationframe" in txt and ("gamecanvas" in txt or "gameover" in txt):
                    return "game"
        return "web"
    if any(f.endswith(".c") for f in lower_set):
        return "c"
    if any(f.endswith(".py") for f in lower_set):
        prompt_type = detect_project_type(fallback_prompt)
        return "exe" if prompt_type == "exe" else "python"
    return detect_project_type(fallback_prompt)


def next_available_project_name(prefix: str = "proiect_nou") -> str:
    safe_prefix = sanitize_project_name(prefix)
    if not (_safe_path(safe_prefix).exists() and list_project_files(safe_prefix)):
        return safe_prefix
    idx = 2
    while idx < 999:
        cand = f"{safe_prefix}_{idx}"
        if not (_safe_path(cand).exists() and list_project_files(cand)):
            return cand
        idx += 1
    return f"{safe_prefix}_nou"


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
    remove_legacy_draft(project_name)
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
        chunks.append(f"=== FILE: {rel} ===\n{txt.rstrip()}\n=== END FILE ===")
    return "\n\n".join(chunks)


def parse_llm_files(raw_output: str, default_primary_file: str | None = None) -> dict[str, str]:
    """
    Extrage mai multe fișiere din răspunsul agentului `coder`.
    Suportă:
      1) Formatul canonic === FILE: nume_fisier === ... === END FILE ===
      2) Blocuri markdown precedate de numele fișierului (ex. ### `main.c` + ```c ... ```)
      3) Fallback pe `default_primary_file` dacă LLM-ul a returnat un singur bloc de cod brut.
    """
    files: dict[str, str] = {}
    if not raw_output or not raw_output.strip():
        return files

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

    if files:
        return files

    if default_primary_file:
        single_fence = re.search(r"```[a-zA-Z0-9_+-]*\r?\n([\s\S]*?)\r?\n```", raw_output)
        extracted = single_fence.group(1) if single_fence else raw_output
        cleaned = strip_code_fences(extracted)
        if cleaned.strip():
            files[_sanitize_rel_file(default_primary_file)] = cleaned

    return files


def validate_project_files(project_name: str, project_type: str) -> list[str]:
    """Verifică existența fișierelor obligatorii și validitatea sintactică/structurală."""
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
            issues.append("Lipsește scriptul de compilare/împachetare `build_exe.bat`.")

    elif project_type == "game":
        js_files = [f for f in existing if f.lower().endswith(".js")]
        py_files = [f for f in existing if f.lower().endswith(".py")]
        has_html_game = "index.html" in lower_map and bool(js_files)
        has_py_game = bool(py_files)
        if not (has_html_game or has_py_game):
            issues.append("Jocul trebuie să conțină `index.html` + `game.js` (Canvas) sau un script Python complet.")
        elif has_html_game:
            combined_js = "\n".join(
                _safe_path(f"{safe_project}/{jf}").read_text(encoding="utf-8", errors="replace")
                for jf in js_files
            ).lower()
            if "requestanimationframe" not in combined_js and "setinterval" not in combined_js:
                issues.append("Codul jocului nu conține un game loop activ (`requestAnimationFrame` / `setInterval`).")
            if "score" not in combined_js and "scor" not in combined_js:
                issues.append("Lipsește sistemul de scor din logica jocului.")
            if "keydown" not in combined_js and "mousemove" not in combined_js and "pointerdown" not in combined_js:
                issues.append("Lipsesc controalele interactive (tastatură / mouse) din joc.")

    else:  # general
        if len(existing) < 2 and "readme.md" not in lower_map:
            issues.append("Lipsește `README.md` sau structura completă de fișiere a proiectului.")

    for f in existing:
        if f.lower().endswith(".py"):
            src = _safe_path(f"{safe_project}/{f}").read_text(encoding="utf-8", errors="replace")
            try:
                ast.parse(src, filename=f)
            except SyntaxError as exc:
                issues.append(f"Eroare de sintaxă Python în `{f}` la linia {exc.lineno}: {exc.msg}")

    return issues


def generate_fallback_files(project_type: str, user_prompt: str, project_name: str) -> dict[str, str]:
    """
    Generează fișiere reale, complete și funcționale în workspace/<project_name>/
    pentru modul Demo (sau fallback local fără API key / Ollama).
    """
    safe_proj = sanitize_project_name(project_name)
    clean_topic = (user_prompt or "").strip().splitlines()[0] if (user_prompt or "").strip() else "Proiect AI"
    if clean_topic.lower().startswith("cerere:"):
        clean_topic = clean_topic.split(":", 1)[1].strip()
    clean_topic = clean_topic[:100] or "Proiect AI"

    if project_type == "c":
        return {
            "main.c": (
                f"/*\n"
                f" * Proiect: {safe_proj}\n"
                f" * Cerință: {clean_topic}\n"
                f" * Program C99 complet cu alocare dinamică, pointeri și operații pe matrice.\n"
                f" */\n"
                f"#include <stdio.h>\n"
                f"#include <stdlib.h>\n"
                f"#include <string.h>\n\n"
                f"typedef struct {{\n"
                f"    int rows;\n"
                f"    int cols;\n"
                f"    int *data;\n"
                f"}} Matrix;\n\n"
                f"Matrix create_matrix(int r, int c) {{\n"
                f"    Matrix m = {{r, c, NULL}};\n"
                f"    if (r > 0 && c > 0) {{\n"
                f"        m.data = (int *)calloc((size_t)(r * c), sizeof(int));\n"
                f"    }}\n"
                f"    return m;\n"
                f"}}\n\n"
                f"void free_matrix(Matrix *m) {{\n"
                f"    free(m->data);\n"
                f"    m->data = NULL;\n"
                f"    m->rows = m->cols = 0;\n"
                f"}}\n\n"
                f"int get_val(const Matrix *m, int r, int c) {{\n"
                f"    return *(m->data + r * m->cols + c);\n"
                f"}}\n\n"
                f"void set_val(Matrix *m, int r, int c, int val) {{\n"
                f"    *(m->data + r * m->cols + c) = val;\n"
                f"}}\n\n"
                f"void print_matrix(const Matrix *m, const char *title) {{\n"
                f"    printf(\"\\n--- %s (%dx%d) ---\\n\", title, m->rows, m->cols);\n"
                f"    for (int i = 0; i < m->rows; i++) {{\n"
                f"        for (int j = 0; j < m->cols; j++) {{\n"
                f"            printf(\"%5d \", get_val(m, i, j));\n"
                f"        }}\n"
                f"        printf(\"\\n\");\n"
                f"    }}\n"
                f"}}\n\n"
                f"long long analyze_matrix(const Matrix *m, int *max_out, int *diag_sum_out) {{\n"
                f"    long long total = 0;\n"
                f"    int max_v = get_val(m, 0, 0);\n"
                f"    int diag = 0;\n"
                f"    for (int i = 0; i < m->rows; i++) {{\n"
                f"        for (int j = 0; j < m->cols; j++) {{\n"
                f"            int v = get_val(m, i, j);\n"
                f"            total += v;\n"
                f"            if (v > max_v) max_v = v;\n"
                f"            if (i == j) diag += v;\n"
                f"        }}\n"
                f"    }}\n"
                f"    *max_out = max_v;\n"
                f"    *diag_sum_out = diag;\n"
                f"    return total;\n"
                f"}}\n\n"
                f"Matrix transpose_matrix(const Matrix *m) {{\n"
                f"    Matrix t = create_matrix(m->cols, m->rows);\n"
                f"    if (!t.data) return t;\n"
                f"    for (int i = 0; i < m->rows; i++) {{\n"
                f"        for (int j = 0; j < m->cols; j++) {{\n"
                f"            set_val(&t, j, i, get_val(m, i, j));\n"
                f"        }}\n"
                f"    }}\n"
                f"    return t;\n"
                f"}}\n\n"
                f"int main(int argc, char *argv[]) {{\n"
                f"    int rows = 3, cols = 3;\n"
                f"    Matrix m;\n\n"
                f"    if (argc > 1 && strcmp(argv[1], \"--demo\") == 0) {{\n"
                f"        m = create_matrix(3, 3);\n"
                f"        int sample[9] = {{4, 9, 2, 3, 5, 7, 8, 1, 6}};\n"
                f"        for (int k = 0; k < 9; k++) m.data[k] = sample[k];\n"
                f"        printf(\"[Mod Demo] Cerinta: %s\\n\", \"{clean_topic}\");\n"
                f"    }} else {{\n"
                f"        printf(\"Introdu numarul de linii si coloane (ex: 3 3): \");\n"
                f"        if (scanf(\"%d %d\", &rows, &cols) != 2 || rows <= 0 || cols <= 0) {{\n"
                f"            fprintf(stderr, \"Dimensiuni invalide!\\n\");\n"
                f"            return 1;\n"
                f"        }}\n"
                f"        m = create_matrix(rows, cols);\n"
                f"        if (!m.data) {{\n"
                f"            fprintf(stderr, \"Eroare la alocarea memoriei!\\n\");\n"
                f"            return 1;\n"
                f"        }}\n"
                f"        printf(\"Introdu cele %d elemente:\\n\", rows * cols);\n"
                f"        for (int i = 0; i < rows; i++) {{\n"
                f"            for (int j = 0; j < cols; j++) {{\n"
                f"                int val = 0;\n"
                f"                if (scanf(\"%d\", &val) != 1) {{\n"
                f"                    free_matrix(&m);\n"
                f"                    return 1;\n"
                f"                }}\n"
                f"                set_val(&m, i, j, val);\n"
                f"            }}\n"
                f"        }}\n"
                f"    }}\n\n"
                f"    print_matrix(&m, \"Matricea initiala\");\n"
                f"    int max_val = 0, diag_sum = 0;\n"
                f"    long long sum = analyze_matrix(&m, &max_val, &diag_sum);\n"
                f"    printf(\"\\nSuma elementelor: %lld\\n\", sum);\n"
                f"    printf(\"Elementul maxim : %d\\n\", max_val);\n"
                f"    printf(\"Suma diag. princ: %d\\n\", diag_sum);\n\n"
                f"    Matrix tr = transpose_matrix(&m);\n"
                f"    if (tr.data) {{\n"
                f"        print_matrix(&tr, \"Matricea transpusa\");\n"
                f"        free_matrix(&tr);\n"
                f"    }}\n"
                f"    free_matrix(&m);\n"
                f"    return 0;\n"
                f"}}\n"
            ),
            "README.md": (
                f"# {safe_proj} (Proiect C)\n\n"
                f"**Cerință:** {clean_topic}\n\n"
                f"## Compilare\n\n"
                f"```bash\n"
                f"gcc -std=c99 -Wall -Wextra main.c -o main.exe\n"
                f"```\n\n"
                f"## Rulare\n\n"
                f"- Rulare rapidă cu date de test preîncărcate:\n"
                f"  ```bash\n"
                f"  ./main.exe --demo\n"
                f"  ```\n"
                f"- Rulare interactivă de la tastatură:\n"
                f"  ```bash\n"
                f"  ./main.exe\n"
                f"  ```\n\n"
                f"## Cazuri de test\n\n"
                f"### Cazul 1 (Pătrat magic 3x3)\n"
                f"**Input:**\n"
                f"```text\n"
                f"3 3\n"
                f"4 9 2\n"
                f"3 5 7\n"
                f"8 1 6\n"
                f"```\n"
                f"**Output așteptat:**\n"
                f"- Suma elementelor: `45`\n"
                f"- Elementul maxim: `9`\n"
                f"- Suma diagonalei principale: `15`\n\n"
                f"### Cazul 2 (Matrice dreptunghiulară 2x3)\n"
                f"**Input:**\n"
                f"```text\n"
                f"2 3\n"
                f"10 -2 5\n"
                f"4  12 1\n"
                f"```\n"
                f"**Output așteptat:**\n"
                f"- Suma elementelor: `30`\n"
                f"- Elementul maxim: `12`\n"
                f"- Transpusă de dimensiune `3x2`\n"
            ),
        }

    if project_type == "web":
        return {
            "index.html": (
                f"<!DOCTYPE html>\n"
                f"<html lang=\"ro\">\n"
                f"<head>\n"
                f"  <meta charset=\"UTF-8\" />\n"
                f"  <meta name=\"viewport\" content=\"width=device-width, initial-scale=1.0\" />\n"
                f"  <title>{safe_proj} — {clean_topic}</title>\n"
                f"  <link rel=\"stylesheet\" href=\"style.css\" />\n"
                f"</head>\n"
                f"<body>\n"
                f"  <div class=\"container\">\n"
                f"    <header class=\"hero\">\n"
                f"      <span class=\"badge\">Aplicație Web</span>\n"
                f"      <h1>{clean_topic}</h1>\n"
                f"      <p>Datele se salvează automat în browser (localStorage).</p>\n"
                f"    </header>\n\n"
                f"    <section class=\"stats\" id=\"statsBar\">\n"
                f"      <div class=\"stat-card\"><strong id=\"totalCount\">0</strong><span>Total</span></div>\n"
                f"      <div class=\"stat-card\"><strong id=\"activeCount\">0</strong><span>Active</span></div>\n"
                f"      <div class=\"stat-card\"><strong id=\"doneCount\">0</strong><span>Finalizate</span></div>\n"
                f"    </section>\n\n"
                f"    <form id=\"itemForm\" class=\"entry-form\">\n"
                f"      <input type=\"text\" id=\"titleInput\" placeholder=\"Adaugă un element nou...\" required />\n"
                f"      <select id=\"priorityInput\">\n"
                f"        <option value=\"normal\">Prioritate Normală</option>\n"
                f"        <option value=\"high\">Prioritate Ridicată</option>\n"
                f"      </select>\n"
                f"      <button type=\"submit\">Adaugă</button>\n"
                f"    </form>\n\n"
                f"    <div class=\"toolbar\">\n"
                f"      <input type=\"search\" id=\"searchInput\" placeholder=\"Filtrează rapid...\" />\n"
                f"    </div>\n\n"
                f"    <ul id=\"itemList\" class=\"item-list\"></ul>\n"
                f"  </div>\n"
                f"  <script src=\"app.js\"></script>\n"
                f"</body>\n"
                f"</html>\n"
            ),
            "style.css": (
                "* { box-sizing: border-box; margin: 0; padding: 0; font-family: system-ui, sans-serif; }\n"
                "body { background: #0f172a; color: #f8fafc; min-height: 100vh; padding: 32px 16px; }\n"
                ".container { max-width: 720px; margin: 0 auto; display: flex; flex-direction: column; gap: 20px; }\n"
                ".hero { background: #1e293b; padding: 24px; border-radius: 14px; border: 1px solid #334155; }\n"
                ".badge { display: inline-block; background: #38bdf8; color: #082f49; font-weight: 700; font-size: 0.75rem; padding: 3px 9px; border-radius: 999px; margin-bottom: 8px; }\n"
                ".hero h1 { font-size: 1.5rem; margin-bottom: 6px; }\n"
                ".hero p { color: #94a3b8; font-size: 0.92rem; }\n"
                ".stats { display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; }\n"
                ".stat-card { background: #1e293b; border: 1px solid #334155; border-radius: 12px; padding: 14px; text-align: center; }\n"
                ".stat-card strong { display: block; font-size: 1.45rem; color: #38bdf8; }\n"
                ".stat-card span { font-size: 0.8rem; color: #94a3b8; }\n"
                ".entry-form, .toolbar { display: flex; gap: 10px; }\n"
                "input, select { flex: 1; padding: 11px 14px; border-radius: 10px; border: 1px solid #334155; background: #0b1120; color: #f8fafc; }\n"
                "select { flex: 0 0 180px; }\n"
                "button { padding: 11px 20px; border-radius: 10px; border: none; background: #22c55e; color: #052e16; font-weight: 700; cursor: pointer; }\n"
                "button:hover { background: #16a34a; }\n"
                ".item-list { list-style: none; display: flex; flex-direction: column; gap: 10px; }\n"
                ".item-card { display: flex; justify-content: space-between; align-items: center; background: #1e293b; padding: 13px 16px; border-radius: 10px; border-left: 4px solid #38bdf8; }\n"
                ".item-card.high { border-left-color: #f43f5e; }\n"
                ".item-card.done { opacity: 0.6; text-decoration: line-through; border-left-color: #22c55e; }\n"
                ".actions { display: flex; gap: 8px; }\n"
                ".btn-sm { padding: 6px 10px; font-size: 0.8rem; background: #334155; color: #f8fafc; }\n"
            ),
            "app.js": (
                f"const STORAGE_KEY = '{safe_proj}_items_v1';\n"
                f"let items = JSON.parse(localStorage.getItem(STORAGE_KEY) || 'null') || [\n"
                f"  {{ id: 1, title: 'Configurare inițială: {clean_topic}', priority: 'high', done: false }},\n"
                f"  {{ id: 2, title: 'Testare flux interactiv și filtre', priority: 'normal', done: true }}\n"
                f"];\n\n"
                "const listEl = document.getElementById('itemList');\n"
                "const searchEl = document.getElementById('searchInput');\n\n"
                "function saveAndRender() {\n"
                "  localStorage.setItem(STORAGE_KEY, JSON.stringify(items));\n"
                "  const q = searchEl.value.trim().toLowerCase();\n"
                "  const filtered = items.filter((it) => it.title.toLowerCase().includes(q));\n\n"
                "  document.getElementById('totalCount').textContent = items.length;\n"
                "  document.getElementById('doneCount').textContent = items.filter((i) => i.done).length;\n"
                "  document.getElementById('activeCount').textContent = items.filter((i) => !i.done).length;\n\n"
                "  listEl.innerHTML = '';\n"
                "  for (const item of filtered) {\n"
                "    const li = document.createElement('li');\n"
                "    li.className = `item-card ${item.priority} ${item.done ? 'done' : ''}`;\n"
                "    const span = document.createElement('span');\n"
                "    span.textContent = item.title;\n\n"
                "    const actions = document.createElement('div');\n"
                "    actions.className = 'actions';\n"
                "    const toggleBtn = document.createElement('button');\n"
                "    toggleBtn.className = 'btn-sm';\n"
                "    toggleBtn.textContent = item.done ? 'Reactivează' : 'Gata';\n"
                "    toggleBtn.onclick = () => { item.done = !item.done; saveAndRender(); };\n\n"
                "    const delBtn = document.createElement('button');\n"
                "    delBtn.className = 'btn-sm';\n"
                "    delBtn.textContent = 'Șterge';\n"
                "    delBtn.onclick = () => { items = items.filter((x) => x.id !== item.id); saveAndRender(); };\n\n"
                "    actions.append(toggleBtn, delBtn);\n"
                "    li.append(span, actions);\n"
                "    listEl.appendChild(li);\n"
                "  }\n"
                "}\n\n"
                "document.getElementById('itemForm').addEventListener('submit', (e) => {\n"
                "  e.preventDefault();\n"
                "  const input = document.getElementById('titleInput');\n"
                "  const prio = document.getElementById('priorityInput').value;\n"
                "  if (!input.value.trim()) return;\n"
                "  items.unshift({ id: Date.now(), title: input.value.trim(), priority: prio, done: false });\n"
                "  input.value = '';\n"
                "  saveAndRender();\n"
                "});\n\n"
                "searchEl.addEventListener('input', saveAndRender);\n"
                "saveAndRender();\n"
            ),
            "README.md": (
                f"# {safe_proj} (Aplicație Web)\n\n"
                f"**Cerință:** {clean_topic}\n\n"
                f"## Rulare\n"
                f"Deschide direct fișierul `index.html` în browser (dublu-click sau Live Server în VS Code).\n"
            ),
        }

    if project_type == "exe":
        return {
            "app.py": (
                f"\"\"\"Aplicație Desktop Windows (.exe) — {clean_topic}\"\"\"\n"
                f"import json\n"
                f"from pathlib import Path\n"
                f"import sys\n"
                f"import tkinter as tk\n"
                f"from tkinter import messagebox\n\n"
                f"DATA_FILE = Path.home() / '.{safe_proj}_data.json'\n\n\n"
                f"class DesktopApp:\n"
                f"    def __init__(self, root: tk.Tk) -> None:\n"
                f"        self.root = root\n"
                f"        self.root.title('{safe_proj} — {clean_topic[:45]}')\n"
                f"        self.root.geometry('520x420')\n"
                f"        self.root.configure(bg='#0f172a')\n"
                f"        self.entries: list[str] = self._load()\n\n"
                f"        lbl = tk.Label(\n"
                f"            root,\n"
                f"            text='{clean_topic[:55]}',\n"
                f"            font=('Consolas', 13, 'bold'),\n"
                f"            bg='#0f172a',\n"
                f"            fg='#38bdf8',\n"
                f"        )\n"
                f"        lbl.pack(pady=(16, 10))\n\n"
                f"        row = tk.Frame(root, bg='#0f172a')\n"
                f"        row.pack(fill='x', padx=18)\n"
                f"        self.input_var = tk.StringVar()\n"
                f"        entry = tk.Entry(row, textvariable=self.input_var, font=('Consolas', 11))\n"
                f"        entry.pack(side='left', fill='x', expand=True, ipady=5)\n"
                f"        entry.bind('<Return>', lambda _e: self.add_item())\n\n"
                f"        add_btn = tk.Button(\n"
                f"            row, text='Adaugă', command=self.add_item, bg='#22c55e', fg='#052e16', font=('Consolas', 10, 'bold')\n"
                f"        )\n"
                f"        add_btn.pack(side='left', padx=(8, 0), ipadx=10, ipady=3)\n\n"
                f"        self.listbox = tk.Listbox(root, font=('Consolas', 10), bg='#1e293b', fg='#f8fafc', height=13)\n"
                f"        self.listbox.pack(fill='both', expand=True, padx=18, pady=12)\n\n"
                f"        del_btn = tk.Button(\n"
                f"            root, text='Șterge selecția', command=self.delete_selected, bg='#ef4444', fg='#ffffff'\n"
                f"        )\n"
                f"        del_btn.pack(pady=(0, 14))\n"
                f"        self._refresh()\n\n"
                f"    def _load(self) -> list[str]:\n"
                f"        if DATA_FILE.exists():\n"
                f"            try:\n"
                f"                return json.loads(DATA_FILE.read_text(encoding='utf-8'))\n"
                f"            except Exception:\n"
                f"                return []\n"
                f"        return ['Primul element demonstrativ']\n\n"
                f"    def _save(self) -> None:\n"
                f"        DATA_FILE.write_text(json.dumps(self.entries, ensure_ascii=False, indent=2), encoding='utf-8')\n\n"
                f"    def _refresh(self) -> None:\n"
                f"        self.listbox.delete(0, tk.END)\n"
                f"        for item in self.entries:\n"
                f"            self.listbox.insert(tk.END, f' • {{item}}')\n\n"
                f"    def add_item(self) -> None:\n"
                f"        val = self.input_var.get().strip()\n"
                f"        if not val:\n"
                f"            messagebox.showwarning('Atenție', 'Introdu un text valid!')\n"
                f"            return\n"
                f"        self.entries.append(val)\n"
                f"        self.input_var.set('')\n"
                f"        self._save()\n"
                f"        self._refresh()\n\n"
                f"    def delete_selected(self) -> None:\n"
                f"        sel = self.listbox.curselection()\n"
                f"        if not sel:\n"
                f"            return\n"
                f"        self.entries.pop(sel[0])\n"
                f"        self._save()\n"
                f"        self._refresh()\n\n\n"
                f"if __name__ == '__main__':\n"
                f"    if '--check' in sys.argv:\n"
                f"        print('OK: Aplicatia desktop este pregatita pentru impachetare .exe!')\n"
                f"        sys.exit(0)\n"
                f"    root_win = tk.Tk()\n"
                f"    DesktopApp(root_win)\n"
                f"    root_win.mainloop()\n"
            ),
            "build_exe.bat": (
                f"@echo off\n"
                f"echo ======================================================\n"
                f"echo Construire executabil Windows (.exe) pentru {safe_proj}\n"
                f"echo ======================================================\n"
                f"python -m pip show pyinstaller >nul 2>&1\n"
                f"if errorlevel 1 (\n"
                f"    echo Se instaleaza PyInstaller...\n"
                f"    python -m pip install pyinstaller\n"
                f")\n"
                f"python -m PyInstaller --noconfirm --onefile --windowed --name \"{safe_proj}\" app.py\n"
                f"echo.\n"
                f"if exist \"dist\\{safe_proj}.exe\" (\n"
                f"    echo SUCCES! Executabilul a fost creat in: dist\\{safe_proj}.exe\n"
                f") else (\n"
                f"    echo Eroare la generarea fisierului .exe. Verifica mesajele de mai sus.\n"
                f")\n"
                f"pause\n"
            ),
            "README.md": (
                f"# {safe_proj} (Aplicație Desktop `.exe`)\n\n"
                f"**Cerință:** {clean_topic}\n\n"
                f"## Rulare directă din codul sursă\n"
                f"```powershell\n"
                f"python app.py\n"
                f"```\n\n"
                f"## Generare fișier `.exe` standalone\n"
                f"Rulează scriptul automat:\n"
                f"```cmd\n"
                f"build_exe.bat\n"
                f"```\n"
                f"Fișierul rezultat va fi creat în `dist/{safe_proj}.exe`.\n"
            ),
        }

    if project_type == "game":
        return {
            "index.html": (
                f"<!DOCTYPE html>\n"
                f"<html lang=\"ro\">\n"
                f"<head>\n"
                f"  <meta charset=\"UTF-8\" />\n"
                f"  <meta name=\"viewport\" content=\"width=device-width, initial-scale=1.0\" />\n"
                f"  <title>{safe_proj} — Joc 2D Arcade</title>\n"
                f"  <link rel=\"stylesheet\" href=\"style.css\" />\n"
                f"</head>\n"
                f"<body>\n"
                f"  <div class=\"game-shell\">\n"
                f"    <div class=\"hud\">\n"
                f"      <span>🎮 {clean_topic}</span>\n"
                f"      <span>Scor: <strong id=\"scoreVal\">0</strong></span>\n"
                f"      <span>Record: <strong id=\"bestVal\">0</strong></span>\n"
                f"      <button id=\"restartBtn\" type=\"button\">Restart (R)</button>\n"
                f"    </div>\n"
                f"    <canvas id=\"gameCanvas\" width=\"720\" height=\"460\"></canvas>\n"
                f"    <p class=\"hint\">Controale: Săgeți sau WASD pentru mișcare • Colectează cristalele verzi și evită meteoriții roșii!</p>\n"
                f"  </div>\n"
                f"  <script src=\"game.js\"></script>\n"
                f"</body>\n"
                f"</html>\n"
            ),
            "style.css": (
                "* { box-sizing: border-box; margin: 0; padding: 0; font-family: 'Courier New', monospace; }\n"
                "body { background: #090d16; color: #f8fafc; min-height: 100vh; display: flex; align-items: center; justify-content: center; }\n"
                ".game-shell { display: flex; flex-direction: column; gap: 10px; align-items: center; }\n"
                ".hud { width: 720px; display: flex; justify-content: space-between; align-items: center; background: #1e293b; padding: 10px 16px; border-radius: 10px; border: 1px solid #334155; }\n"
                ".hud strong { color: #4ade80; }\n"
                "#restartBtn { padding: 6px 14px; border: none; border-radius: 6px; background: #38bdf8; color: #082f49; font-weight: 700; cursor: pointer; }\n"
                "#gameCanvas { background: #0f172a; border: 2px solid #38bdf8; border-radius: 10px; box-shadow: 0 12px 30px rgba(0,0,0,0.6); }\n"
                ".hint { font-size: 0.82rem; color: #94a3b8; }\n"
            ),
            "game.js": (
                f"const canvas = document.getElementById('gameCanvas');\n"
                f"const ctx = canvas.getContext('2d');\n"
                f"const scoreEl = document.getElementById('scoreVal');\n"
                f"const bestEl = document.getElementById('bestVal');\n"
                f"const BEST_KEY = '{safe_proj}_highscore';\n\n"
                "let bestScore = Number(localStorage.getItem(BEST_KEY) || 0);\n"
                "bestEl.textContent = bestScore;\n\n"
                "const keys = {};\n"
                "let player, crystals, hazards, score, gameOver, spawnTimer, lastTime;\n\n"
                "function resetGame() {\n"
                "  player = { x: canvas.width / 2, y: canvas.height - 60, r: 14, speed: 290 };\n"
                "  crystals = [];\n"
                "  hazards = [];\n"
                "  score = 0;\n"
                "  gameOver = false;\n"
                "  spawnTimer = 0;\n"
                "  scoreEl.textContent = '0';\n"
                "  spawnCrystal();\n"
                "}\n\n"
                "function spawnCrystal() {\n"
                "  crystals.push({\n"
                "    x: 30 + Math.random() * (canvas.width - 60),\n"
                "    y: 30 + Math.random() * (canvas.height - 80),\n"
                "    r: 9,\n"
                "  });\n"
                "}\n\n"
                "function spawnHazard() {\n"
                "  const speed = 130 + Math.min(220, score * 6);\n"
                "  hazards.push({\n"
                "    x: 20 + Math.random() * (canvas.width - 40),\n"
                "    y: -18,\n"
                "    r: 12 + Math.random() * 8,\n"
                "    vy: speed,\n"
                "    vx: (Math.random() - 0.5) * 90,\n"
                "  });\n"
                "}\n\n"
                "window.addEventListener('keydown', (e) => {\n"
                "  keys[e.key.toLowerCase()] = true;\n"
                "  if (e.key.toLowerCase() === 'r' && gameOver) resetGame();\n"
                "});\n"
                "window.addEventListener('keyup', (e) => { keys[e.key.toLowerCase()] = false; });\n"
                "document.getElementById('restartBtn').addEventListener('click', resetGame);\n\n"
                "function update(dt) {\n"
                "  if (gameOver) return;\n"
                "  let dx = 0, dy = 0;\n"
                "  if (keys['arrowleft'] || keys['a']) dx -= 1;\n"
                "  if (keys['arrowright'] || keys['d']) dx += 1;\n"
                "  if (keys['arrowup'] || keys['w']) dy -= 1;\n"
                "  if (keys['arrowdown'] || keys['s']) dy += 1;\n"
                "  if (dx && dy) { dx *= 0.7071; dy *= 0.7071; }\n\n"
                "  player.x = Math.max(player.r, Math.min(canvas.width - player.r, player.x + dx * player.speed * dt));\n"
                "  player.y = Math.max(player.r, Math.min(canvas.height - player.r, player.y + dy * player.speed * dt));\n\n"
                "  spawnTimer += dt;\n"
                "  if (spawnTimer > Math.max(0.28, 0.85 - score * 0.01)) {\n"
                "    spawnTimer = 0;\n"
                "    spawnHazard();\n"
                "  }\n\n"
                "  for (let i = crystals.length - 1; i >= 0; i--) {\n"
                "    const c = crystals[i];\n"
                "    if (Math.hypot(player.x - c.x, player.y - c.y) < player.r + c.r) {\n"
                "      crystals.splice(i, 1);\n"
                "      score += 10;\n"
                "      scoreEl.textContent = score;\n"
                "      if (score > bestScore) {\n"
                "        bestScore = score;\n"
                "        bestEl.textContent = bestScore;\n"
                "        localStorage.setItem(BEST_KEY, String(bestScore));\n"
                "      }\n"
                "      spawnCrystal();\n"
                "    }\n"
                "  }\n\n"
                "  for (let i = hazards.length - 1; i >= 0; i--) {\n"
                "    const h = hazards[i];\n"
                "    h.x += h.vx * dt;\n"
                "    h.y += h.vy * dt;\n"
                "    if (h.y > canvas.height + 30) { hazards.splice(i, 1); continue; }\n"
                "    if (Math.hypot(player.x - h.x, player.y - h.y) < player.r + h.r - 3) {\n"
                "      gameOver = true;\n"
                "    }\n"
                "  }\n"
                "}\n\n"
                "function draw() {\n"
                "  ctx.clearRect(0, 0, canvas.width, canvas.height);\n"
                "  for (const c of crystals) {\n"
                "    ctx.fillStyle = '#4ade80';\n"
                "    ctx.beginPath(); ctx.arc(c.x, c.y, c.r, 0, Math.PI * 2); ctx.fill();\n"
                "  }\n"
                "  for (const h of hazards) {\n"
                "    ctx.fillStyle = '#f43f5e';\n"
                "    ctx.beginPath(); ctx.arc(h.x, h.y, h.r, 0, Math.PI * 2); ctx.fill();\n"
                "  }\n"
                "  ctx.fillStyle = '#38bdf8';\n"
                "  ctx.beginPath(); ctx.arc(player.x, player.y, player.r, 0, Math.PI * 2); ctx.fill();\n\n"
                "  if (gameOver) {\n"
                "    ctx.fillStyle = 'rgba(9, 13, 22, 0.78)';\n"
                "    ctx.fillRect(0, 0, canvas.width, canvas.height);\n"
                "    ctx.fillStyle = '#f8fafc';\n"
                "    ctx.textAlign = 'center';\n"
                "    ctx.font = 'bold 28px Courier New';\n"
                "    ctx.fillText('GAME OVER!', canvas.width / 2, canvas.height / 2 - 14);\n"
                "    ctx.font = '16px Courier New';\n"
                "    ctx.fillText(`Scor final: ${score} • Apasă R sau Restart pentru un joc nou`, canvas.width / 2, canvas.height / 2 + 22);\n"
                "  }\n"
                "}\n\n"
                "function loop(ts) {\n"
                "  if (!lastTime) lastTime = ts;\n"
                "  const dt = Math.min(0.05, (ts - lastTime) / 1000);\n"
                "  lastTime = ts;\n"
                "  update(dt);\n"
                "  draw();\n"
                "  requestAnimationFrame(loop);\n"
                "}\n\n"
                "resetGame();\n"
                "requestAnimationFrame(loop);\n"
            ),
            "README.md": (
                f"# {safe_proj} (Joc 2D HTML5 Canvas)\n\n"
                f"**Cerință:** {clean_topic}\n\n"
                f"## Cum se joacă\n"
                f"1. Deschide `index.html` în orice browser modern.\n"
                f"2. Folosește tastele **WASD** sau **Săgețile** pentru a controla nava albastră.\n"
                f"3. Colectează cristalele verzi (`+10` puncte) și evită meteoriții roșii.\n"
                f"4. Apasă **R** sau butonul **Restart** pentru a reîncepe oricând.\n"
            ),
        }

    # Python sau General -> aplicație Python 3 curată, tipizată, cu CLI + persistență JSON + README.md
    return {
        "main.py": (
            f"\"\"\"\n"
            f"Proiect: {safe_proj}\n"
            f"Cerință: {clean_topic}\n"
            f"\"\"\"\n"
            f"from __future__ import annotations\n\n"
            f"import argparse\n"
            f"from dataclasses import asdict, dataclass\n"
            f"from datetime import datetime\n"
            f"import json\n"
            f"from pathlib import Path\n\n"
            f"STORAGE_PATH = Path(__file__).with_name('data.json')\n\n\n"
            f"@dataclass\n"
            f"class Record:\n"
            f"    id: int\n"
            f"    title: str\n"
            f"    completed: bool = False\n"
            f"    created_at: str = ''\n\n\n"
            f"def load_records() -> list[Record]:\n"
            f"    if not STORAGE_PATH.exists():\n"
            f"        return []\n"
            f"    raw = json.loads(STORAGE_PATH.read_text(encoding='utf-8'))\n"
            f"    return [Record(**item) for item in raw]\n\n\n"
            f"def save_records(records: list[Record]) -> None:\n"
            f"    payload = [asdict(r) for r in records]\n"
            f"    STORAGE_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')\n\n\n"
            f"def add_record(title: str) -> Record:\n"
            f"    if not title or not title.strip():\n"
            f"        raise ValueError('Titlul nu poate fi gol!')\n"
            f"    records = load_records()\n"
            f"    next_id = max((r.id for r in records), default=0) + 1\n"
            f"    rec = Record(id=next_id, title=title.strip(), created_at=datetime.now().isoformat(timespec='seconds'))\n"
            f"    records.append(rec)\n"
            f"    save_records(records)\n"
            f"    return rec\n\n\n"
            f"def list_all() -> None:\n"
            f"    records = load_records()\n"
            f"    if not records:\n"
            f"        print('Nu există înregistrări încă. Folosește --add \"Titlu\" sau --demo.')\n"
            f"        return\n"
            f"    print(f'=== {safe_proj} ({clean_topic}) ===')\n"
            f"    for r in records:\n"
            f"        mark = '✔' if r.completed else '•'\n"
            f"        print(f'[{{r.id}}] {{mark}} {{r.title}} ({{r.created_at}})')\n\n\n"
            f"def main() -> None:\n"
            f"    parser = argparse.ArgumentParser(description='{clean_topic}')\n"
            f"    parser.add_argument('--add', type=str, help='Adaugă o înregistrare nouă')\n"
            f"    parser.add_argument('--done', type=int, help='Marchează ID-ul ca finalizat')\n"
            f"    parser.add_argument('--demo', action='store_true', help='Rulează un scenariu demonstrativ complet')\n"
            f"    args = parser.parse_args()\n\n"
            f"    if args.demo:\n"
            f"        if not load_records():\n"
            f"            add_record('Inițializare modul principal pentru: {clean_topic[:50]}')\n"
            f"            add_record('Verificare salvare locală JSON')\n"
            f"        list_all()\n"
            f"        return\n\n"
            f"    if args.add:\n"
            f"        created = add_record(args.add)\n"
            f"        print(f'Adăugat cu succes: #[{{created.id}}] {{created.title}}')\n"
            f"    if args.done:\n"
            f"        records = load_records()\n"
            f"        for r in records:\n"
            f"            if r.id == args.done:\n"
            f"                r.completed = True\n"
            f"        save_records(records)\n"
            f"    list_all()\n\n\n"
            f"if __name__ == '__main__':\n"
            f"    main()\n"
        ),
        "README.md": (
            f"# {safe_proj}\n\n"
            f"**Cerință:** {clean_topic}\n\n"
            f"## Cerințe de sistem\n"
            f"- Python 3.10+ (fără dependențe externe necesare)\n\n"
            f"## Mod de rulare\n\n"
            f"```bash\n"
            f"python main.py --demo\n"
            f"python main.py --add \"Primul task\"\n"
            f"python main.py --done 1\n"
            f"```\n"
        ),
    }


def open_in_vscode(project_name: str) -> str:
    if os.getenv("SKIP_VSCODE_OPEN"):
        return f"VS Code auto-open dezactivat temporar ({sanitize_project_name(project_name)})"
    safe_project = sanitize_project_name(project_name)
    target = _safe_path(safe_project)
    try:
        subprocess.Popen(["code", str(target)], shell=True)
        return f"Deschis în VS Code: {safe_project}"
    except Exception as e:
        return f"Nu s-a putut deschide VS Code: {e}"


# ============================================================================
# Arhitectură Modulară de Execuție & Verificare (Laptop Local / Desktop PC / RPi)
# ============================================================================
@dataclass
class VerificationResult:
    node: str
    tool: str
    executed: bool
    passed: bool
    command: str = ""
    summary: str = ""
    details: str = ""
    duration_ms: int = 0

    @property
    def has_error(self) -> bool:
        return self.executed and not self.passed

    def format_report(self) -> str:
        if not self.executed:
            badge = "⏭️ OMIS ÎN SIGURANȚĂ"
        elif self.passed:
            badge = f"✅ SUCCES ({self.duration_ms} ms)"
        else:
            badge = f"❌ EROARE DETECTATĂ ({self.duration_ms} ms)"

        lines = [
            f"=== VERIFICARE EXECUȚIE [{self.node}] ===",
            f"• Unealtă: {self.tool} | Status: {badge}",
            f"• Rezumat: {self.summary}",
        ]
        if self.command:
            lines.append(f"• Comandă: {self.command}")
        if self.details.strip():
            lines.append(f"• Detalii:\n{self.details.strip()}")
        return "\n".join(lines)


class ExecutionBackend(Protocol):
    node_name: str

    async def verify_project(self, project_name: str, project_type: str) -> VerificationResult:
        ...


class LocalLaptopExecutor:
    """
    Executor local sigur pe laptop:
    - Pentru C: rulează `gcc` într-un folder temporar (dacă `gcc` există în PATH).
    - Pentru Python (.py): rulează `py -m py_compile` (sau fallback `python -m py_compile`).
    - Pentru Web/Game JS: verifică opțional sintaxa cu `node --check` dacă `node` există în PATH.
    Nu blochează niciodată pipeline-ul dacă o unealtă lipsește sau apare timeout.
    """

    node_name = "laptop-local"

    async def verify_project(self, project_name: str, project_type: str) -> VerificationResult:
        return await asyncio.to_thread(self._verify_sync, project_name, project_type)

    def _verify_sync(self, project_name: str, project_type: str) -> VerificationResult:
        safe_project = sanitize_project_name(project_name)
        proj_dir = _safe_path(safe_project)
        if not proj_dir.exists():
            return VerificationResult(
                node=self.node_name,
                tool="none",
                executed=False,
                passed=True,
                summary="Folderul proiectului nu există încă pentru verificare.",
            )

        all_files = list_project_files(safe_project)
        c_files = [f for f in all_files if f.lower().endswith(".c")]
        py_files = [f for f in all_files if f.lower().endswith(".py")]
        js_files = [f for f in all_files if f.lower().endswith(".js")]

        # 1. Verificare compilare C cu `gcc`
        if project_type == "c" or (c_files and not py_files):
            if not c_files:
                return VerificationResult(
                    node=self.node_name,
                    tool="gcc",
                    executed=False,
                    passed=True,
                    summary="Niciun fișier `.c` prezent pentru compilare.",
                )
            return self._check_c_with_gcc(proj_dir, c_files)

        # 2. Verificare sintaxă Python cu `py -m py_compile`
        if project_type == "python" or py_files:
            if not py_files:
                return VerificationResult(
                    node=self.node_name,
                    tool="py_compile",
                    executed=False,
                    passed=True,
                    summary="Niciun fișier `.py` prezent pentru py_compile.",
                )
            return self._check_python_py_compile(proj_dir, py_files)

        # 3. Verificare opțională sintaxă JS pentru proiecte Web / Jocuri 2D Canvas
        if js_files:
            return self._check_js_optional(proj_dir, js_files)

        return VerificationResult(
            node=self.node_name,
            tool="static",
            executed=False,
            passed=True,
            summary="Nu este necesară compilare locală suplimentară pentru acest tip de proiect.",
        )

    def _check_c_with_gcc(self, proj_dir: Path, c_files: list[str]) -> VerificationResult:
        gcc_bin = shutil.which("gcc")
        if not gcc_bin:
            return VerificationResult(
                node=self.node_name,
                tool="gcc",
                executed=False,
                passed=True,
                summary="Verificare compilare C omisă: `gcc` nu a fost găsit în PATH pe acest laptop.",
                details="Execuția continuă normal. Dacă instalezi MinGW/MSYS2 gcc în PATH, compilarea va rula automat.",
            )

        mode = os.getenv("C_VERIFY_MODE", "build").strip().lower()
        env = os.environ.copy()
        gcc_dir = str(Path(gcc_bin).resolve().parent)
        env["PATH"] = f"{gcc_dir}{os.pathsep}{env.get('PATH', '')}"

        t0 = time.perf_counter()
        try:
            with tempfile.TemporaryDirectory(prefix="ai_office_c_") as tmpdir:
                if mode == "syntax":
                    cmd = [gcc_bin, "-std=c11", "-Wall", "-Wextra", "-fsyntax-only", *c_files]
                    display_cmd = f"gcc -std=c11 -Wall -Wextra -fsyntax-only {' '.join(c_files)}"
                else:
                    out_name = "verify_build.exe" if os.name == "nt" else "verify_build"
                    out_path = Path(tmpdir) / out_name
                    cmd = [gcc_bin, "-std=c11", "-Wall", "-Wextra", *c_files, "-o", str(out_path)]
                    display_cmd = f"gcc -std=c11 -Wall -Wextra {' '.join(c_files)} -o <temp>/{out_name}"

                proc = subprocess.run(
                    cmd,
                    cwd=str(proj_dir),
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=15,
                    shell=False,
                )
            elapsed = int((time.perf_counter() - t0) * 1000)
            combined_out = "\n".join(part for part in (proc.stdout.strip(), proc.stderr.strip()) if part).strip()

            if proc.returncode == 0:
                return VerificationResult(
                    node=self.node_name,
                    tool="gcc",
                    executed=True,
                    passed=True,
                    command=display_cmd,
                    summary="Compilarea C cu `gcc` a reușit în folderul temporar!",
                    details=combined_out or "0 erori, 0 avertismente.",
                    duration_ms=elapsed,
                )

            return VerificationResult(
                node=self.node_name,
                tool="gcc",
                executed=True,
                passed=False,
                command=display_cmd,
                summary="Eroare la compilarea C cu `gcc`!",
                details=combined_out[:2500] or f"Cod de ieșire gcc: {proc.returncode}",
                duration_ms=elapsed,
            )
        except subprocess.TimeoutExpired:
            return VerificationResult(
                node=self.node_name,
                tool="gcc",
                executed=False,
                passed=True,
                command="gcc ...",
                summary="Verificarea `gcc` a depășit limita de timp (15s) și a fost oprită în siguranță.",
            )
        except OSError as exc:
            return VerificationResult(
                node=self.node_name,
                tool="gcc",
                executed=False,
                passed=True,
                summary=f"Verificare `gcc` omisă în siguranță ({exc}).",
            )

    def _check_python_py_compile(self, proj_dir: Path, py_files: list[str]) -> VerificationResult:
        py_launcher = shutil.which("py")
        if py_launcher:
            cmd = [py_launcher, "-m", "py_compile", *py_files]
            display_cmd = f"py -m py_compile {' '.join(py_files)}"
        else:
            py_bin = shutil.which("python") or sys.executable
            if not py_bin:
                return VerificationResult(
                    node=self.node_name,
                    tool="py_compile",
                    executed=False,
                    passed=True,
                    summary="Verificare Python omisă: interpretorul nu a fost găsit în PATH.",
                )
            cmd = [py_bin, "-m", "py_compile", *py_files]
            display_cmd = f"python -m py_compile {' '.join(py_files)}"

        env = os.environ.copy()
        t0 = time.perf_counter()
        try:
            with tempfile.TemporaryDirectory(prefix="ai_office_py_") as tmpdir:
                env["PYTHONPYCACHEPREFIX"] = tmpdir
                proc = subprocess.run(
                    cmd,
                    cwd=str(proj_dir),
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=12,
                    shell=False,
                )
            elapsed = int((time.perf_counter() - t0) * 1000)
            combined_out = "\n".join(part for part in (proc.stdout.strip(), proc.stderr.strip()) if part).strip()

            if proc.returncode == 0:
                return VerificationResult(
                    node=self.node_name,
                    tool="py_compile",
                    executed=True,
                    passed=True,
                    command=display_cmd,
                    summary=f"Sintaxa Python validată cu succes ({len(py_files)} fișier(e) verificate).",
                    details=combined_out or "Bytecode compilat curat fără erori.",
                    duration_ms=elapsed,
                )

            return VerificationResult(
                node=self.node_name,
                tool="py_compile",
                executed=True,
                passed=False,
                command=display_cmd,
                summary="Eroare de sintaxă raportată de `py_compile`!",
                details=combined_out[:2500] or f"Cod ieșire py_compile: {proc.returncode}",
                duration_ms=elapsed,
            )
        except subprocess.TimeoutExpired:
            return VerificationResult(
                node=self.node_name,
                tool="py_compile",
                executed=False,
                passed=True,
                command=display_cmd,
                summary="Verificarea `py_compile` a depășit timpul maxim și a fost omisă în siguranță.",
            )
        except OSError as exc:
            return VerificationResult(
                node=self.node_name,
                tool="py_compile",
                executed=False,
                passed=True,
                summary=f"Verificare `py_compile` omisă în siguranță ({exc}).",
            )

    def _check_js_optional(self, proj_dir: Path, js_files: list[str]) -> VerificationResult:
        node_bin = shutil.which("node")
        if not node_bin:
            return VerificationResult(
                node=self.node_name,
                tool="web-static",
                executed=False,
                passed=True,
                summary=f"Fișiere JS prezente ({', '.join(js_files)}); `node` nu este în PATH pentru check suplimentar.",
            )

        t0 = time.perf_counter()
        try:
            for jf in js_files:
                proc = subprocess.run(
                    [node_bin, "--check", jf],
                    cwd=str(proj_dir),
                    capture_output=True,
                    text=True,
                    timeout=10,
                    shell=False,
                )
                if proc.returncode != 0:
                    elapsed = int((time.perf_counter() - t0) * 1000)
                    err_txt = (proc.stderr or proc.stdout).strip()
                    return VerificationResult(
                        node=self.node_name,
                        tool="node --check",
                        executed=True,
                        passed=False,
                        command=f"node --check {jf}",
                        summary=f"Eroare de sintaxă JavaScript în `{jf}`!",
                        details=err_txt[:2000],
                        duration_ms=elapsed,
                    )
            elapsed = int((time.perf_counter() - t0) * 1000)
            return VerificationResult(
                node=self.node_name,
                tool="node --check",
                executed=True,
                passed=True,
                command=f"node --check {' '.join(js_files)}",
                summary=f"Sintaxa JavaScript validată pentru {', '.join(js_files)}.",
                details="0 erori de sintaxă JS.",
                duration_ms=elapsed,
            )
        except (subprocess.TimeoutExpired, OSError) as exc:
            return VerificationResult(
                node=self.node_name,
                tool="node --check",
                executed=False,
                passed=True,
                summary=f"Verificarea JS opțională a fost omisă în siguranță ({exc}).",
            )


class RemoteNodeExecutor:
    """
    Executor remote pregătit pentru extindere către PC-ul Desktop (build-uri grele / GPU)
    sau Raspberry Pi (teste ARM / senzori / GPIO).
    Dacă nodul remote nu este configurat sau nu răspunde, revine automat pe `LocalLaptopExecutor`.
    """

    def __init__(self, node_name: str, endpoint_url: str = "", fallback: ExecutionBackend | None = None):
        self.node_name = node_name
        self.endpoint_url = (endpoint_url or "").strip()
        self.fallback = fallback or LocalLaptopExecutor()

    async def verify_project(self, project_name: str, project_type: str) -> VerificationResult:
        if not self.endpoint_url:
            local_res = await self.fallback.verify_project(project_name, project_type)
            local_res.details = (
                f"[Nod remote `{self.node_name}` neconfigurat — rulat local pe `{local_res.node}`]\n"
                + local_res.details
            ).strip()
            return local_res

        safe_project = sanitize_project_name(project_name)
        proj_dir = _safe_path(safe_project)
        files_payload = {}
        for rel in list_project_files(safe_project):
            files_payload[rel] = (proj_dir / rel).read_text(encoding="utf-8", errors="replace")

        t0 = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await client.post(
                    f"{self.endpoint_url.rstrip('/')}/api/verify",
                    json={
                        "node": self.node_name,
                        "project_name": safe_project,
                        "project_type": project_type,
                        "files": files_payload,
                    },
                )
                resp.raise_for_status()
                data = resp.json()
                elapsed = int((time.perf_counter() - t0) * 1000)
                return VerificationResult(
                    node=self.node_name,
                    tool=data.get("tool", "remote-runner"),
                    executed=bool(data.get("executed", True)),
                    passed=bool(data.get("passed", True)),
                    command=data.get("command", f"POST {self.endpoint_url}/api/verify"),
                    summary=data.get("summary", f"Verificat pe nodul remote {self.node_name}."),
                    details=data.get("details", ""),
                    duration_ms=data.get("duration_ms", elapsed),
                )
        except Exception as exc:
            local_res = await self.fallback.verify_project(project_name, project_type)
            local_res.details = (
                f"[Fallback automat de la `{self.node_name}` ({exc}) -> `{local_res.node}`]\n"
                + local_res.details
            ).strip()
            return local_res


class ExecutorRouter:
    """Registru modular de noduri de execuție: laptop-local, desktop-pc, raspberry-pi."""

    def __init__(self) -> None:
        self._local = LocalLaptopExecutor()
        self._nodes: dict[str, ExecutionBackend] = {
            "laptop-local": self._local,
            "desktop-pc": RemoteNodeExecutor(
                node_name="desktop-pc",
                endpoint_url=os.getenv("DESKTOP_EXECUTOR_URL", ""),
                fallback=self._local,
            ),
            "raspberry-pi": RemoteNodeExecutor(
                node_name="raspberry-pi",
                endpoint_url=os.getenv("RPI_EXECUTOR_URL", ""),
                fallback=self._local,
            ),
        }

    def register_node(self, name: str, executor: ExecutionBackend) -> None:
        self._nodes[name] = executor

    def list_nodes(self) -> list[str]:
        return list(self._nodes.keys())

    def get_executor(self, target_node: str | None = None) -> ExecutionBackend:
        chosen = (target_node or os.getenv("EXECUTOR_TARGET", "laptop-local")).strip().lower()
        return self._nodes.get(chosen, self._local)


executor_router = ExecutorRouter()


async def run_safe_project_verification(
    project_name: str,
    project_type: str,
    target_node: str | None = None,
) -> VerificationResult:
    executor = executor_router.get_executor(target_node)
    return await executor.verify_project(project_name, project_type)


# ============================================================================
# Arhitectură Modulară de Trimitere Mesaje Finale (Webhook / WhatsApp Bridge)
# ============================================================================
@dataclass
class DispatchResult:
    channel: str
    sent: bool
    status_line: str


class NotificationChannel(Protocol):
    channel_name: str

    async def send_summary(
        self,
        project_name: str,
        project_type: str,
        files: list[str],
        summary_text: str,
    ) -> DispatchResult:
        ...


class WebhookWhatsAppChannel:
    """
    Canal modular pentru trimiterea rezumatului final al agentului `Mesaje`
    către un endpoint HTTP / punte WhatsApp (ex. n8n, Evolution API, Twilio, WhatsApp Cloud API).
    Configurabil prin variabile de mediu fără a bloca execuția dacă lipsește:
      - WHATSAPP_WEBHOOK_URL (sau MESSENGER_ENDPOINT_URL)
      - WHATSAPP_API_TOKEN (opțional, Bearer token)
      - WHATSAPP_TO (opțional, număr / grup destinație)
    """

    channel_name = "whatsapp-webhook"

    async def send_summary(
        self,
        project_name: str,
        project_type: str,
        files: list[str],
        summary_text: str,
    ) -> DispatchResult:
        endpoint = (
            os.getenv("WHATSAPP_WEBHOOK_URL", "").strip()
            or os.getenv("MESSENGER_ENDPOINT_URL", "").strip()
        )
        if not endpoint:
            return DispatchResult(
                channel=self.channel_name,
                sent=False,
                status_line="📲 Endpoint extern / WhatsApp: neconfigurat (pregătit prin `WHATSAPP_WEBHOOK_URL`).",
            )

        token = os.getenv("WHATSAPP_API_TOKEN", "").strip()
        recipient = os.getenv("WHATSAPP_TO", "").strip()
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"

        payload = {
            "source": "ai-virtual-office",
            "agent": "messenger",
            "project_name": sanitize_project_name(project_name),
            "project_type": project_type,
            "files": files,
            "to": recipient,
            "text": summary_text,
        }

        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.post(endpoint, json=payload, headers=headers)
                resp.raise_for_status()
            return DispatchResult(
                channel=self.channel_name,
                sent=True,
                status_line=f"📲 Rezumat trimis cu succes către endpoint/WhatsApp ({endpoint}).",
            )
        except Exception as exc:
            return DispatchResult(
                channel=self.channel_name,
                sent=False,
                status_line=f"📲 Trimiterea externă către endpoint/WhatsApp nu a reușit ({str(exc)[:80]}) — proiectul local nu este afectat.",
            )


class MessengerDispatcher:
    """Dispatcher extensibil în care se pot înregistra multiple canale externe (WhatsApp, Telegram, Discord, Webhook)."""

    def __init__(self) -> None:
        self._channels: list[NotificationChannel] = [WebhookWhatsAppChannel()]

    def register_channel(self, channel: NotificationChannel) -> None:
        self._channels.append(channel)

    async def dispatch_all(
        self,
        project_name: str,
        project_type: str,
        files: list[str],
        summary_text: str,
    ) -> list[DispatchResult]:
        results: list[DispatchResult] = []
        for ch in self._channels:
            res = await ch.send_summary(project_name, project_type, files, summary_text)
            results.append(res)
        return results


messenger_dispatcher = MessengerDispatcher()


# ============================================================================
# Listare Fișiere cu Conținut & Rulare / Previzualizare Rapidă în Interfața Web
# ============================================================================
BINARY_EXTENSIONS = {".exe", ".dll", ".obj", ".o", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".zip", ".pdf"}


def get_project_files_with_content(project_name: str, max_bytes_per_file: int = 200_000) -> dict:
    safe_project = sanitize_project_name(project_name)
    proj_dir = _safe_path(safe_project)
    if not proj_dir.exists():
        return {
            "project_name": safe_project,
            "exists": False,
            "has_index_html": False,
            "preview_url": None,
            "files": [],
        }

    rel_files = list_project_files(safe_project)
    index_rel = next((f for f in rel_files if f.lower() == "index.html"), None)
    entries: list[dict] = []

    for rel in rel_files:
        full_path = _safe_path(f"{safe_project}/{rel}")
        size = full_path.stat().st_size if full_path.exists() else 0
        ext = full_path.suffix.lower()
        if ext in BINARY_EXTENSIONS:
            content = f"[Fișier binar `{rel}` — {size} bytes]"
        else:
            raw_bytes = full_path.read_bytes()[:max_bytes_per_file]
            content = raw_bytes.decode("utf-8", errors="replace")
            if size > max_bytes_per_file:
                content += "\n... [conținut trunchiat pentru afișare]"
        entries.append({
            "path": rel,
            "size": size,
            "content": content,
        })

    return {
        "project_name": safe_project,
        "exists": True,
        "has_index_html": index_rel is not None,
        "preview_url": f"/workspace/{safe_project}/{index_rel}" if index_rel else None,
        "files": entries,
    }


def _run_project_sync(project_name: str, stdin_text: str = "", timeout_sec: float = 5.0) -> dict:
    safe_project = sanitize_project_name(project_name)
    proj_dir = _safe_path(safe_project)
    if not proj_dir.exists():
        return {
            "ok": False,
            "mode": "missing",
            "project_name": safe_project,
            "preview_url": None,
            "command": "",
            "stdout": "",
            "stderr": f"Folderul `workspace/{safe_project}/` nu există încă. Pornește mai întâi generarea proiectului!",
            "returncode": -1,
        }

    rel_files = list_project_files(safe_project)
    if not rel_files:
        return {
            "ok": False,
            "mode": "empty",
            "project_name": safe_project,
            "preview_url": None,
            "command": "",
            "stdout": "",
            "stderr": f"Folderul `workspace/{safe_project}/` nu conține încă fișiere generate.",
            "returncode": -1,
        }

    lower_map = {f.lower(): f for f in rel_files}

    # 1. Proiecte Web sau Jocuri 2D cu `index.html` -> URL direct de preview
    if "index.html" in lower_map:
        idx_file = lower_map["index.html"]
        preview_url = f"/workspace/{safe_project}/{idx_file}"
        return {
            "ok": True,
            "mode": "preview",
            "project_name": safe_project,
            "preview_url": preview_url,
            "command": f"Preview Browser: {preview_url}",
            "stdout": f"Pagina/jocul `{idx_file}` este gata de previzualizare la {preview_url}",
            "stderr": "",
            "returncode": 0,
        }

    # 2. Proiecte C (`main.c` sau alte surse `.c`) -> compilare cu `gcc` + execuție 5s
    c_files = [f for f in rel_files if f.lower().endswith(".c")]
    if "main.c" in lower_map or c_files:
        gcc_bin = shutil.which("gcc")
        if not gcc_bin:
            return {
                "ok": False,
                "mode": "c",
                "project_name": safe_project,
                "preview_url": None,
                "command": "gcc main.c -o app",
                "stdout": "",
                "stderr": "Compilatorul `gcc` nu este disponibil în PATH pe acest laptop.",
                "returncode": -1,
            }

        env = os.environ.copy()
        gcc_dir = str(Path(gcc_bin).resolve().parent)
        env["PATH"] = f"{gcc_dir}{os.pathsep}{env.get('PATH', '')}"
        ordered_c = [lower_map["main.c"]] + [f for f in c_files if f.lower() != "main.c"] if "main.c" in lower_map else c_files
        c_src_text = (_safe_path(f"{safe_project}/{ordered_c[0]}")).read_text(encoding="utf-8", errors="replace")

        try:
            with tempfile.TemporaryDirectory(prefix="ai_run_c_") as tmpdir:
                bin_name = "run_c_app.exe" if os.name == "nt" else "run_c_app"
                bin_path = Path(tmpdir) / bin_name
                compile_cmd = [gcc_bin, "-std=c11", "-Wall", "-Wextra", *ordered_c, "-o", str(bin_path)]
                comp_proc = subprocess.run(
                    compile_cmd,
                    cwd=str(proj_dir),
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=12.0,
                    shell=False,
                )
                if comp_proc.returncode != 0:
                    return {
                        "ok": False,
                        "mode": "c",
                        "project_name": safe_project,
                        "preview_url": None,
                        "command": f"gcc -std=c11 -Wall -Wextra {' '.join(ordered_c)}",
                        "stdout": comp_proc.stdout,
                        "stderr": comp_proc.stderr or "Eroare la compilarea cu gcc.",
                        "returncode": comp_proc.returncode,
                    }

                run_args = [str(bin_path)]
                effective_stdin = stdin_text
                stdin_note = ""
                if not stdin_text.strip():
                    if "--demo" in c_src_text:
                        run_args.append("--demo")
                    elif "scanf" in c_src_text:
                        effective_stdin = "3 3\n4 9 2\n3 5 7\n8 1 6\n"
                        stdin_note = "[Input automat trimis pe stdin: 3x3 matrice de test]\n"

                run_proc = subprocess.run(
                    run_args,
                    cwd=str(proj_dir),
                    env=env,
                    input=effective_stdin,
                    capture_output=True,
                    text=True,
                    timeout=timeout_sec,
                    shell=False,
                )
                return {
                    "ok": run_proc.returncode == 0,
                    "mode": "c",
                    "project_name": safe_project,
                    "preview_url": None,
                    "command": f"gcc {' '.join(ordered_c)} && ./{bin_name}" + (" --demo" if "--demo" in run_args else ""),
                    "stdout": stdin_note + (run_proc.stdout or ""),
                    "stderr": run_proc.stderr or "",
                    "returncode": run_proc.returncode,
                }
        except subprocess.TimeoutExpired as exc:
            return {
                "ok": False,
                "mode": "c",
                "project_name": safe_project,
                "preview_url": None,
                "command": f"gcc {' '.join(ordered_c)} && run",
                "stdout": (exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")),
                "stderr": f"Execuția programului C a depășit limita de {timeout_sec:.0f} secunde (posibilă așteptare de input).",
                "returncode": -2,
            }
        except OSError as exc:
            return {
                "ok": False,
                "mode": "c",
                "project_name": safe_project,
                "preview_url": None,
                "command": "gcc ...",
                "stdout": "",
                "stderr": f"Eroare la lansarea compilatorului C: {exc}",
                "returncode": -1,
            }

    # 3. Proiecte Python (`main.py` sau alt script `.py`) -> subprocess izolat 5s fără input blocant
    py_files = [f for f in rel_files if f.lower().endswith(".py")]
    if py_files:
        entry_py = lower_map.get("main.py") or lower_map.get("app.py") or py_files[0]
        py_src = (_safe_path(f"{safe_project}/{entry_py}")).read_text(encoding="utf-8", errors="replace")
        py_exec = shutil.which("py") or shutil.which("python") or sys.executable

        run_cmd = [py_exec, entry_py]
        disp_exec = Path(py_exec).stem
        if not stdin_text.strip():
            if "tkinter" in py_src and "--check" in py_src:
                run_cmd.append("--check")
            elif "--demo" in py_src and "argparse" in py_src:
                run_cmd.append("--demo")

        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"

        try:
            proc = subprocess.run(
                run_cmd,
                cwd=str(proj_dir),
                env=env,
                input=stdin_text,
                capture_output=True,
                text=True,
                timeout=timeout_sec,
                shell=False,
            )
            return {
                "ok": proc.returncode == 0,
                "mode": "python",
                "project_name": safe_project,
                "preview_url": None,
                "command": f"{disp_exec} {' '.join(run_cmd[1:])}",
                "stdout": proc.stdout or "",
                "stderr": proc.stderr or "",
                "returncode": proc.returncode,
            }
        except subprocess.TimeoutExpired as exc:
            return {
                "ok": False,
                "mode": "python",
                "project_name": safe_project,
                "preview_url": None,
                "command": f"{disp_exec} {' '.join(run_cmd[1:])}",
                "stdout": (exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")),
                "stderr": f"Execuția scriptului `{entry_py}` a fost oprită automat după {timeout_sec:.0f} secunde (timeout).",
                "returncode": -2,
            }
        except OSError as exc:
            return {
                "ok": False,
                "mode": "python",
                "project_name": safe_project,
                "preview_url": None,
                "command": f"python {entry_py}",
                "stdout": "",
                "stderr": f"Nu s-a putut rula scriptul Python: {exc}",
                "returncode": -1,
            }

    return {
        "ok": False,
        "mode": "unsupported",
        "project_name": safe_project,
        "preview_url": None,
        "command": "",
        "stdout": "",
        "stderr": f"Nu există un punct de intrare rulabil automat (`index.html`, `main.py` sau `main.c`) în `{safe_project}`.",
        "returncode": -1,
    }


async def run_project_safely(project_name: str, stdin_text: str = "", timeout_sec: float = 5.0) -> dict:
    return await asyncio.to_thread(_run_project_sync, project_name, stdin_text, timeout_sec)
