from __future__ import annotations

import ast
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
import re

from tools import (
    WORKSPACE_DIR,
    list_project_files,
    sanitize_project_name,
    write_project_file,
)

SEVERITY_WEIGHTS = {
    "CRITICAL": 35,
    "MEDIUM": 15,
    "LOW": 5,
}


@dataclass
class AuditFinding:
    severity: str  # CRITICAL | MEDIUM | LOW
    rule_id: str
    file: str
    line: int
    title: str
    recommendation: str


@dataclass
class SecurityAuditReport:
    project_name: str
    project_type: str
    scanned_files: list[str]
    findings: list[AuditFinding] = field(default_factory=list)
    remediated_from_previous: list[AuditFinding] = field(default_factory=list)
    audited_at: str = ""

    def __post_init__(self) -> None:
        if not self.audited_at:
            self.audited_at = datetime.now().isoformat(timespec="seconds")

    @property
    def critical_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == "CRITICAL")

    @property
    def medium_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == "MEDIUM")

    @property
    def low_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == "LOW")

    @property
    def score(self) -> int:
        penalty = sum(SEVERITY_WEIGHTS.get(f.severity, 5) for f in self.findings)
        return max(0, min(100, 100 - penalty))

    @property
    def needs_remediation(self) -> bool:
        return (self.critical_count + self.medium_count) > 0

    def short_summary(self) -> str:
        if not self.findings:
            rem_note = (
                f" ({len(self.remediated_from_previous)} probleme remediate anterior)"
                if self.remediated_from_previous
                else ""
            )
            return f"Scor {self.score}/100 — Nicio vulnerabilitate detectată{rem_note} (AUDIT.md salvat)."
        return (
            f"Scor {self.score}/100 — {self.critical_count} critice, "
            f"{self.medium_count} medii, {self.low_count} minore (vezi AUDIT.md)."
        )

    def format_inspector_block(self) -> str:
        status_icon = "🚨 NECESITĂ REMEDIERE" if self.needs_remediation else "✅ AUDIT TRECUT CU SUCCES"
        lines = [
            f"=== 🛡️ AUDIT SECURITATE & CALITATE COD ({status_icon}) ===",
            f"• Scor Securitate: {self.score}/100 | Fișiere analizate: {', '.join(self.scanned_files) or '-'}",
            f"• Rezumat: {self.critical_count} CRITICE • {self.medium_count} MEDII • {self.low_count} MINORE",
            f"• Raport detaliat salvat în: workspace/{self.project_name}/AUDIT.md",
        ]
        if self.findings:
            lines.append("• Constatări active:")
            for f in self.findings:
                lines.append(
                    f"  - [{f.severity}] {f.file}:{f.line} ({f.rule_id}) — {f.title} "
                    f"-> Recomandare: {f.recommendation}"
                )
        if self.remediated_from_previous:
            lines.append(f"• Remediate în runda de auto-fix ({len(self.remediated_from_previous)}):")
            for rf in self.remediated_from_previous:
                lines.append(f"  - [REZOLVAT] {rf.file}:{rf.line} ({rf.rule_id}) — {rf.title}")
        return "\n".join(lines)

    def to_markdown(self) -> str:
        verdict = (
            "❌ Necesită Remediere (Probleme Critice/Medii)"
            if self.needs_remediation
            else "✅ Aprobat (Fără Riscuri Critice sau Medii)"
        )
        md = [
            f"# 🛡️ Raport Audit Securitate & Calitate — `{self.project_name}`",
            "",
            f"- **Data auditului:** `{self.audited_at}`",
            f"- **Tip proiect:** `{self.project_type.upper()}`",
            f"- **Scor securitate & calitate:** **{self.score} / 100**",
            f"- **Verdict:** {verdict}",
            f"- **Fișiere analizate ({len(self.scanned_files)}):** "
            + (", ".join(f"`{fn}`" for fn in self.scanned_files) if self.scanned_files else "-"),
            "",
            "## Rezumat Constatări",
            "",
            f"| Severitate | Număr |",
            f"| :--- | :---: |",
            f"| 🔴 **CRITICAL** | {self.critical_count} |",
            f"| 🟠 **MEDIUM** | {self.medium_count} |",
            f"| 🟡 **LOW** | {self.low_count} |",
            "",
        ]

        if not self.findings:
            md.extend([
                "## Detalii Analiză",
                "",
                "Nu au fost identificate tipare periculoase (chei API hardcodate, `eval`/`exec`, buffer overflow C, injecții shell sau lipsă critică de validare).",
                "",
            ])
        else:
            md.extend(["## Probleme Identificate", ""])
            for idx, f in enumerate(self.findings, start=1):
                icon = "🔴" if f.severity == "CRITICAL" else "🟠" if f.severity == "MEDIUM" else "🟡"
                md.extend([
                    f"### {idx}. {icon} [{f.severity}] `{f.rule_id}` — `{f.file}` (linia {f.line})",
                    f"- **Descriere:** {f.title}",
                    f"- **Recomandare:** {f.recommendation}",
                    "",
                ])

        if self.remediated_from_previous:
            md.extend(["## Istoric Remedieri (Runda de Corectare)", ""])
            for rf in self.remediated_from_previous:
                md.append(f"- ✅ **[{rf.severity} REZOLVAT]** `{rf.file}:{rf.line}` (`{rf.rule_id}`): {rf.title}")
            md.append("")

        return "\n".join(md)


