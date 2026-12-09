# Copyright 2026 Signet Team
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# SPDX-License-Identifier: Apache-2.0
"""Mô hình viết câu trả lời theo đơn vị (#658): quản trị đơn vị đặt API chuẩn OpenAI (endpoint, khóa, mô hình) cho
riêng đơn vị mình; người dùng của đơn vị đó hỏi đáp, tư vấn tạo ứng dụng qua mô hình ấy. Đơn vị chưa đặt dùng mặc
định của máy (``MOC_ASK_*``). Công tắc của người vận hành ``MOC_ASK_UNIT_API``, mặc định tắt.

- **Theo đơn vị.** Cấu hình của đơn vị nào chỉ phục vụ người dùng đơn vị đó; không đơn vị nào đưa được câu hỏi, đoạn
  căn cứ của đơn vị khác tới endpoint mình chọn. Mô hình của đơn vị không trả lời được thì không lùi về mô hình mặc
  định (đơn vị đã chọn nơi nhận chữ của mình): trợ lý trích đoạn như khi không có mô hình.
- **Khóa chỉ ghi.** Không bao giờ trả về trình duyệt. Mã hóa như tệp (sealed.py): khóa dữ liệu do két cấp, AAD gắn
  đơn vị, nên bản mã của đơn vị này không mở được dưới đơn vị khác. CSDL (``core.tenant_ai``) chỉ giữ bản mã.
- **Chặn SSRF.** Chỉ ``https``. Tên được phân giải ở mỗi lần mở kết nối và nối thẳng tới đúng IP vừa kiểm (đổi DNS
  giữa chừng không lọt); IP phải là địa chỉ công khai (không nội bộ, loopback, link-local, ULA, IPv4 nhúng trong IPv6),
  trừ host người vận hành cho phép ở ``MOC_ASK_UNIT_HOSTS``. Không theo chuyển hướng, không dùng proxy của môi
  trường, ``/models`` giới hạn cỡ và thời gian.
- **Dấu vết.** Mỗi lần đổi: một dòng sổ kiểm toán (host, mô hình, có đổi khóa không; không có khóa), chuông cho lãnh
  đạo đơn vị. Không ghi thân phản hồi của endpoint vào nhật ký (lỗi có thể chép lại khóa hay nội dung).
"""

import asyncio
import base64
import contextvars
import ipaddress
import json
import logging
import socket
import time
import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any
from urllib.parse import urlsplit

import httpx2
from fastapi import Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from .assist.ai import AiClient, NullAi, OpenAiChat
from .auth import Principal
from .sealed import Vault, VaultError, seal, unseal

log = logging.getLogger("svc_files")

ROLE = "tenant_admin"
KEY_ID = uuid.UUID("6a5d8f0e-0658-4c1a-9a1e-6b686f61695f")   # AAD cố định của khóa API, cùng tenant_id trong AAD
CACHE_S = 30.0               # đọc lại cấu hình mỗi 30 giây; lưu ở tiến trình này thì xóa đệm ngay
PROBE_S = 60.0               # mô hình của đơn vị báo lỗi: dò lại /models sau chừng này giây
MODELS_MAX_BYTES = 256 * 1024
MODELS_TIMEOUT_S = 8.0
TEST_TIMEOUT_S = 30.0
CLOSE_AFTER_S = 300.0        # client cũ đóng sau chừng này giây: lượt đang dùng nó (dài nhất vài chục giây) xong trước
NAT64 = ipaddress.ip_network("64:ff9b::/96")   # RFC 6052: cổng NAT64 nối tới IPv4 ở 32 bit cuối

GET_ROW = """
query UnitAi($t: uuid!) {
  core_tenant_ai_by_pk(tenant_id: $t) { endpoint model key_wrapped key_sealed updated_by updated_at }
}"""
# Dòng cấu hình và dòng sổ kiểm toán trong cùng một mutation (một giao dịch): sổ ghi lỗi thì thay đổi cũng không vào
SAVE_ROW = """
mutation SaveUnitAi($o: core_tenant_ai_insert_input!, $e: core_audit_log_insert_input!) {
  insert_core_tenant_ai_one(object: $o, on_conflict: {constraint: tenant_ai_pkey,
      update_columns: [endpoint, model, key_wrapped, key_sealed, updated_by, updated_at]}) { updated_at }
  insert_core_audit_log(objects: [$e]) { affected_rows }
}"""
DROP_ROW = """
mutation DropUnitAi($t: uuid!, $e: core_audit_log_insert_input!) {
  delete_core_tenant_ai_by_pk(tenant_id: $t) { tenant_id }
  insert_core_audit_log(objects: [$e]) { affected_rows }
}"""
DIRECTORS = """
query Directors($t: uuid!) {
  core_users(where: {tenant_id: {_eq: $t}, role: {_eq: "director"}, enabled: {_eq: true}}) { id }
}"""
NOTIFY = """
mutation Notify($rows: [core_notifications_insert_input!]!) {
  insert_core_notifications(objects: $rows, on_conflict: {constraint: notifications_once, update_columns: []}) {
    affected_rows
  }
}"""


