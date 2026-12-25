#!/usr/bin/env python3
"""Tests for handbook_check.py: each check on a small repository built in a temporary folder."""

from __future__ import annotations

import datetime
import json
import pathlib
import subprocess
import sys
import tempfile
import textwrap
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import handbook_check as hc  # noqa: E402

RULES = json.loads((HERE / "rules.json").read_text())["rules"]
TODAY = datetime.date(2026, 11, 7)
LATER = datetime.date(2027, 6, 1)  # after every enforce_from date in the snapshot

GOOD = {
    ".kokeb/handbook.yml": '---\nhandbook: "1.0"\nkind: driver\nlevel: high\n',
    "driver.yml": "---\nname: abc\nversion: 0.1.0\nbus: [spi]\nmcus: [any]\nperipheral: null\nkb_core_min: null\n",
    "CMakeLists.txt": "add_library(abc INTERFACE)\ntarget_compile_features(abc INTERFACE cxx_std_20)\n",
    "cmake/abc_build_settings.cmake": textwrap.dedent("""\
        set(ABC_TARGET_NAME "abc")
        set(ABC_VERSION_MAJOR 0)
        set(ABC_VERSION_MINOR 1)
        set(ABC_VERSION_PATCH 0)
        """),
    "inc/abc.hpp": textwrap.dedent("""\
        #pragma once
        #include <array>
        #include <cstdint>
        // A comment that says new, delete, throw and virtual is fine.
        namespace abc {
        class Abc {
         public:
          Abc(const Abc&) = delete;
          Abc& operator=(const Abc&) = delete;
          static constexpr std::uint32_t kBig = 1'000'000;
          const char* Name() const noexcept { return "new delete throw"; }
        };
        }  // namespace abc
        """),
    "README.md": "# abc\n", "LICENSE": "MIT\n", "CHANGELOG.md": "# Changelog\n",
}


SHA = "3237f1e07be52f9c68ad9769a01ddc5f57f0ebe2"


def make(files: dict[str, str], links: tuple[str, ...] = ()) -> pathlib.Path:
    root = pathlib.Path(tempfile.mkdtemp())
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "add", "-A"], cwd=root, check=True)
    for link in links:  # a submodule: a gitlink in the index, no checkout needed
        subprocess.run(["git", "update-index", "--add", "--cacheinfo", f"160000,{SHA},{link}"], cwd=root, check=True)
    return root


def run(files: dict[str, str], today=LATER, links: tuple[str, ...] = ()) -> hc.Repo:
    root = make(files, links)
    repo = hc.Repo(root, RULES, today)
    repo.load_declaration()
    tracked = repo.tracked()
    repo.check_root_layout(tracked)
    repo.check_firmware_layout(tracked)
    repo.check_software_layout(tracked)
    repo.check_driver_manifest()
    repo.check_cmake(tracked)
    repo.check_sources(tracked)
    repo.check_tracked(tracked)
    repo.settle()
    return repo


def errors(repo: hc.Repo) -> list[tuple[str, str]]:
    return [(f.rule, f.message) for f in repo.findings if f.severity == "error"]


COMMON = {"README.md": "# x\n", "LICENSE": "MIT\n", "CHANGELOG.md": "# Changelog\n", "CMakeLists.txt": "project(x)\n",
          "CMakePresets.json": "{}\n", "tests/a.cpp": "\n", "docs/a.md": "# a\n", "cmake/a.cmake": "\n",
          "_config/a.yml": "\n", "tools/a.py": "\n"}
HAL = {**COMMON, ".kokeb/handbook.yml": '---\nhandbook: "1.0"\nkind: hal\n', "examples/e.cpp": "\n",
       "firmware/CMakeLists.txt": "\n", "firmware/api/nef/hal/a.hpp": "\n", "firmware/api/nef/hal_service/b.hpp": "\n",
       "firmware/lib/managers/m.hpp": "\n", "firmware/boards/host/h.hpp": "\n"}