# ============================================================================
# Reguli de Scanare Statică (Secrete, Python AST, C Bounds/Memory, Web JS)
# ============================================================================
SECRET_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    (
        "SECRET-GOOGLE-API-KEY",
        re.compile(r"AIza[0-9A-Za-z\-_]{35}"),
        "Cheie Google / Gemini API hardcodată direct în codul sursă.",
    ),
    (
        "SECRET-OPENAI-KEY",
        re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9\-_]{20,}\b"),
        "Cheie API privată (`sk-...`) hardcodată în fișier.",
    ),
    (
        "SECRET-GITHUB-TOKEN",
        re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"),
        "Token GitHub personal hardcodat în codul sursă.",
    ),
    (
        "SECRET-LITERAL-ASSIGN",
        re.compile(
            r"(?i)\b(?:api_key|secret_key|private_key|auth_token|password)\s*[:=]\s*[\"'](?!your_|cheia_ta|placeholder|changeme|exemplu|demo)[^\"'$\s]{12,}[\"']"
        ),
        "Credențial sau secret atribuit literal în cod.",
    ),
]


def _scan_secrets(rel_path: str, content: str) -> list[AuditFinding]:
    findings: list[AuditFinding] = []
    for lineno, line in enumerate(content.splitlines(), start=1):
        if "os.getenv" in line or "process.env" in line:
            continue
        for rule_id, pat, title in SECRET_PATTERNS:
            if pat.search(line):
                findings.append(
                    AuditFinding(
                        severity="CRITICAL",
                        rule_id=rule_id,
                        file=rel_path,
                        line=lineno,
                        title=title,
                        recommendation="Mută cheia în fișierul `.env` și citește-o prin `os.getenv(...)`.",
                    )
                )
    return findings


def _scan_python_file(rel_path: str, content: str) -> list[AuditFinding]:
    findings: list[AuditFinding] = []
    try:
        tree = ast.parse(content, filename=rel_path)
    except SyntaxError as exc:
        findings.append(
            AuditFinding(
                severity="CRITICAL",
                rule_id="PY-SYNTAX-ERROR",
                file=rel_path,
                line=exc.lineno or 1,
                title=f"Eroare de sintaxă Python: {exc.msg}",
                recommendation="Corectează sintaxa Python astfel încât modulul să poată fi compilat și rulat.",
            )
        )
        return findings

    uses_input = False
    has_validation_or_try = False

    for node in ast.walk(tree):
        if isinstance(node, (ast.If, ast.Try)):
            has_validation_or_try = True

        if isinstance(node, ast.ExceptHandler):
            if node.type is None:
                findings.append(
                    AuditFinding(
                        severity="MEDIUM",
                        rule_id="PY-BARE-EXCEPT",
                        file=rel_path,
                        line=getattr(node, "lineno", 1),
                        title="Bloc `except:` gol care ascunde inclusiv `KeyboardInterrupt` și erori critice.",
                        recommendation="Prinde excepții specifice (ex: `except ValueError:` sau `except Exception as exc:`).",
                    )
                )

        if isinstance(node, ast.Call):
            func_name = ""
            if isinstance(node.func, ast.Name):
                func_name = node.func.id
            elif isinstance(node.func, ast.Attribute):
                base = node.func.value.id if isinstance(node.func.value, ast.Name) else ""
                func_name = f"{base}.{node.func.attr}" if base else node.func.attr

            lineno = getattr(node, "lineno", 1)

            if func_name in ("eval", "exec"):
                findings.append(
                    AuditFinding(
                        severity="CRITICAL",
                        rule_id="PY-DANGEROUS-EVAL",
                        file=rel_path,
                        line=lineno,
                        title=f"Apel periculos `{func_name}()` detectat (risc de execuție arbitrară de cod).",
                        recommendation="Înlocuiește `eval`/`exec` cu `ast.literal_eval`, `json.loads` sau parsare explicită.",
                    )
                )
            elif func_name in ("os.system", "os.popen"):
                findings.append(
                    AuditFinding(
                        severity="CRITICAL",
                        rule_id="PY-OS-SYSTEM",
                        file=rel_path,
                        line=lineno,
                        title=f"Execuție de comandă shell prin `{func_name}()` vulnerabilă la command injection.",
                        recommendation="Folosește `subprocess.run([...], shell=False, timeout=...)` cu listă de argumente.",
                    )
                )
            elif func_name.startswith("subprocess."):
                for kw in node.keywords:
                    if kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
                        findings.append(
                            AuditFinding(
                                severity="MEDIUM",
                                rule_id="PY-SUBPROCESS-SHELL",
                                file=rel_path,
                                line=lineno,
                                title="Apel `subprocess` cu `shell=True` (risc de injecție de parametri).",
                                recommendation="Transmite comanda ca listă de argumente cu `shell=False`.",
                            )
                        )
            elif func_name in ("pickle.load", "pickle.loads"):
                findings.append(
                    AuditFinding(
                        severity="CRITICAL",
                        rule_id="PY-UNSAFE-PICKLE",
                        file=rel_path,
                        line=lineno,
                        title="Deserializare nesigură cu `pickle` (poate executa cod arbitrar).",
                        recommendation="Folosește `json` pentru stocarea și schimbul de date.",
                    )
                )
            elif func_name == "input":
                uses_input = True

    if uses_input and not has_validation_or_try:
        findings.append(
            AuditFinding(
                severity="MEDIUM",
                rule_id="PY-UNVALIDATED-INPUT",
                file=rel_path,
                line=1,
                title="Date citite cu `input()` fără validare sau tratare a erorilor (`if` / `try-except`).",
                recommendation="Validează datele introduse de utilizator și tratează `ValueError` / `EOFError`.",
            )
        )

    return findings