class EndpointError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def endpoint_host(url: str) -> str:
    """Kiểm dạng endpoint, trả host (chữ thường). Chỉ https, không userinfo, không query/fragment."""
    if not isinstance(url, str) or len(url) > 500 or any(c.isspace() for c in url):
        raise EndpointError(400, "endpoint_invalid", "Endpoint phải là https://máy-chủ/đường-dẫn")
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password or parts.query \
            or parts.fragment:
        raise EndpointError(400, "endpoint_invalid", "Endpoint phải là https://máy-chủ/đường-dẫn")
    try:
        parts.port
    except ValueError:
        raise EndpointError(400, "endpoint_invalid", "Cổng của endpoint không hợp lệ") from None
    return parts.hostname.lower()


def public_ip(text: str) -> bool:
    ip = ipaddress.ip_address(text.split("%", 1)[0])
    if isinstance(ip, ipaddress.IPv6Address):
        ip = ip.ipv4_mapped or ip.sixtofour or (ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF) if ip in NAT64 else ip)
    return ip.is_global and not ip.is_multicast


async def pick_ip(host: str, port: int, allowed: Iterable[str]) -> str:
    """Phân giải ``host``; mọi địa chỉ phải công khai (trừ host được phép). Trả địa chỉ đầu để nối thẳng."""
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError):
        raise EndpointError(502, "endpoint_error", "Không phân giải được tên máy chủ của endpoint") from None
    ips = list(dict.fromkeys(str(info[4][0]) for info in infos))
    if not ips:
        raise EndpointError(502, "endpoint_error", "Không phân giải được tên máy chủ của endpoint")
    if host.lower() not in set(allowed) and not all(public_ip(ip) for ip in ips):
        raise EndpointError(400, "endpoint_blocked", "Endpoint trỏ vào địa chỉ nội bộ: không được phép")
    return ips[0]


class PinnedTransport(httpx2.AsyncBaseTransport):
    """Mỗi yêu cầu: phân giải, kiểm, rồi gửi tới đúng IP đã kiểm. Host và SNI giữ tên gốc (phần mở rộng
    ``sni_hostname`` công khai của httpcore2), nên TLS vẫn kiểm chứng chỉ theo tên. Mỗi transport chỉ phục vụ một host
    (một endpoint, không theo chuyển hướng): kết nối giữ lại trong pool khớp theo IP, không lẫn sang host khác."""

    def __init__(self, allowed: Iterable[str], inner: httpx2.AsyncBaseTransport | None = None) -> None:
        self.allowed = tuple(allowed)
        self.inner = inner or httpx2.AsyncHTTPTransport(trust_env=False)

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        host = request.url.host
        try:
            ip = await pick_ip(host, request.url.port or 443, self.allowed)
        except EndpointError as exc:
            raise httpx2.ConnectError(exc.code, request=request) from None
        request.url = request.url.copy_with(host=ip)
        request.extensions = {**request.extensions, "sni_hostname": host}
        return await self.inner.handle_async_request(request)

    async def aclose(self) -> None:
        await self.inner.aclose()


def pinned_transport(allowed: Iterable[str]) -> httpx2.AsyncBaseTransport:
    return PinnedTransport(allowed)


def client(url: str, key: str, allowed: Iterable[str]) -> httpx2.AsyncClient:
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    return httpx2.AsyncClient(base_url=url, headers=headers, transport=pinned_transport(allowed), trust_env=False,
                              follow_redirects=False, timeout=MODELS_TIMEOUT_S)


def _failed(exc: BaseException) -> EndpointError:
    if isinstance(exc, (TimeoutError, httpx2.TimeoutException)):
        return EndpointError(504, "endpoint_timeout", "Endpoint không trả lời kịp")
    if isinstance(exc, httpx2.ConnectError) and "endpoint_blocked" in str(exc):
        return EndpointError(400, "endpoint_blocked", "Endpoint trỏ vào địa chỉ nội bộ: không được phép")
    return EndpointError(502, "endpoint_error", "Không nối được tới endpoint")