HAL_LINKS = ("firmware/kb-core",)
APP = {**COMMON, ".kokeb/handbook.yml": '---\nhandbook: "1.0"\nkind: firmware\n', "version_lock.txt": "x\n",
       "firmware/CMakeLists.txt": "\n", "firmware/app/a.cpp": "\n", "firmware/images/main/m.cpp": "\n",
       "firmware/variants/v1/kb-image.yml": "\n"}
APP_LINKS = ("firmware/hal-nefas",)


def layout(repo: hc.Repo) -> list[tuple[str, str, str]]:
    """(severity, path, message) of the KB-REPO-010 and KB-REPO-011 findings."""
    return [(f.severity, f.path, f.message) for f in repo.findings if f.rule in ("KB-REPO-010", "KB-REPO-011", "KB-REPO-028", "KB-REPO-029", "KB-REPO-030", "KB-REPO-035", "KB-REPO-031")]


class FirmwareLayoutTest(unittest.TestCase):
    def test_good_hal_and_app_are_clean(self):
        self.assertEqual(layout(run(HAL, links=HAL_LINKS)), [])
        self.assertEqual(layout(run(APP, links=APP_LINKS)), [])

    def test_hal_with_only_boards_passes_with_a_warning(self):
        files = {**COMMON, ".kokeb/handbook.yml": HAL[".kokeb/handbook.yml"], "firmware/boards/x/b.hpp": "\n"}
        found = layout(run(files))
        self.assertEqual([s for s, _, _ in found], ["warning"])
        self.assertIn("code arrives", found[0][2])
        self.assertEqual(errors(run(files)), [])

    def test_hal_without_firmware_fails(self):
        files = {k: v for k, v in HAL.items() if not k.startswith("firmware/")}
        self.assertEqual([p for s, p, _ in layout(run(files)) if s == "error"], ["firmware"])

    def test_hal_missing_parts_and_kb_core(self):
        files = {k: v for k, v in HAL.items() if not k.startswith(("firmware/lib/", "firmware/api/nef/hal/"))}
        paths = sorted(p for s, p, _ in layout(run(files, links=())) if s == "error")
        self.assertEqual(paths, ["firmware/api/nef", "firmware/kb-core", "firmware/lib"])

    def test_hal_kb_core_must_be_a_submodule_not_a_folder(self):
        files = {**HAL, "firmware/kb-core/CMakeLists.txt": "\n"}
        self.assertEqual([p for s, p, _ in layout(run(files)) if s == "error"], ["firmware/kb-core"])

    def test_hal_root_refuses_old_source_folders(self):
        bad = {**HAL, "api/x.hpp": "\n", "lib/y.hpp": "\n", "boards/z.hpp": "\n", "app/a.cpp": "\n",
               "images/i": "\n", "variants/v": "\n", "deps/d": "\n", "stray.txt": "\n"}
        paths = sorted(p for s, p, _ in layout(run(bad, links=HAL_LINKS)) if s == "error")
        self.assertEqual(paths, ["api", "app", "boards", "deps", "images", "lib", "stray.txt", "variants"])
        msg = next(m for s, p, m in layout(run(bad, links=HAL_LINKS)) if p == "api")
        self.assertIn("firmware/api/", msg)

    def test_hal_refuses_product_folders_inside_firmware(self):
        bad = {**HAL, "firmware/app/a.cpp": "\n"}
        self.assertEqual([p for s, p, _ in layout(run(bad, links=HAL_LINKS)) if s == "error"], ["firmware/app"])

    def test_app_root_may_hold_version_lock_but_not_examples(self):
        bad = {**APP, "examples/e.cpp": "\n"}
        self.assertEqual([p for s, p, _ in layout(run(bad, links=APP_LINKS))], ["examples"])

    def test_app_refuses_deps_old_folders_and_missing_parts(self):
        bad = {k: v for k, v in APP.items() if not k.startswith("firmware/variants/")}
        bad.update({"deps/hal-nefas/x": "\n", "main/m.cpp": "\n", "platform/p.cpp": "\n", "hal/h.cpp": "\n"})
        paths = sorted(p for s, p, _ in layout(run(bad, links=APP_LINKS)))
        self.assertEqual(paths, ["deps", "firmware/variants", "hal", "main", "platform"])

    def test_app_has_no_own_kb_core_and_needs_the_hal_gitlink(self):
        own = layout(run(APP, links=APP_LINKS + ("firmware/kb-core",)))
        self.assertEqual([p for _, p, _ in own], ["firmware/kb-core"])
        none = layout(run(APP, links=()))
        self.assertEqual([p for _, p, _ in none], ["firmware"])
        old = layout(run(APP, links=("deps/hal-nefas",)))
        self.assertIn("firmware", [p for _, p, _ in old])

    def test_app_refuses_folders_in_firmware_that_belong_to_the_old_layout(self):
        bad = {**APP, "firmware/deps/x": "\n", "firmware/platform/p.cpp": "\n"}
        self.assertEqual(sorted(p for _, p, _ in layout(run(bad, links=APP_LINKS))), ["firmware/deps", "firmware/platform"])

    def test_findings_warn_before_the_enforce_date(self):
        bad = {**HAL, "api/x.hpp": "\n"}
        self.assertEqual({s for s, _, _ in layout(run(bad, today=TODAY, links=HAL_LINKS))}, {"warning"})
        self.assertEqual({s for s, _, _ in layout(run(bad, today=LATER, links=HAL_LINKS))}, {"error"})

    def test_other_kinds_are_not_checked(self):
        files = {**HAL, ".kokeb/handbook.yml": '---\nhandbook: "1.0"\nkind: library\n', "api/x.hpp": "\n"}
        self.assertEqual(layout(run(files)), [])


