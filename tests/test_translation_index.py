"""C7 documents, second round (2026-12-17): the Portuguese decision
index cannot drift in silence, and the roadmap pair keeps its shape.

DECISIONS.pt-BR.md is an index, not a translation (docs/
translation-policy.md): titles and line numbers only, English
governing. An index nobody checks still drifts -- a new decision
appended to the English, or a section moved, leaves the Portuguese
reader a map of a document that no longer exists. These tests fail
exactly then, so the commit that adds a decision is the commit that
updates the index. Offline, standard library only.
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


class DecisionIndexTest(unittest.TestCase):
    def test_every_english_section_is_indexed_at_its_real_line(self):
        english = read("DECISIONS.md").splitlines()
        sections = {int(m.group(1)): n
                    for n, line in enumerate(english, 1)
                    if (m := re.match(r"## (\d+)\.", line))}
        self.assertGreaterEqual(len(sections), 41)
        indexed = {int(n): int(line) for n, line in re.findall(
            r"^\| (\d+) \| .* \| (\d+) \|$", read("DECISIONS.pt-BR.md"),
            re.M)}
        self.assertEqual(
            indexed, sections,
            "DECISIONS.pt-BR.md index drifted from DECISIONS.md: "
            "update the index in the same commit as the decision")

    def test_index_declares_itself_subordinate(self):
        index = read("DECISIONS.pt-BR.md")
        self.assertIn("o inglês governa", index)
        self.assertIn("não é uma segunda fonte", index)


class RoadmapPairTest(unittest.TestCase):
    def test_same_headings_in_the_same_order(self):
        def levels(rel):
            return [len(m.group(1)) for m in re.finditer(
                r"^(#{1,3}) ", read(rel), re.M)]
        self.assertEqual(levels("ROADMAP.pt-BR.md"), levels("ROADMAP.md"))

    def test_hard_gates_survive_translation(self):
        portuguese = read("ROADMAP.pt-BR.md")
        for needle in ("Nenhum BTC real antes de 2 auditorias",
                       "sem sua própria revisão de diversidade",
                       "6 meses limpos",
                       "para a escala daquela moeda",
                       "o inglês governa"):
            self.assertIn(needle, portuguese)


if __name__ == "__main__":
    unittest.main()
