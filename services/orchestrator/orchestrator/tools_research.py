"""DNS-pinned SSRF-guarded research fetch, Knowledge Lake, and escalation tool handlers."""

from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import json
import logging
import uuid
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse

import httpcore
import httpx

from shared_runtime.pii_guard import redact_pii
from shared_runtime.prompt_guard import check_prompt

from .tools_types import (
    _MAX_FETCH_BYTES,
    _SUPPORT_DELEGATION_ROLES,
    ToolExecutionContext,
    ToolResult,
    is_egress_blocked,
    normalize_agent_role,
    wrap_untrusted_content,
)

LOGGER = logging.getLogger(__name__)


def _agent_tools() -> Any:
    from . import agent_tools as _mod

    return _mod


def _is_non_public_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    # ``not is_global`` is the allow-list form: it also rejects ranges that are
    # neither "private" nor routable, such as CGNAT 100.64.0.0/10, benchmarking
    # and documentation blocks, and IPv4-mapped IPv6 addresses.
    return bool(
        not ip_obj.is_global
        or ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_reserved
        or ip_obj.is_multicast
        or ip_obj.is_unspecified
    )


def _resolve_public_hostname(host: str) -> tuple[bool, str, str | None]:
    facade_socket = _agent_tools().socket
    resolved_ip: str | None = None
    try:
        infos = facade_socket.getaddrinfo(host, None)
    except OSError:
        # Fail closed: if we cannot resolve the host we cannot validate or
        # pin it, and letting the HTTP layer resolve it unchecked would
        # bypass every private-range check above.
        return False, f"Hostname could not be resolved: {host}", None
    for info in infos:
        addr = info[4][0].split("%", 1)[0]
        ip_resolved = ipaddress.ip_address(addr)
        if _is_non_public_ip(ip_resolved):
            return False, f"Hostname resolves to non-public address: {host}", None
        if resolved_ip is None:
            resolved_ip = str(ip_resolved)
    if resolved_ip is None:
        return False, f"Hostname resolved to no addresses: {host}", None
    return True, "", resolved_ip


def _resolve_and_validate_fetch_target(url: str) -> tuple[bool, str, str | None]:
    parsed = urlparse(str(url or "").strip())
    if parsed.scheme.lower() not in {"http", "https"}:
        return False, "Only http:// and https:// URLs are permitted.", None
    host = (parsed.hostname or "").strip().lower()
    if not host:
        return False, "Missing hostname in URL.", None
    if host in {"localhost", "127.0.0.1", "::1"} or host.endswith(".local"):
        return False, f"Loopback or local hostname rejected: {host}", None
    try:
        ip_obj = ipaddress.ip_address(host)
    except ValueError:
        return _resolve_public_hostname(host)
    if _is_non_public_ip(ip_obj):
        return False, f"Private/reserved IP rejected: {host}", None
    return True, "", str(ip_obj)


def _is_safe_fetch_url(url: str) -> tuple[bool, str]:
    safe, reason, _ = _agent_tools()._resolve_and_validate_fetch_target(url)
    return safe, reason


class _PinnedNetworkBackend(httpcore.AsyncNetworkBackend):
    """Connect only to the IP address that passed SSRF validation.

    The HTTP layer would otherwise resolve the hostname a second time, so a
    DNS-rebinding host could pass validation with a public address and then be
    reached at an internal one. Pinning at the socket layer covers http and
    https alike: TLS still uses the original hostname for SNI and certificate
    verification, because httpcore takes ``server_hostname`` from the request
    origin, not from the address it connected to.
    """

    def __init__(self, *, hostname: str, pinned_ip: str) -> None:
        self._hostname = hostname.strip("[]").lower()
        self._pinned_ip = pinned_ip
        self._inner = httpcore.AnyIOBackend()

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Any = None,
    ) -> httpcore.AsyncNetworkStream:
        if host.strip("[]").lower() != self._hostname:
            raise httpcore.ConnectError(f"Refusing unpinned connection to {host}")
        return await self._inner.connect_tcp(
            self._pinned_ip,
            port,
            timeout=timeout,
            local_address=local_address,
            socket_options=socket_options,
        )

    async def connect_unix_socket(
        self,
        path: str,
        timeout: float | None = None,
        socket_options: Any = None,
    ) -> httpcore.AsyncNetworkStream:
        raise httpcore.ConnectError("Unix sockets are not permitted for research.fetch")

    async def sleep(self, seconds: float) -> None:
        await self._inner.sleep(seconds)


class _PinnedTransport(httpx.AsyncHTTPTransport):
    """httpx transport whose connection pool dials only the pinned IP."""

    def __init__(self, *, hostname: str, pinned_ip: str) -> None:
        super().__init__(trust_env=False)
        self.network_backend = _PinnedNetworkBackend(
            hostname=hostname, pinned_ip=pinned_ip
        )
        self._pool = httpcore.AsyncConnectionPool(
            ssl_context=httpx.create_ssl_context(),
            network_backend=self.network_backend,
        )