SOFT = {"README.md": "# x\n", "LICENSE": "MIT\n", "CHANGELOG.md": "# Changelog\n", ".kokeb/handbook.yml": '---\nhandbook: "1.0"\nkind: software\n', "AGENTS.md": "x\n",
        "pyproject.toml": "[project]\n", "src/pkg/a.py": "\n", "tests/t.py": "\n", "docs/d.md": "\n",
        "packaging/p.ps1": "\n", "_config/c.toml": "\n"}


class SoftwareLayoutTest(unittest.TestCase):
    def test_good_software_layout_is_clean(self):
        self.assertEqual(layout(run(SOFT)), [])

    def test_software_refuses_language_folders_and_stray_files_at_the_root(self):
        bad = {**SOFT, "solidworks/a.cs": "\n", "robot_export/b.py": "\n", "notes.txt": "\n", "App.sln": "\n"}
        self.assertEqual(sorted(p for s, p, _ in layout(run(bad)) if s == "error"),
                         ["notes.txt", "robot_export", "solidworks"])

    def test_software_needs_src(self):
        bad = {k: v for k, v in SOFT.items() if not k.startswith("src/")}
        self.assertEqual([p for s, p, _ in layout(run(bad)) if s == "error"], ["src"])

    def test_gateware_layout(self):
        good = {k: v for k, v in SOFT.items() if not k.startswith(("src/", "packaging/", "pyproject"))}
        good.update({".kokeb/handbook.yml": '---\nhandbook: "1.0"\nkind: gateware\n', "src/rtl/top.v": "\n",
                     "src/constraints/pins.csv": "\n"})
        self.assertEqual(layout(run(good)), [])
        bad = {**good, "firmware/a.c": "\n"}
        del bad["src/constraints/pins.csv"]
        self.assertEqual(sorted(p for s, p, _ in layout(run(bad)) if s == "error"), ["firmware", "src/constraints"])

    def test_software_layout_warns_before_its_date(self):
        bad = {**SOFT, "solidworks/a.cs": "\n"}
        self.assertEqual([s for s, _, _ in layout(run(bad, today=TODAY))], ["warning"])

    def test_other_kinds_are_not_checked_for_the_software_layout(self):
        self.assertEqual(layout(run({**SOFT, ".kokeb/handbook.yml": '---\nhandbook: "1.0"\nkind: tooling\n'})), [])


def decl(kind: str) -> str:
    return f'---\nhandbook: "1.0"\nkind: {kind}\n'


