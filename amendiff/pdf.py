"""The glyphs that a PDF made by TeX prints: the text, place, size, colour and font of each.

It reads what pdfTeX, LuaTeX and xdvipdfmx write, and no more than that: no encryption and no damaged files. The pictures
that a document includes are left out, since both versions print them as they are.
"""
from __future__ import annotations

import re
import zlib
from math import inf
from pathlib import Path
from typing import Any, NamedTuple

SPACE = rb'\x00\t\n\f\r '
STRING = rb'\((?:[^()\\]|\\.|\((?:[^()\\]|\\.|\((?:[^()\\]|\\.)*\))*\))*\)'  # parentheses in pairs, three deep
NUMBER = rb'[+-]?(?:\d+(?:\.\d*)?|\.\d+)'
# Comments are passed over, and so are the lines and curves of drawings, which are most of some pages.
TOKEN = re.compile(rb'(?s)%[^\r\n]*|(?>(?:' + NUMBER + rb'\s+){2,6})(?:[mlcvy]|re)\b|(' + STRING + rb'|/[^' + SPACE + rb'()<>\[\]{}/%]*|<<|>>|[\[\]]|<[0-9A-Fa-f\s]*>|' + NUMBER + rb'|[A-Za-z\'"][A-Za-z0-9*\'"]*)')
ESCAPE = re.compile(rb'(?s)\\([0-7]{1,3}|\r\n|.)')
ESCAPED = {b'n': b'\n', b'r': b'\r', b't': b'\t', b'b': b'\b', b'f': b'\f', b'\n': b'', b'\r': b'', b'\r\n': b''}
OBJECT = re.compile(rb'(?<!\d)(\d+) 0 obj\b')
NOTES = ('CreationDate', 'ModDate', 'LastModified', 'Producer', 'Creator', 'PTEX.Fullbanner', 'Metadata', 'Length')
END = re.compile(rb'\bendobj\b|\bstream\r?\n')
# Characters that stand for more than one letter, by their names in an encoding, in Unicode, and by their places in the
# fonts of TeX that come without either.
JOINED = {'ff': 'ff', 'fi': 'fi', 'fl': 'fl', 'ffi': 'ffi', 'ffl': 'ffl', 'f_f': 'ff', 'f_i': 'fi', 'f_l': 'fl', 'f_f_i': 'ffi', 'f_f_l': 'ffl', 'hyphen': '-', 'dotlessi': 'i', 'dotlessj': 'j'}
LIGATURES = {'\ufb00': 'ff', '\ufb01': 'fi', '\ufb02': 'fl', '\ufb03': 'ffi', '\ufb04': 'ffl'}
OLD_TEXT = {11: 'ff', 12: 'fi', 13: 'fl', 14: 'ffi', 15: 'ffl', 16: 'i', 17: 'j'}
OLD_FONT = re.compile(r'CM(?!SY|MI|EX)')

Matrix = tuple[float, float, float, float, float, float]
Object = tuple[Any, bytes | None]  # a value, and the bytes of its stream when it has one
UNIT: Matrix = (1, 0, 0, 1, 0, 0)
BROKEN = (AssertionError, AttributeError, IndexError, KeyError, StopIteration, TypeError, ValueError, zlib.error)  # what a file of another kind can raise here


class Ref(NamedTuple):
    number: int


class Glyph(NamedTuple):
    text: str  # '' for a character that has no letters, such as a sign of a font of symbols without names
    x: float
    y: float
    width: float
    size: float
    colour: tuple[float, ...]
    font: str


class Page(NamedTuple):
    box: list[float]  # left, bottom, right, top
    glyphs: list[Glyph]  # in the order in which they are set
    text: tuple[float, float] = (-inf, inf)  # the heights between which the text stands, without the head and the foot

    def outside(self, g: Glyph) -> bool:
        return not self.text[0] <= g.y <= self.text[1]

    def holds(self, g: Glyph) -> bool:
        left, bottom, right, top = self.box
        return left - 1 <= g.x and g.x + g.width <= right + 1 and bottom - 1 <= g.y <= top + 1


