"""utils/requirements_sync.py: requirements.txt ni o'rnatilgan versiyalar bilan."""

import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from importlib.metadata import PackageNotFoundError
from pathlib import Path

from utils import requirements_sync as rs

STDLIB = frozenset({"os", "sys", "json", "asyncio", "__future__"})
DIST_MAP = {
    "yaml": ["PyYAML"],
    "pandas": ["pandas"],
    "matplotlib": ["matplotlib"],
    "mpl_toolkits": ["matplotlib"],
    "mplfinance": ["mplfinance"],
    "dotenv": ["python-dotenv"],
    "google": ["google-generativeai", "protobuf"],
    "MetaTrader5": ["MetaTrader5"],
}
VERSIONS = {
    "PyYAML": "6.0.2",
    "pandas": "3.0.5",
    "matplotlib": "3.11.2",
    "mplfinance": "0.12.10b0",
    "python-dotenv": "1.0.1",
    "google-generativeai": "0.8.3",
    "google-genai": "3.8.0",
    "protobuf": "5.28.0",
}


def fake_version(name: str) -> str:
    """Soxta muhit: o'rnatilmagan paket PackageNotFoundError beradi."""
    try:
        return VERSIONS[name]
    except KeyError:
        raise PackageNotFoundError(name)


def fake_environment() -> rs.Environment:
    return rs.Environment(stdlib=STDLIB, dist_map=DIST_MAP, version_of=fake_version)


