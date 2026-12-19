# Progress/expected-time contract for
# scripts/verify_cap_ladder_properties.py (speed round
# 2026-12-18 queue: the full grid declared no expected time
# and printed nothing until it finished). These tests run no
# grid: the stage functions are stubbed, because what is
# pinned here is the wiring -- same stages in the same order,
# silence by default for importers, progress on stderr only
# so the stdout result report is unchanged. The checks
# themselves are covered by test_cap_ladder_properties.py
# (reduced) and the hosted full grid.

import contextlib
import importlib.util
import io
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))

_spec = importlib.util.spec_from_file_location(
    "verify_cap_ladder_properties_progress",
    Path(__file__).resolve().parents[2]
    / "scripts" / "verify_cap_ladder_properties.py")
verify = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(verify)

STAGE_FUNCTIONS = (
    "check_constants", "check_genesis", "check_advance_boundaries",
    "check_depeg_grid", "check_draw_post_mortem", "check_mint_grid",
    "check_sequences", "check_malformed", "check_replay_tampering",
)


def _stubbed(calls):
    def make(name):
        def stub(r, *args, **kwargs):
            calls.append((name, args, kwargs))
        return stub
    return {name: make(name) for name in STAGE_FUNCTIONS}


class TestCapLadderProgress(unittest.TestCase):
    def test_same_stages_same_order_and_silent_by_default(self):
        calls = []
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.multiple(verify, **_stubbed(calls)), \
                contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            verify.run_all(reduced=True)
        self.assertEqual([c[0] for c in calls], list(STAGE_FUNCTIONS))
        # reduced is threaded through, and sequences gets no
        # callback unless the caller asked for progress.
        self.assertTrue(all(c[1] == (True,) for c in calls[1:]))
        self.assertEqual(dict((c[0], c[2]) for c in calls)
                         ["check_sequences"], {"progress": None})
        self.assertEqual(out.getvalue(), "")
        self.assertEqual(err.getvalue(), "")

    def test_progress_names_every_stage_and_reaches_sequences(self):
        calls, messages = [], []

        def progress(message):
            messages.append(message)
        with mock.patch.multiple(verify, **_stubbed(calls)):
            verify.run_all(progress=progress)
        self.assertEqual(messages, [
            "stage constants", "stage genesis",
            "stage advance_boundaries", "stage depeg_grid",
            "stage draw_post_mortem", "stage mint_grid",
            "stage sequences", "stage malformed",
            "stage replay_tampering"])
        self.assertIs(dict((c[0], c[2]) for c in calls)
                      ["check_sequences"]["progress"],
                      progress)

    def test_main_declares_expectation_on_stderr_only(self):
        def fake_run_all(reduced=False, progress=None):
            progress("stage sequences")
            r = verify.Results()
            r.check("constants", True)
            return r
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(verify, "run_all", fake_run_all), \
                contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            code = verify.main()
        self.assertEqual(code, 0)
        self.assertIn("1,613,004 checks", err.getvalue())
        self.assertIn("14.3s", err.getvalue())
        self.assertIn("[cap_ladder] stage sequences", err.getvalue())
        # The result report carries no progress noise.
        self.assertIn("TOTAL: 1 checks, 0 failures", out.getvalue())
        self.assertNotIn("[cap_ladder]", out.getvalue())
        self.assertNotIn("elapsed", out.getvalue())

    def test_docstring_declares_dated_measurement(self):
        self.assertIn("1,613,004", verify.__doc__)
        self.assertIn("2026-12-18", verify.__doc__)
        self.assertIn("stderr only", verify.__doc__)


if __name__ == "__main__":
    unittest.main()
