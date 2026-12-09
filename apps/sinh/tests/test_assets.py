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

"""Kiểm tra URL mới của cả module graph khi một phần giao diện đổi."""

import pathlib
import shutil
import sys
import tempfile
import unittest

APP = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP))
import build_assets


class Assets(unittest.TestCase):
    def fixture(self, root):
        public = pathlib.Path(root) / "public"
        shutil.copytree(APP / "public", public)
        (public / "lib").mkdir(exist_ok=True)
        (public / "lib/oidc-client-ts.min.js").write_text("/* vendor */")
        return public

    def test_version_covers_styles_translations_and_relative_imports(self):
        with tempfile.TemporaryDirectory() as tmp:
            public = self.fixture(tmp)
            version = build_assets.build(public)
            built = public / "assets" / version
            html = (public / "index.html").read_text()
            for name in ("app.js", "style.css", "favicon.svg", "lib/oidc-client-ts.min.js"):
                self.assertIn(f'"/sinh/assets/{version}/{name}"', html)
            self.assertIn("'./i18n.js'", (built / "app.js").read_text())
            self.assertEqual((built / "i18n.js").read_bytes(), (public / "i18n.js").read_bytes())
            self.assertEqual((built / "auth.js").read_bytes(), (public / "auth.js").read_bytes())
            self.assertIn("'/sinh/config.json'", (built / "auth.js").read_text())
            self.assertTrue((public / "style.css").is_file())

    def test_changed_dependency_invalidates_entire_graph(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b, tempfile.TemporaryDirectory() as c:
            first, same, changed = self.fixture(a), self.fixture(b), self.fixture(c)
            with (changed / "i18n.js").open("a") as f:
                f.write("\n/* changed translation */\n")
            v = build_assets.build(first)
            self.assertEqual(v, build_assets.build(same))
            self.assertNotEqual(v, build_assets.build(changed))