async def list_models(url: str, key: str, allowed: Iterable[str]) -> list[str]:
    """``GET {url}/models`` — tối đa ``MODELS_MAX_BYTES`` byte trong ``MODELS_TIMEOUT_S`` giây; trả tên mô hình."""
    async def fetch() -> tuple[int, bytes]:
        async with client(url, key, allowed) as http, http.stream("GET", "/models") as r:
            body = b""
            async for chunk in r.aiter_bytes():
                body += chunk
                if len(body) > MODELS_MAX_BYTES:
                    raise EndpointError(502, "endpoint_error", "Danh sách mô hình quá lớn")
            return r.status_code, body

    try:
        status, body = await asyncio.wait_for(fetch(), MODELS_TIMEOUT_S)
    except EndpointError:
        raise
    except (TimeoutError, httpx2.HTTPError) as exc:
        raise _failed(exc) from None
    if status in (401, 403):
        raise EndpointError(502, "endpoint_error", f"Endpoint từ chối khóa (HTTP {status})")
    if status != 200:
        raise EndpointError(502, "endpoint_error", f"Endpoint trả HTTP {status}")
    try:
        items = json.loads(body)["data"]
        names = [str(i["id"]) for i in items if isinstance(i, dict) and isinstance(i.get("id"), str)]
    except (ValueError, KeyError, TypeError):
        raise EndpointError(502, "endpoint_error", "Endpoint không trả danh sách mô hình chuẩn OpenAI") from None
    return sorted(dict.fromkeys(n for n in names if 0 < len(n) <= 200))[:500]


TEST_FORMAT = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}


async def try_model(url: str, key: str, model: str, allowed: Iterable[str]) -> dict[str, Any]:
    """Một lượt ``chat/completions`` có ``response_format`` JSON Schema, như trợ lý và tư vấn tạo ứng dụng gọi."""
    chat = OpenAiChat(url, model, key, transport=pinned_transport(allowed), trust_env=False)
    chat._ready = True
    start = time.monotonic()
    try:
        result = await chat.chat([{"role": "user", "content": 'Trả JSON {"ok": true}.'}], format=TEST_FORMAT,
                                 options={"temperature": 0, "num_predict": 20}, timeout_s=TEST_TIMEOUT_S)
    finally:
        await chat.aclose()
    ms = int((time.monotonic() - start) * 1000)
    if result.content is None:
        if result.warning == "model_timeout":
            raise EndpointError(504, "endpoint_timeout", "Mô hình không trả lời kịp")
        raise EndpointError(502, "endpoint_error", "Mô hình không trả lời được (sai khóa, sai tên mô hình, hoặc "
                            "endpoint không nhận response_format JSON Schema)")
    try:
        ok = json.loads(result.content).get("ok") is True
    except (ValueError, AttributeError):
        ok = False
    return {"ok": True, "json_schema": ok, "ms": ms}


@dataclass
class Row:
    endpoint: str
    model: str
    key_wrapped: str | None
    key_sealed: str | None
    updated_by: str
    updated_at: str

    @property
    def host(self) -> str:
        return endpoint_host(self.endpoint)


@dataclass
class _Cached:
    at: float
    row: Row | None
    ai: OpenAiChat | None = None
    probed: float = 0.0


