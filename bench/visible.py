"""Read the marked PDFs back and count the marked passages that are printed in the colour of their mark.

    visible.py [paper ...]

Only passages of plain words with at least 12 letters are looked for, since a formula does not come back from a PDF as
its source. The list at the end is left out on both sides. Needs mutool.
"""
from __future__ import annotations

import html
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parent / 'tests')]

from made import LIST

from amendiff.reader import group_end
from amendiff.report import LIST_HEAD

DATA = HERE.parent / 'data'
COLOUR = {'TCadd': (38, 96, 164), 'TCdel': (176, 58, 72)}
LIGATURES = {'\ufb00': 'ff', '\ufb01': 'fi', '\ufb02': 'fl', '\ufb03': 'ffi', '\ufb04': 'ffl'}
CHAR = re.compile(r'<char [^>]*?c="([^"]*)"[^>]*?color="#?([0-9a-fA-F]{6})"|<char [^>]*?color="#?([0-9a-fA-F]{6})"[^>]*?c="([^"]*)"')


def letters(s: str) -> str:
    return re.sub(r'[^A-Za-z]', '', ''.join(LIGATURES.get(c, c) for c in s)).lower()


def one(paper: str) -> tuple[str, dict[str, list[int]], list[tuple[str, str]], bool]:
    """For each mark: passages looked for, found in its colour, found in another colour; the first ones not found; and
    whether the list of changes is printed."""
    pdf = next((DATA / 'w' / paper).rglob('marked.pdf'))
    page = subprocess.run(['mutool', 'draw', '-q', '-F', 'stext', '-o', '-', pdf], capture_output=True, text=True, errors='replace', check=False, encoding='utf-8').stdout
    source = pdf.with_suffix('.tex').read_text(errors='replace', encoding='utf-8').partition(LIST_HEAD)[0]
    source = source[source.index('\\begin{document}'):]
    chars = [(c, m[2] or m[3]) for m in CHAR.finditer(page) if (c := html.unescape(m[1] if m[1] is not None else m[4])).strip()]
    starts = [m.start() for m in LIST.finditer(''.join(c[0] for c, _ in chars))]
    chars = chars[:starts[-1]] if starts else chars
    seen, other = {k: '' for k in COLOUR}, ''
    for char, colour in chars:
        rgb = [int(colour[a:a + 2], 16) for a in (0, 2, 4)]
        mark = next((k for k, v in COLOUR.items() if all(abs(a - b) < 4 for a, b in zip(v, rgb))), None)
        if mark:
            seen[mark] += char
        else:
            other += char
    seen, other = {k: letters(v) for k, v in seen.items()}, letters(other)
    counts = {k: [0, 0, 0] for k in COLOUR}
    lost = []
    for m in re.finditer(r'\\(TCadd|TCdel)(?:box)?(?=\{)', source):
        text = source[m.end() + 1:group_end(source, m.end()) - 1]
        if re.search(r'[\\$]', text) or len(wanted := letters(text)) < 12:
            continue
        found = wanted in seen[m[1]]
        counts[m[1]][0] += 1
        counts[m[1]][1] += found
        counts[m[1]][2] += not found and wanted in other
        if not found:
            lost.append((m[1], text[:70].replace('\n', ' ')))
    return paper, counts, lost, bool(starts)


if __name__ == '__main__':
    papers = sys.argv[1:] or sorted({next(q.name for q in [p, *p.parents] if re.fullmatch(r'\d{4}\.\d{5}', q.name)) for p in (DATA / 'w').rglob('marked.pdf')})
    total, lists = [0, 0, 0], 0
    with ThreadPoolExecutor(6) as pool:
        for paper, counts, lost, listed in pool.map(one, papers):
            lists += listed
            print(paper, {k: f'{v[1]}/{v[0]} printed in colour, {v[2]} in black' for k, v in counts.items()}, lost[:3], '' if listed else 'NO LIST IN THE PDF')
            total = [x + sum(v[k] for v in counts.values()) for k, x in enumerate(total)]
    print('all:', total[1], 'of', total[0], 'printed in the colour of the mark;', total[2], 'more printed in another colour;', lists, 'of', len(papers), 'PDFs have the list')