def times(a: Matrix, b: Matrix) -> Matrix:
    return (a[0] * b[0] + a[1] * b[2], a[0] * b[1] + a[1] * b[3], a[2] * b[0] + a[3] * b[2], a[2] * b[1] + a[3] * b[3],
            a[4] * b[0] + a[5] * b[2] + b[4], a[4] * b[1] + a[5] * b[3] + b[5])


def tokens(data: bytes, start: int = 0, end: int | None = None) -> list[bytes]:
    return [m[1] for m in TOKEN.finditer(data, start, len(data) if end is None else end) if m[1] is not None]


def value(found: list[bytes], i: int) -> tuple[Any, int]:
    """The value that begins at a token, and where the next one begins. Numbers are floats, and names are strings."""
    t = found[i]
    if t == b'<<':
        table: dict[str, Any] = {}
        i += 1
        while found[i] != b'>>':
            key = found[i][1:].decode('latin-1')
            table[key], i = value(found, i + 1)
        return table, i + 1
    if t == b'[':
        items = []
        i += 1
        while found[i] != b']':
            x, i = value(found, i)
            items.append(x)
        return items, i + 1
    if t[:1] == b'/':
        return t[1:].decode('latin-1'), i + 1
    if t[:1] == b'(':
        return ESCAPE.sub(lambda m: bytes([int(m[1], 8) & 255]) if m[1][:1].isdigit() else ESCAPED.get(m[1], m[1]), t[1:-1]), i + 1
    if t[:1] == b'<':
        digits = b''.join(t[1:-1].split())
        return bytes.fromhex((digits + b'0' * (len(digits) % 2)).decode()), i + 1
    if t.isdigit() and found[i + 2:i + 3] == [b'R']:
        return Ref(int(t)), i + 3
    return float(t) if t[:1] in b'+-.0123456789' else {b'true': True, b'false': False}.get(t), i + 1


def unpacked(head: dict[str, Any], body: bytes | None) -> bytes:
    kind = head.get('Filter')
    if kind in ('FlateDecode', ['FlateDecode']):
        return zlib.decompressobj().decompress(body or b'')
    return b'' if kind else body or b''


