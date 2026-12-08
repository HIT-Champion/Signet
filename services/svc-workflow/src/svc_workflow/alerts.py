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

Tắt tạm theo đơn vị (#660): Action ``alertMutes``, ``muteAlert``, ``unmuteAlert`` (``/actions/alerts/{name}``), chỉ
quản trị đơn vị. Đơn vị tắt một cảnh báo (tên luật) 1–168 giờ thì ``deliver`` bỏ đơn vị đó khi gửi cảnh báo ấy; đơn vị
khác, người vận hành và Alertmanager không bị ảnh hưởng. Dòng nằm ở bảng ``core.alert_mutes`` (mỗi đơn vị một dòng cho
mỗi cảnh báo, tắt lại thì ghi đè), chỉ svc-workflow ghi; dòng sổ kiểm toán ``alert.muted``, ``alert.unmuted`` (entity
``core.alert_mutes``) ghi cùng một mutation nên cùng giao dịch: không có dòng tắt nào thiếu sổ. Hai cảnh báo về chính
đường gửi (``UNMUTABLE``) không tắt được. Danh sách cảnh báo đang bật để chọn đọc từ API v2 của Alertmanager (mạng
``alerts``), chỉ đọc; tắt cho cả bản cài là việc của người vận hành bằng ``amtool`` (docs/van-hanh.md).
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

# người nhận quản trị đơn vị đã chọn và cảnh báo đơn vị đang tắt (#660), trong đơn vị của phiên
RECIPIENTS = """
query AlertRecipients($now: timestamptz!) {
  core_alert_recipients { user_id }
  core_alert_mutes(where: {ends_at: {_gt: $now}}) { alertname }
}"""

# --- tắt tạm theo đơn vị (#660) ---
# tên luật như trong canh-bao.yml (GatewayMetricsDown…)
ALERTNAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,99}")
# cảnh báo về chính đường gửi: đơn vị tắt thì không còn biết chuông, email của mình hỏng (CHECK trong migration
# 1792281605500 cũng chặn)
UNMUTABLE = frozenset({"AlertDeliveryFailing", "AlertmanagerDown"})
MAX_HOURS = 168             # tắt lâu nhất 7 ngày: lâu hơn là sửa luật qua PR (docs/van-hanh.md mục Cảnh báo)
MAX_REASON = 300
MUTE_ENTITY = "core.alert_mutes"

MUTES = """
query AlertMutes($now: timestamptz!) {
  core_alert_mutes(where: {ends_at: {_gt: $now}}, order_by: {ends_at: asc}) {
    alertname ends_at reason created_by created_at
  }
}"""

# dòng tắt và dòng sổ trong một mutation: Hasura chạy chung một giao dịch
MUTE = """
mutation TatCanhBao($m: core_alert_mutes_insert_input!, $e: core_audit_log_insert_input!) {
  insert_core_alert_mutes_one(object: $m, on_conflict: {constraint: alert_mutes_pkey,
                                                        update_columns: [ends_at, reason, created_by, created_at]}) {
    alertname
  }
  insert_core_audit_log(objects: [$e]) { affected_rows }
}"""

UNMUTE = """
mutation BatLaiCanhBao($a: String!, $e: core_audit_log_insert_input!) {
  delete_core_alert_mutes(where: {alertname: {_eq: $a}}) { affected_rows }
  insert_core_audit_log(objects: [$e]) { affected_rows }
}"""

MUTES_DOC = action_doc({
    "200": {"description": "AlertMutes: cảnh báo đơn vị đang tắt, cảnh báo Alertmanager đang giữ tắt được "
                           "(db/metadata/actions.graphql)"},
    "400": error_doc("Sai định dạng Action, tên cảnh báo, số giờ (1–168) hay lý do (1–300 ký tự); not_mutable: "
                     "cảnh báo về đường gửi"),
    "401": error_doc("Thiếu hoặc sai X-Moc-Action-Secret: không phải Hasura gọi"),
    "403": error_doc("Không phải quản trị đơn vị"),
    "404": error_doc("Đơn vị không tắt cảnh báo này, hoặc đã hết hạn"),
    "500": error_doc("Lỗi không mong đợi; câu trả về có mã yêu cầu để tra nhật ký"),
    "503": error_doc("Chưa ghi được CSDL (dòng tắt cùng sổ kiểm toán), thử lại sau"),
})


