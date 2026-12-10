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

"""Duyệt dòng của ứng dụng tạo từ mô tả trên động cơ quy trình (#664).

Bảng sinh có mục ``duyet`` (migration 1792281605400_sinh_duyet) chạy quy trình riêng của bảng ``sinh-<bảng>``
(sinh_bpmn.py: tên ứng dụng, nhãn từng bước, nhánh "Đồng ý"/"Từ chối" có sơ đồ), deploy lúc dòng đầu cần duyệt và
deploy lại khi các bước đổi; đọc được chú thích bảng thì vậy, không thì quy trình chung ``sinh-duyet``
(processes/sinh/sinh-duyet.bpmn20.xml). Nhóm ứng viên ``t:<đơn vị>:<vai của bước>``, businessKey
``<đơn vị>:<bảng>:<id dòng>``.

CSDL vẫn là nơi kiểm: trigger moc_duyet đọc vai, người từ token (bước nào vai nào duyệt, người tạo dòng không tự
duyệt, người duyệt không sửa ô khác, dòng đã có kết quả chỉ quản trị đơn vị sửa, xóa). Từ migration
1792281605600_sinh_duyet_quy_trinh, mỗi lần thêm dòng, quyết định một bước, xóa dòng còn chờ, trigger ghi thêm một
dòng vào hàng ``core.sinh_duyet_viec`` trong cùng giao dịch. ``run_once`` đọc hàng theo thứ tự, đưa Flowable theo
CSDL: khởi chạy phiên, hoàn thành việc của bước vừa quyết (người nhận việc là người duyệt), hủy phiên của dòng đã
xóa; việc nào còn chờ thì báo người có vai của bước (trừ người tạo dòng), khóa chống trùng theo dòng và bước. Làm
xong dòng hàng nào thì xóa dòng đó; lỗi (Flowable chưa lên) thì để vòng sau, dòng sau của cùng bản ghi cũng đợi.

Duyệt từ "Việc của tôi" (Action completeTask) hay từ nút của /sinh (``POST /api/workflow/sinh/duyet/<bảng>/<id>``,
token client app-sinh): ghi quyết định qua PostgREST bằng chính token của người duyệt — trigger kiểm như mọi lần ghi
— rồi chạy hàng ngay để việc trong Flowable xong cùng lượt bấm. CSDL trước, Flowable sau: lần ghi trigger từ chối
không chạm tới quy trình; ghi được mà Flowable lỗi thì vòng nền làm nốt. Ai ghi thẳng ``/rest/v1`` cũng qua đúng
trigger đó, quy trình theo sau như vậy.

``GET /api/workflow/sinh/duyet/<bảng>/<id>``: lịch sử duyệt của dòng từ lịch sử Flowable (bước, vai, người, kết quả,
ý kiến, lúc nhận, lúc xong), cho người đọc được dòng đó qua PostgREST (RLS của khung xét).
``GET /api/workflow/sinh/so-do/<bảng>/<id>``: sơ đồ quy trình của dòng (bố cục BPMN của đúng bản đã deploy, bước,
nhánh đã đi, bước đang chờ), cùng điều kiện đọc.
"""

import asyncio
import hashlib
import json
import logging
import re
import uuid
from collections.abc import Coroutine
from typing import Annotated, Any, Self

import httpx2
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .apps.auth import AppUser, AuthError, TokenVerifier
from .app_access import approvers, group
from .config import Settings
from .flowable import FlowableClient, FlowableError, Task
from .hasura import Actor, HasuraClient, HasuraError
from .notify import Notifier, load_people
from .parts import deploy_processes, every
from .sinh_bpmn import build, is_app_key, parse_note, process_key
from .so_do import deployed_layout, with_states

log = logging.getLogger("svc_workflow")

KEY = "sinh-duyet"
APP = "sinh"                              # client app-sinh của /sinh
CHO, DA_DUYET, TU_CHOI = "Chờ duyệt", "Đã duyệt", "Từ chối"
OUTCOMES = {"duyet": True, "tu_choi": False}
DELETED = "dong-da-xoa"                   # deleteReason khi dòng còn chờ bị xóa
SYSTEM = "svc-workflow"
BANG = re.compile(r"[a-z][a-z0-9_]{0,62}")
DONG = re.compile(r"[1-9][0-9]{0,17}")
BATCH = 50
MAX_NOTE = 1000                           # y_kien_duyet varchar(1000)