class UnitAi:
    """Cấu hình và client mô hình của từng đơn vị; đọc bằng khóa quản trị Hasura, khóa API mở bằng két."""

    def __init__(self, *, enabled: bool, allowed: Iterable[str], hasura: Any, vault: Vault | None,
                 clock: Callable[[], float] = time.monotonic,
                 transport: Callable[[], httpx2.AsyncBaseTransport] | None = None) -> None:
        self.enabled = enabled
        self.allowed = tuple(h.lower() for h in allowed)
        self.hasura = hasura
        self.vault = vault
        self._clock = clock
        self._transport = transport or (lambda: pinned_transport(self.allowed))
        self._cache: dict[uuid.UUID, _Cached] = {}
        self._closing: set[asyncio.Task[None]] = set()

    async def row(self, tenant_id: uuid.UUID) -> Row | None:
        data = await self.hasura.admin(GET_ROW, {"t": str(tenant_id)})
        got = data.get("core_tenant_ai_by_pk")
        return Row(**got) if got else None

    async def open_key(self, tenant_id: uuid.UUID, row: Row) -> str:
        if not row.key_wrapped or not row.key_sealed:
            return ""
        if self.vault is None:
            raise EndpointError(503, "vault_unavailable", "Két bí mật chưa bật: không mở được khóa đã lưu")
        try:
            dek = await self.vault.unwrap(row.key_wrapped)
        except VaultError:
            raise EndpointError(503, "vault_unavailable", "Két bí mật chưa sẵn sàng") from None
        return unseal(base64.b64decode(row.key_sealed), dek, tenant_id, KEY_ID).decode()

    async def seal_key(self, tenant_id: uuid.UUID, key: str) -> tuple[str, str]:
        if self.vault is None:
            raise EndpointError(503, "vault_unavailable", "Két bí mật chưa bật: không lưu được khóa")
        try:
            dek, wrapped = await self.vault.datakey()
        except VaultError:
            raise EndpointError(503, "vault_unavailable", "Két bí mật chưa sẵn sàng") from None
        return wrapped, base64.b64encode(seal(key.encode(), dek, tenant_id, KEY_ID)).decode()

    def forget(self, tenant_id: uuid.UUID) -> None:
        cached = self._cache.pop(tenant_id, None)
        if cached and cached.ai is not None:
            task = asyncio.get_running_loop().create_task(self._close_later(cached.ai))
            self._closing.add(task)
            task.add_done_callback(self._closing.discard)

    async def _close_later(self, ai: AiClient) -> None:
        """Lượt đang chạy có thể còn giữ client cũ (đã lấy trước khi đổi cấu hình): để nó xong rồi mới đóng."""
        await asyncio.sleep(CLOSE_AFTER_S)
        await ai.aclose()

    async def for_tenant(self, tenant_id: uuid.UUID) -> tuple[AiClient, str] | None:
        """(client, host) mô hình của đơn vị, hoặc None (công tắc tắt, đơn vị chưa đặt): dùng mặc định của máy."""
        if not self.enabled:
            return None
        now = self._clock()
        cached = self._cache.get(tenant_id)
        if cached is None or now - cached.at > CACHE_S:
            row = await self.row(tenant_id)
            if cached is not None and cached.row == row:
                cached.at = now
            else:
                if cached is not None:
                    self.forget(tenant_id)
                ai = None
                if row is not None:
                    key = await self.open_key(tenant_id, row)
                    ai = OpenAiChat(row.endpoint, row.model, key, transport=self._transport(), trust_env=False)
                cached = self._cache[tenant_id] = _Cached(now, row, ai)
        if cached.ai is not None and not cached.ai.chat_available and now - cached.probed > PROBE_S:
            cached.probed = now
            await cached.ai.probe()
        return (cached.ai, cached.row.host) if cached.ai is not None and cached.row is not None else None




# Mô hình của đơn vị cho lượt đang chạy (hỏi đáp, tư vấn tạo ứng dụng): (client, host); None = mặc định của máy
UNIT: contextvars.ContextVar[tuple[AiClient, str | None] | None] = contextvars.ContextVar("unit_ai", default=None)


class ScopedAi:
    """Bọc mô hình mặc định: phần viết (``chat``) theo mô hình của đơn vị nếu lượt này có (``UNIT``); nhúng luôn ở
    mặc định (mỗi chỉ mục Meilisearch chỉ một bộ nhúng). Vòng dò nền chạy trên client mặc định, không ở đây."""

    def __init__(self, default: AiClient, default_host: str | None = None) -> None:
        self.default = default
        self.default_host = default_host

    def _writer(self) -> AiClient:
        unit = UNIT.get()
        return unit[0] if unit is not None else self.default

    @property
    def chat_model(self) -> str | None:
        return self._writer().chat_model

    @property
    def chat_where(self) -> str:
        return self._writer().chat_where

    @property
    def chat_available(self) -> bool:
        return self._writer().chat_available

    @property
    def chat_host(self) -> str | None:
        """Host đã viết câu trả lời (#658): hiện cạnh câu trả lời và ghi vào sổ; None khi mô hình chạy tại chỗ."""
        unit = UNIT.get()
        return unit[1] if unit is not None else self.default_host

    @property
    def embed_model(self) -> str | None:
        return self.default.embed_model

    @property
    def embed_error(self) -> str | None:
        return self.default.embed_error

    @property
    def embed_available(self) -> bool:
        return self.default.embed_available

    async def embed(self, texts: Any, *, query: bool, timeout_s: float) -> list[list[float]] | None:
        return await self.default.embed(texts, query=query, timeout_s=timeout_s)

    async def chat(self, messages: list[dict[str, str]], *, format: dict[str, Any], options: dict[str, Any],
                   timeout_s: float) -> Any:
        return await self._writer().chat(messages, format=format, options=options, timeout_s=timeout_s)

    async def run(self) -> None:
        return None

    async def aclose(self) -> None:
        return None


