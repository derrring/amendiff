"""How the files of a document are put in their places. TeX runs once for each document here, to say what it read.

Run with: python3 -m unittest discover -s tests
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from amendiff.files import WATCH, Flat, flatten, reads
from amendiff.pipeline import prepare
from amendiff.reader import Failure
from amendiff.tex import Tex

BEGIN = '\\documentclass{article}\\usepackage{import,subfiles,tabularx}\n'


class Joined(unittest.TestCase):
    def flat(self, text: str, files: dict[str, str], head: str = '', own: bool = False) -> Flat:
        """A document whose main file has a text, with its files put together; its text is given back without the ends."""
        with tempfile.TemporaryDirectory() as t:
            home, d = Path(t).resolve() / 'home', Path(t).resolve() / 'work'
            d.mkdir()
            for name, x in {**files, 'main.tex': f'{BEGIN}{head}\\begin{{document}}\n{text}\n\\end{{document}}\n'}.items():
                (home / name).parent.mkdir(parents=True, exist_ok=True)
                (home / name).write_text(x, encoding='utf-8')
            tex = Tex(d, home)
            (d / 'job.tex').write_text(WATCH + (home / 'main.tex').read_text(encoding='utf-8'), encoding='utf-8')
            tex.run('job')
            flat = flatten(home / 'main.tex', reads((d / 'job.log').read_text(encoding='utf-8')), tex.inputs('job') - {home / 'main.tex'}, own=own)
            # Every line that is taken whole from a file is the line of that file that place() names.
            at = 0
            for line in flat.text.splitlines(keepends=True):
                name, _, number = flat.place(at).rpartition(':')
                there = (home / name).read_text(encoding='utf-8').splitlines()
                if any(line.strip() and line.strip() == x.strip() for x in there):
                    self.assertEqual(there[int(number) - 1].strip(), line.strip())
                at += len(line)
            return flat

    def joined(self, *args: object, **how: bool) -> str:
        return self.flat(*args, **how).text.partition('\\begin{document}\n')[2].removesuffix('\n\\end{document}\n')  # type: ignore[arg-type]

    def test_the_end_of_a_file_ends_a_line(self) -> None:
        # As TeX does, and not as latexpand, which joins the last two of these: a file without a last line end loses the empty
        # line after it there.
        for last, after, joined in (('b\n', '\nc', 'b\nc'), ('b', ' c', 'b\n c'), ('b % x', 'c', 'b % x\nc'), ('b', '\n\nc', 'b\n\nc'), ('b\n\n', '{}', 'b\n\n{}')):
            with self.subTest(last=last, after=after):
                self.assertEqual(self.joined(f'a\n\\input{{x}}{after}', {'x.tex': last}), f'a\n{joined}')

    def test_an_error_of_the_new_version_is_told_where_the_author_finds_it(self) -> None:
        begin, end = '\\documentclass{article}\n\\begin{document}\n', '\\end{document}\n'
        for text, chapter, said in ((f'{begin}A \\nosuch here.\n{end}', '', r'new\.tex:3: Undefined control sequence, behind "A \\nosuch"$'),
                                    (f'{begin}One.\n\\input{{ch/two}}\n{end}', 'Two.\n\nA \\nosuch here.\n', r'ch/two\.tex:3: Undefined control sequence, behind "A \\nosuch"$')):
            with self.subTest(said), tempfile.TemporaryDirectory() as t:
                (Path(t) / 'ch').mkdir()
                for name, x in {'old.tex': f'{begin}One.\n{end}', 'new.tex': text, 'ch/two.tex': chapter}.items():
                    (Path(t) / name).write_text(x, encoding='utf-8')
                with self.assertRaisesRegex(Failure, said):
                    prepare(Path(t) / 'old.tex', Path(t) / 'new.tex', Path(t) / 'work')

    def test_the_ways_to_read_a_file(self) -> None:
        files = {'x.tex': 'X\n', 'd/y.tex': 'Y\n\\endinput no\nmore\n', 'z.txt': 'Z\n', 'e f/z.tex': 'Z\n', 'c/one.tex': 'One.\n\\input{more}\n', 'c/more.tex': 'More.\n', 'c/p.tex': 'P\n\\input x\nQ\n\\input{x}\n',
                 'c/rows.tex': 'a & b\n', 's.tex': '\\documentclass[main]{subfiles}\n\\begin{document}\nS\n\\end{document}\n', 'l.tex': 'L\n\\begin{verbatim}\n\\begin{document}\nM\n\\end{document}\n\\end{verbatim}\nN\n'}
        head = '\\newcommand{\\sect}[2]{\\section{#1}\\input{c/#2}}\\newcommand\\both{\\input{x}\\input{c/more}}\n% \\newcommand\\both{\\input{none}}\n\\newcommand\\here{c}\\newcommand\\plain[1]{% \\input{#1}\n  \\input{#1}\\unskip}\\includeonly{x, % the first\n  d/y,e f/z}\n'
        for command, text in {'\\input{x} \\input{z.txt}!': 'X\n Z\n!', '\\input x !': 'X\n!', '\\input{d/y}.': 'Y\n no\n.', '% \\input{x}': '% \\input{x}', '\\verb|\\input{x}| \\input{l}': '\\verb|\\input{x}| L',
                              '\\include{d/y}\\include{c/more}': '\\clearpage{}\nY\n no\n\n\\clearpage{}\\include{c/more}', '\\input{c/p}': 'P\nX\nQ\nX', '\\iffalse\\input{x}\\fi': '\\iffalse\\input{x}\\fi',
                              '\\InputIfFileExists {x}% as here\n {[}\n {]}': '[X', '\\InputIfFileExists{none}{[}{]}': '\\InputIfFileExists{none}{[}{]}', '\\input{s}': 'S', '\\subfile{s}': 'S', '\\import{c/}{one}': 'One.\nMore.',
                              '\\noindent\\input{x}': '\\noindent X', '\\input{\\here/more}': 'More.', '\\include{e f/z}': '\\clearpage{}\nZ\n\\clearpage{}',
                              '\\makeatletter\\@@input x \\makeatother': '\\makeatletter\\@@input x \\makeatother', '\\both!': 'X\nMore.\n!', '\\plain{x} of': '% \\input{x}\n  X\n\\unskip{} of',
                              '\\sect{First}{more}\\label{more}': '\\section{First}More.\n\\label{more}', '\\label{x}\\ref{x} \\input{x}\\ref{x}': '\\label{x}\\ref{x} X\n\\ref{x}',
                              '\\begin{tabularx}{3cm}{lX}\n\\input{c/rows}\n\\end{tabularx}': '\\begin{tabularx}{3cm}{lX}\na & b\n\\end{tabularx}',
                              '\\makeatletter\\@for\\y:=x,s\\do{\\input{\\y}}\\ref{x}': '\\makeatletter\\@for\\y:=x,s\\do{\\input{\\y}}\\ref{x}'}.items():
            with self.subTest(command):
                got = self.joined(command, files, head)
                self.assertEqual(got[:len(text)] if text.endswith('L') else got, text)
        self.assertRegex(self.joined('\\import{c/}{one}', files, own=True), r'endcsname\{\{c/\}\}[^\n]*\nOne\.\nMore\.\n\\endgroup')

    def test_a_file_is_the_one_that_tex_took(self) -> None:
        # What \\input names is looked for beside the main file, not beside the file that has it.
        self.assertEqual(self.joined('\\input{c/a}', {'c/a.tex': '\\input{b}\n', 'c/b.tex': 'wrong\n', 'b.tex': 'right\n'}), 'right')

    def test_the_line_that_ends_the_reading_of_a_file(self) -> None:
        once = '\\ifdefined\\once\n  \\endinput\n\\fi\n\\def\\once{}\nA\n'
        shown = 'A \\verb|\\endinput| b\nC\n'
        for text, joined in ((shown, shown[:-1]), ('A\nB \\endinput c\nD\n', 'A\nB  c'), ('A % \\endinput\nB\n', 'A % \\endinput\nB'), (once, once[:-1])):
            with self.subTest(text):
                self.assertEqual(self.joined('\\input{x}', {'x.tex': text}), joined)

    def test_files_that_name_each_other_end(self) -> None:
        # A file that a label names is not put into another one again and again.
        files = {f'c/{n}.tex': f'\\section{{{n}}}\\label{{{n}}}\n' + ''.join(f'\\ref{{{m}}}\n' for m in range(9)) for n in range(9)}
        text = self.joined(''.join(f'\\input{{c/{n}}}\n' for n in range(9)), files)
        self.assertEqual((text.count('\\section'), text.count('\\ref')), (9, 81))


if __name__ == '__main__':
    unittest.main()
