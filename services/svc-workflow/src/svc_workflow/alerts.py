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

"""Cảnh báo vận hành ra chuông, email, webhook (F3.13, #284).

Prometheus tính luật cảnh báo (``platform/monitoring/canh-bao.yml``) rồi đẩy cảnh báo đang bật sang Alertmanager.
Alertmanager gom theo tên cảnh báo, chống gửi dồn (``platform/monitoring/alertmanager.yml``) và gọi ``POST /ops/alerts``
ở đây kèm ``Authorization: Bearer <MOC_ALERT_TOKEN>``. Mỗi cảnh báo ``firing`` hay ``resolved`` thành một thông báo
``ops.alert`` ở mọi đơn vị: thành phần dùng chung gián đoạn thì đơn vị nào cũng chịu. Trong mỗi đơn vị, người nhận là
những người quản trị đơn vị đã chọn (bảng ``core.alert_recipients``, #660) còn mở tài khoản; chưa chọn ai thì mọi
quản trị đơn vị (vai trò ``tenant_admin``). Thông báo đi qua ``Notifier`` như mọi thông báo khác, nên email, webhook,
SMS, Zalo dùng lại cấu hình kênh sẵn có (``MOC_NOTIFY_*_KINDS``), không khai bí mật lần thứ hai trong Alertmanager.

Chống trùng: khóa ``ops.alert:<fingerprint>:<startsAt>:<status>``. Alertmanager gửi lại (``repeat_interval``, mất nhật
ký gửi khi khởi động lại) không sinh dòng thứ hai; sự cố bật lại sau khi đã hết có ``startsAt`` mới nên là thông báo
mới. Ghi CSDL lỗi thì trả 503 để Alertmanager gửi lại cả lô.

Thông báo chỉ mang tên cảnh báo, mức, câu tóm tắt của luật và nhãn thành phần, route: không có dữ liệu của người dùng.

Tắt tạm (silence, #660): Action ``alertSilences``, ``silenceAlert``, ``unsilenceAlert`` (``/actions/alerts/{name}``),
chỉ quản trị đơn vị. svc-workflow gọi API v2 của Alertmanager (mạng ``alerts``; svc-files và dịch vụ khác không tới
được). Lệnh tắt của Alertmanager có hiệu lực với cả bản cài, nên mọi quản trị đơn vị thấy mọi lệnh đang có kèm đơn vị
tạo; chỉ đơn vị tạo gỡ được (``createdBy`` = ``signet:<đơn vị>:<người>``), lệnh tạo bằng ``amtool`` chỉ người vận hành
máy chủ gỡ. Tạo, gỡ đều ghi sổ kiểm toán của đơn vị (``alert.silenced``, ``alert.unsilenced``, entity ``ops.silence``):
chưa ghi được sổ thì lệnh vừa tạo bị gỡ ngay.
"""

# Không dùng "from __future__ import annotations": FastAPI cần đọc được kiểu khai báo của route trong install().
import hmac
import json
import logging
import re
import uuid
from collections.abc import Coroutine
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Self

import httpx2
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from .config import Settings
from .hasura import Actor, HasuraClient, HasuraError
from .notify import Notifier
from .parts import action_doc, action_error, error_doc

log = logging.getLogger("svc_workflow")

KIND = "ops.alert"
ACTOR = "svc-workflow"
ROLE = "tenant_admin"
# Alertmanager gửi nhiều nhất max_alerts cảnh báo mỗi lần (alertmanager.yml); thân lớn hơn là không phải nó
MAX_ALERTS = 50
# nhãn của luật cảnh báo (canh-bao.yml) chép vào thông báo; nhãn khác (instance, job…) bỏ
LABELS = ("component", "route")
FINGERPRINT = re.compile(r"[0-9a-f]{1,64}")
TIMESTAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,9})?(Z|[+-]\d{2}:\d{2})")
CONTROL = re.compile(r"[\x00-\x1f\x7f]+")

TENANTS = """
query Tenants { core_tenants(order_by: {code: asc}) { id code } }"""