class unit_scope:
    """Đặt ``UNIT`` cho lượt của một người dùng. Đọc cấu hình lỗi thì lượt chạy không mô hình (không lùi về mặc
    định: đơn vị đã chọn nơi nhận chữ của mình)."""

    def __init__(self, units: UnitAi | None, tenant_id: uuid.UUID) -> None:
        self.units, self.tenant_id = units, tenant_id
        self._token: contextvars.Token[Any] | None = None

    async def __aenter__(self) -> None:
        unit: tuple[AiClient, str | None] | None = None
        if self.units is not None and self.units.enabled:
            try:
                unit = await self.units.for_tenant(self.tenant_id)
            except Exception as exc:  # noqa: BLE001 — két, Hasura lỗi: lượt này không dùng mô hình
                log.warning(json.dumps({"event": "office.assist.unit_ai_failed", "tenant_id": str(self.tenant_id),
                                        "error": type(exc).__name__}, ensure_ascii=False))
                unit = (NullAi(), None)
        self._token = UNIT.set(unit)

    async def __aexit__(self, *exc: object) -> None:
        if self._token is not None:
            UNIT.reset(self._token)


class UnitIn(BaseModel):
    endpoint: str = Field(min_length=9, max_length=500)
    khoa: str | None = Field(default=None, max_length=4000)


class ModelIn(UnitIn):
    model: str = Field(min_length=1, max_length=200)


def _error(exc: EndpointError, endpoint: str | None = None) -> HTTPException:
    # người vận hành thấy vì sao endpoint hỏng mà không cần ảnh màn hình; câu báo là chuỗi cố định, không có khóa
    if endpoint is not None:
        try:
            host: str | None = endpoint_host(endpoint)
        except EndpointError:                                            # chính endpoint sai dạng: không có host
            host = None
        log.warning(json.dumps({"event": "ai.unit_endpoint_failed", "host": host, "code": exc.code,
                                "message": exc.message}, ensure_ascii=False))
    return HTTPException(status_code=exc.status, detail={"code": exc.code, "message": exc.message})