ROBOT = {"README.md": "# x\n", "LICENSE": "MIT\n", "CHANGELOG.md": "# Changelog\n", ".kokeb/handbook.yml": decl("robot"),
         "cad/a.step": "\n", "models/r/robot.urdf": "\n", "bom/b.csv": "\n", "docs/d.md": "\n", "src/s.py": "\n"}
ASSETS = {"README.md": "# x\n", "LICENSE": "MIT\n", "CHANGELOG.md": "# Changelog\n", ".kokeb/handbook.yml": decl("assets"),
          ".gitattributes": "*.stl filter=lfs\n", "robots/eb1/manifest.yaml": "\n", "docs/d.md": "\n"}


class RobotAndAssetsLayoutTest(unittest.TestCase):
    def test_good_layouts_are_clean(self):
        self.assertEqual(layout(run(ROBOT)), [])
        self.assertEqual(layout(run(ASSETS)), [])

    def test_robot_refuses_stray_folders_and_needs_a_design(self):
        bad = {**{k: v for k, v in ROBOT.items() if not k.startswith(("cad/", "models/"))}, "scripts/a.py": "\n"}
        self.assertEqual(sorted(p for s, p, _ in layout(run(bad)) if s == "error"), ["cad", "scripts"])

    def test_paths_with_spaces_are_one_path(self):
        files = {**ROBOT, "cad/My Part.step": "\n"}
        self.assertEqual(layout(run(files)), [])

    def test_assets_index_file_is_allowed(self):
        self.assertEqual(layout(run({**ASSETS, "robots.yaml": "\n"})), [])

    def test_family_robot_layout_is_clean(self):
        files = {**{k: v for k, v in ROBOT.items() if not k.startswith(("cad/", "models/", "bom/"))},
                 "robots/eb1/cad/a.step": "\n", "robots/eb1/manifest.yaml": "\n", "common/p.step": "\n",
                 "vendor/x/SOURCE.yaml": "\n"}
        self.assertEqual(layout(run(files)), [])

    def test_big_cad_file_must_be_lfs(self):
        old = hc.LFS_MIN_BYTES
        hc.LFS_MIN_BYTES = 50
        try:
            plain = {**ROBOT, "cad/big.step": "x" * 200}
            self.assertEqual([p for s, p, _ in layout(run(plain)) if s == "error"], ["cad/big.step"])
            lfs = {**plain, ".gitattributes": "*.step filter=lfs diff=lfs merge=lfs -text\n"}
            self.assertEqual(layout(run(lfs)), [])
        finally:
            hc.LFS_MIN_BYTES = old

    def test_assets_needs_manifests(self):
        bad = {k: v for k, v in ASSETS.items() if not k.startswith("robots/")}
        self.assertEqual([p for s, p, _ in layout(run(bad)) if s == "error"], ["robots"])

    def test_assets_refuses_a_big_file(self):
        old = hc.ASSETS_MAX_BYTES
        hc.ASSETS_MAX_BYTES = 60
        try:
            bad = {**ASSETS, "robots/eb1/big.stl": "x" * 100}
            self.assertEqual([p for s, p, _ in layout(run(bad)) if s == "error"], ["robots/eb1/big.stl"])
        finally:
            hc.ASSETS_MAX_BYTES = old


