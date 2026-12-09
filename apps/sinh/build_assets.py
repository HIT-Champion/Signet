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

"""Đóng gói tài nguyên trình duyệt theo băm nội dung; không đổi API hoặc cấu hình đăng nhập."""

from __future__ import annotations

import hashlib
from pathlib import Path
import shutil
import sys


def build(public: Path) -> str:
    # Một namespace cho toàn bộ module graph: các import tương đối tiếp tục ở cùng phiên bản.
    files = sorted(p for p in public.rglob("*") if p.is_file() and "assets" not in p.relative_to(public).parts)
    digest = hashlib.sha256()
    for path in files:
        name = path.relative_to(public).as_posix().encode()
        data = path.read_bytes()
        digest.update(len(name).to_bytes(8, "big") + name)
        digest.update(len(data).to_bytes(8, "big") + data)
    version = digest.hexdigest()[:20]
    prefix = f"/sinh/assets/{version}/"
    target = public / "assets" / version
    target.mkdir(parents=True, exist_ok=False)
    for path in files:
        if path.name == "index.html" and path.parent == public:
            continue
        dest = target / path.relative_to(public)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dest)
    index = public / "index.html"
    html = index.read_text(encoding="utf-8")
    for path in files:
        rel = path.relative_to(public).as_posix()
        if rel == "index.html":
            continue
        html = html.replace(f'"/sinh/{rel}"', f'"{prefix}{rel}"')
    index.write_text(html, encoding="utf-8", newline="\n")
    # Giữ URL cũ cho tab đã mở; HTML mới chỉ tải các tài nguyên ở namespace mới.
    return version


if __name__ == "__main__":
    print(build(Path(sys.argv[1])))
