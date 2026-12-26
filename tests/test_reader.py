"""Readings that once went wrong without an error: the marked file still compiled after repair, with fewer marks.

Each test names the reading and where it was seen. Run with: python3 -m unittest discover -s tests
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from amentex.reader import Atom, Reader  # noqa: E402


def atoms(source: str) -> list[Atom]:
    reader = Reader(source)
    reader.read(0, len(source), 0, 'text')
    return reader.atoms


def texts(source: str) -> list[str]:
    return [source[a.start:a.end] for a in atoms(source)]


class Reading(unittest.TestCase):
    def test_bibitem_before_endbibitem_is_no_environment(self) -> None:
        # Some bibliography styles close every item with \endbibitem. Read as an environment, \bibitem lost its label and
        # key, and marks went into the label: 113 edits of arXiv 2603.02117 were given up.
        source = '\\bibitem[\\protect\\citeauthoryear{Abel et~al.}{2000}]{abel} A paper.\n\\endbibitem\n'
        self.assertIn('\\bibitem[\\protect\\citeauthoryear{Abel et~al.}{2000}]{abel}', texts(source))
        self.assertNotIn('\\begin{bibitem}', [a.key for a in atoms(source)])

    def test_percent_sign_in_an_address_is_a_character(self) -> None:
        # In the address of \href, hyperref reads % as a character. Read as a comment it hid the closing brace,
        # and the address was marked word by word (arXiv 2603.01430).
        source = 'See \\href{https://example.org/a%2Fb%2Fc.ipynb}{the notebook} for it.'
        self.assertIn('\\href{https://example.org/a%2Fb%2Fc.ipynb}{the notebook}', texts(source))

    def test_proof_written_without_begin_is_an_environment(self) -> None:
        # \proof ... \endproof, as some journal classes write it. Read as two commands, a deleted proof was put into a box
        # together with its \endproof, which is not allowed there (arXiv 2603.04065).
        source = '\\proof{Proof of the lemma.} We show it. \\qed \\endproof Next.'
        found = atoms(source)
        self.assertEqual([a.key for a in found if a.key.startswith(('\\begin{', '\\end{'))], ['\\begin{proof}[', '\\end{proof}'])
        self.assertTrue(all(a.kind == 'struct' for a in found if a.key.startswith(('\\begin{', '\\end{'))))

    def test_an_address_is_not_running_text(self) -> None:
        # The argument of an unknown command is read as text only if it has words with blanks between them. An e-mail
        # address read as text was marked inside \ead, which elsarticle does not survive (arXiv 2603.05271).
        source = '\\ead{someone@mail.maths.example.org} \\remark{This is a longer remark, with several words.}'
        found = atoms(source)
        self.assertEqual((found[0].kind, source[found[0].start:found[0].end]), ('call', '\\ead{someone@mail.maths.example.org}'))
        self.assertIn('remark', [a.key for a in found if a.kind == 'word'])


if __name__ == '__main__':
    unittest.main()