class HandbookCheckTest(unittest.TestCase):
    def test_good_driver_is_clean(self):
        self.assertEqual([(f.rule, f.message) for f in run(GOOD).findings], [])

    def test_heap_exceptions_rtti_virtual_in_code(self):
        bad = dict(GOOD)
        bad["src/abc.ipp"] = textwrap.dedent("""\
            void F() {
              int* p = new int(1);
              delete p;
              void* q = malloc(4);
              try { throw 1; } catch (...) {}
              auto& t = typeid(int);
            }
            struct B { virtual void G(); };
            """)
        rules = sorted({r for r, _ in errors(run(bad))})
        self.assertEqual(rules, ["KB-ARCH-011", "KB-CPP-002", "KB-CPP-003"])
        found = errors(run(bad))
        self.assertEqual(sum(r == "KB-CPP-003" for r, _ in found), 3)  # new, delete, malloc

    def test_placement_new_and_deleted_functions_are_fine(self):
        ok = dict(GOOD)
        ok["inc/abc.hpp"] = GOOD["inc/abc.hpp"] + "void H(void* b) = delete;\n"
        self.assertEqual(errors(run(ok)), [])

    def test_driver_includes_only_the_subset(self):
        bad = dict(GOOD)
        bad["inc/abc.hpp"] = GOOD["inc/abc.hpp"].replace("#include <array>", "#include <vector>\n#include <cstdio>")
        msgs = [m for r, m in errors(run(bad)) if r == "KB-CPP-012"]
        self.assertEqual(len(msgs), 2)

    def test_cmake_follows_the_declared_standard(self):
        lang = "language:\n  standard: {n}\n"
        cmake = {23: GOOD["CMakeLists.txt"].replace("cxx_std_20", "cxx_std_23"),
                 20: GOOD["CMakeLists.txt"]}

        def findings(declared, cmake_text):
            files = {**GOOD, "CMakeLists.txt": cmake_text}
            if declared:
                files["driver.yml"] = GOOD["driver.yml"] + lang.format(n=declared)
            return [f for f in run(files).findings if "cmake-cxx-standard" in str(f)]

        self.assertEqual(findings(None, cmake[20]), [])       # no declaration: C++20, as before
        self.assertEqual(findings(20, cmake[20]), [])
        self.assertEqual(findings(23, cmake[23]), [])         # a driver that declares 23 is held to 23
        self.assertTrue(any("C++23" in str(f) for f in findings(23, cmake[20])))
        self.assertTrue(any("C++20" in str(f) for f in findings(20, cmake[23])))
        self.assertEqual(findings("twenty", cmake[20]), [])    # malformed: falls back to 20

    def test_library_reads_kb_yml_when_driver_yml_is_absent(self):
        lib = {k: v for k, v in GOOD.items() if k != "driver.yml"}
        lib[".kokeb/handbook.yml"] = GOOD[".kokeb/handbook.yml"].replace("kind: driver", "kind: library")
        lib["kb.yml"] = "---\nname: kb-core\nlanguage:\n  standard: 23\n"

        def cmake_findings(files):
            return [f for f in run(files).findings if "cmake-cxx-standard" in str(f)]

        c23 = GOOD["CMakeLists.txt"].replace("cxx_std_20", "cxx_std_23")
        self.assertEqual(cmake_findings({**lib, "CMakeLists.txt": c23}), [])       # kb.yml says 23, cmake agrees
        self.assertTrue(any("C++23" in str(f) for f in cmake_findings(lib)))       # cmake still at 20: reported
        no_decl = {**lib, "kb.yml": "---\nname: kb-core\n"}
        self.assertEqual(cmake_findings(no_decl), [])                              # nothing declared: 20
        self.assertEqual([m for r, m in errors(run(lib)) if r == "KB-REPO-018"], [])  # no driver.yml demanded

    def test_driver_yml_wins_over_kb_yml(self):
        files = {**GOOD, "kb.yml": "language:\n  standard: 23\n"}
        self.assertEqual([f for f in run(files).findings if "cmake-cxx-standard" in str(f)], [])

    def test_cmake_glob_and_missing_cxx20(self):
        bad = dict(GOOD)
        bad["CMakeLists.txt"] = "file(GLOB SRC src/*.cpp)\nadd_library(abc ${SRC})\n"
        rules = sorted(r for r, _ in errors(run(bad)))
        self.assertIn("KB-BLD-002", rules)
        self.assertIn("KB-CPP-001", rules)

    def test_glob_in_tests_is_allowed(self):
        ok = dict(GOOD)
        ok["tests/CMakeLists.txt"] = "file(GLOB T test_*.cpp)\n"
        self.assertEqual(errors(run(ok)), [])

    def test_manifest_must_match_build_settings(self):
        bad = dict(GOOD)
        bad["driver.yml"] = GOOD["driver.yml"].replace("0.1.0", "0.2.0").replace("[spi]", "[warp]")
        msgs = [m for r, m in errors(run(bad)) if r == "KB-REPO-018"]
        self.assertEqual(len(msgs), 2)

    def test_root_layout(self):
        bad = dict(GOOD)
        bad[".clang-format.bak"] = "x"
        bad["scripts/a.sh"] = "x"
        self.assertEqual(len([r for r, _ in errors(run(bad)) if r == "KB-REPO-005"]), 2)

    def test_untracked_root_entries_are_ignored(self):
        root = make(GOOD)
        (root / "build").mkdir()
        (root / "build" / "x.o").write_text("")
        repo = hc.Repo(root, RULES, LATER)
        repo.load_declaration()
        repo.check_root_layout(repo.tracked())
        self.assertEqual(repo.findings, [])

    def test_tracked_sdkconfig_and_pdf(self):
        bad = dict(GOOD)
        bad["examples/esp32/sdkconfig"] = "CONFIG_X=y\n"
        bad["docs/ds.pdf"] = "%PDF"
        rules = sorted(r for r, _ in errors(run(bad)))
        self.assertEqual(rules, ["KB-DOC-035", "KB-REPO-016"])

    def test_proposed_rule_warns_before_its_date(self):
        bad = dict(GOOD)
        bad["CMakeLists.txt"] = GOOD["CMakeLists.txt"] + "file(GLOB X src/*.cpp)\n"
        rules = json.loads(json.dumps(RULES))
        rules["KB-BLD-002"].update(status="proposed", enforce_from="2027-01-15")
        root = make(bad)
        for today, expected in ((TODAY, "warning"), (LATER, "error")):
            repo = hc.Repo(root, rules, today)
            repo.load_declaration()
            repo.check_cmake(repo.tracked())
            repo.settle()
            self.assertEqual([f.severity for f in repo.findings if f.rule == "KB-BLD-002"], [expected])

    def test_waiver_turns_an_error_into_a_notice_and_expires(self):
        bad = dict(GOOD)
        bad["CMakeLists.txt"] = GOOD["CMakeLists.txt"] + "file(GLOB X src/*.cpp)\n"
        waived = dict(bad)
        waived[".kokeb/handbook.yml"] = GOOD[".kokeb/handbook.yml"] + textwrap.dedent("""\
            waivers:
              - rule: KB-BLD-002
                reason: sources move to an explicit list in #12
                approved_by: "@N3b3x"
                until: 2027-12-31
            """)
        repo = run(waived)
        self.assertEqual([f.severity for f in repo.findings if f.rule == "KB-BLD-002"], ["notice"])
        expired = dict(waived)
        expired[".kokeb/handbook.yml"] = waived[".kokeb/handbook.yml"].replace("2027-12-31", "2027-01-01")
        rules = sorted(r for r, _ in errors(run(expired)))
        self.assertIn("KB-REPO-003", rules)
        self.assertIn("KB-BLD-002", rules)

    def test_declaration_is_checked(self):
        bad = dict(GOOD)
        bad[".kokeb/handbook.yml"] = '---\nhandbook: latest\nkind: gadget\nlevel: extreme\ncolour: red\n'
        msgs = [m for r, m in errors(run(bad)) if r == "KB-REPO-002"]
        self.assertEqual(len(msgs), 4)

    def test_rules_outside_the_level_do_not_apply(self):
        repo = hc.Repo(pathlib.Path("."), RULES, LATER)
        repo.kind, repo.level = "driver", "standard"
        self.assertFalse(repo.applies("KB-TST-004"))  # coverage floor: high and above
        repo.level = "high"
        self.assertTrue(repo.applies("KB-TST-004"))

    def test_stripping_keeps_lines_and_ignores_literals(self):
        src = 'a = "x // not a comment";  // new\n/* delete\n throw */ b = \'"\';\nc = 1\'000;\n'
        out = hc.strip_comments_and_strings(src)
        self.assertEqual(out.count("\n"), src.count("\n"))
        for word in ("new", "delete", "throw"):
            self.assertNotIn(word, out)
        self.assertIn("c = 1'000;", out)


if __name__ == "__main__":
    unittest.main()
