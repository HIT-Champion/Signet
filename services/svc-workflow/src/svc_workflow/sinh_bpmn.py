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

"""Quy trình duyệt riêng của từng ứng dụng tạo từ mô tả (#664).

Mỗi bảng có duyệt một quy trình ``sinh-<bảng>`` mang tên ứng dụng: mỗi bước một việc mang nhãn của bước trong đặc
tả ("Trưởng bộ môn duyệt"), sau mỗi bước một gateway rẽ "Từ chối" tới kết thúc "Không duyệt" ngay dưới nó, "Đồng ý"
sang bước sau hay tới kết thúc "Đã duyệt". Có BPMN DI nên Giám sát quy trình và trang /sinh vẽ được sơ đồ, tô đúng
nhánh đã đi. Biến, formKey (sinh.buoc<n>), nhóm ứng viên ``t:<đơn vị>:<vai>`` giống quy trình chung sinh-duyet, nên
phần đồng bộ CSDL → Flowable (sinh_duyet.py) không đổi.

Tên ứng dụng, nhãn bước đọc từ chú thích bảng (sinh_khung.tao_chu_thich): dòng đầu là tên, dòng ``duyet: {…}`` là các
bước ``[{vai, nhan}]``. Số bước, vai theo đối số của trigger moc_duyet (hàng core.sinh_duyet_viec) vì CSDL kiểm theo
đó; nhãn chỉ dùng khi vai của bước khớp.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any
from xml.sax.saxutils import escape, quoteattr

PREFIX = "sinh-"
# Flowable bỏ khóa khỏi id định nghĩa khi "<khóa>:<bản>:<id>" quá 64 ký tự (id có thể là UUID 36 ký tự); khóa không
# mang trong id thì Task.process_key rỗng và việc không còn nhận ra là của quy trình này
MAX_KEY = 22
MAX_NAME = 200
ROLE_STEP = {"manager": "Trưởng bộ phận duyệt", "director": "Lãnh đạo đơn vị duyệt",
             "tenant_admin": "Quản trị đơn vị duyệt"}

# bố cục DI: hàng chính ở y 100 (giữa việc), kết thúc "Không duyệt" ngay dưới gateway của bước
TASK_W, TASK_H, GW, EV = 120, 80, 50, 36
ROW_Y, REJECT_Y = 100, 218
STEP_GAP = 290                       # từ mép trái việc này tới việc sau: việc, đường, gateway, nhánh "Đồng ý"


def process_key(bang: str) -> str:
    key = PREFIX + bang
    return key if len(key) <= MAX_KEY else f"{PREFIX}{bang[:9]}-{hashlib.sha256(bang.encode()).hexdigest()[:7]}"


def is_app_key(key: str) -> bool:
    """Khóa của quy trình riêng một bảng sinh; ứng dụng cắm thêm luôn có dấu chấm (<ứng dụng>.<quy trình>)."""
    return key.startswith(PREFIX) and "." not in key


def parse_note(note: str) -> tuple[str, list[dict[str, Any]]]:
    """Chú thích bảng → (tên ứng dụng, các bước [{vai, nhan}] của dòng ``duyet:``); thiếu thì chuỗi rỗng, []."""
    lines = (note or "").splitlines()
    name = lines[0].strip() if lines else ""
    steps: list[dict[str, Any]] = []
    for line in lines[1:]:
        if line.strip().startswith("duyet:"):
            try:
                buoc = json.loads(line.strip().removeprefix("duyet:")).get("buoc")
            except (ValueError, AttributeError):
                buoc = None
            steps = [b for b in buoc if isinstance(b, dict)] if isinstance(buoc, list) else []
    return name[:MAX_NAME], steps


def step_names(roles: list[str], steps: list[dict[str, Any]]) -> list[str]:
    """Nhãn tiếng Việt của từng bước: nhãn trong đặc tả khi vai khớp, không thì theo vai."""
    out = []
    for i, vai in enumerate(roles):
        spec = steps[i] if i < len(steps) else {}
        nhan = spec.get("nhan")
        vi = nhan.get("vi") if isinstance(nhan, dict) else nhan
        same = spec.get("vai") == vai
        out.append(str(vi).strip()[:MAX_NAME] if same and isinstance(vi, str) and vi.strip()
                   else ROLE_STEP.get(vai, f"Duyệt bước {i + 1}"))
    return out


def build(bang: str, name: str, roles: list[str], steps: list[dict[str, Any]]) -> bytes:
    """BPMN 2.0 có DI của quy trình duyệt riêng bảng ``bang``; ``roles`` là vai từng bước (một bước trở lên)."""
    if not roles:
        raise ValueError("cần ít nhất một bước duyệt")
    key = process_key(bang)
    names = step_names(roles, steps)
    n = len(roles)
    x = [120 + i * STEP_GAP for i in range(n)]              # mép trái việc của từng bước
    end_x = x[-1] + STEP_GAP
    flows: list[str] = []
    shapes: list[str] = []
    edges: list[str] = []

    def shape(el: str, left: float, top: float, w: float, h: float) -> None:
        shapes.append(f'<bpmndi:BPMNShape id="{el}_hinh" bpmnElement="{el}">'
                      f'<omgdc:Bounds x="{left}" y="{top}" width="{w}" height="{h}"/></bpmndi:BPMNShape>')

    def edge(el: str, *points: tuple[float, float]) -> None:
        way = "".join(f'<omgdi:waypoint x="{px}" y="{py}"/>' for px, py in points)
        edges.append(f'<bpmndi:BPMNEdge id="{el}_duong" bpmnElement="{el}">{way}</bpmndi:BPMNEdge>')

    def flow(el: str, src: str, dst: str, label: str = "", cond: str = "") -> None:
        attr = f' name={quoteattr(label)}' if label else ""
        body = (f'<conditionExpression xsi:type="tFormalExpression"><![CDATA[{cond}]]></conditionExpression>'
                if cond else "")
        flows.append(f'<sequenceFlow id="{el}" sourceRef="{src}" targetRef="{dst}"{attr}>{body}</sequenceFlow>')

    nodes = ['<startEvent id="batDau" name="Gửi"/>']
    shape("batDau", 40, ROW_Y - EV / 2, EV, EV)
    flow("vao1", "batDau", "buoc1")
    edge("vao1", (40 + EV, ROW_Y), (x[0], ROW_Y))
    for i in range(1, n + 1):
        left = x[i - 1]
        gw_left = left + TASK_W + 50
        gw_mid = gw_left + GW / 2
        nxt = f"buoc{i + 1}" if i < n else "daDuyet"
        nodes += [
            (f'<userTask id="buoc{i}" name={quoteattr(names[i - 1])} flowable:formKey="sinh.buoc{i}" '
             f'flowable:candidateGroups="t:${{tenantId}}:${{vai{i}}}"/>'),
            f'<exclusiveGateway id="kq{i}" default="dongY{i}"/>',
            f'<endEvent id="khongDuyet{i}" name="Không duyệt"/>',
        ]
        shape(f"buoc{i}", left, ROW_Y - TASK_H / 2, TASK_W, TASK_H)
        shape(f"kq{i}", gw_left, ROW_Y - GW / 2, GW, GW)
        shape(f"khongDuyet{i}", gw_mid - EV / 2, REJECT_Y - EV / 2, EV, EV)
        flow(f"sau{i}", f"buoc{i}", f"kq{i}")
        edge(f"sau{i}", (left + TASK_W, ROW_Y), (gw_left, ROW_Y))
        flow(f"tuChoi{i}", f"kq{i}", f"khongDuyet{i}", "Từ chối", f"${{ketQua{i} == 'tu_choi'}}")
        edge(f"tuChoi{i}", (gw_mid, ROW_Y + GW / 2), (gw_mid, REJECT_Y - EV / 2))
        flow(f"dongY{i}", f"kq{i}", nxt, "Đồng ý")
        edge(f"dongY{i}", (gw_left + GW, ROW_Y), (x[i] if i < n else end_x, ROW_Y))
    nodes.append('<endEvent id="daDuyet" name="Đã duyệt"/>')
    shape("daDuyet", end_x, ROW_Y - EV / 2, EV, EV)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<definitions xmlns="http://www.omg.org/spec/BPMN/20100524/MODEL" xmlns:flowable="http://flowable.org/bpmn"'
        ' xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"'
        ' xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI"'
        ' xmlns:omgdc="http://www.omg.org/spec/DD/20100524/DC" xmlns:omgdi="http://www.omg.org/spec/DD/20100524/DI"'
        ' targetNamespace="https://moc.example/bpmn/sinh">\n'
        f'<process id="{key}" name={quoteattr(name[:MAX_NAME] or bang)} isExecutable="true">\n'
        f'<documentation>{escape(f"Duyệt dòng của bảng sinh.{bang}")}</documentation>\n'
        + "\n".join(nodes + flows)
        + f'\n</process>\n<bpmndi:BPMNDiagram id="soDo"><bpmndi:BPMNPlane id="soDoQuyTrinh" bpmnElement="{key}">\n'
        + "\n".join(shapes + edges)
        + "\n</bpmndi:BPMNPlane></bpmndi:BPMNDiagram>\n</definitions>\n"
    ).encode()
