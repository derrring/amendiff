"""Readings that once went wrong without an error: the marked file still compiled after repair, with fewer marks.

Each test names the reading and where it was seen. Run with: python3 -m unittest discover -s tests
"""
from __future__ import annotations

import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from amendiff import check, engine, report
from amendiff.reader import Atom, Reader, end_document, plain, read, spelled
from amendiff.tex import BEFORE


def atoms(source: str) -> list[Atom]:
    reader = Reader(source)
    reader.read(0, len(source), 0, 'text')
    return reader.atoms


def texts(source: str) -> list[str]:
    return [source[a.start:a.end] for a in atoms(source)]


class Reading(unittest.TestCase):
    def test_braces_and_the_form_of_an_accent_make_no_other_word(self) -> None:
        # {H}amiltonian and Hamiltonian print the same.
        for one, two in (('{H}amiltonian', 'Hamiltonian'), ('{PDE}s', 'PDEs'), ('Mac{K}ay', 'MacKay'), ('N{\\"{o}}tzli', 'N\\"otzli'), ('{\\O}rsted', '{\\O}rsted'), ('{B}\\"{a}cklund', 'B{\\"a}cklund')):
            with self.subTest(one):
                self.assertEqual(*([(a.kind, a.key) for a in atoms(f'The {x} here.')] for x in (one, two)))
        self.assertEqual([a.key for a in atoms('{KdV} is')], ['{', 'KdV', '}', 'is'])
        for word, *ways in (('Zoë', r'Zo\"e', r'Zo\"{e}', r'Zo{\"e}'), ('naïve', r'na\"\i ve', r'na\"{\i}ve', r'na\"ive'), ('François', r'Fran\c cois', r'Fran\c{c}ois'), ('Čech', r'\v Cech', r'{\v C}ech'),
                            ('Erdős', r'Erd\H os', r'Erd{\H{o}}s'), ('Øre', r'\O re', r'\O{}re', r'{\O}re'), ('Straße', r'Stra\ss e', r'Stra{\ss}e'), ('Nguyễn', r'Nguy\~{\^e}n'), ('Việt', r'Vi\d{\^e}t'), ('Brazovskĭ', r'Brazovsk\u\i{}', r'Brazovsk\u{\i}'), ('Ångström', r'\r{A}ngstr\"om', r'\AA ngstr{\"o}m')):
            for way in ways:
                with self.subTest(way):
                    self.assertEqual([a.key for a in atoms(f'The {way} here.')], ['The', word, 'here', '.'])
                    self.assertEqual(check.words(way), check.words(word))
                    for page in ('We met %s there.', 'We met \\mbox{%s} there, and \\bibinfo{author}{%s, K.} too.', '\\begin{tabular}{ll} %s & 1 \\\\ b & 2 \\end{tabular}'):
                        old, new = (f'\\documentclass{{article}}\n\\begin{{document}}\n{page.replace("%s", x)}\n\\end{{document}}\n' for x in (way, word))
                        self.assertEqual(engine.compare(old, new)[:2], ([], []))
        # The blank behind a letter does not go past a paragraph. A command of the document can have the name of a letter, and \i is often \item.
        self.assertEqual([(a.key, a.par) for a in atoms('Gro\\ss\n\nNext \\O{n} \\i Last')], [('Groß', True), ('Next', True), ('\\O{n}', False), ('\\i', False), ('Last', False)])

    def test_what_prints_otherwise_stays_a_change(self) -> None:
        # The dot of an i and a j, a blank behind a letter, the line behind a comment, code, and two characters that Unicode calls the same.
        for one, two in ((r'Brazovsk\u{i}', r'Brazovsk\u{\i}'), (r'Jok\k{\i}bas', r'Jok\k{i}bas'), (r'wr\'{j}f', r'wr\'{\j}f'), (r'Troms\o Bod\o', r'Troms\o{} Bod\o'), (r'M\o \O re', r'M\o{} \O re'), (r'Wei\ss', r'Hei\ss'),
                         ('% at Bod\\o\n12 ships', '% at Bod\\o\n13 ships'), ('at \\H\n\nNext', 'at \\H\nNext'), (r'c\t{oo}k', r'c\t{oo}ks'), ('神山', '\ufa19山'), (r'\verb|\"a|', r'\verb|\"{a}|'), (r'\lstinline[language=TeX]|\"a|', r'\lstinline[language=TeX]|\"{a}|')):
            for page in ('We met %s there.', '\\begin{tabular}{lll}\na & %s & 1 \\\\ b & c & 2 \\end{tabular}'):
                with self.subTest(two, page=page):
                    old, new = (f'\\documentclass{{article}}\n\\begin{{document}}\n{page.replace("%s", x)}\n\\end{{document}}\n' for x in (one, two))
                    self.assertTrue(engine.compare(old, new)[0])

    def test_letters_by_command_and_by_sign_give_the_same_marks(self) -> None:
        # Marks, extracts and counts are put together from pieces of the source, and TeX skips the blank behind \o.
        names = {'ø': r'\o', 'ß': r'\ss', 'Å': r'\AA', 'ö': r'\"o'}

        def by_command(s: str) -> str:
            return re.sub(r'([øßÅö])(\w?)( (?![&\\]))?', lambda m: names[m[1]] + ('' if m[1] == 'ö' else '{}' if m[2] else '\\' if m[3] else '') + m[2] + (m[3] or ''), s)

        def printed(s: str) -> str:
            return re.sub(r'\{\}|(?<!\\)\\(?= )|\s+(?=&|\\(?!TC(?:del|add)))', '', spelled(s))  # no blank is printed at the edge of a cell or a line

        places = ['In Tromsø the radiation is 5 Å or more.', r'{\bf Tromsø} and \emph{by Gauß} too.', r'One\footnote{From Tromsø and Gauß here.} note.', r'\name{Gauß}{Carl Friedrich}', r'It is \lstinline{solve}. By Hölder, \verb|x|, and Gauß.',
                  r'\begin{tabular}{ll} Tromsø & North \\ Gauß sum & 5 Å \end{tabular}', '\\begin{algorithm}\\begin{algorithmic}\n\\State go to Tromsø\n\\State then north\n\\end{algorithmic}\\end{algorithm}',
                  '\\begin{algorithm}\ngo to Tromsø \\;\nthen north \\;\n\\end{algorithm}', '\\begin{itemize}\n\\item by Gauß\n\\item and Green\n\\end{itemize}', '\\begin{thebibliography}{9}\n\\bibitem{a} C. Gauß and S. Green.\n\\end{thebibliography}']
        pairs = [*((x, '') for x in places), *(('', x) for x in places), ('By Gauß and Green, it is good.', 'By Gauß, it is good.'), *((places[n], places[n].replace(a, b)) for n, a, b in ((4, 'solve', 'x'), (5, 'North', 'South'), (5, '\\end', '\\\\ 7 Å & Weiß \\end'), (6, 'then', 'and')))]
        for pair in pairs:
            found = []
            for way in (str, by_command):
                old, new = (f'\\documentclass{{article}}\n\\begin{{document}}\nIt is here.\n\n{way(x)}\n\nIt was there.\n\\end{{document}}\n' for x in pair)
                edits, missing, _ = engine.compare(old, new)
                with tempfile.TemporaryDirectory() as t:
                    (Path(t) / f'{BEFORE}.tex').write_text(old, encoding='utf-8')
                    quotes = report.Quotes(Path(t), new)
                    said = [printed(quotes.text(kind, x)) for e in edits for kind, x in (('del', e.gone), ('add', e.come))]
                found.append((printed(engine.render(new, edits)), said, [*map(dict, check.unexplained(old, new, edits, missing))]))
            with self.subTest(pair):
                self.assertEqual(*found)

    def test_blanks_and_needless_braces_make_no_other_formula(self) -> None:
        # \bar u and \bar{u} print the same.
        same = (r'\bar u', r'\bar{u}'), (r'\hat V_n', r'\hat{V}_{n}'), (r'\frac12', r'\frac{1}{2}'), (r'\mathcal Cf', r'\mathcal{C}f'), (r'\bar\gamma^2', r'\bar{\gamma}^{2}'), ('a b', 'ab'), (r'a \alpha', r'a\alpha'), (r'\norm x', r'\norm{x}')
        other = (r'\bar uv', r'\bar{uv}'), ('x^12', 'x^{12}'), ('1{,}000', '1,000'), (r'\text{a b}', r'\text{ab}'), (r'{\bf}x', r'\bf x'), (r'\{a\}', 'a'), (r'\bar u', r'\bar v')
        for wrap in ('$%s$', r'\[%s\]', '\\begin{align}%s&=1\\end{align}', '\\begin{tabular}{ll}$%s$ & b\\\\ c & d\\end{tabular}'):
            for pairs, equal in ((same, True), (other, False)):
                for one, two in pairs:
                    with self.subTest(wrap % one, other=two):
                        first, second = ([a.key for a in atoms(wrap % x)] for x in (one, two))
                        self.assertEqual(first == second, equal)

    def test_a_formula_that_begins_a_row_ends_where_it_ends(self) -> None:
        # The $ behind \\ begins a formula. Not seen, it would take the blanks from what stands between two formulas.
        for name, how in (('tabular', '{ll}'), ('algorithmic', '[1]')):
            with self.subTest(name):
                one, two = (rf'\begin{{{name}}}{how} x & y \\ $a$ & {x} & $b$ \\ $c$ & d \end{{{name}}}' for x in ('base line', 'baseline'))
                self.assertNotEqual([a.key for a in atoms(one)], [a.key for a in atoms(two)])

    def test_a_formula_with_other_braces_is_marked_where_it_changed(self) -> None:
        page = '\\documentclass{article}\n\\begin{document}\n\\[%s\\]\n\\end{document}\n'
        for one, two, step in ((r'\bar u=\hat q_n+1', r'\bar{u}=\hat{q}_n+2', ('1', '2')), (r'\boldsymbol\alpha+x_{\mathrm a}=c', r'\boldsymbol{\alpha}+x_{\mathrm{a}}=d', ('c', 'd'))):
            with self.subTest(one):
                marks, _, _ = engine.compare(page % one, page % two)
                self.assertEqual([e.steps for e in marks], [[step]])

    def test_a_switch_of_the_document_does_not_take_the_next_command(self) -> None:
        # \ifreport \begin is no test of two commands, and the option of the float is no text.
        found = [a.key for a in atoms('\\ifreport\n\\begin{table}[ht!]\n\\fi\n\\ifx\\one\\two\n\\section{A}\n\\fi\n')]
        self.assertEqual(found, ['\\ifreport', '\\begin{table}', '\\fi', '\\ifx\\one\\two', '\\section{', 'A', '}', '\\fi'])

    def test_the_key_of_an_entry_can_stand_after_a_comment(self) -> None:
        # The style of ACM writes it so, and BibTeX does where it breaks a line. The old entries do not go between label and key.
        for source in ('\\bibitem[Abel et~al\\mbox{.}(2000)]%\n        {abel}\n', '\\bibitem{abel}\n', '\\bibitem [A]\n{ abel }\n', '\\bibitem[{A [b]}]{abel}\n'):
            with self.subTest(source):
                a = atoms(source + 'A paper.\n')[0]
                self.assertEqual((a.key, a.end), ('\\bibitem{abel}', len(source) - 1))

    def test_bibitem_before_endbibitem_is_no_environment(self) -> None:
        # Some bibliography styles close every item with \endbibitem. Read as an environment, \bibitem would lose its label and
        # key, and marks would go into the label.
        source = '\\bibitem[\\protect\\citeauthoryear{Abel et~al.}{2000}]{abel} A paper.\n\\endbibitem\n'
        self.assertIn('\\bibitem[\\protect\\citeauthoryear{Abel et~al.}{2000}]{abel}', texts(source))
        self.assertNotIn('\\begin{bibitem}', [a.key for a in atoms(source)])

    def test_percent_sign_in_an_address_is_a_character(self) -> None:
        # In the address of \href, hyperref reads % as a character. Read as a comment it would hide the closing brace, and the
        # address would be marked word by word.
        source = 'See \\href{https://example.org/a%2Fb%2Fc.ipynb}{the notebook} for it.'
        self.assertIn('\\href{https://example.org/a%2Fb%2Fc.ipynb}{the notebook}', texts(source))

    def test_proof_written_without_begin_is_an_environment(self) -> None:
        # \proof ... \endproof, as some journal classes write it. Read as two commands, a deleted proof would go into a box
        # together with its \endproof, which is not allowed there.
        source = '\\proof{Proof of the lemma.} We show it. \\qed \\endproof Next.'
        found = atoms(source)
        self.assertEqual([a.key for a in found if a.key.startswith(('\\begin{', '\\end{'))], ['\\begin{proof}[', '\\end{proof}'])
        self.assertTrue(all(a.kind == 'struct' for a in found if a.key.startswith(('\\begin{', '\\end{'))))

    def test_an_address_is_not_running_text(self) -> None:
        # The argument of an unknown command is read as text only if it has words with blanks between them. An e-mail address read
        # as text would be marked inside \ead, which elsarticle does not survive.
        source = '\\ead{someone@mail.maths.example.org} \\remark{This is a longer remark, with several words.}'
        found = atoms(source)
        self.assertEqual((found[0].kind, source[found[0].start:found[0].end]), ('call', '\\ead{someone@mail.maths.example.org}'))
        self.assertIn('remark', [a.key for a in found if a.kind == 'word'])

    def test_a_percent_sign_after_a_line_end_begins_a_comment(self) -> None:
        # In \\% the two backslashes end a row, and the percent sign after them begins a comment. Read as an escaped percent sign,
        # the comment would be a part of the formula: one in which only it changes would be listed with nothing to show, and an
        # \end{align} in it would end the environment.
        self.assertEqual(plain('$$ a = b \\\\% a remark\n c = d $$'), plain('$$ a = b \\\\\n c = d $$'))
        self.assertIn('\\%', plain('$$ 50\\% $$'))
        source = '\\begin{align} a \\\\% \\end{align} in a remark\n b \\end{align} rest'
        self.assertEqual(texts(source)[0], '\\begin{align} a \\\\% \\end{align} in a remark\n b \\end{align}')

    def test_a_chapter_begins_a_block(self) -> None:
        # Two chapters with no blank line between them, as latexpand leaves them after \include. If \chapter did not begin a
        # block, both would be one block in the version without the figure, and the first would come out deleted and added whole.
        old = ('\\documentclass{report}\n\\begin{document}\n\\chapter{One}\nThis is the first version of chapter one.\n'
               '\\begin{figure}\\caption{A box.}\\end{figure}\n\\chapter{Two}\nChapter two came after it.\n\\end{document}\n')
        new = old.replace('first', 'second').replace('\\begin{figure}\\caption{A box.}\\end{figure}\n', '')
        marks, _, _ = engine.compare(old, new)
        self.assertEqual([(e.kind, e.gone, e.come) for e in marks], [('del', 'first', ''), ('add', '', 'second'), ('del', 'A box.', '')])

    def test_an_overlay_specification_belongs_to_its_command(self) -> None:
        # beamer writes \item<3-> for an item that shows from the third slide on. Read as words, the specification of an added
        # item would go inside the mark: it would be printed, and the item would show on every slide.
        slides = ('\\documentclass{beamer}\n\\begin{document}\n\\begin{frame}<1-2>{A title}\n\\begin{itemize}\n\\item<3-> A point.\n'
                  '\\end{itemize}\n\\end{frame}\n\\end{document}\n')
        got = [slides[a.start:a.end] for a in read(slides)[0]]
        self.assertIn('\\item<3->', got)
        self.assertIn('\\begin{frame}<1-2>{', got)
        self.assertNotIn('<', got)
        # beamer takes it after a blank as well.
        apart = slides.replace('\\item<3->', '\\item <3->')
        self.assertIn('\\item <3->', [apart[a.start:a.end] for a in read(apart)[0]])
        # After another command it is text, and not to be lost without a message.
        self.assertIn('body', texts(slides.replace('A point.', 'A point {\\tt <body>}.')))
        # Only beamer has them: in another class the same characters are text.
        article = slides.replace('{beamer}', '{article}')
        self.assertIn('<', [article[a.start:a.end] for a in read(article)[0]])

    def test_the_title_of_a_frame_is_compared(self) -> None:
        # The braced group after \begin{frame} is no argument to leave out of the comparison: a changed title would be neither
        # marked nor listed.
        old = '\\documentclass{beamer}\n\\begin{document}\n\\begin{frame}{Results}\nSome text.\n\\end{frame}\n\\end{document}\n'
        marks, missing, _ = engine.compare(old, old.replace('{Results}', '{Main Results}'))
        self.assertEqual([(e.kind, e.gone, e.come) for e in marks], [('add', '', 'Main')])
        self.assertEqual(missing, [])

    def test_the_title_of_an_environment_is_compared_when_a_group_follows_it(self) -> None:
        # The group is not the argument. Taken for it, the title before it would be left out, without a mark or an entry in the
        # list.
        old = '\\documentclass{article}\n\\begin{document}\n\\begin{remark}[On the old bound]{\\rm We note that it is sharp.}\\end{remark}\n\\end{document}\n'
        marks, missing, _ = engine.compare(old, old.replace('old bound', 'new bound').replace('is sharp', 'is not sharp'))
        self.assertEqual([(e.kind, e.gone, e.come) for e in marks], [('del', 'old', ''), ('add', '', 'new'), ('add', '', 'not')])
        self.assertEqual(missing, [])
        # The other order.
        old = '\\documentclass{article}\n\\begin{document}\n\\begin{exercise}{The heat equation on a ball}[10 points] Solve it.\\end{exercise}\n\\end{document}\n'
        marks, missing, _ = engine.compare(old, old.replace('heat', 'wave').replace('10', '20'))
        self.assertEqual([(e.kind, e.gone, e.come) for e in marks], [('del', 'heat', ''), ('add', '', 'wave'), ('del', '10', ''), ('add', '', '20')])
        self.assertEqual(missing, [])

    def test_a_changed_argument_that_no_mark_shows_is_listed(self) -> None:
        # A width, a placement, a short title or an overlay belongs to its command, and a change in it would not show at all.
        for old, new, rest in (('\\begin{minipage}{0.4\\textwidth}', '\\begin{minipage}{0.5\\textwidth}', 'Some text.\\end{minipage}'),
                               ('\\begin{figure}[ht]', '\\begin{figure}[p]', 'Some text.\\end{figure}'),
                               ('\\begin{center}{\\Large Old Title}', '\\begin{center}{\\Large New Title}', 'Some text.\\end{center}'),
                               ('\\begin{remark}[Case $p=2$]', '\\begin{remark}[Case $p=3$]', 'Some text.\\end{remark}'),
                               ('\\only<2>{', '\\only<3>{', 'Some text.}'), ('\\item<2->', '\\item<3->', ' Some text.'), ('\\item<2->[', '\\item<3->[', 'Name] Some text.')):
            page = f'\\documentclass{{beamer}}\n\\begin{{document}}\n{old}{rest}\n\\end{{document}}\n'
            marks, missing, _ = engine.compare(page, page.replace(old, new))
            self.assertEqual((marks, [(x.kind, x.text) for x in missing]), ([], [('del', old), ('add', new)]))

    def test_a_short_title_that_came_or_went_is_listed(self) -> None:
        # So are the words of a \caption[...]{ that is new.
        page = '\\documentclass{article}\n\\begin{document}\nSome words.\n\n%s\n\\end{document}\n'
        for part, head in (('\\begin{figure}\n\\caption[Two ponds]{The ponds behind the mill.}\n\\end{figure}', '\\caption[Two ponds]{...}'),
                           ('\\section[The mill]{The mill and its two ponds}\n\nIt grinds.', '\\section[The mill]{...}')):
            for kind, old, new in (('add', '', part), ('del', part, '')):
                marks, missing, _ = engine.compare(page % old, page % new)
                self.assertIn((kind, head), [(x.kind, x.text) for x in missing])
                self.assertEqual(check.unexplained(page % old, page % new, marks, missing), ({}, {}))

    def test_the_settings_of_a_slide_are_no_title(self) -> None:
        # Marked as the name of a theorem is, they would stop beamer at each, and the marks would go out one by one.
        page = '\\documentclass{beamer}\n\\begin{document}\n%s\\end{document}\n'
        slide = ('\\begin{frame}[plain]\n\\begin{columns}[T,onlytextwidth]\n\\begin{column}[bottom]{0.5\\textwidth}\nA half.\n\\end{column}\n\\end{columns}\n\\end{frame}\n')
        marks, _, _ = engine.compare(page % '', page % slide)
        self.assertEqual([e.come for e in marks], ['A half.'])

    def test_a_slide_that_went_stands_between_the_others(self) -> None:
        # In the next one it would run off the slide.
        def slide(title: str, *points: str) -> str:
            return f'\\begin{{frame}}{{{title}}}\n\\begin{{itemize}}\n' + ''.join(f'\\item {x}\n' for x in points) + '\\end{itemize}\n\\end{frame}\n\n'

        page = '\\documentclass{beamer}\n\\begin{document}\n%s\\end{document}\n'
        first, last = slide('Rivers', 'Water runs to the sea.', 'Bridges are narrow.'), slide('Hills', 'Paths climb in turns.', 'Sheep graze there.')
        lakes, ice = slide('Lakes', 'A lake keeps the rain.', 'Fish winter at the bottom.'), slide('Ice', 'It carries a man.')
        new = page % (first + last)
        for gone, words in ((lakes, ['Lakes', 'bottom']), (lakes + '\\section{Winter}\n\n' + ice, ['Lakes', 'Winter', 'Ice', 'carries'])):
            for old in (first + gone + last, first.replace('narrow', 'low') + gone + last.replace('Paths climb', 'A path climbs')):
                marks, _, _ = engine.compare(page % old, new)
                told = [(p.at, p.levels[0]) for e in sorted(marks, key=lambda e: e.at) if e.kind == 'del' for p in e.pieces]
                spots = [next(at for at, text in told if w in text) for w in words]
                for at in spots:
                    self.assertEqual(new.count('\\begin{frame}', 0, at), new.count('\\end{frame}', 0, at))
                whole = ' '.join(text for _, text in told)
                self.assertEqual(sorted(words, key=whole.index), words)
        # The slides on both sides of it became one.
        old, new = (page % ''.join(f'\\begin{{frame}}{{{x}}}\n{text}\n\\end{{frame}}\n\n' for x, text in slides) for slides in (
            (('Rivers', 'Water runs.'), ('Lakes', 'A lake keeps the rain.'), ('Hills', 'Paths climb.')), (('Rivers', 'Water runs.\n\nPaths climb.'),)))
        marks, _, _ = engine.compare(old, new)
        self.assertEqual([e.at > new.index('\\end{frame}') for e in marks if 'keeps' in e.gone], [True])

    def test_a_changed_command_around_text_that_stayed_is_listed(self) -> None:
        # No mark shows it, and the command does not say that there are no changes.
        for old, new in (('\\section{', '\\subsection{'), ('\\textbf{', '\\emph{'), ('\\While{$k<10$}{', '\\While{$k<20$}{')):
            page = f'\\documentclass{{article}}\n\\begin{{document}}\n{old}Compute the next value of the solution.}}\n\\end{{document}}\n'
            marks, missing, _ = engine.compare(page, page.replace(old, new))
            self.assertEqual((marks, [(x.kind, x.text) for x in missing]), ([], [('del', old + '...}'), ('add', new + '...}')]))
        page = '\\documentclass{article}\n\\begin{document}\n\\begin{equation} x=1 \\end{equation}\n\\end{document}\n'
        _, missing, _ = engine.compare(page, page.replace('{equation}', '{equation*}'))
        self.assertEqual([x.text for x in missing], ['\\begin{equation}', '\\begin{equation*}'])

    def test_an_item_is_listed_only_when_no_mark_shows_it(self) -> None:
        page = '\\documentclass{article}\n\\begin{document}\n\\begin{itemize}\n\\item First point.\n\nSecond point.\n\\end{itemize}\n\\end{document}\n'
        for new, shown, listed in ((page.replace('\n\nSecond', '\n\\item A new point here.\n\nSecond'), ['add'], []), (page.replace('\n\nSecond', '\n\n\\item Second'), [], ['\\item']),
                                   (page.replace('Second point', '\\item \\textbf{Second} point'), [], ['\\item', '\\textbf{...}'])):
            marks, missing, _ = engine.compare(page, new)
            self.assertEqual(([e.kind for e in marks], [x.text for x in missing]), (shown, listed))

    def test_a_percent_sign_in_code_is_a_character(self) -> None:
        # Read as the start of a comment, it would hide a change after it in its line.
        for old, new in (('\\begin{lstlisting}\nprintf("%d", x)\n\\end{lstlisting}', '\\begin{lstlisting}\nprintf("%s", y)\n\\end{lstlisting}'),
                         ('\\begin{verbatim}\n7 % 2\n\\end{verbatim}', '\\begin{verbatim}\n7 % 3\n\\end{verbatim}'),
                         ('\\begin{BVerbatim}\nif x:\n    y\n\\end{BVerbatim}', '\\begin{BVerbatim}\nif x:\n  y\n\\end{BVerbatim}'),
                         ('\\begin{python}\nx = 1 % 2\n\\end{python}', '\\begin{python}\nx = 1 % 3\n\\end{python}'),
                         # Manuals show code and its result with these.
                         ('\\begin{tcblisting}{}\n\\emph{old}\n\\end{tcblisting}', '\\begin{tcblisting}{}\n\\emph{new}\n\\end{tcblisting}'),
                         ('\\begin{dispExample*}{}\n\\emph{old}\n\\end{dispExample*}', '\\begin{dispExample*}{}\n\\emph{new}\n\\end{dispExample*}'),
                         ('\\begin{LTXexample}\n\\emph{old}\n\\end{LTXexample}', '\\begin{LTXexample}\n\\emph{new}\n\\end{LTXexample}'),
                         ('\\begin{ccode}\nx = old\n\\end{ccode}', '\\begin{ccode}\nx = new\n\\end{ccode}'),
                         ('\\verb|%d|', '\\verb|%s|'), ('\\lstinline{%d}', '\\lstinline{%s}'),
                         ('\\lstinline[language=C]|%d|', '\\lstinline[language=C]|%s|'), ('\\mintinline{c}{%d}', '\\mintinline{c}{%s}'),
                         ('\\Verb|%d|', '\\Verb|%s|')):
            page = f'\\documentclass{{article}}\n\\lstnewenvironment{{python}}{{}}{{}}\n\\newminted{{c}}{{}}\n\\begin{{document}}\nCode: {old} and more.\n\\end{{document}}\n'
            marks, missing, _ = engine.compare(page, page.replace(old, new))
            # The code is marked or listed whole: a mark inside it would be printed as code.
            self.assertEqual([e.come for e in marks if e.come], [new])
            self.assertEqual([e.gone.removeprefix('\\mbox{').removesuffix('}') if e.gone.startswith('\\mbox') else e.gone for e in marks if e.gone] + [x.text for x in missing], [old])

    def test_the_name_of_a_method_is_no_code(self) -> None:
        # \mint of minted takes code, and a document can have a \mint of its own. Read as code, all up to the next comma would be
        # one piece.
        self.assertEqual(texts('We present \\mint, which learns, and more')[2:6], ['\\mint', ',', 'which', 'learns'])

    def test_chinese_and_japanese_are_compared_by_character(self) -> None:
        # They are written without blanks. Read as one word, a clause in which two characters change would be deleted and added
        # whole.
        self.assertEqual(texts('用 Newton 方法。まず'), ['用', 'Newton', '方', '法', '。', 'ま', 'ず'])
        old = '\\documentclass{ctexart}\n\\begin{document}\n我们回顾连续问题的基本性质。\n\\end{document}\n'
        marks, _, _ = engine.compare(old, old.replace('基本', '主要'))
        self.assertEqual([(e.kind, e.gone, e.come) for e in marks], [('del', '基本', ''), ('add', '', '主要')])
        # No blank is put beside the deleted text, where the document has none.
        self.assertEqual(marks[0].pieces[0].levels[0], '\\TCdel{基本}')

    def test_what_tex_does_not_read_is_no_change(self) -> None:
        # Text behind the first \end{document} is not read, also when a second one follows, nor is text that is switched off.
        page = '\\documentclass{article}\n%s\\begin{document}\nFirst words.%s\n\nLast words.\n\\end{document}\n%s'
        for form in ('%% %s', '\n%% %s', '\n\\begin{comment}\n%s\n\\end{comment}', ' \\iffalse %s \\fi'):
            for old, new in ((form % 'old', form % 'new'), ('', form % 'new'), (form % 'old', '')):
                self.assertEqual(engine.compare(page % ('', old, ''), page % ('', new, ''))[:2], ([], []), form)
        for old, new in (('An old draft.', 'A new one.'), ('', 'A draft.')):
            self.assertEqual(engine.compare(page % ('% old\n', '', old + '\n\\end{document}'), page % ('% new\n', '', new + '\n\\end{document}'))[:2], ([], []))

    def test_what_prints_is_no_comment(self) -> None:
        # The other branch of \iffalse prints, and so does a theorem named `comment`.
        page = '\\newtheorem{comment}{Comment}\n\\begin{document}\nFirst words.\n%s\nLast words.\n\\end{document}\n'
        marks, missing, _ = engine.compare(page % '\\iffalse 0.12 off \\else It says 0.12. \\fi', page % '\\iffalse 0.77 off \\else It says 0.77. \\fi')
        self.assertEqual(([(e.gone, e.come) for e in marks], missing), ([('0.12', ''), ('', '0.77')], []))
        for own in ('\\newtheorem{comment}{Comment}', '\\spnewtheorem{comment}{Comment}{}{}', '\\includecomment{comment}'):
            told = page.replace('\\newtheorem{comment}{Comment}', own) % '\\begin{comment} It says 0.12. \\end{comment}'
            marks, missing, _ = engine.compare(told, told.replace('0.12', '0.77'))
            self.assertEqual((marks, [x.kind for x in missing]), ([], ['del', 'add']), own)

    def test_a_picture_in_the_argument_of_a_command_is_a_picture(self) -> None:
        # In \subfloat it is no word to be coloured and underlined.
        for command in ('\\subfloat[t]', '\\subfloat', '\\fbox', '\\makebox[3cm][c]', '\\own'):
            for picture in ('\\includegraphics[width=3cm]{a}', '\\begin{tikzpicture}\\draw (0,0);\\end{tikzpicture}'):
                self.assertEqual([a.kind for a in atoms(f'{command}{{{picture}}}')], ['struct', 'picture', 'struct'])
        settings = '\\adjustbox{trim=0.2cm 0.2cm 1.5cm 0.2cm, clip, center, max width=3cm}{\\includegraphics{a}}'  # printed as a caption
        self.assertEqual([a.kind for a in atoms(settings)], ['struct', 'picture', 'struct'])
        for caption in ('[Noisy]', '[$K=3$]', '{The noisy data of it}'):
            self.assertEqual([a.kind for a in atoms(f'\\subfloat{caption}{{\\includegraphics{{a}}}}') if a.kind != 'word'], ['struct', *['math'] * ('$' in caption), 'struct', 'picture', 'struct'])

    def test_the_document_ends_at_the_first_end_that_tex_reads(self) -> None:
        end = '\\end{document}'
        page = '\\newcommand{\\own}{%s}\\lstnewenvironment{mine}{}{}\n\\begin{document}\n%%s\nLast.\n%s\nDraft.\n%s\n' % ((end,) * 3)
        for hides in ('5\\%%', '%% %s', '\\verb|%s|', '\\verb*+%s+', '\\lstinline|%s|', '\\newcommand{\\stop}{%s}', '\\ifshort%s\\fi', '\\ifshort\n\\else\n%s\n\\fi', '\\iftoggle{short}{%s}{}', '\\ifthenelse{\\boolean{short}}{}{%s}', '|%s|', '\\iffalse %s \\fi', *(f'\\begin{{{x}}}\n%s\n\\end{{{x}}}' for x in ('verbatim', 'verbatim*', 'lstlisting', 'mine', 'comment'))):
            text = page % (hides % (end if '%s' in hides else ()))
            self.assertEqual(text[end_document(text):], f'{end}\nDraft.\n{end}\n', hides)
        by_macro = '\\begin{document}\nA macro ends it.'
        self.assertEqual(end_document(by_macro), len(by_macro))

    def test_a_formula_that_holds_a_drawn_picture_and_nothing_else_is_that_picture(self) -> None:
        picture = '\\begin{tikzcd} A \\arrow[r] & B \\end{tikzcd}'
        for before, behind in (('\\[ ', '. \\]'), ('$$', '$$'), ('\\begin{equation}\\label{x} ', '\\label{y}\\end{equation}'), ('\\[ x = ', '\\]'), ('\\[', ' + 1\\]')):
            found = [(a.kind, (before + picture + behind)[a.start:a.end]) for a in atoms(before + picture + behind)]
            alone = '=' not in before and '+' not in behind
            self.assertEqual(found, [('struct', before), ('picture', picture), ('struct', behind)] if alone else [('display', before + picture + behind)])

    def test_the_lines_of_an_algorithm(self) -> None:
        # Where each line begins, for the packages in which a command begins it and for the one in which \\; ends it.
        def lines(source: str) -> list[str]:
            (block,) = (a for a in atoms(source) if a.kind == 'lines')
            out: list[str] = []
            for a in block.inner[1:-1]:
                out += [''] if a.par or not out else []
                out[-1] += f'{a.key} '
            return [x.strip() for x in out]

        self.assertEqual(lines('\\begin{algorithmic}[1]\\Require a list\n\\If{$x$ is large} \\Comment{rare}\n\\State go\n on\n\\EndIf\\end{algorithmic}'),
                         ['\\item\\Require a list', '\\item\\If { x is large } \\Comment { rare }', '\\item\\State go on', '\\item\\EndIf'])
        self.assertEqual(lines('\\begin{algorithm}[H]\\SetAlgoLined\n\\KwIn{a list}\n$a \\; b$ is set\\;\n\\If{$x$ is large}{go\n on\\tcp*[f]{rare}\n\\Foo{$x$}\\;}\n\\Return $x$\\;\\end{algorithm}'),
                         ['\\SetAlgoLined', '\\item\\KwIn { a list }', 'a\\;b is set \\;', '\\item\\If { x is large }', '\\item{If1', 'go on \\tcp*[f] { rare }', '\\Foo{$x$} \\;', '\\item}If1', '\\Return x \\;'])
        self.assertEqual(lines('\\algnewcommand\\Data{\\item[Data:]}\\begin{algorithmic}\\State go\n\\Data a list\\end{algorithmic}'), ['\\item\\State go', '\\item\\Data a list'])
        # One that is written as text has no lines of its own.
        self.assertEqual([a.kind for a in atoms('\\begin{algorithm}\\textbf{Input:} $a \\; b$\n\nDo it.\\end{algorithm}') if a.kind == 'lines'], [])


if __name__ == '__main__':
    unittest.main()