# người nhận quản trị đơn vị đã chọn (#660), trong đơn vị của phiên
RECIPIENTS = """
query AlertRecipients { core_alert_recipients { user_id } }"""

# --- tắt tạm (#660) ---
# tên luật như trong canh-bao.yml (GatewayMetricsDown…); id lệnh tắt là UUID do Alertmanager cấp
ALERTNAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,99}")
SILENCE_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
OWNER = re.compile(r"signet:([0-9a-f-]{36}):(.{1,200})")
MAX_HOURS = 168             # tắt lâu nhất 7 ngày: lâu hơn là sửa luật qua PR (docs/van-hanh.md mục Cảnh báo)
MAX_COMMENT = 300
SILENCE_ENTITY = "ops.silence"

AUDIT = """
mutation GhiSoTatCanhBao($e: core_audit_log_insert_input!) {
  insert_core_audit_log(objects: [$e]) { affected_rows }
}"""

SILENCES_DOC = action_doc({
    "200": {"description": "AlertSilences: lệnh tắt đang có hiệu lực hoặc chờ, cảnh báo Alertmanager đang giữ "
                           "(db/metadata/actions.graphql)"},
    "400": error_doc("Sai định dạng Action, tên cảnh báo, số giờ (1–168) hay lý do (1–300 ký tự)"),
    "401": error_doc("Thiếu hoặc sai X-Moc-Action-Secret: không phải Hasura gọi"),
    "403": error_doc("Không phải quản trị đơn vị, hoặc lệnh tắt do đơn vị khác, người vận hành máy chủ tạo"),
    "404": error_doc("Không có lệnh tắt này, hoặc lệnh đã hết hạn"),
    "500": error_doc("Lỗi không mong đợi; câu trả về có mã yêu cầu để tra nhật ký"),
    "503": error_doc("Chưa gọi được Alertmanager hoặc chưa ghi được sổ kiểm toán, thử lại sau"),
})


class BadAlert(ValueError):
    """Thân không phải webhook của Alertmanager."""


class SilenceError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def _refuse(status: int, code: str, message: str) -> HTTPException:
    headers = {"WWW-Authenticate": "Bearer"} if status == 401 else None
    return HTTPException(status, {"code": code, "message": message}, headers)


