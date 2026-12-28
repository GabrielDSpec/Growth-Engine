import json
import os
import threading
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from core.database import get_connection
from core.utils import registrar_log
from core.video_factory.pipeline import recover_and_auto_resume_vf_jobs, start_video_production
from core.video_factory.script_generator import suggest_next_topic
from core.video_factory.storage import STORAGE_ROOT, list_channels

STATE_FILE = os.path.join(STORAGE_ROOT, "scheduler_state.json")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _resolve_tz(tz_name: Optional[str]) -> ZoneInfo:
    try:
        return ZoneInfo(str(tz_name or "America/Sao_Paulo").strip() or "America/Sao_Paulo")
    except ZoneInfoNotFoundError:
        return ZoneInfo("America/Sao_Paulo")


def _get_interval_seconds() -> int:
    raw = os.environ.get("VF_SCHEDULER_INTERVAL_SEC", "60").strip()
    try:
        return max(10, int(raw))
    except ValueError:
        return 60


def _count_channel_production_jobs_today(channel: Dict[str, Any]) -> int:
    tz = _resolve_tz(channel.get("fuso_horario"))
    today_local = datetime.now(tz).date()

    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT criado_em FROM vf_video_jobs
            WHERE channel_id = ?
              AND tipo <> 'dna'
              AND status NOT IN ('erro', 'failed', 'rejeitado')
            """,
            (int(channel["id"]),),
        ).fetchall()
    finally:
        conn.close()

    count = 0
    for row in rows:
        raw_ts = str(row["criado_em"] or "").strip()
        if not raw_ts:
            continue
        try:
            dt_utc = datetime.strptime(raw_ts[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
            if dt_utc.astimezone(tz).date() == today_local:
                count += 1
        except ValueError:
            continue
    return count


def _has_active_production_job(channel_id: Optional[int] = None) -> bool:
    conn = get_connection()
    try:
        if channel_id is not None:
            row = conn.execute(
                """
                SELECT 1 FROM vf_video_jobs
                WHERE channel_id = ?
                  AND tipo <> 'dna'
                  AND status IN ('queued', 'running', 'em_progresso', 'publicando', 'retomando_auto')
                LIMIT 1
                """,
                (int(channel_id),),
            ).fetchone()
        else:
            row = conn.execute(
                """
                SELECT 1 FROM vf_video_jobs
                WHERE tipo <> 'dna'
                  AND status IN ('queued', 'running', 'em_progresso', 'retomando_auto')
                LIMIT 1
                """
            ).fetchone()
        return row is not None
    finally:
        conn.close()


class VideoFactoryScheduler:
    """Agendador autônomo multi-canal thread-safe com estado persistido em JSON."""

    def __init__(self, state_path: str = STATE_FILE) -> None:
        self._state_path = state_path
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._state: Dict[str, Any] = self._load_state()

    def _load_state(self) -> Dict[str, Any]:
        default_state = {
            "enabled": False,
            "last_tick": None,
            "last_actions": [],
            "running": False,
        }
        if os.path.isfile(self._state_path):
            try:
                with open(self._state_path, "r", encoding="utf-8") as handle:
                    loaded = json.load(handle)
                if isinstance(loaded, dict):
                    default_state["enabled"] = bool(loaded.get("enabled", False))
                    default_state["last_tick"] = loaded.get("last_tick")
                    actions = loaded.get("last_actions")
                    default_state["last_actions"] = actions[-20:] if isinstance(actions, list) else []
            except (OSError, ValueError):
                pass
        return default_state

    def _save_state(self) -> None:
        os.makedirs(os.path.dirname(self._state_path), exist_ok=True)
        payload = {
            "enabled": bool(self._state.get("enabled", False)),
            "last_tick": self._state.get("last_tick"),
            "last_actions": list(self._state.get("last_actions") or [])[-20:],
            "running": bool(self._state.get("running", False)),
        }
        with open(self._state_path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)

    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "enabled": bool(self._state.get("enabled", False)),
                "running": bool(self._state.get("running", False)),
                "thread_alive": bool(self._thread and self._thread.is_alive()),
                "interval_sec": _get_interval_seconds(),
                "last_tick": self._state.get("last_tick"),
                "last_actions": list(self._state.get("last_actions") or []),
            }

    def set_enabled(self, enabled: bool) -> Dict[str, Any]:
        with self._lock:
            self._state["enabled"] = bool(enabled)
            self._save_state()
            registrar_log(
                f"[VideoFactory] Agendador autônomo {'ativado' if enabled else 'pausado'}."
            )
            return self.get_status()

    def start(self) -> None:
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._loop,
                name="vf-autonomous-scheduler",
                daemon=True,
            )
            self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2)

    def _loop(self) -> None:
        while not self._stop_event.wait(_get_interval_seconds()):
            # Watchdog de auto-retomada roda SEMPRE (mesmo com criação automática pausada)
            try:
                recover_and_auto_resume_vf_jobs(include_stuck_running=False)
            except Exception as exc:
                registrar_log(f"[VideoFactory] Erro no watchdog de auto-retomada: {exc}")

            with self._lock:
                enabled = bool(self._state.get("enabled", False))
            if enabled:
                try:
                    self.run_cycle(dry_run=False, force=False)
                except Exception as exc:
                    registrar_log(f"[VideoFactory] Erro no ciclo do agendador: {exc}")

    def run_cycle(self, dry_run: bool = False, force: bool = False) -> Dict[str, Any]:
        with self._lock:
            if not force and not dry_run and not self._state.get("enabled", False):
                return {"skipped": True, "reason": "Agendador pausado.", "actions": []}
            if self._state.get("running"):
                return {"skipped": True, "reason": "Ciclo já em execução.", "actions": []}
            self._state["running"] = True
            self._save_state()

        actions: List[Dict[str, Any]] = []
        tick_time = _utc_now_iso()
        try:
            if _has_active_production_job(channel_id=None):
                actions.append(
                    {
                        "timestamp": tick_time,
                        "action": "aguardando",
                        "detail": "Já existe 1 render pesado em andamento; aguardando liberação de CPU/GPU.",
                    }
                )
            else:
                channels = [ch for ch in list_channels(enriched=True) if int(ch.get("ativo") or 0) == 1]
                for channel in channels:
                    channel_id = int(channel["id"])
                    target_daily = max(1, int(channel.get("videos_por_dia") or 1))
                    done_today = _count_channel_production_jobs_today(channel)
                    if done_today >= target_daily:
                        continue
                    if _has_active_production_job(channel_id=channel_id):
                        continue

                    tema = suggest_next_topic(channel, allow_llm=not dry_run)
                    template_type = str(channel.get("default_template") or "dna_2d").strip().lower()

                    if dry_run:
                        actions.append(
                            {
                                "timestamp": tick_time,
                                "action": "dry_run_agendaria",
                                "channel_id": channel_id,
                                "channel_nome": channel["nome"],
                                "template_type": template_type,
                                "tema": tema,
                                "done_today": done_today,
                                "target_daily": target_daily,
                            }
                        )
                    else:
                        job_id = start_video_production(
                            channel_id=channel_id,
                            tema=tema,
                            template_type=template_type,
                            modo_teste_rapido=False,
                        )
                        actions.append(
                            {
                                "timestamp": tick_time,
                                "action": "disparado",
                                "job_id": job_id,
                                "channel_id": channel_id,
                                "channel_nome": channel["nome"],
                                "template_type": template_type,
                                "tema": tema,
                                "done_today": done_today,
                                "target_daily": target_daily,
                            }
                        )
                        registrar_log(
                            f"[VideoFactory] Agendador disparou job={job_id} canal={channel['slug']} tema={tema!r}"
                        )
                        # No máximo 1 render pesado por vez globalmente
                        break

                if not actions:
                    actions.append(
                        {
                            "timestamp": tick_time,
                            "action": "ocioso",
                            "detail": "Todos os canais ativos atingiram a meta diária ou não há canais ativos.",
                        }
                    )
        finally:
            with self._lock:
                self._state["running"] = False
                self._state["last_tick"] = tick_time
                history = list(self._state.get("last_actions") or [])
                history.extend(actions)
                self._state["last_actions"] = history[-20:]
                self._save_state()

        return {
            "ok": True,
            "dry_run": bool(dry_run),
            "tick": tick_time,
            "actions": actions,
            "status": self.get_status(),
        }


_SCHEDULER_INSTANCE: Optional[VideoFactoryScheduler] = None
_SCHEDULER_LOCK = threading.Lock()


def get_scheduler() -> VideoFactoryScheduler:
    global _SCHEDULER_INSTANCE
    with _SCHEDULER_LOCK:
        if _SCHEDULER_INSTANCE is None:
            _SCHEDULER_INSTANCE = VideoFactoryScheduler()
        return _SCHEDULER_INSTANCE


def start_scheduler() -> VideoFactoryScheduler:
    scheduler = get_scheduler()
    scheduler.start()
    return scheduler