def install(app: FastAPI, *, units: UnitAi, hasura: Any, default_model: Callable[[], str | None],
            principal: Callable[..., Principal]) -> None:
    def admin(who: Principal) -> None:
        if who.role != ROLE:
            raise HTTPException(status_code=403, detail={"code": "forbidden",
                                                         "message": "Chỉ quản trị đơn vị đặt được mô hình AI"})

    def switched_on() -> None:
        if not units.enabled:
            raise _error(EndpointError(409, "unit_api_off", "Máy chủ chưa cho đơn vị tự đặt mô hình AI "
                                       "(MOC_ASK_UNIT_API)"))

    async def key_for(who: Principal, body: UnitIn) -> str:
        """Khóa trong yêu cầu (chuỗi rỗng: endpoint không đòi khóa), hoặc thiếu thì khóa đã lưu — chỉ khi cùng host
        với cấu hình đã lưu: đổi host thì phải nhập lại khóa."""
        host = endpoint_host(body.endpoint)
        if body.khoa is not None:
            return body.khoa.strip()
        row = await units.row(who.tenant_id)
        if row is None or row.host != host:
            raise EndpointError(400, "key_required", "Nhập khóa API cho endpoint này")
        return await units.open_key(who.tenant_id, row)

    def view(row: Row | None) -> dict[str, Any] | None:
        if row is None:
            return None
        return {"endpoint": row.endpoint, "model": row.model, "host": row.host, "co_khoa": bool(row.key_sealed),
                "cap_nhat_luc": row.updated_at, "cap_nhat_boi": row.updated_by}

    @app.get("/api/ai/don-vi", summary="Mô hình AI của đơn vị (#658)",
             description="Chỉ quản trị đơn vị. Không bao giờ trả khóa API, chỉ `co_khoa`.")
    async def get_unit(who: Annotated[Principal, Depends(principal)]) -> dict[str, Any]:
        admin(who)
        row = await units.row(who.tenant_id) if units.enabled else None
        model = default_model()
        return {"bat": units.enabled, "cau_hinh": view(row), "mac_dinh": {"co": model is not None, "model": model}}

    @app.post("/api/ai/don-vi/mo-hinh", summary="Liệt kê mô hình của một endpoint chuẩn OpenAI (#658)")
    async def models(body: UnitIn, who: Annotated[Principal, Depends(principal)]) -> dict[str, Any]:
        admin(who)
        switched_on()
        try:
            return {"mo_hinh": await list_models(body.endpoint, await key_for(who, body), units.allowed)}
        except EndpointError as exc:
            raise _error(exc, body.endpoint) from None

    @app.post("/api/ai/don-vi/thu", summary="Thử một mô hình: một lượt chat có JSON Schema (#658)")
    async def test(body: ModelIn, who: Annotated[Principal, Depends(principal)]) -> dict[str, Any]:
        admin(who)
        switched_on()
        try:
            return await try_model(body.endpoint, await key_for(who, body), body.model, units.allowed)
        except EndpointError as exc:
            raise _error(exc, body.endpoint) from None

    def audit(who: Principal, request: Request, details: dict[str, Any]) -> dict[str, Any]:
        """Dòng sổ ai.unit_changed, ghi cùng mutation với cấu hình (khóa quản trị: đặt tenant_id thẳng)."""
        return {"tenant_id": str(who.tenant_id), "actor_id": who.user_id, "actor_kind": "user",
                "request_id": request.state.request_id, "action": "ai.unit_changed", "entity": "core.tenant_ai",
                "entity_id": str(who.tenant_id), "diff": details}

    async def notify(who: Principal, request: Request, details: dict[str, Any]) -> None:
        rid = request.state.request_id
        try:
            people = await hasura.admin(DIRECTORS, {"t": str(who.tenant_id)})
            stamp = datetime.now(UTC).isoformat()
            rows = [{"tenant_id": str(who.tenant_id), "user_id": p["id"], "kind": "ai.unit_changed",
                     "key": f"ai.unit_changed:{stamp}", "data": {**details, "by": who.display_name or who.user_id}}
                    for p in people.get("core_users") or []]
            if rows:
                await hasura.admin(NOTIFY, {"rows": rows})
        except Exception as exc:  # noqa: BLE001 — chuông lỗi không hủy thay đổi đã vào sổ
            log.warning(json.dumps({"event": "office.ai.unit_notify_failed", "request_id": rid,
                                    "error": type(exc).__name__}, ensure_ascii=False))

    @app.post("/api/ai/don-vi", summary="Lưu mô hình AI của đơn vị (#658)",
              description="Đổi host thì phải nhập khóa mới. Ghi sổ kiểm toán, báo lãnh đạo đơn vị.")
    async def save(body: ModelIn, request: Request, who: Annotated[Principal, Depends(principal)]) -> dict[str, Any]:
        admin(who)
        switched_on()
        try:
            key = await key_for(who, body)
            await list_models(body.endpoint, key, units.allowed)         # endpoint phải trả lời trước khi lưu
            wrapped, sealed = await units.seal_key(who.tenant_id, key) if key else (None, None)
        except EndpointError as exc:
            raise _error(exc, body.endpoint) from None
        details = {"host": endpoint_host(body.endpoint), "model": body.model.strip(),
                   "key_changed": body.khoa is not None}
        await hasura.admin(SAVE_ROW, {"o": {
            "tenant_id": str(who.tenant_id), "endpoint": body.endpoint.rstrip("/"), "model": body.model.strip(),
            "key_wrapped": wrapped, "key_sealed": sealed, "updated_by": who.user_id,
            "updated_at": datetime.now(UTC).isoformat()}, "e": audit(who, request, details)})
        units.forget(who.tenant_id)
        await notify(who, request, details)
        return {"cau_hinh": view(await units.row(who.tenant_id))}

    @app.post("/api/ai/don-vi/xoa", summary="Bỏ mô hình riêng, về mặc định của máy (#658)")
    async def drop(request: Request, who: Annotated[Principal, Depends(principal)]) -> dict[str, Any]:
        admin(who)
        switched_on()
        details = {"host": None, "model": None, "key_changed": True}
        await hasura.admin(DROP_ROW, {"t": str(who.tenant_id), "e": audit(who, request, details)})
        units.forget(who.tenant_id)
        await notify(who, request, details)
        return {"cau_hinh": None}