async def _tool_knowledge_search(
    args: dict[str, Any],
    ctx: ToolExecutionContext,
) -> ToolResult:
    call_id = str(args.get("_call_id") or "")
    query = str(args.get("query") or "").strip()
    language = str(args.get("language") or ctx.target_language or "python").strip().lower()
    top_k = max(1, min(20, int(args.get("top_k") or 5)))
    if not query:
        return ToolResult(call_id, "knowledge.search", "Query is required.", is_error=True)

    hits: list[dict[str, Any]] = []
    if ctx.settings is not None:
        facade = _agent_tools()
        hits = await asyncio.to_thread(
            facade.knowledge_lake.query_documentation,
            settings=ctx.settings,
            language=language,
            concept=query,
            top_k=top_k,
            hybrid=True,
        )
    payload_json = json.dumps(
        {"language": language, "query": query, "results": hits}, indent=2
    )
    return ToolResult(
        call_id,
        "knowledge.search",
        wrap_untrusted_content(
            payload_json,
            source=f"knowledge.search:{language}:{query[:40]}",
            kind="knowledge_lake",
        ),
        output_data={"results": hits},
    )


async def _tool_knowledge_save(
    args: dict[str, Any],
    ctx: ToolExecutionContext,
) -> ToolResult:
    call_id = str(args.get("_call_id") or "")
    title = str(args.get("title") or "").strip()
    content = str(args.get("content") or "").strip()
    source_url = str(args.get("source_url") or "").strip()
    file_ref = str(args.get("file_ref") or "").strip()
    language = str(args.get("language") or ctx.target_language or "python").strip().lower()
    if not title or not content:
        return ToolResult(
            call_id,
            "knowledge.save",
            "Both title and content are required.",
            is_error=True,
        )
    if not source_url and not file_ref:
        return ToolResult(
            call_id,
            "knowledge.save",
            "Knowledge entry requires a provenance reference (source_url or file_ref).",
            is_error=True,
        )

    topic_slug = hashlib.sha256(title.encode("utf-8")).hexdigest()[:12]
    inj = check_prompt(f"{title}\n{content}\n{source_url}\n{file_ref}")
    if inj.is_suspicious and inj.risk_level in {"high", "critical"}:
        LOGGER.warning(
            "knowledge.save blocked suspicious payload (%s) for mission=%s",
            inj.summary,
            ctx.mission_id,
        )
        return ToolResult(
            call_id,
            "knowledge.save",
            f"Knowledge entry rejected by prompt safety guard ({inj.risk_level}: {inj.summary}).",
            is_error=True,
        )

    safe_title, _ = redact_pii(title)
    safe_content, _ = redact_pii(content)
    safe_source_url = redact_pii(source_url)[0] if source_url else ""
    safe_file_ref = redact_pii(file_ref)[0] if file_ref else ""
    project_id = str(getattr(ctx, "project_id", "") or "").strip() or None
    tenant_id = str(getattr(ctx, "tenant_id", "") or "").strip() or None
    saved_at = datetime.now(UTC).isoformat()

    knowledge_id = f"lesson.agent_note.{language}.{(ctx.mission_id or 'agent-session')[:16]}.{topic_slug}"
    payload = {
        "title": safe_title,
        "language": language,
        "source_url": safe_source_url or None,
        "file_ref": safe_file_ref or None,
        "combined_text": f"{safe_title}\n{safe_content}",
        "saved_by": ctx.agent_id,
        "mission_id": ctx.mission_id,
        "project_id": project_id,
        "tenant_id": tenant_id,
        "saved_at": saved_at,
    }
    persisted = False
    if ctx.settings is not None:
        facade = _agent_tools()
        try:
            persisted = bool(
                await asyncio.to_thread(
                    facade.knowledge_lake.index_mission_lesson,
                    settings=ctx.settings,
                    mission_id=ctx.mission_id or "agent-session",
                    category="agent_note",
                    topic=topic_slug,
                    language=language,
                    summary=f"{safe_title}\n{safe_content}",
                    details={
                        "title": safe_title,
                        "source_url": safe_source_url or None,
                        "file_ref": safe_file_ref or None,
                        "saved_by": ctx.agent_id,
                        "saved_at": saved_at,
                    },
                    project_id=project_id,
                    tenant_id=tenant_id,
                )
            )
        except Exception as exc:
            LOGGER.warning("knowledge.save persistence error: %s", exc)
    return ToolResult(
        call_id,
        "knowledge.save",
        json.dumps({"knowledge_id": knowledge_id, "persisted": persisted}, indent=2),
        output_data={
            "knowledge_id": knowledge_id,
            "persisted": persisted,
            "payload": payload,
        },
        is_mutating=True,
    )


async def _read_response_bytes_capped(resp: Any) -> str:
    chunks: list[bytes] = []
    total = 0
    async for chunk in resp.aiter_bytes():
        remaining = _MAX_FETCH_BYTES - total
        if remaining <= 0:
            break
        chunks.append(chunk[:remaining])
        total += min(len(chunk), remaining)
        if total >= _MAX_FETCH_BYTES:
            break
    return b"".join(chunks).decode(resp.encoding or "utf-8", errors="replace")