class BadAlert(ValueError):
    """Thân không phải webhook của Alertmanager."""


class MuteError(Exception):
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


def parse_mute(payload: Any) -> tuple[str, int, str]:
    """Đối số của muteAlert → (tên cảnh báo, số giờ, lý do đã làm sạch); sai thì MuteError 400."""
    payload = payload if isinstance(payload, dict) else {}
    alertname, hours, reason = payload.get("alertname"), payload.get("hours"), payload.get("reason")
    if not (isinstance(alertname, str) and ALERTNAME.fullmatch(alertname)):
        raise MuteError(400, "bad_request", "Tên cảnh báo sai dạng: chữ, số, dấu gạch dưới, vd ComponentDown")
    if alertname in UNMUTABLE:
        raise MuteError(400, "not_mutable", "Cảnh báo về đường gửi cảnh báo không tắt được")
    if not (type(hours) is int and 1 <= hours <= MAX_HOURS):
        raise MuteError(400, "bad_request", f"Số giờ tắt phải từ 1 tới {MAX_HOURS}")
    reason = _text(reason, MAX_REASON + 1) if isinstance(reason, str) else ""
    if not reason or len(reason) > MAX_REASON:
        raise MuteError(400, "bad_request", f"Cần lý do tắt, tối đa {MAX_REASON} ký tự")
    return alertname, hours, reason