def _strip_c_comments_keep_lines(code: str) -> str:
    code_no_block = re.sub(
        r"/\*[\s\S]*?\*/",
        lambda m: "\n" * m.group(0).count("\n"),
        code,
    )
    return re.sub(r"//[^\r\n]*", "", code_no_block)


def _scan_c_file(rel_path: str, content: str) -> list[AuditFinding]:
    findings: list[AuditFinding] = []
    clean = _strip_c_comments_keep_lines(content)
    lines = clean.splitlines()

    has_alloc = False
    has_free = bool(re.search(r"\bfree\s*\(", clean))

    for lineno, line in enumerate(lines, start=1):
        if re.search(r"\bgets\s*\(", line):
            findings.append(
                AuditFinding(
                    severity="CRITICAL",
                    rule_id="C-BANNED-GETS",
                    file=rel_path,
                    line=lineno,
                    title="Funcția `gets()` este interzisă în C modern deoarece provoacă buffer overflow.",
                    recommendation="Înlocuiește `gets(buf)` cu `fgets(buf, sizeof(buf), stdin)`.",
                )
            )

        # scanf / fscanf / sscanf cu `%s` fără limită de lățime (ex. %63s)
        if re.search(r"\b(?:f|s)?scanf\s*\([^;]*%[0-9]*s", line):
            if re.search(r"\b(?:f|s)?scanf\s*\([^;]*%s", line):
                findings.append(
                    AuditFinding(
                        severity="CRITICAL",
                        rule_id="C-UNBOUNDED-SCANF",
                        file=rel_path,
                        line=lineno,
                        title="Citire `scanf(\"%s\", ...)` fără limită de caractere (risc direct de buffer overflow).",
                        recommendation="Specifică dimensiunea maximă a bufferului (ex. `scanf(\"%63s\", buf)`) sau folosește `fgets()`.",
                    )
                )

        if re.search(r"\b(?:strcpy|strcat|sprintf)\s*\(", line):
            findings.append(
                AuditFinding(
                    severity="MEDIUM",
                    rule_id="C-UNSAFE-STRING-FN",
                    file=rel_path,
                    line=lineno,
                    title="Folosire funcție C fără verificare de lungime (`strcpy` / `strcat` / `sprintf`).",
                    recommendation="Folosește `snprintf` sau verifică explicit dimensiunea bufferului destinație.",
                )
            )

        if re.search(r"\b(?:malloc|calloc|realloc)\s*\(", line):
            has_alloc = True

    # Verificăm dacă există apeluri `scanf` al căror rezultat nu este validat nicăieri în fișier
    if re.search(r"\bscanf\s*\(", clean):
        checked_scanf = bool(
            re.search(r"(?:if|while)\s*\([^)]*\bscanf\s*\(", clean)
            or re.search(r"\bscanf\s*\([^;]*\)\s*(?:==|!=|<|>|<=|>=)", clean)
        )
        if not checked_scanf:
            first_scanf_line = next(
                (idx for idx, ln in enumerate(lines, start=1) if re.search(r"\bscanf\s*\(", ln)),
                1,
            )
            findings.append(
                AuditFinding(
                    severity="MEDIUM",
                    rule_id="C-UNCHECKED-SCANF",
                    file=rel_path,
                    line=first_scanf_line,
                    title="Rezultatul returnat de `scanf()` nu este verificat pentru input invalid.",
                    recommendation="Verifică numărul de elemente citite (ex. `if (scanf(\"%d\", &n) != 1) return 1;`).",
                )
            )

    if has_alloc and not has_free:
        findings.append(
            AuditFinding(
                severity="MEDIUM",
                rule_id="C-MEMORY-LEAK",
                file=rel_path,
                line=1,
                title="Memorie alocată dinamic (`malloc`/`calloc`) fără niciun apel `free()` în fișier.",
                recommendation="Eliberează memoria alocată dinamic cu `free()` pe toate ramurile de ieșire.",
            )
        )

    return findings