class TempProject(unittest.TestCase):
    """Vaqtinchalik loyiha papkasi."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def put(self, rel: str, text: str = "") -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="")
        return path


class NormalizeNameTests(unittest.TestCase):
    def test_case_and_separators_are_ignored(self) -> None:
        self.assertEqual(rs.normalize_name("Python_Dotenv"), "python-dotenv")
        self.assertEqual(rs.normalize_name("zope.interface"), "zope-interface")
        self.assertEqual(rs.normalize_name("Flask"), rs.normalize_name("flask"))


class ScanProjectTests(TempProject):
    def test_collects_absolute_imports_from_every_nesting_level(self) -> None:
        self.put("bot.py", "import os\nimport yaml\nfrom utils.x import y\n")
        self.put(
            "utils/a.py",
            "try:\n    import mplfinance as mpf\nexcept ImportError:\n"
            "    mpf = None\n\n\ndef f():\n"
            "    from google.generativeai import types\n"
            "    from . import sibling\n    from .b import c\n",
        )
        scan = rs.scan_project(self.root)
        self.assertEqual(
            scan.modules,
            {
                "os",
                "yaml",
                "utils.x",
                "utils.x.y",
                "mplfinance",
                "google.generativeai",
                "google.generativeai.types",
            },
        )

    def test_from_import_also_yields_the_imported_submodule(self) -> None:
        self.put(
            "a.py", "from google import genai\nfrom os import path\nfrom m import *\n"
        )
        scan = rs.scan_project(self.root)
        self.assertEqual(scan.modules, {"google", "google.genai", "os", "os.path", "m"})

    def test_skips_tests_virtualenvs_caches_and_data_folders(self) -> None:
        self.put("tests/test_x.py", "import pytest\n")
        self.put(".venv/lib/x.py", "import dotvenv_pkg\n")
        self.put("myenv/pyvenv.cfg", "home = /usr\n")
        self.put("myenv/m.py", "import hidden_pkg\n")
        self.put("__pycache__/z.py", "import cache_pkg\n")
        self.put("logs/l.py", "import logs_pkg\n")
        self.put("vector_db/v.py", "import vec_pkg\n")
        self.put("real.py", "import pandas\n")
        scan = rs.scan_project(self.root)
        self.assertEqual(scan.modules, {"pandas"})

    def test_syntax_error_file_is_reported_not_fatal(self) -> None:
        self.put("broken.py", "def (:\n")
        self.put("ok.py", "import yaml\n")
        scan = rs.scan_project(self.root)
        self.assertEqual(scan.modules, {"yaml"})
        self.assertEqual(scan.broken, ("broken.py",))

    def test_local_names_are_top_level_modules_and_folders(self) -> None:
        self.put("bot.py", "")
        self.put("core/indicator.py", "")
        self.put("utils/a.py", "")
        self.put("tests/t.py", "")
        self.put(".venv/x.py", "")
        scan = rs.scan_project(self.root)
        self.assertTrue({"bot", "core", "utils"} <= set(scan.local))
        self.assertNotIn(".venv", scan.local)

    def test_env_file_is_never_read(self) -> None:
        self.put(".env", "TELEGRAM_BOT_TOKEN=import secret_token_pkg\n")
        self.put("bot.py", "import yaml\n")
        scan = rs.scan_project(self.root)
        self.assertEqual(scan.modules, {"yaml"})


class ThirdPartyModulesTests(unittest.TestCase):
    def test_drops_stdlib_and_local_modules(self) -> None:
        scan = rs.ScanResult(
            modules=frozenset({"os", "json.tool", "utils.x", "core", "yaml", "pandas"}),
            local=frozenset({"utils", "core", "bot"}),
            broken=(),
        )
        self.assertEqual(rs.third_party_modules(scan, STDLIB), ["pandas", "yaml"])

    def test_local_name_wins_over_pypi_name(self) -> None:
        scan = rs.ScanResult(
            modules=frozenset({"config.settings"}),
            local=frozenset({"config"}),
            broken=(),
        )
        self.assertEqual(rs.third_party_modules(scan, STDLIB), [])


class ResolvePinsTests(unittest.TestCase):
    def resolve(self, modules: list) -> rs.Resolution:
        return rs.resolve_pins(modules, DIST_MAP, fake_version)

    def test_single_distribution_is_pinned_with_installed_version(self) -> None:
        res = self.resolve(["yaml", "dotenv"])
        self.assertEqual(res.pins, {"PyYAML": "6.0.2", "python-dotenv": "1.0.1"})

    def test_two_modules_of_one_distribution_pin_it_once(self) -> None:
        res = self.resolve(["matplotlib.pyplot", "mpl_toolkits.mplot3d"])
        self.assertEqual(res.pins, {"matplotlib": "3.11.2"})

    def test_namespace_package_is_narrowed_by_dotted_prefix(self) -> None:
        res = self.resolve(["google.generativeai"])
        self.assertEqual(res.pins, {"google-generativeai": "0.8.3"})
        self.assertEqual(res.ambiguous, {})

    def test_unnarrowable_namespace_is_reported_ambiguous(self) -> None:
        res = self.resolve(["google.cloud"])
        self.assertEqual(res.pins, {})
        self.assertEqual(
            res.ambiguous, {"google.cloud": ["google-generativeai", "protobuf"]}
        )

    def test_duplicate_listing_of_one_distribution_is_not_ambiguous(self) -> None:
        dist_map = {"yaml": ["PyYAML", "PyYAML", "pyyaml"]}
        res = rs.resolve_pins(["yaml"], dist_map, fake_version)
        self.assertEqual(res.pins, {"PyYAML": "6.0.2"})
        self.assertEqual(res.ambiguous, {})

    def test_specific_submodule_import_clears_the_namespace_ambiguity(self) -> None:
        dist_map = {"google": ["protobuf", "google-genai", "google-auth"]}
        res = rs.resolve_pins(["google", "google.genai"], dist_map, fake_version)
        self.assertEqual(res.pins, {"google-genai": "3.8.0"})
        self.assertEqual(res.ambiguous, {})

    def test_unrelated_submodule_does_not_clear_other_ambiguity(self) -> None:
        dist_map = {"google": ["protobuf", "google-genai", "google-auth"]}
        res = rs.resolve_pins(["google.cloud", "google.genai"], dist_map, fake_version)
        self.assertEqual(res.pins, {"google-genai": "3.8.0"})
        self.assertEqual(list(res.ambiguous), ["google.cloud"])

    def test_not_installed_modules_are_reported_missing(self) -> None:
        res = self.resolve(["MetaTrader5", "no_such_module", "yaml"])
        self.assertEqual(res.pins, {"PyYAML": "6.0.2"})
        self.assertEqual(res.missing, ["MetaTrader5", "no_such_module"])


class MergeRequirementsTests(unittest.TestCase):
    PINS = {"PyYAML": "6.0.2", "pandas": "3.0.5", "mplfinance": "0.12.10b0"}

    def merge(self, text: str, pins=None) -> rs.MergeResult:
        return rs.merge_requirements(text, self.PINS if pins is None else pins)

    def test_rewrites_loose_specifier_to_exact_pin(self) -> None:
        res = self.merge("pandas>=2.0\nPyYAML\nmplfinance==0.12.10b0\n")
        self.assertEqual(
            res.text, "pandas==3.0.5\nPyYAML==6.0.2\nmplfinance==0.12.10b0\n"
        )
        self.assertEqual(
            res.changes,
            (
                rs.Change("pandas", ">=2.0", "==3.0.5"),
                rs.Change("PyYAML", None, "==6.0.2"),
            ),
        )

    def test_already_pinned_to_installed_version_is_untouched(self) -> None:
        text = "pandas==3.0.5\n"
        res = self.merge(text, {"pandas": "3.0.5"})
        self.assertEqual(res.text, text)
        self.assertEqual(res.changes, ())

    def test_keeps_extras_marker_and_inline_comment(self) -> None:
        res = self.merge(
            'pandas[performance]>=2,<3 ; sys_platform == "win32"  # jadval\n',
            {"pandas": "3.0.5"},
        )
        self.assertEqual(
            res.text,
            'pandas[performance]==3.0.5 ; sys_platform == "win32"  # jadval\n',
        )

    def test_missing_package_is_appended(self) -> None:
        res = self.merge(
            "pandas==3.0.5\n", {"pandas": "3.0.5", "mplfinance": "0.12.10b0"}
        )
        self.assertEqual(res.text, "pandas==3.0.5\nmplfinance==0.12.10b0\n")
        self.assertEqual(res.changes, (rs.Change("mplfinance", None, "==0.12.10b0"),))

    def test_append_adds_missing_final_newline_first(self) -> None:
        res = self.merge("pandas==3.0.5", {"pandas": "3.0.5", "mplfinance": "1.0"})
        self.assertEqual(res.text, "pandas==3.0.5\nmplfinance==1.0\n")

    def test_crlf_file_stays_crlf(self) -> None:
        res = self.merge(
            "pandas>=2\r\nflask==3.1.3\r\n", {"pandas": "3.0.5", "mplfinance": "1.0"}
        )
        self.assertEqual(
            res.text, "pandas==3.0.5\r\nflask==3.1.3\r\nmplfinance==1.0\r\n"
        )
        self.assertNotIn("\n", res.text.replace("\r\n", ""))

    def test_matching_ignores_case_and_separators(self) -> None:
        res = self.merge("Python_Dotenv>=1.0\n", {"python-dotenv": "1.0.1"})
        self.assertEqual(res.text, "Python_Dotenv==1.0.1\n")

    def test_leaves_unrelated_and_special_lines_alone(self) -> None:
        text = (
            "# kutubxonalar\n"
            "\n"
            "-r requirements-dev.txt\n"
            "--index-url https://example.invalid/simple\n"
            "mytool @ https://example.invalid/mytool.zip\n"
            "flask==3.1.3\n"
        )
        res = self.merge(text, {"pandas": "3.0.5"})
        self.assertEqual(res.text, text + "pandas==3.0.5\n")

    def test_direct_reference_line_is_never_rewritten(self) -> None:
        text = "mytool @ https://example.invalid/mytool.zip\n"
        res = self.merge(text, {"mytool": "2.0"})
        self.assertEqual(res.text, text + "mytool==2.0\n")

    def test_url_line_is_not_mistaken_for_a_package(self) -> None:
        text = "https://example.invalid/x.zip\n"
        res = self.merge(text, {"https": "1.0"})
        self.assertEqual(res.text, text + "https==1.0\n")

    def test_duplicate_lines_of_one_package_are_all_updated(self) -> None:
        res = self.merge("pandas>=1\npandas<4\n", {"pandas": "3.0.5"})
        self.assertEqual(res.text, "pandas==3.0.5\npandas==3.0.5\n")

    def test_empty_text_gets_all_pins_sorted_case_insensitively(self) -> None:
        res = self.merge("")
        self.assertEqual(
            res.text, "mplfinance==0.12.10b0\npandas==3.0.5\nPyYAML==6.0.2\n"
        )

    def test_no_pins_means_no_change(self) -> None:
        res = self.merge("flask==3.1.3\n", {})
        self.assertEqual(res.text, "flask==3.1.3\n")
        self.assertEqual(res.changes, ())


class MainTests(TempProject):
    def run_main(self, *argv: str):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = rs.main(list(argv), root=self.root, environment=fake_environment())
        return code, buf.getvalue()

    def setUp(self) -> None:
        super().setUp()
        self.put(
            "core/indicator.py",
            "import matplotlib.pyplot as plt\ntry:\n    import mplfinance as mpf\n"
            "except ImportError:\n    mpf = None\n",
        )
        self.put("bot.py", "import os\nimport yaml\nfrom core.indicator import X\n")

    def test_dry_run_prints_plan_and_writes_nothing(self) -> None:
        req = self.put("requirements.txt", "PyYAML>=5\n")
        code, out = self.run_main()
        self.assertEqual(code, 0)
        self.assertEqual(req.read_text(encoding="utf-8"), "PyYAML>=5\n")
        self.assertIn("PyYAML", out)
        self.assertIn("==6.0.2", out)
        self.assertIn("mplfinance==0.12.10b0", out)
        self.assertIn("--write", out)
        self.assertFalse((self.root / "requirements.txt.bak").exists())

    def test_write_updates_file_and_keeps_a_backup(self) -> None:
        req = self.put("requirements.txt", "PyYAML>=5\n")
        code, _ = self.run_main("--write")
        self.assertEqual(code, 0)
        self.assertEqual(
            req.read_text(encoding="utf-8"),
            "PyYAML==6.0.2\nmatplotlib==3.11.2\nmplfinance==0.12.10b0\n",
        )
        self.assertEqual(
            (self.root / "requirements.txt.bak").read_text(encoding="utf-8"),
            "PyYAML>=5\n",
        )

    def test_second_write_is_idempotent(self) -> None:
        self.put("requirements.txt", "PyYAML>=5\n")
        self.run_main("--write")
        first = (self.root / "requirements.txt").read_bytes()
        code, out = self.run_main("--write")
        self.assertEqual(code, 0)
        self.assertEqual((self.root / "requirements.txt").read_bytes(), first)
        self.assertIn("o'zgarish yo'q", out)

    def test_missing_requirements_file_is_created(self) -> None:
        code, _ = self.run_main("--write")
        self.assertEqual(code, 0)
        self.assertEqual(
            (self.root / "requirements.txt").read_text(encoding="utf-8"),
            "matplotlib==3.11.2\nmplfinance==0.12.10b0\nPyYAML==6.0.2\n",
        )
        self.assertFalse((self.root / "requirements.txt.bak").exists())

    def test_add_option_pins_a_package_that_is_not_imported(self) -> None:
        self.put("bot.py", "import os\n")
        self.put("core/indicator.py", "import matplotlib\n")
        code, out = self.run_main("--add", "pandas", "--write")
        self.assertEqual(code, 0)
        text = (self.root / "requirements.txt").read_text(encoding="utf-8")
        self.assertIn("pandas==3.0.5", text)
        self.assertIn("matplotlib==3.11.2", text)

    def test_add_unknown_package_is_reported_and_not_fatal(self) -> None:
        code, out = self.run_main("--add", "no_such_pkg")
        self.assertEqual(code, 0)
        self.assertIn("no_such_pkg", out)

    def test_not_installed_import_is_reported_but_not_pinned(self) -> None:
        self.put("utils/mt5.py", "import MetaTrader5 as mt5\n")
        code, out = self.run_main("--write")
        self.assertEqual(code, 0)
        self.assertIn("MetaTrader5", out)
        text = (self.root / "requirements.txt").read_text(encoding="utf-8")
        self.assertNotIn("MetaTrader5", text)

    def test_exclude_drops_a_package_from_the_plan(self) -> None:
        code, out = self.run_main("--exclude", "mplfinance", "--write")
        self.assertEqual(code, 0)
        text = (self.root / "requirements.txt").read_text(encoding="utf-8")
        self.assertEqual(text, "matplotlib==3.11.2\nPyYAML==6.0.2\n")
        self.assertIn("O'tkazib yuborildi (--exclude): mplfinance", out)

    def test_exclude_leaves_an_existing_line_untouched(self) -> None:
        self.put("requirements.txt", "mplfinance>=0.12\n")
        self.run_main("--exclude", "mplfinance", "--write")
        text = (self.root / "requirements.txt").read_text(encoding="utf-8")
        self.assertEqual(text, "mplfinance>=0.12\nmatplotlib==3.11.2\nPyYAML==6.0.2\n")

    def test_exclude_ignores_case_and_separators(self) -> None:
        self.run_main("--exclude", "MPLFinance", "pyyaml", "--write")
        text = (self.root / "requirements.txt").read_text(encoding="utf-8")
        self.assertEqual(text, "matplotlib==3.11.2\n")

    def test_exclude_wins_over_add(self) -> None:
        self.run_main("--add", "pandas", "--exclude", "pandas", "--write")
        text = (self.root / "requirements.txt").read_text(encoding="utf-8")
        self.assertNotIn("pandas", text)

    def test_exclude_of_an_unknown_name_is_harmless(self) -> None:
        code, out = self.run_main("--exclude", "nothing_here", "--write")
        self.assertEqual(code, 0)
        self.assertNotIn("O'tkazib yuborildi", out)
        text = (self.root / "requirements.txt").read_text(encoding="utf-8")
        self.assertEqual(
            text, "matplotlib==3.11.2\nmplfinance==0.12.10b0\nPyYAML==6.0.2\n"
        )

    def test_excluding_everything_means_no_change(self) -> None:
        code, out = self.run_main(
            "--exclude", "matplotlib", "mplfinance", "pyyaml", "--write"
        )
        self.assertEqual(code, 0)
        self.assertIn("o'zgarish yo'q", out)
        self.assertFalse((self.root / "requirements.txt").exists())

    def test_custom_file_name(self) -> None:
        code, _ = self.run_main("--file", "reqs.txt", "--write")
        self.assertEqual(code, 0)
        self.assertTrue((self.root / "reqs.txt").exists())
        self.assertFalse((self.root / "requirements.txt").exists())

    def test_env_values_never_reach_output_or_requirements(self) -> None:
        self.put(".env", "TELEGRAM_BOT_TOKEN=123456:SECRETVALUE\n")
        code, out = self.run_main("--write")
        text = (self.root / "requirements.txt").read_text(encoding="utf-8")
        self.assertNotIn("SECRETVALUE", out + text)

    def test_old_python_without_stdlib_names_fails_with_a_message(self) -> None:
        saved = sys.stdlib_module_names
        del sys.stdlib_module_names
        try:
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = rs.main([], root=self.root)
        finally:
            sys.stdlib_module_names = saved
        self.assertEqual(code, 2)
        self.assertIn("3.10", buf.getvalue())

    def test_real_environment_resolves_an_installed_distribution(self) -> None:
        import importlib.metadata as md

        env = rs.real_environment()
        self.assertIn("os", env.stdlib)
        single = {
            top: dists[0]
            for top, dists in env.dist_map.items()
            if len({rs.normalize_name(d) for d in dists}) == 1
        }
        if not single:
            self.skipTest("o'rnatilgan paket topilmadi")
        top, dist = sorted(single.items())[0]
        res = rs.resolve_pins([top], env.dist_map, env.version_of)
        self.assertEqual(res.pins, {dist: md.version(dist)})


if __name__ == "__main__":
    unittest.main()