class Pdf:
    def __init__(self, data: bytes) -> None:
        self.objects: dict[int, Object] = {}
        self.fonts: dict[int, Font] = {}
        packed, at = [], 0
        while (m := OBJECT.search(data, at)) and (stop := END.search(data, m.end())):
            head, body, at = value(tokens(data, m.end(), stop.start()) or [b'null'], 0)[0], None, stop.end()
            if stop[0].startswith(b'stream'):
                length = head.get('Length')
                at = at + int(length) if isinstance(length, float) else data.find(b'endstream', at)
                body = data[stop.end():at]
                if head.get('Type') == 'ObjStm':
                    packed.append((unpacked(head, body), int(head['First'])))
            self.objects[int(m[1])] = head, body
        for text, first in packed:
            numbers = [int(x) for x in text[:first].split()]
            places = [*numbers[1::2], len(text) - first]
            for n, a, b in zip(numbers[::2], places, places[1:]):
                self.objects[n] = value(tokens(text, first + a, first + b), 0)[0], None

    def get(self, x: Any) -> Any:
        """A value, or what a reference to one leads to."""
        while isinstance(x, Ref):
            x = self.objects.get(x.number, (None, None))[0]
        return x

    def stream(self, x: Any) -> bytes:
        return b'\n'.join(unpacked(*self.objects[r.number]) for r in ([x] if isinstance(x, Ref) else self.get(x) or []))

    def pages(self) -> list[Page]:
        out: list[Page] = []

        def walk(node: dict[str, Any], given: dict[str, Any]) -> None:
            node = given | node
            if node.get('Type') == 'Pages':
                for kid in self.get(node['Kids']):
                    walk(self.get(kid), {k: node[k] for k in ('MediaBox', 'Resources') if k in node})
            else:
                glyphs: list[Glyph] = []
                self.show(self.stream(node.get('Contents')), self.get(node.get('Resources')) or {}, UNIT, (0.0,), glyphs)
                out.append(Page([self.get(x) for x in self.get(node['MediaBox'])], glyphs))

        walk(self.get(next(x['Pages'] for x, _ in self.objects.values() if isinstance(x, dict) and x.get('Type') == 'Catalog')), {})
        return out

    def font(self, ref: Ref) -> Font:
        if ref.number not in self.fonts:
            self.fonts[ref.number] = Font(self, self.get(ref))
        return self.fonts[ref.number]

    def show(self, content: bytes, resources: dict[str, Any], ctm: Matrix, colour: tuple[float, ...], out: list[Glyph], depth: int = 0) -> None:
        """Follows the operators of a page, or of a box that TeX saved, and adds what they print to `out`."""
        fonts, forms = self.get(resources.get('Font')) or {}, self.get(resources.get('XObject')) or {}
        text = line = UNIT  # where the next glyph stands, and where the line began
        font: Font | None = None
        size = lead = rise = between = blank = 0.0
        scale = 1.0
        kept: list[tuple[Matrix, tuple[float, ...], Font | None, float, float, float, float, float, float]] = []
        args: list[Any] = []
        found, i = tokens(content), 0
        while i < len(found):
            if found[i][:1] in b'+-.0123456789':
                args.append(float(found[i]))
                i += 1
                continue
            if found[i][:1] in b'/([<':
                x, i = value(found, i)
                args.append(x)
                continue
            name, i = found[i].decode('latin-1'), i + 1
            if name in ('T*', "'", '"'):
                line = text = times((1, 0, 0, 1, 0, -lead), line)
            if name in ('Tj', 'TJ', "'", '"') and font:
                m, along = times(text, ctm), 0.0
                stretch, area = (m[0] ** 2 + m[1] ** 2) ** .5, abs(m[0] * m[3] - m[1] * m[2]) ** .5
                for part in args[-1] if isinstance(args[-1], list) else args[-1:]:
                    if isinstance(part, float):
                        along -= part / 1000 * size * scale
                        continue
                    for code in font.codes(part):
                        width = font.widths.get(code, font.default) * size * scale
                        out.append(Glyph(font.letters(code), m[0] * along + m[2] * rise + m[4], m[1] * along + m[3] * rise + m[5], width * stretch, size * area, colour, font.name))
                        along += width + (between + (blank if code == 32 and not font.wide else 0)) * scale
                text = times((1, 0, 0, 1, along, 0), text)
            elif name in ('Td', 'TD'):
                line = text = times((1, 0, 0, 1, args[-2], args[-1]), line)
                lead = -args[-1] if name == 'TD' else lead
            elif name == 'Tm':
                a, b, c, d, e, f = args[-6:]
                line = text = (a, b, c, d, e, f)
            elif name == 'BT':
                line = text = UNIT
            elif name == 'Tf':
                font, size = self.font(fonts[args[-2]]), args[-1]
            elif name == 'q':
                kept.append((ctm, colour, font, size, lead, rise, between, blank, scale))
            elif name == 'Q' and kept:
                ctm, colour, font, size, lead, rise, between, blank, scale = kept.pop()
            elif name == 'cm':
                a, b, c, d, e, f = args[-6:]
                ctm = times((a, b, c, d, e, f), ctm)
            elif name in ('g', 'rg', 'k', 'sc', 'scn'):
                colour = tuple(x for x in args if isinstance(x, float))
            elif name == 'TL':
                lead = args[-1]
            elif name == 'Ts':
                rise = args[-1]
            elif name == 'Tc':
                between = args[-1]
            elif name == 'Tw':
                blank = args[-1]
            elif name == 'Tz':
                scale = args[-1] / 100
            elif name == 'Do' and depth < 5 and args[-1] in forms:
                form = self.get(forms[args[-1]])
                if form.get('Subtype') == 'Form' and not any(k.startswith('PTEX.') for k in form):  # these came with a picture
                    a, b, c, d, e, f = form.get('Matrix') or UNIT
                    self.show(self.stream(forms[args[-1]]), self.get(form.get('Resources')) or resources, times((a, b, c, d, e, f), ctm), colour, out, depth + 1)
            elif name == 'ID':  # the bytes of a small picture
                i = next((k for k in range(i, len(found)) if found[k] == b'EI'), len(found))
            args.clear()


