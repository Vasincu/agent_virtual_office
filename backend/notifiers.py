from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import json
import os
from pathlib import Path
import threading
from typing import Protocol
from urllib.parse import parse_qs, urlparse
import httpx

WORKSPACE_DIR = (Path(__file__).resolve().parent.parent / "workspace").resolve()
WORKSPACE_DIR.mkdir(parents=True, exist_ok=True)
NOTIFICATIONS_LOG_FILE = WORKSPACE_DIR / "notifications.log"

_LOG_LOCK = threading.Lock()


@dataclass
class NotificationPayload:
    project_name: str
    language: str
    review_status: str
    files: list[str]
    summary: str = ""
    had_retry: bool = False
    created_at: str = ""

    def __post_init__(self) -> None:
        if not self.created_at:
            self.created_at = datetime.now().isoformat(timespec="seconds")

    def format_compact_message(self) -> str:
        files_str = ", ".join(self.files) if self.files else "(niciun fișier)"
        retry_note = " (după 1 rundă de auto-fix)" if self.had_retry else ""
        lines = [
            f"🤖 [AI Virtual Office] Proiect finalizat: {self.project_name}",
            f"• Limbaj / Tip: {self.language.upper()}",
            f"• Status Review: {self.review_status}{retry_note}",
            f"• Fișiere create ({len(self.files)}): {files_str}",
        ]
        if self.summary.strip():
            short_sum = self.summary.strip().splitlines()[0][:180]
            lines.append(f"• Notă: {short_sum}")
        return "\n".join(lines)


@dataclass
class NotificationResult:
    channel: str
    delivered_remote: bool
    logged_local: bool
    status_line: str


class NotificationAdapter(Protocol):
    name: str

    async def send(self, payload: NotificationPayload) -> NotificationResult:
        ...


def _append_local_notification_log(
    payload: NotificationPayload,
    delivery_tag: str,
    detail: str = "",
) -> bool:
    """Salvează istoricul notificărilor în `workspace/notifications.log` (thread-safe)."""
    WORKSPACE_DIR.mkdir(parents=True, exist_ok=True)
    files_csv = ", ".join(payload.files) if payload.files else "-"
    detail_suffix = f" | info={detail}" if detail else ""
    entry = (
        f"[{payload.created_at}] status={delivery_tag} | project={payload.project_name} "
        f"| lang={payload.language.upper()} | review={payload.review_status} "
        f"| files=[{files_csv}]{detail_suffix}\n"
    )
    with _LOG_LOCK:
        with NOTIFICATIONS_LOG_FILE.open("a", encoding="utf-8") as fh:
            fh.write(entry)
    return True


def get_configured_webhook_url() -> str:
    """Citește URL-ul de webhook din `.env` (`WEBHOOK_URL`, cu fallback pe aliasurile existente)."""
    return (
        os.getenv("WEBHOOK_URL", "").strip()
        or os.getenv("WHATSAPP_WEBHOOK_URL", "").strip()
        or os.getenv("MESSENGER_ENDPOINT_URL", "").strip()
    )


def is_webhook_configured() -> bool:
    return bool(get_configured_webhook_url())


def _build_platform_webhook_body(webhook_url: str, payload: NotificationPayload) -> dict:
    """
    Construiește corpul JSON compatibil automat cu:
    - Discord Webhooks (`content`, `username`)
    - Telegram Bot API `sendMessage` (`chat_id`, `text`)
    - n8n / WhatsApp Local Bridge / Webhook generic (câmpuri structurate + `text` / `message`)
    """
    compact_text = payload.format_compact_message()
    lower_url = webhook_url.lower()

    if "discord.com/api/webhooks" in lower_url or "discordapp.com/api/webhooks" in lower_url:
        return {
            "username": "Robo-Msg • AI Virtual Office",
            "content": compact_text,
        }

    if "api.telegram.org/bot" in lower_url:
        parsed = urlparse(webhook_url)
        qs_chat = parse_qs(parsed.query).get("chat_id", [""])[0]
        chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip() or qs_chat
        body: dict = {"text": compact_text}
        if chat_id:
            body["chat_id"] = chat_id
        return body

    recipient = os.getenv("WHATSAPP_TO", "").strip()
    return {
        "source": "ai-virtual-office",
        "agent": "messenger",
        "project_name": payload.project_name,
        "language": payload.language,
        "review_status": payload.review_status,
        "had_retry": payload.had_retry,
        "files": payload.files,
        "created_at": payload.created_at,
        "to": recipient,
        "text": compact_text,
        "message": compact_text,
        "content": compact_text,
    }


