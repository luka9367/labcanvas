"""In-process runner for the durable run queue.

Runs are persisted before execution and every pipeline event is appended to
the event log, so clients can reconnect and replay with Last-Event-ID.
A single-node deployment can run this manager inside the API process; the same
RunStore/RunManager interfaces allow the execution loop to move to dedicated
worker processes later without changing the HTTP contract.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
from pathlib import Path
from typing import Any, AsyncIterator, Callable, Optional

from app.core.config import DATA_DIR
from app.services.model_context import CURRENT_RUN_ID
from app.services.run_store import RunStore, TERMINAL_STATUSES, utcnow

logger = logging.getLogger(__name__)

StreamFactory = Callable[[dict[str, Any]], AsyncIterator[str]]


def payload_hash(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def classify_error(message: str) -> str:
    text = (message or "").lower()
    if any(token in text for token in ("401", "403", "unauthorized", "api key", "apikey", "密钥")):
        return "provider_auth_error"
    if any(token in text for token in ("429", "rate limit", "too many requests", "限流", "频繁")):
        return "provider_rate_limited"
    if any(token in text for token in ("timeout", "timed out", "超时")):
        return "provider_timeout"
    if any(token in text for token in ("connect", "network", "dns", "网络")):
        return "provider_unavailable"
    if "画像" in text or "invalid" in text:
        return "pipeline_error"
    return "pipeline_error"


class RunManager:
    def __init__(
        self,
        store: RunStore,
        stream_factory: Optional[StreamFactory] = None,
        max_concurrent: Optional[int] = None,
    ):
        self.store = store
        self.stream_factory = stream_factory
        self.max_concurrent = max_concurrent or int(os.environ.get("LAB_CANVAS_MAX_RUNS", "3"))
        self._tasks: dict[str, asyncio.Task[Any]] = {}
        self._cancel_requested: set[str] = set()
        self._semaphores: dict[int, asyncio.Semaphore] = {}
        self._shutting_down = False

    def _semaphore(self) -> asyncio.Semaphore:
        loop_id = id(asyncio.get_running_loop())
        sem = self._semaphores.get(loop_id)
        if sem is None:
            sem = asyncio.Semaphore(self.max_concurrent)
            self._semaphores[loop_id] = sem
        return sem

    def create_run(
        self,
        payload: dict[str, Any],
        idempotency_key: Optional[str] = None,
        retry_of: Optional[str] = None,
        client_id: Optional[str] = None,
    ) -> tuple[dict[str, Any], bool]:
        return self.store.create_run(
            payload=payload,
            payload_hash=payload_hash(payload),
            idempotency_key=idempotency_key,
            retry_of=retry_of,
            client_id=client_id,
        )

    def launch(self, run_id: str) -> None:
        task = self._tasks.get(run_id)
        if task and not task.done():
            return
        task = asyncio.create_task(self._run(run_id), name=f"labcanvas-run-{run_id}")
        self._tasks[run_id] = task
        task.add_done_callback(lambda _task: self._tasks.pop(run_id, None))

    async def _stream(self, run: dict[str, Any]) -> AsyncIterator[str]:
        if self.stream_factory is not None:
            async for chunk in self.stream_factory(run):
                yield chunk
            return

        # Lazy imports keep unit tests free from provider dependencies.
        from app.services.channel_service import resolve_channel_service
        from app.services.pipeline.base import PipelineContext, PipelineMode
        from app.services.pipeline.factory import create_pipeline

        mode_map = {
            "auto": PipelineMode.AUTO,
            "draft": PipelineMode.DRAFT,
            "generate": PipelineMode.GENERATE,
            "assembly": PipelineMode.ASSEMBLY,
        }
        payload = run["payload"]
        mode = mode_map.get(str(payload.get("mode") or "auto"), PipelineMode.AUTO)
        context = PipelineContext(
            prompt=str(payload.get("prompt") or ""),
            mode=mode,
            reference_image=payload.get("reference_image"),
            style_reference=payload.get("style_reference"),
            language=str(payload.get("language") or "zh"),
        )
        pipeline = create_pipeline(mode, resolve_channel_service(payload))
        async for chunk in pipeline.execute_stream(context):
            yield chunk

    async def _execute(self, run_id: str) -> None:
        run = self.store.get_run(run_id)
        if not run or run["status"] not in ("queued", "running"):
            return
        if run_id in self._cancel_requested:
            raise asyncio.CancelledError

        self.store.update_run(run_id, status="running", started_at=utcnow())
        final_result: Optional[dict[str, Any]] = None
        stream_error: Optional[str] = None

        async for chunk in self._stream(run):
            if run_id in self._cancel_requested:
                raise asyncio.CancelledError
            data: dict[str, Any]
            if isinstance(chunk, dict):
                data = chunk
            else:
                try:
                    parsed = json.loads(chunk)
                    data = parsed if isinstance(parsed, dict) else {"step": "message", "message": str(chunk)}
                except (TypeError, ValueError):
                    data = {"step": "message", "message": str(chunk)}
            self.store.append_event(run_id, data)
            step = data.get("step")
            if step in ("complete", "finished"):
                final_result = data
            if step == "error" or data.get("status") == "error":
                stream_error = str(data.get("message") or "生成失败")

        if run_id in self._cancel_requested:
            raise asyncio.CancelledError
        now = utcnow()
        if stream_error:
            self.store.update_run(
                run_id, status="failed", error_code=classify_error(stream_error),
                error_message=stream_error, ended_at=now,
            )
        elif final_result is None:
            message = "生成结束但未返回完整结果"
            self.store.append_event(run_id, {"step": "error", "message": message, "code": "empty_result"})
            self.store.update_run(
                run_id, status="failed", error_code="empty_result",
                error_message=message, ended_at=now,
            )
        else:
            self.store.update_run(
                run_id, status="succeeded",
                result_json=json.dumps(final_result, ensure_ascii=False),
                ended_at=now,
            )
            try:
                from app.services.quota_service import credits_for_payload

                self.store.charge_run(run_id, credits_for_payload(run["payload"]))
            except Exception:  # pragma: no cover - quota accounting must not break runs
                logger.exception("Failed to charge quota for run %s", run_id)

    async def _run(self, run_id: str) -> None:
        try:
            async with self._semaphore():
                token = CURRENT_RUN_ID.set(run_id)
                try:
                    await self._execute(run_id)
                finally:
                    CURRENT_RUN_ID.reset(token)
        except asyncio.CancelledError:
            current = self.store.get_run(run_id)
            if current and current["status"] not in TERMINAL_STATUSES:
                if self._shutting_down:
                    message, code, status = "服务正在关闭，任务已中断，请重试", "server_shutdown", "interrupted"
                else:
                    message, code, status = "生成已取消", "canceled", "canceled"
                try:
                    self.store.append_event(run_id, {"step": "error" if status == "interrupted" else "canceled", "message": message, "code": code})
                    self.store.update_run(
                        run_id, status=status, error_code=code, error_message=message, ended_at=utcnow()
                    )
                except Exception:  # pragma: no cover - best-effort persistence during shutdown
                    logger.exception("Failed to persist cancellation for run %s", run_id)
        except Exception as exc:  # unexpected failure outside the pipeline generator
            message = str(exc) or "生成失败"
            logger.exception("Run %s crashed: %s", run_id, message)
            try:
                self.store.append_event(run_id, {"step": "error", "message": message, "code": classify_error(message)})
                self.store.update_run(
                    run_id, status="failed", error_code=classify_error(message),
                    error_message=message, ended_at=utcnow(),
                )
            except Exception:
                logger.exception("Failed to persist run failure for %s", run_id)
        finally:
            self._cancel_requested.discard(run_id)

    async def cancel(self, run_id: str) -> Optional[dict[str, Any]]:
        run = self.store.get_run(run_id)
        if run is None:
            return None
        if run["status"] in TERMINAL_STATUSES:
            return run
        self._cancel_requested.add(run_id)
        task = self._tasks.get(run_id)
        if task and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            except Exception:
                logger.exception("Error while cancelling run %s", run_id)
        else:
            now = utcnow()
            self.store.append_event(run_id, {"step": "canceled", "message": "生成已取消", "code": "canceled"})
            self.store.update_run(
                run_id, status="canceled", error_code="canceled",
                error_message="生成已取消", ended_at=now,
            )
        return self.store.get_run(run_id)

    def retry(self, run_id: str) -> tuple[Optional[dict[str, Any]], bool]:
        previous = self.store.get_run(run_id)
        if previous is None:
            return None, False
        return self.create_run(
            previous["payload"], idempotency_key=None, retry_of=run_id, client_id=previous.get("client_id")
        )

    def recover_interrupted(self) -> int:
        return self.store.recover_interrupted()

    async def shutdown(self) -> None:
        self._shutting_down = True
        tasks = [task for task in self._tasks.values() if not task.done()]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._shutting_down = False


_manager: Optional[RunManager] = None


def get_run_manager() -> RunManager:
    global _manager
    if _manager is None:
        db_path = os.environ.get("LABCANVAS_RUNS_DB") or str(Path(DATA_DIR) / "runs.db")
        _manager = RunManager(RunStore(db_path))
    return _manager


def reset_run_manager_for_tests() -> None:
    global _manager
    _manager = None
