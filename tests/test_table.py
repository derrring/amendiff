"""How two tables are read, paired and marked. The marks are compiled in test_build.py.

Run with: python3 -m unittest discover -s tests
"""
from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from amendiff import engine, table
from amendiff.reader import read

HEAD = 'Name & One & Two'
ROWS = ['alpha & 1.5 & 2.5', 'beta & 3.5 & 4.5', 'gamma & 5.5 & 6.5', 'delta & 7.5 & 8.5']


def tabular(rows: list[str], begin: str = '\\begin{tabular}{lrr}') -> str:
    return f'{begin}\n' + '\n'.join(f'{r} \\\\' for r in rows) + f'\n\\end{{{begin.split("{")[1][:-1]}}}'


def cells(source: str) -> list[list[str]]:
    rows = table.grid(source, table.body(source, 0), source.rindex('\\end'))
    return [[source[c.start:c.end] for c in r.cells] for r in rows]


def marked(old: str, new: str) -> tuple[str, list[engine.Edit]]:
    """The marked body, and the edits."""
    before, after = (f'\\documentclass{{article}}\n\\begin{{document}}\nWords.\n\n{x}\n\nMore words.\n\\end{{document}}\n' for x in (old, new))
    marks, _, extra = engine.compare(before, after)
    return engine.render(after, marks, extra).split('\nWords.')[1], marks