class UniversalWebhookAdapter:
    """
    Adaptor modular pentru agentul `messenger`:
    - Trimite rezumatul către `WEBHOOK_URL` (n8n, Telegram, Discord, WhatsApp local bridge) dacă este setat.
    - Dacă `WEBHOOK_URL` lipsește, funcționează silențios fără erori și doar salvează în `workspace/notifications.log`.
    """

    name = "universal-webhook"

    async def send(self, payload: NotificationPayload) -> NotificationResult:
        webhook_url = get_configured_webhook_url()
        if not webhook_url:
            logged = _append_local_notification_log(payload, "LOCAL_ONLY")
            return NotificationResult(
                channel=self.name,
                delivered_remote=False,
                logged_local=logged,
                status_line="📝 Notificare salvată local în `workspace/notifications.log` (`WEBHOOK_URL` neconfigurat).",
            )

        token = (
            os.getenv("WEBHOOK_TOKEN", "").strip()
            or os.getenv("WHATSAPP_API_TOKEN", "").strip()
        )
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"

        json_body = _build_platform_webhook_body(webhook_url, payload)

        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.post(webhook_url, json=json_body, headers=headers)
                resp.raise_for_status()
            logged = _append_local_notification_log(payload, "WEBHOOK_OK", detail=f"HTTP {resp.status_code}")
            return NotificationResult(
                channel=self.name,
                delivered_remote=True,
                logged_local=logged,
                status_line="📲 Notificare trimisă prin `WEBHOOK_URL` și salvată în `workspace/notifications.log`.",
            )
        except Exception as exc:
            short_err = str(exc)[:90]
            logged = _append_local_notification_log(payload, "WEBHOOK_ERROR", detail=short_err)
            return NotificationResult(
                channel=self.name,
                delivered_remote=False,
                logged_local=logged,
                status_line=(
                    f"📝 Salvat în `workspace/notifications.log` "
                    f"(trimiterea `WEBHOOK_URL` nu a răspuns: {short_err})."
                ),
            )


class MessengerNotificationService:
    """Serviciu modular în care pot fi înregistrate adaptoare suplimentare de notificare."""

    def __init__(self) -> None:
        self._adapters: list[NotificationAdapter] = [UniversalWebhookAdapter()]

    def register_adapter(self, adapter: NotificationAdapter) -> None:
        self._adapters.append(adapter)

    async def notify_project_done(
        self,
        project_name: str,
        language: str,
        review_notes: str,
        files: list[str],
        summary_text: str = "",
        had_retry: bool = False,
    ) -> list[NotificationResult]:
        clean_review = (review_notes or "").lstrip()
        if clean_review.upper().startswith("[RETRY]"):
            review_status = "REMEDIAT" if had_retry else "CU OBSERVAȚII"
        else:
            review_status = "APROBAT (după auto-fix)" if had_retry else "APROBAT"

        payload = NotificationPayload(
            project_name=project_name,
            language=language,
            review_status=review_status,
            files=list(files or []),
            summary=summary_text,
            had_retry=had_retry,
        )
        results: list[NotificationResult] = []
        for adapter in self._adapters:
            results.append(await adapter.send(payload))
        return results


notification_service = MessengerNotificationService()