QUEUE = """
query SinhDuyetHang($n: Int!) {
  core_sinh_duyet_viec(order_by: {id: asc}, limit: $n) {
    id tenant_id bang dong su_kien vai created_by trang_thai buoc_duyet nguoi_duyet y_kien_duyet
  }
}"""
DONE = """
mutation SinhDuyetXong($id: bigint!) { delete_core_sinh_duyet_viec_by_pk(id: $id) { id } }"""
# chú thích bảng (tên ứng dụng, dòng duyet:) không có trong GraphQL; bảng đã qua BANG nên ghép vào câu được
CACHE_LIMIT = 256
NOTE_SQL = "select coalesce(obj_description(to_regclass('{schema}.{bang}'), 'pg_class'), '')"


def _schema(bang: str) -> str:
    # Mã phần mở rộng Office không chứa hai dấu gạch dưới liên tiếp.
    return "app_" + bang[5:] if bang.startswith("app__") else "sinh"


class SinhDuyetError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.fields: dict[str, str] | None = None     # như WorkflowError, cho action_error của Văn phòng


def is_sinh(key: str) -> bool:
    """Việc, phiên của duyệt dòng sinh: quy trình chung hay quy trình riêng một bảng."""
    return key == KEY or is_app_key(key)


def business_key(tenant: object, bang: str, dong: object) -> str:
    return f"{tenant}:{bang}:{dong}"


def step_of(form_key: str) -> int:
    """Bước của việc theo formKey sinh.buoc1, sinh.buoc2."""
    return int(form_key.rpartition("buoc")[2] or 0)


def outcome(ev: dict[str, Any], step: int) -> str | None:
    """Kết quả CSDL đã ghi cho bước step theo bản chụp của dòng hàng: duyet, tu_choi, hay None khi bước còn chờ."""
    if ev["buoc_duyet"] > step:
        return "duyet"
    if ev["buoc_duyet"] == step and ev["trang_thai"] != CHO:
        return "duyet" if ev["trang_thai"] == DA_DUYET else "tu_choi"
    return None


def decided_here(ev: dict[str, Any], step: int) -> bool:
    """Bản chụp ghi đúng lần quyết định bước step (nguoi_duyet, y_kien_duyet là của bước này): vừa có kết quả ở bước
    này, hoặc vừa duyệt bước này sang bước sau. Bản chụp muộn hơn (bỏ lỡ một dòng hàng) thì không biết ai duyệt."""
    if ev["su_kien"] != "quyet":
        return False
    return (ev["buoc_duyet"] == step and ev["trang_thai"] != CHO) or (ev["buoc_duyet"] == step + 1
                                                                      and ev["trang_thai"] == CHO)


def inbox_entry(task: Task, actor: Actor) -> dict[str, Any] | None:
    """Việc duyệt dòng cho hộp việc của Văn phòng (Action myTasks); việc khác, khác đơn vị, dòng của chính người này
    (trigger không cho tự duyệt) thì None."""
    v = task.variables
    if not is_sinh(task.process_key) or v.get("tenantId") != str(actor.tenant_id) \
            or v.get("initiator") == actor.user_id:
        return None
    return {"id": task.id, "name": task.name, "form_key": task.form_key, "document_id": None,
            "created_at": task.created_at, "due_on": None, "urgency": "normal",
            # /sinh mở bảng theo #; ?dong chỉ để hộp việc hiện số dòng
            "link": f"/sinh/?dong={v.get('dong', '')}#{v.get('bang', '')}"}


def _check_row(bang: str, dong: str) -> None:
    if not BANG.fullmatch(bang) or not DONG.fullmatch(dong):
        raise SinhDuyetError(404, "row_not_found", "Không có dòng này")