@dataclass
class OpsAlerts:
    """Route nhận cảnh báo của Alertmanager và Action tắt tạm theo đơn vị, gắn vào app theo khuôn ``parts.Part``; không
    có việc nền."""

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
        """Ghi thông báo cho người nhận của từng đơn vị, trừ cảnh báo đơn vị đang tắt → số thông báo vừa ghi (bỏ
        khóa đã có)."""
        sent = 0
        for tenant in (await self.hasura.as_system(TENANTS))["core_tenants"]:
            actor = Actor(ACTOR, uuid.UUID(tenant["id"]), "service", None)
            people = await self.notifier.people(actor)
            mine = await self.hasura.as_service(actor, RECIPIENTS, {"now": datetime.now(UTC).isoformat()})
            chosen = {r["user_id"] for r in mine["core_alert_recipients"]}
            muted = {r["alertname"] for r in mine["core_alert_mutes"]}
            # người đã chọn mà nay đã khóa tài khoản thì bỏ; không còn ai thì về mặc định, cảnh báo không rơi mất
            targets = (chosen & people.keys()) or people.with_role(ROLE)
            for key, data in alerts:
                if data["alert"] not in muted or data["alert"] in UNMUTABLE:
                    sent += len(await self.notifier.send(actor, targets, KIND, key, None, data))
        return sent

    # --- tắt tạm theo đơn vị (#660) ----------------------------------------------------------------------------------

    async def held(self) -> list[dict[str, str]]:
        """Cảnh báo Alertmanager đang giữ mà đơn vị tắt được, mỗi tên luật một dòng; chưa gọi được thì rỗng (chỉ là
        gợi ý, tắt theo đơn vị không cần Alertmanager)."""
        try:
            r = await self.alertmanager.get("/api/v2/alerts")
            alerts = r.json() if r.is_success else []
        except (httpx2.HTTPError, ValueError):
            alerts = []
        names: dict[str, str] = {}
        for alert in alerts if isinstance(alerts, list) else []:
            name = (alert.get("labels") or {}).get("alertname") if isinstance(alert, dict) else None
            if isinstance(name, str) and ALERTNAME.fullmatch(name) and name not in UNMUTABLE and name not in names:
                names[name] = _text((alert.get("annotations") or {}).get("summary") or name, 300)
        return [{"alertname": n, "summary": names[n]} for n in sorted(names)]

    async def mutes(self, actor: Actor) -> list[dict[str, Any]]:
        now = datetime.now(UTC).isoformat()
        return (await self.hasura.as_service(actor, MUTES, {"now": now}))["core_alert_mutes"]

    @staticmethod
    def _audit(actor: Actor, action: str, alertname: str, diff: dict[str, Any]) -> dict[str, Any]:
        return {"actor_id": actor.user_id, "actor_kind": "user", "request_id": actor.request_id or None,
                "action": action, "entity": MUTE_ENTITY, "entity_id": alertname, "diff": diff}

    async def mute(self, actor: Actor, payload: Any) -> None:
        alertname, hours, reason = parse_mute(payload)
        now = datetime.now(UTC)
        ends = (now + timedelta(hours=hours)).isoformat()
        row = {"alertname": alertname, "ends_at": ends, "reason": reason, "created_by": actor.user_id,
               "created_at": now.isoformat()}
        audit = self._audit(actor, "alert.muted", alertname,
                            {"alertname": alertname, "hours": hours, "ends_at": ends, "reason": reason})
        await self.hasura.as_service(actor, MUTE, {"m": row, "e": audit})
        log.info(json.dumps({"event": "ops.alert.muted", "alert": alertname, "hours": hours, "user_id": actor.user_id,
                             "tenant_id": str(actor.tenant_id), "request_id": actor.request_id}))

    async def unmute(self, actor: Actor, alertname: Any) -> None:
        if not (isinstance(alertname, str) and ALERTNAME.fullmatch(alertname)):
            raise MuteError(400, "bad_request", "Tên cảnh báo sai dạng")
        found = next((m for m in await self.mutes(actor) if m["alertname"] == alertname), None)
        if found is None:
            raise MuteError(404, "not_found", "Đơn vị không tắt cảnh báo này, hoặc đã hết hạn")
        audit = self._audit(actor, "alert.unmuted", alertname, {"alertname": alertname, "ends_at": found["ends_at"]})
        await self.hasura.as_service(actor, UNMUTE, {"a": alertname, "e": audit})
        log.info(json.dumps({"event": "ops.alert.unmuted", "alert": alertname, "user_id": actor.user_id,
                             "tenant_id": str(actor.tenant_id), "request_id": actor.request_id}))

    def install(self, app: FastAPI) -> None:
        @app.post("/ops/alerts", status_code=204,
                  summary="Nhận cảnh báo của Alertmanager → thông báo ops.alert cho quản trị đơn vị (F3.13)",
                  description="Chỉ Alertmanager gọi (receiver webhook trong platform/monitoring/alertmanager.yml), kèm "
                              "Authorization: Bearer MOC_ALERT_TOKEN. Thân là webhook phiên bản 4 của Alertmanager; "
                              "mỗi cảnh báo firing/resolved thành một thông báo cho người nhận của mọi đơn vị (mặc "
                              "định quản trị đơn vị), trừ đơn vị đang tắt cảnh báo đó; gửi lại không sinh thông báo "
                              "thứ hai.",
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
                  summary="Tắt tạm cảnh báo vận hành cho riêng đơn vị (quản trị đơn vị, #660): alertMutes, "
                          "muteAlert, unmuteAlert",
                  openapi_extra=MUTES_DOC)
        async def mutes_action(name: str, request: Request) -> JSONResponse:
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
                if name == "muteAlert":
                    await self.mute(actor, payload)
                elif name == "unmuteAlert":
                    await self.unmute(actor, payload.get("alertname") if isinstance(payload, dict) else None)
                elif name != "alertMutes":
                    return action_error(400, "bad_request", "Không có Action này")
                return JSONResponse({"mutes": await self.mutes(actor), "alerts": await self.held()})
            except MuteError as exc:
                return action_error(exc.status, exc.code, exc.message)
            except HasuraError as exc:
                log.warning(json.dumps({"event": "ops.alert.mute_failed", "action": name, "code": exc.code,
                                        "request_id": actor.request_id}))
                return action_error(503, "unavailable", "Chưa gọi được CSDL, thử lại sau")
            except Exception:  # noqa: BLE001 — không để lộ chi tiết nội bộ cho client
                log.exception(json.dumps({"event": "ops.alert.mute_failed", "action": name,
                                          "request_id": actor.request_id}))
                return action_error(500, "internal",
                                    "Lỗi không mong đợi; đã ghi nhật ký với mã " + (actor.request_id or "?"))
