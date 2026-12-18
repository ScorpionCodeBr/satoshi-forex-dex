"""C7 closing sweep (2026-12-17): the version string is checked,
and feed endpoints are configurable.

Two defects the hidden clients named: docs-sync checked no version
string (five crate bumps had already been missed once), and every
feed/explorer endpoint was hardcoded, so an operator could not
point the same parsers at a mirror without editing code. These
tests prove the version check catches a divergence on every
surface it claims to cover (mutated temporary copies, the tree
itself untouched) and that the environment overrides actually
replace the endpoints -- and refuse a malformed explorer set
instead of silently corroborating against the defaults.
Offline: no network, no real funds.
"""
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

spec = importlib.util.spec_from_file_location(
    "check_docs_sync", ROOT / "scripts" / "check_docs_sync.py")
docs_sync = importlib.util.module_from_spec(spec)
spec.loader.exec_module(docs_sync)

SURFACES = [
    "CHANGELOG.md", "CHANGELOG.pt-BR.md", "README.md",
    "README.pt-BR.md", "prototype/sfd-vault/Cargo.toml",
    "prototype/Cargo.lock",
]


def copy_surfaces(tmp):
    for rel in SURFACES:
        dest = Path(tmp) / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / rel, dest)


class VersionCheckTests(unittest.TestCase):
    def test_real_tree_agrees(self):
        results = docs_sync.version_checks(ROOT)
        self.assertEqual(len(results), 8)
        self.assertTrue(all(ok for _, ok, _ in results), results)

    def test_every_surface_divergence_is_caught(self):
        canonical = None
        for name, ok, _ in docs_sync.version_checks(ROOT):
            if name.startswith("version "):
                canonical = name.split()[1]
        self.assertIsNotNone(canonical)
        # Mutate one surface at a time (never the canonical line
        # itself in the CHANGELOG.md case: its top entry is the
        # surface under test there).
        mutations = {
            "CHANGELOG.md": (f"## {canonical} —", "## 9.9.9 —"),
            "CHANGELOG.pt-BR.md": (
                f"Versão atual do desenho: {canonical}",
                "Versão atual do desenho: 9.9.9"),
            "README.md": (f"Design version **{canonical}**",
                          "Design version **9.9.9**"),
            "README.pt-BR.md": (f"Versão do desenho **{canonical}**",
                                "Versão do desenho **9.9.9**"),
            "prototype/sfd-vault/Cargo.toml": (
                f'version = "{canonical}"', 'version = "9.9.9"'),
            "prototype/Cargo.lock": (
                f'name = "sfd-vault"\nversion = "{canonical}"',
                'name = "sfd-vault"\nversion = "9.9.9"'),
        }
        for rel, (old, new) in mutations.items():
            with tempfile.TemporaryDirectory() as tmp:
                copy_surfaces(tmp)
                path = Path(tmp) / rel
                text = path.read_text(encoding="utf-8")
                self.assertIn(old, text, rel)
                path.write_text(text.replace(old, new, 1),
                                encoding="utf-8")
                results = docs_sync.version_checks(tmp)
                failed = [n for n, ok, _ in results if not ok]
                self.assertTrue(
                    failed, f"{rel} divergence not caught: {results}")

    def test_missing_canonical_line_fails_not_crashes(self):
        with tempfile.TemporaryDirectory() as tmp:
            copy_surfaces(tmp)
            path = Path(tmp) / "CHANGELOG.md"
            path.write_text("# Changelog\n\nno version here\n",
                            encoding="utf-8")
            results = docs_sync.version_checks(tmp)
            self.assertEqual(len(results), 1)
            self.assertFalse(results[0][1])


class FeedConfigTests(unittest.TestCase):
    def run_snippet(self, code, env):
        full_env = dict(os.environ)
        full_env.update(env)
        return subprocess.run(
            [sys.executable, "-c", code], capture_output=True,
            text=True, env=full_env, timeout=120)

    def test_chainview_endpoints_overridable_and_malformed_refuses(self):
        code = (f"import sys; sys.path.insert(0, {str(ROOT / 'prototype')!r});"
                "import chainview; print(chainview.ENDPOINTS)")
        ok = self.run_snippet(code, {
            "SFD_CHAINVIEW_ENDPOINTS":
            "mine=https://explorer.invalid/api,other=https://b.invalid/api/"})
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertIn("mine", ok.stdout)
        self.assertIn("https://b.invalid/api'", ok.stdout)
        bad = self.run_snippet(code, {
            "SFD_CHAINVIEW_ENDPOINTS": "not-a-url"})
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn("SFD_CHAINVIEW_ENDPOINTS", bad.stderr)
        dup = self.run_snippet(code, {
            "SFD_CHAINVIEW_ENDPOINTS":
            "a=https://x.invalid,a=https://y.invalid"})
        self.assertNotEqual(dup.returncode, 0)

    def test_oracle_and_brl_feed_urls_overridable(self):
        oracle_dir = str(ROOT / "prototype" / "oracle")
        code = (f"import sys; sys.path.insert(0, {oracle_dir!r});"
                "import oracle, btc_brl_feed;"
                "print(oracle._URLS['btc_usd_venue_c']"
                " if 'btc_usd_venue_c' in oracle._URLS"
                " else list(oracle._URLS.values())[0]);"
                "print(sorted(btc_brl_feed.VENUE_URLS.values())[0])")
        # Override the first key of each dict by its real env name,
        # discovered from the modules rather than restated here.
        probe = self.run_snippet(
            f"import sys; sys.path.insert(0, {oracle_dir!r});"
            "import oracle, btc_brl_feed;"
            "print(list(oracle._URLS)[0]);"
            "print(sorted(btc_brl_feed.VENUE_URLS)[0])", {})
        self.assertEqual(probe.returncode, 0, probe.stderr)
        url_key, venue = probe.stdout.split()
        env = {f"SFD_ORACLE_URL_{url_key.upper()}":
               "https://mirror.invalid/ticker",
               f"SFD_BRL_FEED_URL_{venue.upper()}":
               "https://mirror.invalid/brl"}
        # The BRL print is the sorted-first value; make the override
        # sort first so the assertion is exact.
        env[f"SFD_BRL_FEED_URL_{venue.upper()}"] = "https://aaa.invalid/brl"
        got = self.run_snippet(code, env)
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertIn("https://mirror.invalid/ticker", got.stdout)
        self.assertIn("https://aaa.invalid/brl", got.stdout)


if __name__ == "__main__":
    unittest.main()
