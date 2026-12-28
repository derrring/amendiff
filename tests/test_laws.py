"""Laws that hold for every pair of sources, checked on made-up papers and on damaged copies of them. Needs no TeX.

Run with: python3 -m unittest discover -s tests
"""
from __future__ import annotations

import random
import sys
import unittest
from collections.abc import Iterator
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]

from made import Paper

from amentex import engine
from amentex.check import source_kept, undone, unexplained, words
from amentex.reader import begin_document

SEEDS = range(1, 13)
DAMAGE = ('', '{', '}', '$', '$$', '\\', '%', '\\begin{align}', '\\end{itemize}', '&', '\\iffalse ', '[', ']')


def versions(seed: int) -> tuple[str, str]:
    return Paper(random.Random(seed)).write()


def damaged(source: str, rng: random.Random, times: int = 12) -> Iterator[str]:
    """Copies of a source, each cut at a random place of its body, with a brace, a dollar sign or half an environment
    left there."""
    body = begin_document(source).end()
    for _ in range(times):
        a = rng.randrange(body, len(source))
        b = min(len(source), a + rng.choice((1, 2, 7, 60, 900, 6000)))
        yield source[:a] + rng.choice(DAMAGE) + source[b:]


def survives(old: str, new: str) -> bool:
    """Compares two sources, of which one may be damaged, and says whether the new one comes back with every edit out."""
    marks, _, extra = engine.compare(old, new)
    engine.render(new, marks, extra)
    return source_kept(new, marks, extra)


class Laws(unittest.TestCase):
    def test_with_every_mark_out_the_file_is_the_new_source(self) -> None:
        for seed in SEEDS:
            old, new = versions(seed)
            for style in ('line', 'shade'):
                marks, _, extra = engine.compare(old, new, style)
                self.assertTrue(marks, f'seed {seed}: no change was found')
                self.assertTrue(source_kept(new, marks, extra), f'seed {seed}, {style}')

    def test_a_formula_marked_in_parts_gives_the_old_one_back(self) -> None:
        seen = 0
        for seed in SEEDS:
            old, new = versions(seed)
            marks, _, _ = engine.compare(old, new)
            for e in marks:
                if e.kind == 'change':
                    seen += 1
                    self.assertTrue(undone(e, new), f'seed {seed}: {e.before!r}')
        self.assertGreater(seen, 20, 'the made-up papers no longer have formulas that are marked in parts')

    def test_a_change_that_is_neither_marked_nor_listed_is_found(self) -> None:
        for seed in SEEDS:
            old, new = versions(seed)
            marks, missing, _ = engine.compare(old, new)
            self.assertEqual(unexplained(old, new, marks, missing), ({}, {}), f'seed {seed}')
            for kind in ('del', 'add'):
                lost = next(e for e in marks if e.kind == kind and words(e.gone + e.come))
                gone, come = unexplained(old, new, [e for e in marks if e is not lost], missing)
                self.assertEqual((gone, come), (words(lost.gone), words(lost.come)), f'seed {seed}')

    def test_a_word_that_holds_the_old_one_is_not_taken_for_a_split_one(self) -> None:
        # An algorithm was not marked, and "stable" that became "unstable" passed without a word (review of 2026-12-28).
        old = '\\begin{document}It is stable.\\end{document}'
        self.assertEqual(unexplained(old, old.replace('stable', 'unstable'), [], []), ({'stable': 1}, {'unstable': 1}))

    def test_only_new_shows_nothing_that_was_deleted(self) -> None:
        for seed in SEEDS:
            old, new = versions(seed)
            marks, _, extra = engine.compare(old, new, deletions=False)
            body = engine.render(new, marks, extra).split('\\makeatother\n')[-1]
            self.assertNotRegex(body, r'\\TC(?:del|cut|block)\b|tcdel', f'seed {seed}')

    def test_words_are_counted_as_they_are_printed(self) -> None:
        # The label of an entry is no text of it, and braces that keep a capital split no word. Both were reported as changes.
        for source, found in (('\\bibitem[Abel et~al\\mbox{.}(2000)]%\n  {abel}\nThe {H}amiltonian of a {PDE}s.', {'The': 1, 'Hamiltonian': 1, 'PDEs': 1}),
                              ('\\emph{Long}er \\bibfield{author}{Abel} See \\url{a%20b} now.', {'Longer': 1, 'author': 1, 'Abel': 1, 'See': 1, 'now': 1})):
            with self.subTest(source):
                self.assertEqual(words(source), found)

    def test_the_definitions_at_the_head_of_a_bibliography_are_no_text(self) -> None:
        # A style of natbib writes them. "\\expandafter" was marked as an added word, and the first old entry went before them,
        # where no text can stand (2603.01331; the references of 6 of the 71 papers begin so).
        old = ('\\begin{document}We follow \\citet{b}.\n\\begin{thebibliography}{2}\n\\bibitem[Abel(2001)]{a}\nAnna Abel. A first paper.\n\n'
               '\\bibitem[Beck(2002)]{b}\nBert Beck. A second paper.\n\\end{thebibliography}\\end{document}')
        head = '\\expandafter\\ifx\\csname urlstyle\\endcsname\\relax\n  \\providecommand{\\doi}[1]{doi: #1}\\else\n  \\providecommand{\\doi}{doi: \\begingroup \\urlstyle{rm}\\Url}\\fi\n'
        new = old[:old.index('\\bibitem')] + head + old[old.index('\\bibitem[Beck'):]
        marks, missing, _ = engine.compare(old, new)
        self.assertEqual([(e.kind, e.at) for e in marks], [('del', new.index('\\bibitem'))])
        self.assertEqual(unexplained(old, new, marks, missing), ({}, {}))

    def test_damaged_sources_are_compared_without_an_error(self) -> None:
        for seed in range(1, 7):
            _, new = versions(seed)
            for k, broken in enumerate(damaged(new, random.Random(seed))):
                self.assertTrue(survives(new, broken), f'seed {seed}, copy {k}, as the new version')
                self.assertTrue(survives(broken, new), f'seed {seed}, copy {k}, as the old version')


if __name__ == '__main__':
    unittest.main()