def _text(value: Any, limit: int) -> str:
    """Chữ một dòng, bỏ ký tự điều khiển, cắt ở ``limit`` ký tự."""
    text = " ".join(CONTROL.sub(" ", str(value)).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def parse(body: Any) -> list[tuple[str, dict[str, Any]]]:
    """Thân webhook của Alertmanager (phiên bản 4) → (khóa chống trùng, dữ liệu thông báo) của từng cảnh báo."""
    if not isinstance(body, dict) or not isinstance(body.get("alerts"), list):
        raise BadAlert("thiếu danh sách alerts")
    if not 1 <= len(body["alerts"]) <= MAX_ALERTS:
        raise BadAlert(f"cần 1–{MAX_ALERTS} cảnh báo")
    out: list[tuple[str, dict[str, Any]]] = []
    for alert in body["alerts"]:
        if not isinstance(alert, dict):
            raise BadAlert("cảnh báo không phải đối tượng JSON")
        status, fingerprint, starts = alert.get("status"), alert.get("fingerprint"), alert.get("startsAt")
        labels, annotations = alert.get("labels"), alert.get("annotations") or {}
        if status not in ("firing", "resolved"):
            raise BadAlert("status phải là firing hoặc resolved")
        if not (isinstance(fingerprint, str) and FINGERPRINT.fullmatch(fingerprint)):
            raise BadAlert("fingerprint sai dạng")
        if not (isinstance(starts, str) and TIMESTAMP.fullmatch(starts)):
            raise BadAlert("startsAt sai dạng")
        if not (isinstance(labels, dict) and labels.get("alertname")) or not isinstance(annotations, dict):
            raise BadAlert("thiếu nhãn alertname")
        data: dict[str, Any] = {
            "status": status,
            "alert": _text(labels["alertname"], 100),
            "severity": _text(labels.get("severity") or "", 20),
            "message": _text(annotations.get("summary") or labels["alertname"], 300),
            "starts_at": starts,
        }
        for name in LABELS:
            if labels.get(name):
                data[name] = _text(labels[name], 100)
        ends = alert.get("endsAt")
        if status == "resolved" and isinstance(ends, str) and TIMESTAMP.fullmatch(ends):
            data["ends_at"] = ends
        out.append((f"{KIND}:{fingerprint}:{starts}:{status}", data))
    return out


def parse_silence(payload: Any) -> tuple[str, int, str]:
    """Đối số của silenceAlert → (tên cảnh báo, số giờ, lý do đã làm sạch); sai thì SilenceError 400."""
    payload = payload if isinstance(payload, dict) else {}
    alertname, hours, comment = payload.get("alertname"), payload.get("hours"), payload.get("comment")
    if not (isinstance(alertname, str) and ALERTNAME.fullmatch(alertname)):
        raise SilenceError(400, "bad_request", "Tên cảnh báo sai dạng: chữ, số, dấu gạch dưới, vd ComponentDown")
    if not (type(hours) is int and 1 <= hours <= MAX_HOURS):
        raise SilenceError(400, "bad_request", f"Số giờ tắt phải từ 1 tới {MAX_HOURS}")
    comment = _text(comment, MAX_COMMENT + 1) if isinstance(comment, str) else ""
    if not comment or len(comment) > MAX_COMMENT:
        raise SilenceError(400, "bad_request", f"Cần lý do tắt, tối đa {MAX_COMMENT} ký tự")
    return alertname, hours, comment


def owner(created_by: Any) -> tuple[str | None, str | None]:
    """``createdBy`` của lệnh tắt → (đơn vị, người) khi Signet tạo; lệnh tạo bằng amtool → (None, None)."""
    m = OWNER.fullmatch(created_by) if isinstance(created_by, str) else None
    return (m.group(1), m.group(2)) if m else (None, None)


def silence_row(silence: dict[str, Any], tenant: str, units: dict[str, str]) -> dict[str, Any]:
    """Một lệnh tắt của Alertmanager → AlertSilence cho người gọi ở đơn vị ``tenant``. Người tạo chỉ hiện với chính
    đơn vị đó; đơn vị khác thấy mã đơn vị tạo."""
    matchers = [m for m in silence.get("matchers") or [] if isinstance(m, dict)]
    ops = {(False, True): "=", (False, False): "!=", (True, True): "=~", (True, False): "!~"}
    text = ", ".join(f'{m.get("name")}{ops[bool(m.get("isRegex")), m.get("isEqual", True) is not False]}'
                     f'"{m.get("value")}"' for m in matchers)
    alertname = next((m.get("value") for m in matchers if m.get("name") == "alertname" and not m.get("isRegex")
                      and m.get("isEqual", True) is not False), None)
    unit, user = owner(silence.get("createdBy"))
    mine = unit == tenant
    return {"id": silence.get("id"), "matchers": _text(text, 300),
            "alertname": _text(alertname, 100) if alertname else None,
            "starts_at": silence.get("startsAt"), "ends_at": silence.get("endsAt"),
            "comment": _text(silence.get("comment") or "", MAX_COMMENT), "unit": units.get(unit or ""),
            "created_by": user if mine else None, "mine": mine}


@dataclass
class OpsAlerts:
    """Route nhận cảnh báo của Alertmanager và Action tắt tạm, gắn vào app theo khuôn ``parts.Part``; không có việc
    nền."""

    settings: Settings
    hasura: HasuraClient
    notifier: Notifier
    alertmanager: httpx2.AsyncClient

    @classmethod
    def build(cls, settings: Settings, hasura: HasuraClient, notifier: Notifier) -> Self:
        return cls(settings, hasura, notifier, httpx2.AsyncClient(base_url=settings.alertmanager_url, timeout=10.0))

    def jobs(self) -> list[Coroutine[Any, Any, None]]:
        return []

    async def aclose(self) -> None:
        await self.alertmanager.aclose()

    def check(self, authorization: str) -> bool:
        scheme, _, given = authorization.partition(" ")
        token = self.settings.alert_token
        return bool(token) and scheme.lower() == "bearer" and hmac.compare_digest(given.strip().encode(),
                                                                                  token.encode())

    async def deliver(self, alerts: list[tuple[str, dict[str, Any]]]) -> int:
        """Ghi thông báo cho quản trị của từng đơn vị → số thông báo vừa ghi (bỏ khóa đã có)."""
        sent = 0
        for tenant in (await self.hasura.as_system(TENANTS))["core_tenants"]:
            actor = Actor(ACTOR, uuid.UUID(tenant["id"]), "service", None)
            people = await self.notifier.people(actor)
            chosen = {r["user_id"] for r in (await self.hasura.as_service(actor, RECIPIENTS))["core_alert_recipients"]}
            # người đã chọn mà nay đã khóa tài khoản thì bỏ; không còn ai thì về mặc định, cảnh báo không rơi mất
            targets = (chosen & people.keys()) or people.with_role(ROLE)
            for key, data in alerts:
                sent += len(await self.notifier.send(actor, targets, KIND, key, None, data))
        return sent

    # --- tắt tạm (#660) ----------------------------------------------------------------------------------------------

    async def _am(self, method: str, path: str, **kwargs: Any) -> Any:
        """Gọi API v2 của Alertmanager → JSON (None khi 404); lỗi mạng, mã khác 2xx → SilenceError 503."""
        try:
            r = await self.alertmanager.request(method, path, **kwargs)
        except httpx2.HTTPError as exc:
            raise SilenceError(503, "alertmanager_unavailable", "Chưa gọi được Alertmanager, thử lại sau") from exc
        if r.status_code == 404:
            return None
        if not r.is_success:
            raise SilenceError(503, "alertmanager_unavailable", f"Alertmanager trả HTTP {r.status_code}")
        return r.json() if r.content else None

    async def _audit(self, actor: Actor, action: str, silence_id: str, diff: dict[str, Any]) -> None:
        row = {"actor_id": actor.user_id, "actor_kind": "user", "request_id": actor.request_id or None,
               "action": action, "entity": SILENCE_ENTITY, "entity_id": silence_id, "diff": diff}
        await self.hasura.as_service(actor, AUDIT, {"e": row})

    async def board(self, actor: Actor) -> dict[str, Any]:
        """Lệnh tắt đang có hiệu lực hoặc chờ (mọi đơn vị, hết sớm trước) và tên các cảnh báo Alertmanager đang giữ."""
        silences = await self._am("GET", "/api/v2/silences") or []
        alerts = await self._am("GET", "/api/v2/alerts", params={"silenced": "true", "inhibited": "true"}) or []
        units = {t["id"]: t["code"] for t in (await self.hasura.as_system(TENANTS))["core_tenants"]}
        rows = [silence_row(s, str(actor.tenant_id), units) for s in silences
                if isinstance(s, dict) and (s.get("status") or {}).get("state") in ("active", "pending")]
        names: dict[str, str] = {}
        for alert in alerts:
            name = (alert.get("labels") or {}).get("alertname") if isinstance(alert, dict) else None
            if isinstance(name, str) and ALERTNAME.fullmatch(name) and name not in names:
                names[name] = _text((alert.get("annotations") or {}).get("summary") or name, 300)
        return {"silences": sorted(rows, key=lambda r: str(r["ends_at"])),
                "alerts": [{"alertname": n, "summary": names[n]} for n in sorted(names)]}

    async def silence(self, actor: Actor, payload: Any) -> None:
        alertname, hours, comment = parse_silence(payload)
        now = datetime.now(UTC)
        body = {"matchers": [{"name": "alertname", "value": alertname, "isRegex": False, "isEqual": True}],
                "startsAt": now.isoformat(), "endsAt": (now + timedelta(hours=hours)).isoformat(),
                "createdBy": f"signet:{actor.tenant_id}:{actor.user_id}", "comment": comment}
        sid = (await self._am("POST", "/api/v2/silences", json=body) or {}).get("silenceID")
        if not (isinstance(sid, str) and SILENCE_ID.fullmatch(sid)):
            raise SilenceError(503, "alertmanager_unavailable", "Alertmanager không trả mã lệnh tắt")
        try:
            await self._audit(actor, "alert.silenced", sid, {"alertname": alertname, "hours": hours,
                                                             "ends_at": body["endsAt"], "comment": comment})
        except HasuraError:
            # lệnh tắt không có dòng sổ thì không được có hiệu lực: gỡ ngay; gỡ cũng lỗi thì để lại dấu trong nhật ký
            try:
                await self._am("DELETE", f"/api/v2/silence/{sid}")
            except SilenceError:
                log.error(json.dumps({"event": "ops.silence.unaudited", "silence_id": sid, "alert": alertname,
                                      "tenant_id": str(actor.tenant_id), "request_id": actor.request_id}))
            raise
        log.info(json.dumps({"event": "ops.silence.created", "silence_id": sid, "alert": alertname, "hours": hours,
                             "user_id": actor.user_id, "tenant_id": str(actor.tenant_id),
                             "request_id": actor.request_id}))

    async def unsilence(self, actor: Actor, silence_id: Any) -> None:
        if not (isinstance(silence_id, str) and SILENCE_ID.fullmatch(silence_id)):
            raise SilenceError(400, "bad_request", "Mã lệnh tắt sai dạng")
        found = await self._am("GET", f"/api/v2/silence/{silence_id}")
        if not isinstance(found, dict) or (found.get("status") or {}).get("state") == "expired":
            raise SilenceError(404, "not_found", "Không có lệnh tắt này, hoặc lệnh đã hết hạn")
        if owner(found.get("createdBy"))[0] != str(actor.tenant_id):
            raise SilenceError(403, "not_yours", "Lệnh tắt này do đơn vị khác hoặc người vận hành máy chủ tạo: "
                                                 "chỉ nơi tạo gỡ được")
        await self._am("DELETE", f"/api/v2/silence/{silence_id}")
        row = silence_row(found, str(actor.tenant_id), {})
        try:
            await self._audit(actor, "alert.unsilenced", silence_id, {"alertname": row["alertname"],
                                                                      "ends_at": row["ends_at"]})
        except HasuraError as exc:
            # shortcut: gỡ trước, ghi sổ sau — sổ lỗi thì lệnh đã gỡ chỉ còn dấu trong nhật ký; gỡ làm cảnh báo hiện
            # lại (không giấu gì) nên chấp nhận, cần chặt hơn thì ghi sổ trước khi gỡ
            log.warning(json.dumps({"event": "ops.silence.unaudited", "silence_id": silence_id,
                                    "tenant_id": str(actor.tenant_id), "request_id": actor.request_id}))
            raise SilenceError(503, "unavailable", "Đã gỡ lệnh tắt nhưng chưa ghi được sổ kiểm toán") from exc
        log.info(json.dumps({"event": "ops.silence.removed", "silence_id": silence_id, "user_id": actor.user_id,
                             "tenant_id": str(actor.tenant_id), "request_id": actor.request_id}))

    def install(self, app: FastAPI) -> None:
        @app.post("/ops/alerts", status_code=204,
                  summary="Nhận cảnh báo của Alertmanager → thông báo ops.alert cho quản trị đơn vị (F3.13)",
                  description="Chỉ Alertmanager gọi (receiver webhook trong platform/monitoring/alertmanager.yml), kèm "
                              "Authorization: Bearer MOC_ALERT_TOKEN. Thân là webhook phiên bản 4 của Alertmanager; "
                              "mỗi cảnh báo firing/resolved thành một thông báo cho mọi người dùng vai trò "
                              "tenant_admin, gửi lại không sinh thông báo thứ hai.",
                  responses={400: {"description": "Thân không phải webhook của Alertmanager"},
                             401: {"description": "Thiếu hoặc sai token"},
                             404: {"description": "Chưa đặt MOC_ALERT_TOKEN"},
                             503: {"description": "Chưa ghi được CSDL, Alertmanager sẽ gửi lại"}})
        async def ops_alerts(request: Request) -> Response:
            # Khai trả 204 nên chỉ có một return (204 không thân); lỗi ném ra cho FastAPI như apps/api.py
            if not self.settings.alert_token:
                raise _refuse(404, "not_found", "Chưa bật cảnh báo vận hành (MOC_ALERT_TOKEN)")
            if not self.check(request.headers.get("authorization", "")):
                raise _refuse(401, "unauthorized", "Sai token của Alertmanager")
            try:
                alerts = parse(await request.json())
            except ValueError as exc:       # JSON hỏng (JSONDecodeError là ValueError) hoặc sai dạng
                raise _refuse(400, "bad_request", f"Thân không phải webhook của Alertmanager: {exc}") from exc
            try:
                sent = await self.deliver(alerts)
            except HasuraError as exc:
                log.warning(json.dumps({"event": "ops.alert.failed", "error": str(exc)}, ensure_ascii=False))
                raise _refuse(503, "database_unavailable", "Chưa ghi được thông báo, Alertmanager sẽ gửi lại") from exc
            log.info(json.dumps({"event": "ops.alert.received", "alerts": [d["alert"] for _, d in alerts],
                                 "notifications": sent}, ensure_ascii=False))
            return Response(status_code=204)

        @app.post("/actions/alerts/{name}",
                  summary="Tắt tạm cảnh báo vận hành (quản trị đơn vị, #660): alertSilences, silenceAlert, "
                          "unsilenceAlert",
                  openapi_extra=SILENCES_DOC)
        async def silences_action(name: str, request: Request) -> JSONResponse:
            given = request.headers.get("x-moc-action-secret", "")
            if not hmac.compare_digest(given.encode(), self.settings.action_secret.encode()):
                return action_error(401, "unauthorized", "Chỉ Hasura được gọi")
            try:
                body: dict[str, Any] = await request.json()
                session = {k.lower(): v for k, v in (body.get("session_variables") or {}).items()}
                payload = body.get("input") or {}
                if (body.get("action") or {}).get("name") != name:
                    return action_error(400, "bad_request", "Tên Action không khớp đường dẫn")
                actor = Actor.from_session(session, request.state.request_id)
            except (ValueError, KeyError, TypeError, AttributeError):
                return action_error(400, "bad_request", "Yêu cầu không đúng định dạng Action")
            if actor.role != ROLE:
                return action_error(403, "forbidden", "Chỉ quản trị đơn vị tắt tạm được cảnh báo")
            try:
                if name == "silenceAlert":
                    await self.silence(actor, payload)
                elif name == "unsilenceAlert":
                    await self.unsilence(actor, payload.get("id") if isinstance(payload, dict) else None)
                elif name != "alertSilences":
                    return action_error(400, "bad_request", "Không có Action này")
                return JSONResponse(await self.board(actor))
            except SilenceError as exc:
                return action_error(exc.status, exc.code, exc.message)
            except HasuraError as exc:
                log.warning(json.dumps({"event": "ops.silence.action_failed", "action": name, "code": exc.code,
                                        "request_id": actor.request_id}))
                return action_error(503, "unavailable", "Chưa gọi được CSDL, thử lại sau")
            except Exception:  # noqa: BLE001 — không để lộ chi tiết nội bộ cho client
                log.exception(json.dumps({"event": "ops.silence.action_failed", "action": name,
                                          "request_id": actor.request_id}))
                return action_error(500, "internal",
                                    "Lỗi không mong đợi; đã ghi nhật ký với mã " + (actor.request_id or "?"))