class SinhDuyet:
    """Phần duyệt dòng sinh (khuôn parts.Part): luôn bật, không theo cờ Văn phòng."""

    def __init__(self, hasura: HasuraClient, flowable: FlowableClient, notifier: Notifier, rest_url: str,
                 verifier: TokenVerifier | None, *, processes_dir: str = "", interval_s: float = 0,
                 transport: httpx2.AsyncBaseTransport | None = None) -> None:
        self.hasura = hasura
        self.flowable = flowable
        self.notifier = notifier
        self.verifier = verifier
        self.processes_dir = processes_dir
        self.interval_s = interval_s
        self._rest = httpx2.AsyncClient(base_url=rest_url, timeout=10.0, transport=transport)
        self._lock = asyncio.Lock()          # vòng nền và lượt chạy ngay sau một lần duyệt không làm trùng dòng hàng
        self._deployed: dict[str, str] = {}  # bảng → tên deployment đã chắc có trên Flowable
        self._layouts: dict[str, dict[str, Any] | None] = {}   # id định nghĩa → bố cục; định nghĩa không đổi

    @classmethod
    def build(cls, settings: Settings, hasura: HasuraClient, flowable: FlowableClient, notifier: Notifier,
              verifier: TokenVerifier | None) -> Self:
        return cls(hasura, flowable, notifier, settings.rest_url, verifier,
                   processes_dir=f"{settings.processes_dir}/sinh", interval_s=settings.sinh_duyet_interval_s)

    def jobs(self) -> list[Coroutine[Any, Any, None]]:
        jobs = [deploy_processes(self.flowable, self.processes_dir)] if self.processes_dir else []
        if self.interval_s > 0:
            jobs.append(every(self.interval_s, "sinh.duyet.synced", self.run_once))
        return jobs

    async def aclose(self) -> None:
        await self._rest.aclose()

    # --- CSDL → Flowable ------------------------------------------------------------------------------

    async def run_once(self) -> int:
        """Làm các dòng hàng, cũ trước → số dòng đã xong. Khóa quản trị (as_system) vì hàng gồm mọi đơn vị."""
        async with self._lock:
            rows = (await self.hasura.as_system(QUEUE, {"n": BATCH}))["core_sinh_duyet_viec"]
            stuck: set[str] = set()
            done = 0
            for ev in rows:
                key = business_key(ev["tenant_id"], ev["bang"], ev["dong"])
                if key in stuck:          # dòng trước của cùng bản ghi chưa xong: giữ thứ tự
                    continue
                try:
                    await self._sync(ev, key)
                    await self.hasura.as_system(DONE, {"id": ev["id"]})
                except (FlowableError, HasuraError) as exc:
                    stuck.add(key)
                    log.warning(json.dumps({"event": "sinh.duyet.sync_failed", "id": ev["id"], "error": str(exc)[:300]},
                                           ensure_ascii=False))
                    continue
                done += 1
            return done

    async def _find(self, bang: str, key: str) -> str | None:
        """Phiên của dòng: quy trình riêng của bảng trước, rồi quy trình chung (dòng chạy từ trước khi có bản riêng)."""
        return await self.flowable.find_process(process_key(bang), key) or await self.flowable.find_process(KEY, key)

    async def _process_for(self, ev: dict[str, Any]) -> str:
        """Khóa để khởi chạy phiên của dòng: quy trình riêng của bảng, deploy khi chưa có bản đúng tên, các bước hiện
        hành. Không đọc được chú thích bảng thì quy trình chung; Flowable lỗi thì để vòng sau như mọi lỗi Flowable."""
        bang, vai = ev["bang"], [str(v) for v in ev["vai"]]
        if not BANG.fullmatch(bang):
            return KEY
        try:
            rows = await self.hasura.read_sql(NOTE_SQL.format(schema=_schema(bang), bang=bang))
        except HasuraError as exc:
            log.warning(json.dumps({"event": "sinh.duyet.note_failed", "bang": bang, "error": str(exc)[:300]},
                                   ensure_ascii=False))
            return KEY
        name, steps = parse_note(rows[0][0] if rows and rows[0] else "")
        xml = build(bang, name, vai, steps)
        key = process_key(bang)
        deployment = f"{key}@{hashlib.sha256(xml).hexdigest()[:12]}"
        if self._deployed.get(bang) != deployment:
            if await self.flowable.deploy_file(deployment, f"{key}.bpmn20.xml", xml):
                log.info(json.dumps({"event": "sinh.duyet.deployed", "bang": bang, "deployment": deployment}))
            self._deployed[bang] = deployment
        return key

    async def _sync(self, ev: dict[str, Any], key: str) -> None:
        pid = await self._find(ev["bang"], key)
        if ev["su_kien"] == "xoa":
            if pid is not None and await self.flowable.process_tasks(pid):
                await self.flowable.delete_process(pid, DELETED)
            return
        vai = list(ev["vai"])
        if pid is None:
            pid = await self.flowable.start_process(await self._process_for(ev), key, {
                "tenantId": str(ev["tenant_id"]), "bang": ev["bang"], "dong": str(ev["dong"]),
                "initiator": ev.get("created_by") or "", "soBuoc": len(vai),
                **{f"vai{i}": v for i, v in enumerate(vai, 1)},
            })
        for _ in vai:                        # mỗi lượt xong nhiều nhất một bước
            tasks = await self.flowable.process_tasks(pid)
            if not tasks:
                return
            task = tasks[0]
            step = step_of(task.form_key)
            result = outcome(ev, step)
            if result is None:
                users = await approvers(self.hasura, ev['tenant_id'], ev['bang'], step)
                if users is not None:
                    if task.assignee and task.assignee not in users:
                        await self.flowable.claim(task.id,None)
                    await self.flowable.replace_candidate_groups(task.id, [group(ev['tenant_id'], ev['bang'], step)])
                await self._notify(ev, step, vai)
                return
            mine = decided_here(ev, step)
            if mine and ev.get("nguoi_duyet") and task.assignee != ev["nguoi_duyet"]:
                await self.flowable.claim(task.id, ev["nguoi_duyet"])
            await self.flowable.complete(task.id, {f"ketQua{step}": result,
                                                   f"yKien{step}": (ev.get("y_kien_duyet") or "") if mine else ""})

    async def _notify(self, ev: dict[str, Any], step: int, vai: list[str]) -> None:
        actor = Actor(SYSTEM, uuid.UUID(str(ev["tenant_id"])), "service", None)
        people = await load_people(self.hasura, actor)
        users = people.with_role(vai[step - 1]) - {ev.get("created_by")}
        assigned = await approvers(self.hasura, ev['tenant_id'], ev['bang'], step)
        if assigned is not None:
            users = assigned - {ev.get('created_by')}
        await self.notifier.send(actor, users, "sinh.duyet", f"sinh:{ev['bang']}:{ev['dong']}:{step}", None,
                                 {"bang": ev["bang"], "dong": str(ev["dong"]), "buoc": step, "so_buoc": len(vai)})

    # --- duyệt, lịch sử ------------------------------------------------------------------------------------

    async def _call(self, token: str, method: str, bang: str, dong: str, **kwargs: Any) -> list[dict[str, Any]]:
        """Một lời gọi PostgREST bằng token người dùng → các dòng trả về; lỗi của trigger, RLS → SinhDuyetError."""
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/json",
                   "Prefer": "return=representation"}
        if bang.startswith("app__"):
            headers["Accept-Profile" if method == "GET" else "Content-Profile"] = "sinh_tao"
        try:
            r = await self._rest.request(method, f"/{bang}", params={"id": f"eq.{dong}", **kwargs.pop("params", {})},
                                         headers=headers, **kwargs)
        except httpx2.HTTPError as exc:
            raise SinhDuyetError(503, "rest_unavailable", "Chưa gọi được CSDL, thử lại sau") from exc
        try:
            body = r.json()
        except ValueError:
            body = None
        if r.status_code < 300 and isinstance(body, list):
            return body
        message = body.get("message") if isinstance(body, dict) else None
        if r.status_code in (401, 403):
            raise SinhDuyetError(r.status_code, "forbidden", message or "Không có quyền")
        if r.status_code == 404:
            raise SinhDuyetError(404, "row_not_found", "Không có dòng này")
        if 400 <= r.status_code < 500:
            raise SinhDuyetError(400, "rejected", message or "CSDL từ chối")
        raise SinhDuyetError(503, "rest_unavailable", "Chưa gọi được CSDL, thử lại sau")

    async def decide(self, token: str, bang: str, dong: str, approve: bool, note: str = "") -> dict[str, Any]:
        """Ghi quyết định của bước đang chờ bằng token người duyệt, rồi đưa Flowable theo ngay → dòng sau khi ghi.
        Luôn gửi y_kien_duyet (rỗng là null) để ý kiến của bước trước không dính sang bước này."""
        _check_row(bang, dong)
        note = (note or "").strip()
        if len(note) > MAX_NOTE:
            raise SinhDuyetError(400, "note_too_long", f"Ý kiến dài quá {MAX_NOTE} ký tự")
        rows = await self._call(token, "PATCH", bang, dong,
                                json={"trang_thai": DA_DUYET if approve else TU_CHOI, "y_kien_duyet": note or None})
        if not rows:
            raise SinhDuyetError(404, "row_not_found", "Không có dòng này")
        try:
            await self.run_once()
        except HasuraError as exc:      # đã ghi CSDL: vòng nền làm nốt phần Flowable
            log.warning(json.dumps({"event": "sinh.duyet.sync_later", "error": str(exc)[:300]}, ensure_ascii=False))
        return rows[0]

    async def history(self, token: str, tenant: uuid.UUID, bang: str, dong: str) -> list[dict[str, Any]]:
        """Các bước duyệt của dòng, cũ trước. Dòng không đọc được bằng token này (khác đơn vị, không có) → 404."""
        _check_row(bang, dong)
        if not await self._call(token, "GET", bang, dong, params={"select": "id"}):
            raise SinhDuyetError(404, "row_not_found", "Không có dòng này")
        try:
            pid = await self._find(bang, business_key(tenant, bang, dong))
            rows = await self.flowable.historic_tasks({"processInstanceId": pid, "includeProcessVariables": True}) \
                if pid else []
            people = await load_people(self.hasura, Actor(SYSTEM, tenant, "service", None)) if rows else {}
        except (FlowableError, HasuraError) as exc:
            raise SinhDuyetError(503, "workflow_unavailable", "Chưa lấy được lịch sử duyệt, thử lại sau") from exc
        out = []
        for row in sorted(rows, key=lambda r: r.get("startTime") or ""):
            v = {x["name"]: x.get("value") for x in row.get("variables") or []}
            step = step_of(row.get("formKey") or "")
            done = bool(row.get("endTime")) and not row.get("deleteReason")
            person = people.get(row.get("assignee") or "")
            out.append({"buoc": step, "vai": v.get(f"vai{step}"), "nguoi": person.full_name if person else None,
                        "ket_qua": v.get(f"ketQua{step}") if done else None,
                        "y_kien": (v.get(f"yKien{step}") or None) if done else None,
                        "bat_dau": row.get("startTime"), "xong": row.get("endTime")})
        return out

    async def diagram(self, token: str, tenant: uuid.UUID, bang: str, dong: str) -> dict[str, Any]:
        """Sơ đồ phiên của dòng: hình từ BPMN của đúng bản đã deploy, ``state`` từng hình, đường (done, active, "").
        Chưa có phiên (hàng chưa chạy tới) thì ``diagram`` null. Dòng không đọc được bằng token này → 404."""
        _check_row(bang, dong)
        if not await self._call(token, "GET", bang, dong, params={"select": "id"}):
            raise SinhDuyetError(404, "row_not_found", "Không có dòng này")
        try:
            pid = await self._find(bang, business_key(tenant, bang, dong))
            rows = await self.flowable.historic_processes({"processInstanceId": pid}) if pid else []
            definition_id = str(rows[0].get("processDefinitionId") or "") if rows else ""
            if definition_id not in self._layouts:
                if len(self._layouts) >= CACHE_LIMIT:
                    self._layouts.clear()
                self._layouts[definition_id] = await deployed_layout(self.flowable, definition_id)
            found = self._layouts[definition_id]
            activities = await self.flowable.activities(pid) if pid and found else []
        except FlowableError as exc:
            raise SinhDuyetError(503, "workflow_unavailable", "Chưa lấy được sơ đồ quy trình, thử lại sau") from exc
        return {"diagram": with_states(found, activities) if found else None}

    async def complete_task(self, actor: Actor, token: str, task_id: str, outcome_: str,
                            data: dict[str, Any] | None) -> dict[str, Any] | None:
        """Action completeTask với việc duyệt dòng (kết quả duyet | tu_choi, data.y_kien tùy chọn). Kết quả khác thì
        None, Văn phòng tự xử lý; việc không thuộc quy trình này, đơn vị này → 404."""
        if outcome_ not in OUTCOMES:
            return None
        try:
            task = await self.flowable.task(task_id)
        except FlowableError as exc:
            raise SinhDuyetError(503, "workflow_unavailable", "Chưa gọi được động cơ quy trình, thử lại sau") from exc
        if task is None or not is_sinh(task.process_key) or task.variables.get("tenantId") != str(actor.tenant_id):
            raise SinhDuyetError(404, "task_not_found", "Việc không còn — có thể đã có người xử lý")
        if not token:
            raise SinhDuyetError(401, "missing_token", "Thiếu token đăng nhập")
        note = (data or {}).get("y_kien") or ""
        await self.decide(token, str(task.variables.get("bang", "")), str(task.variables.get("dong", "")),
                          OUTCOMES[outcome_], str(note))
        return {"task_id": task_id, "document_id": None}

    # --- route -------------------------------------------------------------------------------------------

    def install(self, app: FastAPI) -> None:
        bearer = HTTPBearer(auto_error=False)
        verifier = self.verifier

        def caller(creds: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]) -> tuple[AppUser, str]:
            if creds is None:
                raise HTTPException(401, {"code": "missing_token", "message": "Thiếu token đăng nhập"},
                                    {"WWW-Authenticate": "Bearer"})
            if verifier is None:
                raise HTTPException(503, {"code": "not_configured",
                                          "message": "Chưa cấu hình kiểm token (MOC_PUBLIC_URL hoặc MOC_OIDC_ISSUER)"})
            try:
                return verifier.verify(creds.credentials, APP), creds.credentials
            except AuthError as exc:
                raise HTTPException(exc.status, {"code": exc.code, "message": exc.message}) from exc

        Caller = Annotated[tuple[AppUser, str], Depends(caller)]
        tags = ["Duyệt dòng của ứng dụng tạo từ mô tả"]
        common = {401: {"description": "Thiếu hoặc sai token, hoặc token không phải của client app-sinh"},
                  404: {"description": "Không có dòng này, hoặc dòng không thuộc đơn vị của người gọi"},
                  503: {"description": "Chưa gọi được CSDL hay động cơ quy trình"}}

        def refused(exc: SinhDuyetError) -> HTTPException:
            return HTTPException(exc.status, {"code": exc.code, "message": exc.message})

        @app.get("/api/workflow/sinh/duyet/{bang}/{dong}", tags=tags, responses=common,
                 summary="Lịch sử duyệt của một dòng: bước, vai, người, kết quả, ý kiến, lúc nhận, lúc xong")
        async def history(bang: str, dong: str, who: Caller) -> list[dict[str, Any]]:
            try:
                return await self.history(who[1], who[0].tenant_id, bang, dong)
            except SinhDuyetError as exc:
                raise refused(exc) from exc

        @app.get("/api/workflow/sinh/so-do/{bang}/{dong}", tags=tags, responses=common,
                 summary="Sơ đồ quy trình duyệt của một dòng: bước đã qua, nhánh đã đi, bước đang chờ")
        async def diagram(bang: str, dong: str, who: Caller) -> dict[str, Any]:
            try:
                return await self.diagram(who[1], who[0].tenant_id, bang, dong)
            except SinhDuyetError as exc:
                raise refused(exc) from exc

        @app.post("/api/workflow/sinh/duyet/{bang}/{dong}", tags=tags,
                  responses={**common, 400: {"description": "Trigger moc_duyet từ chối (vd dòng đã có kết quả)"},
                             403: {"description": "Không phải vai của bước đang chờ, hoặc là người tạo dòng"}},
                  openapi_extra={"requestBody": {"required": True, "content": {"application/json": {"schema": {
                      "type": "object", "required": ["ket_qua"], "properties": {
                          "ket_qua": {"type": "string", "enum": list(OUTCOMES)},
                          "y_kien": {"type": "string", "maxLength": MAX_NOTE}}}}}}},
                  summary="Duyệt hay từ chối bước đang chờ của một dòng; việc trong Flowable xong cùng lượt")
        async def decide(bang: str, dong: str, who: Caller, request: Request) -> dict[str, Any]:
            try:
                body = await request.json()
            except ValueError:
                body = None
            if not isinstance(body, dict) or body.get("ket_qua") not in OUTCOMES \
                    or not isinstance(body.get("y_kien", ""), str):
                raise HTTPException(400, {"code": "bad_request",
                                          "message": 'Thân yêu cầu: {"ket_qua": "duyet" | "tu_choi", "y_kien"?}'})
            try:
                row = await self.decide(who[1], bang, dong, OUTCOMES[body["ket_qua"]], body.get("y_kien") or "")
            except SinhDuyetError as exc:
                raise refused(exc) from exc
            log.info(json.dumps({"event": "sinh.duyet.decided", "bang": bang, "dong": dong,
                                 "ket_qua": body["ket_qua"], "user_id": who[0].user_id}))
            return row