async def _fetch_via_pinned_http(url: str) -> tuple[int, str, str, str | None]:
    """Return ``(status, content_type, body_text, error_message)``."""
    facade = _agent_tools()
    safe, reason, resolved_ip = facade._resolve_and_validate_fetch_target(url)
    if not safe:
        return 0, "", "", reason
    transport = facade._PinnedTransport(
        hostname=str(urlparse(url).hostname or ""),
        pinned_ip=str(resolved_ip),
    )
    try:
        async with facade.httpx.AsyncClient(
            timeout=10.0,
            follow_redirects=False,
            trust_env=False,
            transport=transport,
        ) as client:
            async with client.stream(
                "GET",
                url,
                headers={"User-Agent": "theFactory-AgentHarness/1.0"},
            ) as resp:
                status = int(resp.status_code)
                ctype = str(resp.headers.get("content-type") or "text/plain")
                text = await _read_response_bytes_capped(resp) if 200 <= status < 300 else ""
                return status, ctype, text, None
    except Exception as exc:
        return 0, "", "", f"Fetch failed for {url}: {exc}"


async def _tool_research_fetch(
    args: dict[str, Any],
    ctx: ToolExecutionContext,
) -> ToolResult:
    call_id = str(args.get("_call_id") or "")
    blocked, block_reason = is_egress_blocked(ctx.data_classification, ctx.settings)
    if blocked:
        return ToolResult(call_id, "research.fetch", block_reason, is_error=True)
    url = str(args.get("url") or "").strip()
    if ctx.fetch_handler is not None:
        status, ctype, text = await ctx.fetch_handler(url)
    else:
        status, ctype, text, err = await _fetch_via_pinned_http(url)
        if err is not None:
            return ToolResult(call_id, "research.fetch", err, is_error=True)

    if 300 <= status < 400:
        return ToolResult(
            call_id,
            "research.fetch",
            f"HTTP {status} redirect refused for {url}",
            is_error=True,
        )
    if status >= 400:
        return ToolResult(
            call_id,
            "research.fetch",
            f"HTTP {status} fetching {url}",
            is_error=True,
        )

    wrapped = wrap_untrusted_content(
        text[:_MAX_FETCH_BYTES], source=url, kind="fetched_web_page"
    )
    return ToolResult(
        call_id,
        "research.fetch",
        wrapped,
        output_data={"url": url, "status": status, "content_type": ctype, "text": wrapped},
    )


async def _tool_ask_pm(
    args: dict[str, Any],
    ctx: ToolExecutionContext,
) -> ToolResult:
    call_id = str(args.get("_call_id") or "")
    question = str(args.get("question") or "").strip()
    if not question:
        return ToolResult(call_id, "ask.pm", "Question cannot be empty.", is_error=True)
    record = {
        "escalation_id": f"esc-{uuid.uuid4().hex[:8]}",
        "from_agent": ctx.agent_id,
        "role": ctx.canonical_role,
        "question": question,
        "recorded_at": datetime.now(UTC).isoformat(),
    }
    ctx.escalations.append(record)
    return ToolResult(
        call_id,
        "ask.pm",
        json.dumps({"recorded": True, "escalation": record}, indent=2),
        output_data=record,
    )


async def _tool_ask_user(
    args: dict[str, Any],
    ctx: ToolExecutionContext,
) -> ToolResult:
    call_id = str(args.get("_call_id") or "")
    question = str(args.get("question") or "").strip()
    if not question:
        return ToolResult(call_id, "ask.user", "Question cannot be empty.", is_error=True)
    record = {
        "question_id": f"usrq-{uuid.uuid4().hex[:8]}",
        "from_agent": ctx.agent_id,
        "question": question,
        "recommended_default": str(args.get("recommended_default") or ""),
        "recorded_at": datetime.now(UTC).isoformat(),
    }
    ctx.user_questions.append(record)
    return ToolResult(
        call_id,
        "ask.user",
        json.dumps({"awaiting_user": True, "question": record}, indent=2),
        output_data=record,
        needs_user_input=True,
    )


async def _tool_delegate(
    args: dict[str, Any],
    ctx: ToolExecutionContext,
) -> ToolResult:
    call_id = str(args.get("_call_id") or "")
    target_role = normalize_agent_role(str(args.get("role") or ""))
    goal = str(args.get("goal") or "").strip()
    if not goal:
        return ToolResult(
            call_id, "delegate", "Delegation goal is required.", is_error=True
        )
    if target_role not in _SUPPORT_DELEGATION_ROLES:
        return ToolResult(
            call_id,
            "delegate",
            (
                f"Role {target_role!r} cannot be spawned via delegate (Decision D1 keeps "
                "single-specialist routing; only support-ring roles are delegatable)."
            ),
            is_error=True,
        )
    if ctx.delegate_handler is None:
        return ToolResult(
            call_id,
            "delegate",
            "Delegation handler is not configured for this activation.",
            is_error=True,
        )
    sub_result = await ctx.delegate_handler(target_role, goal, args)
    return ToolResult(
        call_id,
        "delegate",
        json.dumps(sub_result, indent=2),
        output_data=sub_result,
    )
