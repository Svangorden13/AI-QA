import base64
import json
import os
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from .base_polled_prompt_wrapper import BasePolledPromptWrapper


class HypervisorWrapper(BasePolledPromptWrapper, provider_name="hypervisor"):
    """Single-turn prompt/response adapter over /api/hypervisor/threads."""

    ACTIVE_STATUSES = {"running", "pending", "queued", "in_progress", ""}
    ERROR_STATUSES = {"error", "failed", "failure"}

    def __init__(
        self,
        base_url: Optional[str] = None,
        assistant: Optional[str] = None,
        model: Optional[str] = None,
        effort: Optional[str] = None,
        workdir: Optional[str] = None,
        persona: Optional[str] = None,
        project_id: Optional[str] = None,
        auth_token: Optional[str] = None,
        basic_auth: Optional[Tuple[str, str]] = None,
        host_header: Optional[str] = None,
        timeout: float = 120.0,
        poll_interval: float = 0.5,
        max_poll_attempts: Optional[int] = None,
    ) -> None:
        super().__init__(
            timeout=timeout,
            poll_interval=poll_interval,
            max_poll_attempts=max_poll_attempts,
        )
        self.base_url = (base_url or os.getenv("HYPERVISOR_URL") or "http://127.0.0.1:8080").rstrip("/")
        self.assistant = assistant
        self.model = model
        self.effort = effort
        self.workdir = workdir
        self.persona = persona
        self.project_id = project_id
        self.auth_token = auth_token or os.getenv("HYPERVISOR_TOKEN")

        if basic_auth is not None:
            self.basic_auth: Optional[Tuple[str, str]] = basic_auth
        else:
            env_user = os.getenv("HYPERVISOR_BASIC_USER")
            env_pass = os.getenv("HYPERVISOR_BASIC_PASS")
            self.basic_auth = (env_user, env_pass) if (env_user is not None and env_pass is not None) else None

        self.host_header = host_header or os.getenv("HYPERVISOR_HOST")

    def _init_client(self) -> None:
        return None

    def _request_json(
        self,
        method: str,
        path: str,
        payload: Optional[Dict[str, Any]] = None,
        query: Optional[Dict[str, Any]] = None,
        request_timeout: Optional[float] = None,
    ) -> Dict[str, Any]:
        url = f"{self.base_url}{path}"
        if query:
            filtered = {k: v for k, v in query.items() if v is not None}
            if filtered:
                url = f"{url}?{urlencode(filtered)}"

        headers: Dict[str, str] = {"Accept": "application/json"}
        if self.host_header:
            headers["Host"] = self.host_header

        data: Optional[bytes] = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(payload).encode("utf-8")

        if self.auth_token:
            headers["Authorization"] = f"Bearer {self.auth_token}"
        elif self.basic_auth is not None:
            user, password = self.basic_auth
            token = base64.b64encode(f"{user}:{password}".encode("utf-8")).decode("ascii")
            headers["Authorization"] = f"Basic {token}"

        effective_timeout = self.timeout if request_timeout is None else max(0.1, request_timeout)
        req = Request(url=url, data=data, headers=headers, method=method)
        try:
            with urlopen(req, timeout=effective_timeout) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw else {}
        except HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Hypervisor HTTP {exc.code} on {method} {path}: {body}") from exc
        except URLError as exc:
            raise RuntimeError(f"Hypervisor connection error on {method} {path}: {exc.reason}") from exc

    def _send_prompt(
        self,
        user_prompt: str,
        system_prompt: str = "",
        temperature: Optional[float] = None,
        response_mime_type: Optional[str] = None,
        response_format: Optional[str] = None,
        addl_config_args: Optional[Dict[str, Any]] = None,
        request_timeout: Optional[float] = None,
    ) -> Dict[str, Any]:
        effective_message = (
            f"{system_prompt}\n\n{user_prompt}".strip() if system_prompt else user_prompt
        )

        body: Dict[str, Any] = {"message": effective_message}
        for key, val in (
            ("assistant", self.assistant),
            ("model", self.model),
            ("effort", self.effort),
            ("workdir", self.workdir),
            ("persona", self.persona),
            ("project_id", self.project_id),
            ("temperature", temperature),
            ("response_mime_type", response_mime_type),
            ("response_format", response_format),
        ):
            if val is not None:
                body[key] = val

        if addl_config_args:
            for key, val in addl_config_args.items():
                if val is not None:
                    body[key] = val

        resp = self._request_json(
            "POST",
            "/api/hypervisor/threads",
            payload=body,
            request_timeout=request_timeout,
        )
        thread = resp.get("thread") or resp
        thread_id = thread.get("id")
        if not thread_id:
            raise RuntimeError(f"Hypervisor createThread response missing thread id: {resp}")

        return {"thread_id": thread_id}

    @staticmethod
    def _extract_single_response_text(raw_text: str) -> str:
        text = raw_text.strip()
        if not text:
            return ""

        for line in text.splitlines():
            candidate = line.strip()
            if not candidate:
                continue
            try:
                parsed = json.loads(candidate)
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, dict) and "response" in parsed:
                return str(parsed["response"]).strip()

        try:
            parsed = json.loads(text)
            if isinstance(parsed, dict) and "response" in parsed:
                return str(parsed["response"]).strip()
            if isinstance(parsed, list) and parsed and isinstance(parsed[0], dict) and "response" in parsed[0]:
                return str(parsed[0]["response"]).strip()
        except json.JSONDecodeError:
            pass

        return text

    @classmethod
    def _extract_error_detail(cls, thread: Dict[str, Any], events: List[Dict[str, Any]]) -> str:
        for field in ("error", "error_message", "last_error", "message", "reason"):
            val = thread.get(field)
            if isinstance(val, str) and val.strip():
                return val.strip()
            if isinstance(val, dict):
                msg = val.get("message") or val.get("error") or val.get("detail")
                if isinstance(msg, str) and msg.strip():
                    return msg.strip()

        sorted_events = sorted(events, key=lambda e: e.get("seq", 0))
        for ev in reversed(sorted_events):
            is_err = bool(ev.get("is_error")) or str(ev.get("type") or "").lower() in ("error", "tool_error")
            if not is_err:
                continue
            for field in ("error", "text", "message", "content", "output"):
                val = ev.get(field)
                if isinstance(val, str) and val.strip():
                    return cls._extract_single_response_text(val)
                if isinstance(val, dict):
                    msg = val.get("message") or val.get("error") or val.get("detail")
                    if isinstance(msg, str) and msg.strip():
                        return msg.strip()

        return ""

    @classmethod
    def _extract_assistant_text(cls, events: List[Dict[str, Any]]) -> str:
        sorted_events = sorted(events, key=lambda e: e.get("seq", 0))
        chunks: List[str] = []

        for ev in sorted_events:
            if ev.get("role") != "assistant" or ev.get("is_error"):
                continue

            ev_type = ev.get("type")
            text = ev.get("text")

            if isinstance(text, str) and text.strip():
                if ev_type != "tool_call":
                    extracted = cls._extract_single_response_text(text)
                    if extracted:
                        chunks.append(extracted)
            elif ev.get("question"):
                q = str(ev["question"]).strip()
                opts = ev.get("options")
                if isinstance(opts, list) and opts:
                    formatted_opts = "\n".join(f"- {o}" for o in opts)
                    chunks.append(f"{q}\n{formatted_opts}".strip())
                else:
                    chunks.append(q)

        if chunks:
            return chunks[-1]

        for ev in reversed(sorted_events):
            if ev.get("role") == "assistant" and not ev.get("is_error"):
                for field in ("text", "content", "output"):
                    val = ev.get(field)
                    if isinstance(val, str) and val.strip():
                        extracted = cls._extract_single_response_text(val)
                        if extracted:
                            return extracted

        return ""

    def _poll_response(
        self,
        job_handle: Dict[str, Any],
        deadline: float,
    ) -> Optional[Dict[str, Any]]:
        thread_id = job_handle["thread_id"]
        encoded_id = quote(str(thread_id), safe="")
        remaining = max(0.1, deadline - time.monotonic())

        detail = self._request_json(
            "GET",
            f"/api/hypervisor/threads/{encoded_id}",
            query={"since": 0},
            request_timeout=remaining,
        )

        thread = detail.get("thread") or {}
        status = (thread.get("status") or "").lower()
        events = detail.get("events") or []

        err_detail = self._extract_error_detail(thread, events)
        if status in self.ERROR_STATUSES or err_detail:
            msg = err_detail or f"ended in {status or 'unknown'} status"
            raise RuntimeError(f"Hypervisor thread '{thread_id}' failed: {msg}")

        if status in self.ACTIVE_STATUSES:
            return None

        assistant_text = self._extract_assistant_text(events)
        if assistant_text:
            model_version = (
                thread.get("model")
                or thread.get("assistant")
                or self.model
                or self.assistant
                or "hypervisor"
            )
            return {
                "text": assistant_text,
                "model_version": model_version,
            }

        # Thread reached a non-active state without assistant text yet; give a few polls
        # in case the final message event lands right after status changes.
        empty_polls = job_handle.get("empty_polls", 0) + 1
        job_handle["empty_polls"] = empty_polls
        if empty_polls < 4:
            return None

        model_version = (
            thread.get("model")
            or thread.get("assistant")
            or self.model
            or self.assistant
            or "hypervisor"
        )
        return {
            "text": "",
            "model_version": model_version,
        }