class Font:
    """The widths of the characters of a font, and the letters that they stand for."""

    def __init__(self, pdf: Pdf, d: dict[str, Any]) -> None:
        self.name = d.get('BaseFont', '').rpartition('+')[2]
        self.wide = d.get('Subtype') == 'Type0'  # two bytes for each character
        self.text: dict[int, str] = {}
        self.widths: dict[int, float] = {}
        self.default = 0.0
        if self.wide:
            below = pdf.get(pdf.get(d['DescendantFonts'])[0])
            self.default = below.get('DW', 1000.0) / 1000
            w, i = pdf.get(below.get('W')) or [], 0
            while i < len(w):
                first, then = int(w[i]), pdf.get(w[i + 1])
                if isinstance(then, list):
                    self.widths.update((first + k, x / 1000) for k, x in enumerate(then))
                    i += 2
                else:
                    self.widths.update(dict.fromkeys(range(first, int(then) + 1), w[i + 2] / 1000))
                    i += 3
        else:
            unit = abs(pdf.get(d['FontMatrix'])[0]) if d.get('Subtype') == 'Type3' else .001
            self.widths = {int(d.get('FirstChar', 0)) + k: pdf.get(x) * unit for k, x in enumerate(pdf.get(d.get('Widths')) or [])}
            if OLD_FONT.match(self.name):
                self.text.update(OLD_TEXT)
            encoding, code = pdf.get(d.get('Encoding')), 0
            for x in encoding.get('Differences', []) if isinstance(encoding, dict) else []:
                if isinstance(x, float):
                    code = int(x)
                else:
                    self.text[code] = JOINED.get(x, x if len(x) == 1 else chr(code) if 32 < code < 127 and x.isalpha() else '')
                    code += 1
        if 'ToUnicode' in d:
            self.unicode(pdf.stream(d['ToUnicode']))

    def unicode(self, table: bytes) -> None:
        def text(digits: bytes) -> str:
            return ''.join(LIGATURES.get(c, c) for c in bytes.fromhex(digits.decode()).decode('utf-16-be', 'replace'))

        for block in re.findall(rb'(?s)beginbfchar(.*?)endbfchar', table):
            self.text.update((int(a, 16), text(b)) for a, b in re.findall(rb'<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>', block))
        for block in re.findall(rb'(?s)beginbfrange(.*?)endbfrange', table):
            for a, b, first, each in re.findall(rb'<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(?:<([0-9A-Fa-f]+)>|\[([^\]]*)\])', block):
                low, high = int(a, 16), int(b, 16)
                if first and (s := text(first)):
                    self.text.update((k, s[:-1] + chr(ord(s[-1]) + k - low)) for k in range(low, high + 1))
                else:
                    self.text.update((low + k, text(x)) for k, x in enumerate(re.findall(rb'<([0-9A-Fa-f]+)>', each)))

    def codes(self, s: bytes) -> list[int]:
        return [s[k] << 8 | s[k + 1] for k in range(0, len(s) - 1, 2)] if self.wide else list(s)

    def letters(self, code: int) -> str:
        return self.text.get(code, chr(code) if 32 <= code < 127 and not self.wide else '')


def picture(path: Path) -> object:
    """What the file of a picture holds, without the dates and the programs that it names, so that one that was drawn again
    from the same data is the same."""
    data = path.read_bytes()
    if data.startswith(b'%PDF'):
        try:
            return [(n, {k: v for k, v in head.items() if k not in NOTES} if isinstance(head, dict) else head, body and unpacked(head, body) or body)
                    for n, (head, body) in sorted(Pdf(data).objects.items()) if not (isinstance(head, dict) and head.get('Type') in ('XRef', 'ObjStm', 'Metadata'))]
        except BROKEN:
            return data
    if data.startswith(b'\x89PNG'):
        out, at = [], 8
        while at < len(data):  # the length of a part, its name, what it holds, and a check sum
            stop = at + 12 + int.from_bytes(data[at:at + 4])
            out += [data[at:stop]] if data[at + 4:at + 8] not in (b'tEXt', b'zTXt', b'iTXt', b'tIME') else []
            at = stop
        return out
    return re.sub(rb'(?<=[\r\n])%%(?:CreationDate|Creator|Title|For):[^\r\n]*', b'', data) if data.startswith(b'%!PS') else data


class Unreadable(Exception):
    """A PDF with something in it that this module does not know."""


def read(path: Path) -> list[Page]:
    try:
        return Pdf(path.read_bytes()).pages()
    except BROKEN as e:
        raise Unreadable(f'{path.name} could not be read back: {type(e).__name__}: {e}') from e