def _scan_js_or_html_file(rel_path: str, content: str) -> list[AuditFinding]:
    findings: list[AuditFinding] = []
    for lineno, line in enumerate(content.splitlines(), start=1):
        if re.search(r"\beval\s*\(|\bnew\s+Function\s*\(", line):
            findings.append(
                AuditFinding(
                    severity="CRITICAL",
                    rule_id="JS-DANGEROUS-EVAL",
                    file=rel_path,
                    line=lineno,
                    title="Folosire `eval()` / `new Function()` în JavaScript (risc XSS și execuție cod).",
                    recommendation="Elimină `eval()` și folosește `JSON.parse()` sau funcții explicite.",
                )
            )
        if re.search(r"\.innerHTML\s*=\s*[^;]*\.value\b", line) and "escape" not in line.lower():
            findings.append(
                AuditFinding(
                    severity="MEDIUM",
                    rule_id="JS-DOM-XSS",
                    file=rel_path,
                    line=lineno,
                    title="Atribuire directă a valorii unui input în `innerHTML` fără sanitizare (risc DOM XSS).",
                    recommendation="Folosește `textContent` sau o funcție de escapare HTML înainte de afișare.",
                )
            )
    return findings


def run_security_audit(
    project_name: str,
    project_type: str,
    previous_findings: list[AuditFinding] | None = None,
) -> SecurityAuditReport:
    """
    Analizează fișierele din `workspace/<project_name>/` pentru vulnerabilități de securitate
    și probleme frecvente de calitate a codului.
    """
    safe_project = sanitize_project_name(project_name)
    proj_dir = (WORKSPACE_DIR / safe_project).resolve()
    all_files = [
        f
        for f in list_project_files(safe_project)
        if f.lower() not in ("audit.md", "main_draft.txt")
    ]

    findings: list[AuditFinding] = []
    for rel in all_files:
        full_path = proj_dir / rel
        if not full_path.exists() or not full_path.is_file():
            continue
        suffix = full_path.suffix.lower()
        if suffix in (".exe", ".dll", ".png", ".jpg", ".jpeg", ".gif", ".ico", ".zip"):
            continue

        content = full_path.read_text(encoding="utf-8", errors="replace")

        if suffix not in (".md", ".txt"):
            findings.extend(_scan_secrets(rel, content))

        if suffix == ".py":
            findings.extend(_scan_python_file(rel, content))
        elif suffix in (".c", ".h"):
            findings.extend(_scan_c_file(rel, content))
        elif suffix in (".js", ".html"):
            findings.extend(_scan_js_or_html_file(rel, content))

    # Calculăm ce probleme anterioare au fost remediate între runda 1 și runda 2
    remediated: list[AuditFinding] = []
    if previous_findings:
        active_keys = {(f.rule_id, f.file) for f in findings}
        for prev in previous_findings:
            if (prev.rule_id, prev.file) not in active_keys:
                remediated.append(prev)

    return SecurityAuditReport(
        project_name=safe_project,
        project_type=project_type,
        scanned_files=all_files,
        findings=findings,
        remediated_from_previous=remediated,
    )


def save_audit_markdown(project_name: str, report: SecurityAuditReport) -> str:
    """Salvează raportul `AUDIT.md` în `workspace/<project_name>/AUDIT.md`."""
    return write_project_file(project_name, "AUDIT.md", report.to_markdown())