class Tables(unittest.TestCase):
    def test_a_cell_is_what_is_printed_in_it(self) -> None:
        source = ('\\begin{tabular*}{5cm}[t]{l@{ & }r}\\toprule % a & b \\\\\n\\multicolumn{2}{c}{\\textbf{A \\& B}} \\\\[2pt] \\cmidrule(lr){1-2}\n'
                  '\\rowcolor{red} {a & b} & \\multirow{2}{*}{$x$} \\\\*\\hline\n\\begin{tabular}{c}u & v\\\\w\\end{tabular} & \\tabularnewline\n\\hline {\\bf last} % & \n & [0, 1] % \\\\\n\\end{tabular*}')
        self.assertEqual(cells(source), [['\\textbf{A \\& B}'], ['{a & b}', '$x$'], ['\\begin{tabular}{c}u & v\\\\w\\end{tabular}', ''], ['{\\bf last}', '[0, 1]']])

    def test_a_table_is_known_by_its_cells_and_not_by_its_name(self) -> None:
        for begin in ('\\begin{longtblr}{lrr}', '\\begin{mine}', '\\begin{NiceTabular}{lrr}[hvlines]'):
            with self.subTest(begin):
                out, _ = marked(tabular([HEAD, *ROWS], begin), tabular([HEAD, *ROWS[:3], 'delta & 7.5 & 8.7'], begin))
                self.assertIn('delta & 7.5 & {\\TCcell{8.5}{8.7}} \\\\', out)

    def test_rows_that_came_and_went_stand_in_their_places(self) -> None:
        out, marks = marked(tabular([HEAD, *ROWS]), tabular([HEAD, 'first & 0.5 & 0.6', *ROWS[:2], ROWS[3]]))
        self.assertIn('{\\TCaddbox{first}} & {\\TCaddbox{0.5}} & {\\TCaddbox{0.6}} \\\\\nalpha', out)
        self.assertIn('beta & 3.5 & 4.5 \\\\ {\\TCdelbox{gamma}} & {\\TCdelbox{5.5}} & {\\TCdelbox{6.5}} \\\\ \ndelta', out)
        self.assertEqual([(e.kind, e.gone or e.come) for e in marks], [('del', 'gamma 5.5 6.5'), ('add', 'first 0.5 0.6')])

    def test_a_deleted_row_stays_on_its_side_of_a_line(self) -> None:
        # The first row under \\midrule was printed above it, and in a longtable at the head of every page.
        for line in ('\\midrule', '\\hline\\endhead', '\\addlinespace[2pt]\n\\cmidrule(lr){1-2}'):
            with self.subTest(line):
                out, _ = marked(tabular([HEAD, f'{line}\n{ROWS[0]}', *ROWS[1:]]), tabular([HEAD, f'{line}\n{ROWS[1]}', *ROWS[2:]]))
                self.assertRegex(out, re.escape(f'Two \\\\\n{line}') + r'\s*\{\\TCdelbox\{alpha\}\}[^\n]*\\\\ \s*beta')
        out, _ = marked(tabular([HEAD, *ROWS[:3], f'\\midrule\n{ROWS[3]}']), tabular([HEAD, *ROWS[:2], f'\\midrule\n{ROWS[3]}']))
        self.assertRegex(out, r'beta[^\n]*\\\\ \{\\TCdelbox\{gamma\}\}[^\n]*\n\\midrule\ndelta')
        out, _ = marked(tabular(['top & 1 & 2', f'\\rowcolor{{red}} {HEAD}', *ROWS]), tabular([f'\\rowcolor{{red}} {HEAD}', *ROWS]))
        self.assertRegex(out, r'\{\\TCdelbox\{top\}\}[^\n]*\\\\ \n?\\rowcolor\{red\} Name')

    def test_a_deleted_row_that_does_not_fill_the_old_columns(self) -> None:
        wide = ['Name & New & One & Two', 'alpha & 9 & 1.5 & 2.5', 'beta & 9 & 3.5 & 4.5', 'delta & 9 & 7.5 & 8.5']
        for row in ('gamma & \\multicolumn{2}{c}{not run}', 'gamma & 5.5'):
            with self.subTest(row):
                out, _ = marked(tabular([HEAD, *ROWS[:2], row, ROWS[3]]), tabular(wide, '\\begin{tabular}{lrrr}'))
                self.assertIn('\\TCunder', out)

    def test_what_changed_around_a_cell_is_listed(self) -> None:
        for old, new in (('\\multicolumn{2}{c}{Ours} & Theirs', '\\multicolumn{1}{c}{Ours} & Theirs'), ('alpha & 1.5 & 2.5', '\\rowcolor{yellow} alpha & 1.5 & 2.5'),
                         ('alpha & 1.5 & 2.5', 'alpha & \\cellcolor{yellow} 1.5 & 2.5')):
            with self.subTest(new):
                a, b = (f'\\documentclass{{article}}\n\\begin{{document}}\n{tabular([HEAD, x, *ROWS[1:]])}\n\\end{{document}}\n' for x in (old, new))
                marks, missing, _ = engine.compare(a, b)
                self.assertEqual(marks, [])
                self.assertTrue(missing)
        a, b = (f'\\begin{{document}}\n{tabular([HEAD, *ROWS])}\n\\end{{document}}\n'.replace('6.5 \\\\', x) for x in ('6.5 \\\\', '6.5 \\tabularnewline'))
        self.assertEqual(engine.compare(a, b)[:2], ([], []))

    def test_a_command_without_a_name_beside_a_cell(self) -> None:
        # \\nonumber prints nothing and counts nothing, and the reader gives it an empty name.
        rows = [HEAD, '\\nonumber alpha & 1.5 & 2.5', *ROWS[1:]]
        out, marks = marked(tabular(rows), tabular([*rows[:4], 'delta & 7.6 & 8.5']))
        self.assertEqual(len(marks), 1)
        self.assertIn('{\\TCcell{7.5}{7.6}}', out)

    def test_a_row_that_is_switched_off_is_no_cell(self) -> None:
        text = 'words that go on for long enough to be marked one by one in their cell'
        rows = [HEAD, 'alpha & 1.5 & 2.5', f'\\iffalse\nbeta & {text} & 4.5 \\\\\n\\fi\ngamma & 5.5 & 6.5']
        source = tabular(rows)
        self.assertEqual(cells(source)[2], ['gamma', '5.5', '6.5'])
        out, _ = marked(source, tabular([*rows[:2], rows[2].replace('long', 'much')]))
        self.assertNotIn('\\TC', out)

    def test_a_deleted_row_leaves_the_place_of_a_new_column_empty(self) -> None:
        new = ['Name & One & New & Two', 'alpha & 1.5 & 9 & 2.5', 'beta & 3.5 & 9 & 4.5', 'delta & 7.5 & 9 & 8.5']
        out, _ = marked(tabular([HEAD, *ROWS]), tabular(new, '\\begin{tabular}{lrrr}'))
        self.assertIn('{\\TCdelbox{gamma}} & {\\TCdelbox{5.5}} &  & {\\TCdelbox{6.5}} \\\\', out)

    def test_a_deleted_last_row_after_one_without_an_end(self) -> None:
        old, new = (tabular(x).replace(' \\\\\n\\end', '\n\\end') for x in ([HEAD, *ROWS], [HEAD, *ROWS[:3]]))
        self.assertIn('gamma & 5.5 & 6.5\n \\\\ {\\TCdelbox{delta}} & {\\TCdelbox{7.5}} & {\\TCdelbox{8.5}}\\end', marked(old, new)[0])

    def test_the_old_table_stands_by_itself_where_the_new_one_has_no_place(self) -> None:
        less = [' & '.join(r.split(' & ')[:2]) for r in [HEAD, *ROWS]]
        numbered = '\\begin{tblr}{colspec={lrr},row{4}={red}}'
        cases = {'a column went': (tabular([HEAD, *ROWS]), tabular(less, '\\begin{tabular}{lr}')),
                 'other rows': (tabular([HEAD, *ROWS]), tabular([HEAD, 'one & 1.6 & 2.6', 'two & 3.6 & 4.6', 'three & 5.6 & 6.6', ROWS[3]])),
                 'a style by the number of a row': (tabular([HEAD, *ROWS], numbered), tabular([HEAD, *ROWS[1:]], numbered)),
                 'a cell over several rows': (tabular([HEAD, '\\multirow{2}{*}{a} & 1 & 2', ' & 3 & 4', ' & 5 & 6']), tabular([HEAD, '\\multirow{2}{*}{a} & 1 & 2', ' & 5 & 6']))}
        for name, (old, new) in cases.items():
            with self.subTest(name):
                out, _ = marked(old, new)
                self.assertRegex(out, r'\\TCtables \\begin[\s\S]*\\end\{\w+\}\\TCunder\{\\begin')
                self.assertNotIn('\\TCcell', out)

    def test_old_values_stand_in_place_however_many_changed(self) -> None:
        # With more than a third of them the old table stood by itself, and one had to look from one to the other.
        rows = [f'{name} & {n}.{{k}} & {n + 1}.{{k}}' for n, name in enumerate(('alpha', '', 'beta', '', 'gamma', ''))]
        old, new = (tabular([HEAD, *(r.replace('{k}', k) for r in rows)]) for k in '12')
        out, marks = marked(old, new)
        self.assertEqual((out.count('\\TCcell'), len(marks), out.count('\\\\')), (12, 12, new.count('\\\\')))
        # With all of these a table of 60 rows is higher than a page, but not one that goes over pages.
        out, _ = marked(*(tabular([HEAD, *(f'r{n} & {n}.{k} & 1' for n in range(60))]) for k in (1, 2)))
        self.assertEqual((out.count('\\TCcell'), out.count('\\TColdtable')), (0, 1))
        begin = '\\begin{longtable}{lrr}'
        out, _ = marked(*(tabular([HEAD, *(f'r{n} & {n}.{k} & 1' for n in range(60))], begin) for k in (1, 2)))
        self.assertEqual(out.count('\\TCcell'), 60)
        out, _ = marked(*(tabular([HEAD, *(f'r{n} & {n}.{k if n == 7 else 1} & 1' for n in range(60))]) for k in (1, 2)))
        self.assertEqual(out.count('\\TCcell'), 1)

    def test_a_table_that_goes_over_pages_is_not_put_into_a_box(self) -> None:
        begin = '\\begin{longtable}{lrr}'
        out, _ = marked(tabular([HEAD, *ROWS], begin), tabular([HEAD, 'one & 1.6 & 2.6', 'two & 3.6 & 4.6', 'three & 5.6 & 6.6', ROWS[3]], begin))
        self.assertNotIn('\\TCtables', out)
        self.assertRegex(out, r'\\end\{longtable\}\s*\\par\\noindent \\TColdplain\{\\begin\{longtable\}[\s\S]*More words')

    def test_words_are_marked_in_a_cell_with_much_text(self) -> None:
        # Side by side, the old and the new words made the column wider (2603.01521).
        text = 'The scheme is stable in the discrete norm and converges with order two when the data are smooth'
        for old, new, shown in (('two when', 'three when', 'with order \\TCswap{\\TCdel{two} }{\\TCadd{three}} when'), ('The scheme', 'Our scheme', 'a & \\TCswap{\\TCdel{The} }{\\TCadd{Our}} scheme'),
                                ('two when', 'when', 'with order \\TCdel{two} when'), ('two when', 'two $h$ when', 'two \\TCaddbox{$h$} when'), ('two when', '$h^2$ here when', 'order \\TCswap{\\TCdel{two} }{\\TCaddbox{$h^2$}\\TCadd{ here}} when')):
            with self.subTest(new):
                out, _ = marked(tabular([HEAD, f'a & {text} & 1']), tabular([HEAD, f'a & {text.replace(old, new)} & 1']))
                self.assertIn(shown, out)

    def test_deleted_paragraphs_do_not_go_into_a_float(self) -> None:
        # They followed the \\centering that the two floats share, and the float was higher than any page (2603.01367).
        old = '\\begin{figure}\n\\centering\nPicture\n\\caption{Old one}\n\\end{figure}\n\nA paragraph that is gone.\n'
        out, _ = marked(old, '\\begin{table}\n\\centering\n\\caption{New one}\n\\end{table}\n')
        self.assertRegex(out, r'\\end\{table\}[\s\S]*A paragraph that is gone')
        out, _ = marked(old.replace('A paragraph', '').replace('that is gone.', ''), '\\begin{table}\n\\centering\n\\caption{New one}\n\\end{table}\n')
        self.assertRegex(out, r'Picture[\s\S]*\\end\{table\}')

    def test_an_environment_of_the_document_that_begins_code_is_code(self) -> None:
        # A mark over several lines of it lost the breaks between them (2603.01463).
        define = '\\newenvironment{lean}[1][x]%\n  {\\small\\Verbatim[commandchars=\\\\\\{\\}]}%\n  {\\endVerbatim}\n\\newenvironment{note}{\\small}{}\n'
        atoms, _ = read(define + '\\begin{document}\n\\begin{lean}\na b\n\\end{lean}\n\\begin{note}\nc d\n\\end{note}\n\\end{document}\n')
        self.assertEqual([a.kind for a in atoms], ['block', 'struct', 'word', 'word', 'struct'])

    def test_a_break_of_lines_before_a_word_is_no_command(self) -> None:
        names = engine.Names('', '', '\\begin{document}', frozenset({'me'}))
        self.assertEqual(names.rename('Na\\\\me \\me'), 'Na\\\\me \\TCname{me}')


if __name__ == '__main__':
    unittest.main()
