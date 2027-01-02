"""Read a LaTeX source into atoms.

An atom is a piece of the source that the comparison treats as one thing: a word, a formula, a command with its arguments,
or a piece of structure such as \\begin{theorem} or a brace. The reader does not run TeX. What it knows about commands and
environments is in the tables below; a command that is in none of them is read by its looks, as is_text() says.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

MATH_ENV = {'equation', 'align', 'gather', 'multline', 'flalign', 'alignat', 'eqnarray', 'displaymath', 'math', 'dmath', 'xalignat', 'xxalignat', 'empheq', 'numcases', 'subnumcases', 'IEEEeqnarray'}
CODE_ENV = {'verbatim', 'Verbatim', 'BVerbatim', 'LVerbatim', 'alltt', 'lstlisting', 'minted',
            'tcblisting', 'dispListing', 'dispExample', 'LTXexample'}  # printed as it stands
DRAWN = {'tikzpicture', 'picture', 'pspicture', 'tikzcd', 'forest'}  # a picture that TeX draws
CLOSED_ENV = CODE_ENV | DRAWN | {'filecontents', 'axis'}
CELL_ENV = {'tabular': 1, 'tabularx': 2, 'tabulary': 2, 'longtable': 1, 'array': 1, 'tblr': 1, 'supertabular': 1, 'tabu': 1, 'tabbing': 0}
ENV_ARGS = {'CJK': 2, 'minipage': 1, 'thebibliography': 1, 'wrapfigure': 2, 'wraptable': 2, 'subfigure': 1, 'subtable': 1, 'multicols': 1, 'adjustwidth': 2, 'list': 2, 'spacing': 1, 'tcolorbox': 0}
LIST_ENV = {'itemize', 'enumerate', 'description', 'thebibliography', 'list', 'compactitem', 'compactenum', 'inparaenum', 'algorithmic'}
ALGORITHM = {'algorithm', 'algorithm2e', 'procedure', 'function'}  # algorithm2e has its lines in these, others an algorithmic
PLAIN_OPTION = {'figure', 'table', 'minipage', 'subfigure', 'subtable', 'wrapfigure', 'wraptable', 'tcolorbox', 'multicols', 'adjustbox', 'mdframed', 'spacing', 'frame', 'columns', 'column'} | LIST_ENV | ALGORITHM

# Commands whose last argument is running text, with the number of arguments before it.
TEXT = dict.fromkeys('part chapter section subsection subsubsection paragraph subparagraph caption footnote footnotetext emph textbf textit textsl textsc textrm textsf texttt textup textmd textnormal underline uline title author date thanks address email institute abstract keywords subtitle mbox centerline text uppercase MakeUppercase captionof'.split(), 0)
TEXT |= dict.fromkeys('frametitle framesubtitle only uncover visible invisible onslide alert structure'.split(), 0)  # of beamer
TEXT |= {'textcolor': 1, 'parbox': 1, 'multicolumn': 2, 'multirow': 2, 'colorbox': 1, 'fcolorbox': 2, 'captionof': 1, 'scalebox': 1, 'raisebox': 1, 'rotatebox': 1, 'resizebox': 2, 'hyperref': 0}
# The commands that begin a line of an algorithmic environment, in small letters, and those that do so in capitals only.
LINES = set('state statex require ensure input output if elsif elseif else endif for forall endfor while endwhile repeat until loop endloop procedure endprocedure function endfunction'.split())
CAPITALS = {'RETURN', 'PRINT', 'STMT', 'INPUTS', 'ENDINPUTS', 'OUTPUTS', 'ENDOUTPUTS', 'GLOBALS', 'BODY', 'ENDBODY'}
OPENS = {'if', 'elsif', 'elseif', 'else', 'for', 'forall', 'while', 'repeat', 'loop', 'procedure', 'function', 'inputs', 'outputs', 'body'}  # a block
STEP = re.compile(r'\\item\\st(?:atex?|mt)', re.IGNORECASE)  # the key of a line without a word of its own
# Commands that print nothing themselves, with the number of arguments that belong to them.
HIDDEN = dict.fromkeys('expandafter noindent indent par newpage clearpage cleardoublepage pagebreak nopagebreak linebreak nolinebreak newline smallskip medskip bigskip vfill hfill centering raggedright raggedleft maketitle tableofcontents appendix qed qedhere bf it em rm sf tt sc sl bfseries itshape rmfamily sffamily ttfamily scshape upshape mdseries normalfont normalsize small footnotesize scriptsize tiny large Large LARGE huge Huge hline toprule midrule bottomrule endhead endfirsthead endfoot endlastfoot nonumber notag allowdisplaybreaks sloppy fussy protect relax bgroup egroup begingroup endgroup frontmatter mainmatter backmatter newblock and AND And makeatletter makeatother onecolumn twocolumn doublespacing singlespacing onehalfspacing printbibliography phantomsection selectfont strut leavevmode ignorespaces unskip displaystyle fi else undefined balance flushbottom raggedbottom startpage'.split(), 0)
HIDDEN |= dict.fromkeys('label vspace hspace input include bibliography bibliographystyle pagestyle thispagestyle pagenumbering markboth addcontentsline setcounter addtocounter setlength addtolength color cline cmidrule rowcolor cellcolor columncolor addlinespace specialrule graphicspath hypersetup captionsetup setlist usepackage theoremstyle linespread fontsize enlargethispage phantom hphantom vphantom stepcounter refstepcounter counterwithin numberwithin arraystretch crefname Crefname hypertarget subjclass nocite newtheorem pdfbookmark'.split(), 1)
HIDDEN |= {'markboth': 2, 'addcontentsline': 3, 'setcounter': 2, 'addtocounter': 2, 'setlength': 2, 'addtolength': 2, 'specialrule': 3, 'fontsize': 2, 'counterwithin': 2, 'numberwithin': 2, 'crefname': 3, 'Crefname': 3, 'newtheorem': 2, 'pdfbookmark': 2, 'addlinespace': 0}
# Environments for code that a document defines. \\newminted{c}{...} defines ccode, unless a name in brackets comes first.
CODE_DEFINED = re.compile(r'\\(?:lstnewenvironment|(?:Define|Custom)VerbatimEnvironment|(?:re)?newtcblisting|(?:New|Declare)TCBListing)\s*(?:\[[^\]]*\])?\s*\{([^{}*]+)\*?\}|\\newminted\s*(?:\[([^][]+)\]|\{([^{}]+)\})')
ENV_DEFINED = re.compile(r'\\(?:re)?newenvironment\*?\s*\{([^{}*]+)\}(?:\s*\[[^\]]*\])*(?:\s|%.*\n)*\{')
BEGINS_CODE = re.compile(rf'\\(?:begin\s*\{{)?(?:{"|".join(sorted(CODE_ENV))})(?![A-Za-z])')
VERBATIM = {'verb', 'Verb', 'lstinline', 'mintinline'}  # code in a line, between two equal characters or in braces
LENGTHS = {'vskip', 'hskip', 'kern', 'lower', 'raise'}  # a length follows, without braces
GRAPHICS = {'includegraphics', 'includesvg', 'epsfig', 'psfig', 'includepdf'}
OPTION_ONLY = {'addlinespace'}  # HIDDEN commands without an argument whose option belongs to them
KEYS = {'href': 2, 'crefrange': 2, 'Crefrange': 2}  # REFERENCE commands with more than one argument
TESTS = {'if' + x for x in ('', 'x', 'cat', 'num', 'dim', 'odd', 'case', 'defined', 'csname', 'eof', 'void', 'hbox', 'vbox')}  # what follows is compared; a switch of \newif has nothing
ADDRESS = {'url', 'href'}  # their first argument is an address, in which a percent sign is a character
LINK = re.compile(rf'\\(?:{"|".join(sorted(ADDRESS))})(?![A-Za-z])\s*(?:\[[^\]]*\])?\s*\{{(?:[^{{}}\\]|\\.)*\}}')  # with the address
TITLED_ENV = {'frame', 'block', 'alertblock', 'exampleblock'}  # their first argument is a title, which is text
# What beamer writes after a command, \\item or \\begin{...} to say on which slides it shows: <2->, <1,3>, <alert@2>.
OVERLAY = re.compile(r'<[\w\s@:|,+.*()-]*>')
OVERLAY_OF_ITEM = re.compile(r'[^\S\n]*' + OVERLAY.pattern)  # after another command and a blank it is text
OVERLAID = re.compile(r'^(\\[A-Za-z]+\*?)' + OVERLAY_OF_ITEM.pattern)
BEAMER = re.compile(r'\\documentclass\s*(?:\[[^\]]*\])?\s*\{beamer\}|\\usepackage\s*(?:\[[^\]]*\])?\s*\{beamerarticle\}')
NOT_PLAIN = {'csname', 'input', 'item', 'bibitem', 'document'}  # \\x ... \\endx is no environment for these
LENGTH = re.compile(r'\s*=?\s*-?[\d.]*\s*(?:\\[A-Za-z]+|[a-z]{2})(?:\s*(?:plus|minus)\s*-?[\d.]+\s*[a-z]{2,5})*')
DEFINE = re.compile(r'(?:re|provide)?newcommand|providecommand|DeclareMathOperator|DeclareRobustCommand|DeclarePairedDelimiter\w*|[egx]?def|let|newenvironment|renewenvironment|newcounter|newlength|newif')
REFERENCE = re.compile(r'\w*cite\w*|\w*ref|url|href|gls\w*|ac[slfp]?')

# The letters that a command prints, and the accents with the sign of Unicode for each. A letter can have two accents. TeX skips the blanks
# and one line end behind the name of a command. \i is a letter under an accent only, since documents give this name to \item.
LETTERS = {'ss': 'ß', 'ae': 'æ', 'AE': 'Æ', 'oe': 'œ', 'OE': 'Œ', 'aa': 'å', 'AA': 'Å', 'o': 'ø', 'O': 'Ø', 'l': 'ł', 'L': 'Ł', 'i': 'ı', 'j': 'ȷ'}
ACCENTS = dict(zip('`\'^"~=.cvuHkrbd', '\u0300\u0301\u0302\u0308\u0303\u0304\u0307\u0327\u030c\u0306\u030b\u0328\u030a\u0331\u0323'))
NAMES = '|'.join(LETTERS)
SKIPPED = r'(?:[ \t]+|[ \t]*\n[ \t]*)(?=\S)'
NAMED = rf'\\(?:{NAMES})(?![A-Za-z])(?:\{{\}}|{SKIPPED}(?=[^\W_]|\\(?:["\'`^~=.]|(?:{NAMES}|[cvuHkrbd])(?![A-Za-z])))|(?!\{{))'
OVER = rf'\\(?:["\'`^~=.]|[cvuHkrbd](?![A-Za-z])(?:{SKIPPED})?)'
ACCENT = rf'{OVER}(?:\{{(?:[A-Za-z]|{NAMED})\}}|[A-Za-z]|{NAMED})'
ACCENT = rf'{OVER}\{{{ACCENT}\}}|{ACCENT}|(?!\\[ij]){NAMED}'
SPELLED = re.compile(rf'\\(?P<code>{"|".join(sorted(VERBATIM))})(?![A-Za-z])\*?|(?P<word>\{{(?:{ACCENT})\}}|{ACCENT})(?P<blank>{SKIPPED})?')
# Chinese characters and Japanese kana, which are written without blanks between words: each is a word of its own.
CJK = r'\u2e80-\u2fdf\u3005-\u3007\u3040-\u30ff\u31f0-\u31ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff66-\uff9f\U00020000-\U0003ffff'
CJK_LINE = re.compile(rf'[{CJK}\u3000-\u303f\uff00-\uffef]')  # these and their punctuation: no blank stands beside them
LETTER = rf'(?:(?![{CJK}])[^\W_]|\\t\{{\w\w\}})'
HELD = rf'\{{(?:{LETTER}|{ACCENT})+\}}'  # letters in braces, as a bibliography keeps its capitals
SIGN = r'---?|``|\'\'|[?!]`|(?s:.)'  # with those that a font prints as one: a mark between the two would part them
WORD = re.compile(rf"[{CJK}]|\d+(?:\.\d+)+(?!{LETTER})|(?:{LETTER}|{ACCENT}|{HELD}(?={LETTER}|{ACCENT}))(?:{LETTER}|{ACCENT}|{HELD}|['’-](?={LETTER}))*")
# A percent sign begins a comment unless a backslash escapes it. After \\\\, which ends a row or a line, it begins one, so
# the backslashes before it are counted in pairs. For use inside a larger pattern; without_comments() takes them out.
COMMENT = r'(?<!\\)(?:\\\\)*%[^\n]*'
BRACES = r'\{(?:[^{}]|\{(?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*\})*\}'
BIBITEM = r'\\bibitem(?![A-Za-z])\s*(?:\[(?:[^\[\]{}]|' + BRACES + r')*\])?(?:\s|%[^\n]*\n)*\{\s*([^{}]*?)\s*\}'  # with its label and its key
ENTRY = re.compile(f'{COMMENT}|{BIBITEM}')
# The commands that begin a part of the document, from the highest level down.
HEADINGS = ('part', 'chapter', 'section', 'subsection', 'subsubsection', 'paragraph', 'subparagraph')
HEADING = re.compile(r'\\(' + '|'.join(HEADINGS) + r')(\*?)(?![A-Za-z])')
HOLDS_PICTURE = re.compile(r'\\(?:' + '|'.join(sorted(GRAPHICS - {'includepdf'})) + r')(?![A-Za-z])|\\begin\{(?:' + '|'.join(sorted(DRAWN)) + r')\}')
ONLY_DRAWN = re.compile(r'\s*(?:\\label\{[^{}]*\}\s*)?\\begin\{(' + '|'.join(sorted(DRAWN)) + r')\}')
FORMULA = re.compile(r'(?s)(?<!\\)(\$\$?).*?(?<!\\)\1|\\\(.*?\\\)|\\\[.*?\\\]|\\begin\{(' + '|'.join(sorted(MATH_ENV)) + r')(\*?)\}.*?\\end\{\2\3\}')
ITEMS = re.compile(r'\\(?:alg)?(?:re)?(?:new|provide)command\*?\s*\{?\\([A-Za-z@]+)\}?\s*(?:\[\d\])?\s*\{\s*\\item(?![A-Za-z])')  # a macro that begins an item
IN_MATH = re.compile(r'(?<!\\)[_^&]')
# A macro of the document, how many arguments it has, and whether the first is an option.
MACRO = re.compile(r'\\(?:(?:re)?newcommand|providecommand|DeclareRobustCommand)\*?\s*\{?\\([A-Za-z@]+)(?:\}?\s*\[(\d)\]\s*(\[)?)?|\\def\s*\\([A-Za-z@]+)((?:#\d)*)')
SPACE = re.compile(r'(?:[^\S\n]|\n|~|\\ |%[^\n]*(?:\n|$))+')
NAME = re.compile(r'\\([A-Za-z@]+)\*?|\\(.)', re.DOTALL)


@dataclass(frozen=True)
class Atom:
    """A piece of the source. 'word', 'math', 'call', 'display', 'block', 'picture', 'table' and 'lines' are content, 'struct' is not."""
    kind: str
    key: str
    start: int
    end: int
    place: int   # the innermost argument, group or environment; a mark never crosses its border
    flow: str    # 'text' where a paragraph can stand before it, 'arg' inside an argument, 'cell' inside a table
    par: bool    # a paragraph starts here
    weight: int  # letters and digits a reader would miss
    inner: tuple[Atom, ...] = ()  # of a 'table' and of the 'lines' of an algorithm: what it holds, from its \\begin to its \\end
    labels: tuple[str, ...] = ()


INLINE = {'word', 'math', 'call'}
HOLDS = {'table', 'lines'}  # atoms that have others inside


def code_end(s: str, name: str, j: int, end: int | None = None) -> int:
    r"""The position after code in a line, \verb|...|, \lstinline[...]{...} or \mintinline{language}|...|, whose name ends at j, or 0."""
    end = len(s) if end is None else end
    if name != 'verb':
        j = past(r'(?:\[[^\]]*\])?', s, j, end)
    if name == 'mintinline' and s.startswith('{', j):
        j = group_end(s, j)
    if not 0 < j < end:
        return 0
    stop = group_end(s, j, comments=False) if s[j] == '{' else s.find(s[j], j + 1, end) + 1
    return stop if j < stop <= end else 0


def letters(word: str) -> str:
    """A word as it prints, however its accents are written: with a command, in braces, or as one sign."""
    def one(m: re.Match[str]) -> str:
        sign, letter = ACCENTS[m[1]], m[2]
        if letter in 'ijıȷ' and not (letter == 'i' and m[1] in '`\'^"=.'):  # whether the dot is printed depends on the accent
            whole = unicodedata.normalize('NFC', {'ı': 'i', 'ȷ': 'j'}.get(letter, '') + sign)
            return whole if len(whole) == 1 and letter in 'ıȷ' and m[1] not in 'ckbd' else letter + sign
        return unicodedata.normalize('NFC', letter + sign)

    word = re.sub(rf'\\({NAMES})(?![A-Za-z])(?:\{{\}}|\s+)?', lambda m: LETTERS[m[1]], word).replace('{', '').replace('}', '')
    while (new := re.sub(r'\\([`\'^"~=.cvuHkrbd])\s*([^\W_])(?![\u0300-\u036f])', one, word)) != word:  # the inner one of two first
        word = new
    return word


def spelled(s: str) -> str:
    """A source with each of its accents as letters() has it, and without the blanks that TeX skips there. Code in a line stays."""
    out, i = '', 0
    while m := SPELLED.search(s, i):
        stop = code_end(s, m['code'], m.end()) or m.end() if m['code'] else m.end()
        bare = m['word'] and re.search(rf'\\(?:{NAMES})$', m['word'])  # the blank behind it is not printed
        out += s[i:m.start()] + (letters(m['word']) + (m['blank'] or '') * (not bare) if m['word'] else s[m.start():stop])
        i = stop
    return out + s[i:]


def weigh(s: str) -> int:
    return len(re.findall(r'[^\W_]', s))


def group_end(s: str, i: int, close: str = '}', comments: bool = True) -> int:
    """The position after the group or option that opens at i, or -1. Without `comments`, a percent sign is a character."""
    depth, j = 0, i
    while j < len(s):
        c = s[j]
        if c == '\\':
            j += 2
            continue
        if c == '%' and comments:
            j = s.find('\n', j)
            if j < 0:
                return -1
        elif c == '{':
            depth += 1
        elif c == '}':
            depth -= 1
            if depth < 0:
                return -1
        if depth == 0 and s[j] == close and j > i:
            return j + 1
        j += 1
    return -1


def dollar_end(s: str, i: int, mark: str) -> int:
    """The position after the closing $ or $$ of the formula that opens at i, or -1."""
    depth, j = 0, i + len(mark)
    while j < len(s):
        c = s[j]
        if c == '\\':
            j += 2
            continue
        if c == '%':
            j = s.find('\n', j)
            if j < 0:
                return -1
        elif c == '{':
            depth += 1
        elif c == '}':
            depth -= 1
        elif depth == 0 and s.startswith(mark, j):
            return j + len(mark)
        if depth < 0 or (mark == '$' and re.match(r'\n\s*\n', s[j:j + 40])):
            return -1
        j += 1
    return -1


def past(pattern: str, s: str, i: int = 0, end: int | None = None) -> int:
    """Where what the pattern matches at i ends. The pattern has to match there, if only the empty string."""
    m = re.compile(pattern).match(s, i, len(s) if end is None else end)
    assert m, (pattern, s[i:i + 20])
    return m.end()


def has_percent(s: str) -> bool:
    """Whether an address in it has a percent sign, which begins a comment when the text stands in the argument of a command."""
    return any('%' in m[0] for m in LINK.finditer(s))


def trimmed(s: str) -> str:
    """Without the blanks around it, but for the one of a command such as `\\ ` at the end."""
    out = s.strip()
    return s.lstrip()[:len(out) + bool(re.search(r'(?<!\\)(?:\\\\)*\\$', out))]


def without_comments(s: str, join: bool = False, blanks: bool = False) -> str:
    """The source without its comments. join: without the line end after each comment too, as TeX reads it. blanks: with as many
    blanks in the place of each, so that what follows keeps its position."""
    return re.sub(f'({LINK.pattern})|{COMMENT}' + (r'\n?' if join else ''), lambda m: m[1] or m[0][:(k := m[0].index('%'))] + ' ' * (len(m[0]) - k) * blanks, s)


def ends_lines(s: str) -> bool:
    """Whether a \\; that ends a line of algorithm2e is in it. In a formula that is a space."""
    return bool(re.search(r'(?<!\\)(?:\\\\)*\\;', without_formulas(s)))


def without_formulas(s: str) -> str:
    return FORMULA.sub(' ', without_comments(s))


def conditional_end(s: str, i: int, end: int, branch: bool = False) -> int:
    """The position after the \\fi that ends the conditional whose test starts at i, or -1. branch: after its \\else, if it has one."""
    depth = 1
    for m in re.compile(COMMENT + r'|\\(if|fi|else(?![A-Za-z@]))([A-Za-z@]*)').finditer(s, i, end):
        if m[1] == 'else':
            if branch and depth == 1:
                return m.end()
            continue
        if m[1] == 'if' and m[2] not in ('f', 'thenelse') or m[1] == 'fi' and not m[2]:
            depth += 1 if m[1] == 'if' else -1
            if depth == 0:
                return m.end()
    return -1


# In a group with one of these the braces matter.
SWITCH = re.compile(r'\\(?:over|atop|choose|above|bf|rm|it|sf|tt|cal|mit|sl|color|displaystyle|textstyle|scriptstyle|scriptscriptstyle|bfseries|itshape)(?![A-Za-z])')
# What the comparison sees of a formula: a command, a text in it, whose blanks count, or one character.
SYMBOL = re.compile(r'\\(?:text(?:rm|bf|it|sl|sf|tt|sc|up|md|normal)?|[mhf]box|(?:short)?intertext|tag)\*?\s*' + BRACES + r'|\\[A-Za-z@]+\*?|\\.|\S', re.DOTALL)
IN_LINE = re.compile(r'\\[^(]|\$((?:[^$\\]|\\.)+)\$|\\\(([\s\S]*?)\\\)')  # the first finds what is none, as \\$ at the end of a row


def symbols(s: str) -> list[str]:
    """What TeX reads of a formula. Blanks do not count, nor do the braces around one letter, one digit or one command: \\bar u is
    \\bar{u}, and x^2 is x^{2}."""
    out: list[str] = []
    for x in SYMBOL.findall(s):
        if x == '}' and len(out) > 1 and out[-2] == '{' and re.fullmatch(r'[^\W_]|\\[A-Za-z@]+', out[-1]) and not SWITCH.match(out[-1]):
            del out[-2]
        else:
            out.append(x)
    return out


def labels_in(s: str) -> tuple[str, ...]:
    return tuple(re.findall(r'\\label\s*\{([^{}]*)\}', without_comments(s))) if '\\label' in s else ()


def symbolic(s: str) -> str:
    """A formula as the comparison sees it, still one that can be read as a formula."""
    out = ''
    for x in symbols(plain(s)):
        out += ' ' * (x[0].isalpha() and bool(re.search(r'\\[A-Za-z@]+$', out))) + x
    return out


def with_formulas(s: str) -> str:
    """A text with formulas in it, such as a cell of a table, as the comparison sees it."""
    return IN_LINE.sub(lambda m: f'${symbolic(m[1] or m[2])}$' if m[1] or m[2] else m[0], as_printed(s))


def as_printed(s: str) -> str:
    """plain() with each accent in one form. A comment goes first, since a command at its end would take the line behind it."""
    return plain(spelled(without_comments(s, join=True)))


def plain(s: str) -> str:
    """A formula or a block as the comparison sees it: without comments, labels and the exact spacing."""
    s = without_comments(s, join=True)
    s = re.sub(r'\\label\s*\{[^}]*\}|\\(?:nonumber|notag)\b', '', s)
    s = re.sub(r'\s+', ' ', s)
    return re.sub(r' ?([^\w\\\u0300-\u036f]) ?', r'\1', s).strip()


class Reader:
    """Reads a source into atoms. What it does not understand becomes a single character, never an error."""

    def __init__(self, text: str) -> None:
        self.s, self.places, self.par = text, 0, True
        self.stop = -1  # where an \\end{document} was met, after which nothing is read
        self.open = 0  # the end of the conditionals that are open, in which none counts
        self.atoms: list[Atom] = []
        self.lines = ''  # in an algorithm: 'begin' where a command begins each line, 'end' where \\; ends it
        self.items = {*ITEMS.findall(text)}
        defined = {a or b: int(n or 0) - bool(option) + len(more) // 2 for a, n, option, b, more in MACRO.findall(text)}
        self.macros = {*defined} - self.items
        self.keys = KEYS | {name: n for name, n in defined.items() if n > 0}
        body = BODY.search(text)
        self.overlays = bool(body and BEAMER.search(without_comments(text[:body.start(1)])))  # only beamer has them
        self.code = CODE_ENV | {a or b or c + 'code' for a, b, c in CODE_DEFINED.findall(text)} | {m[1] for m in ENV_DEFINED.finditer(text) if BEGINS_CODE.search(text, m.end(), group_end(text, m.end() - 1))}
        # Environments written as \\proof ... \\endproof.
        self.plain = {x for x in re.findall(r'\\end([A-Za-z]+)(?![A-Za-z{])', text) if re.search(rf'\\{x}(?![A-Za-z])', text)} - NOT_PLAIN

    def add(self, kind: str, start: int, end: int, place: int, flow: str, key: str | None = None, weight: int | None = None) -> None:
        raw = self.s[start:end]
        if key is None:
            key = plain(OVERLAID.sub(r'\1', raw) if self.overlays and kind == 'struct' else raw)
        self.atoms.append(Atom(kind, key, start, end, place, flow, self.par, weigh(raw) if weight is None else weight, labels=labels_in(raw)))
        self.par = False

    def groups(self, i: int, most: int, address: bool = False) -> list[tuple[int, int]]:
        """The options and arguments that follow i directly; at most `most` arguments. With `address` the first is one, as in \\url."""
        found: list[tuple[int, int]] = []
        braces = 0
        while i < len(self.s) and self.s[i] in '[{(' and braces <= most:
            if self.s[i] == '{' and braces == most:
                break
            if self.s[i] == '(' and found:
                break
            j = group_end(self.s, i, {'[': ']', '{': '}', '(': ')'}[self.s[i]], not (address and self.s[i] == '{' and not braces))
            if j < 0:
                break
            braces += self.s[i] == '{'
            found.append((i, j))
            i = j
        return found

    def inside(self, start: int, end: int, flow: str) -> None:
        self.places += 1
        self.read(start, end, self.places, flow)

    def read(self, i: int, end: int, place: int, flow: str) -> None:
        s = self.s
        while i < end and self.stop < 0:
            if m := SPACE.match(s, i, end):
                # A line that holds only a comment does not end a paragraph; an empty line does.
                if re.search(r'\n[^\S\n]*\n', re.sub(r'%[^\n]*\n[^\S\n]*', '', m[0]) if '%' in m[0] else m[0]) or re.search(r'%[^\n]*\n[^\S\n]*\n', m[0]):
                    self.par = True
                i = m.end()
            elif m := WORD.match(s, i, end):
                self.add('word', i, m.end(), place, flow, letters(m[0]))
                i = m.end()
            elif s[i] == '$':
                mark = '$$' if s.startswith('$$', i) else '$'
                j = dollar_end(s, i, mark)
                if 0 < j <= end:
                    if mark == '$' or not self.only_drawn(i, i + 2, j - 2, j, place, flow):
                        self.add('display' if mark == '$$' else 'math', i, j, place, flow, symbolic(s[i + len(mark):j - len(mark)]))
                    i = j
                else:
                    self.add('struct', i, i + 1, place, flow)
                    i += 1
            elif s[i] == '\\':
                i = self.command(i, end, place, flow)
            elif s[i] == '{':
                j = group_end(s, i)
                self.add('struct', i, i + 1, place, flow)
                if 0 < j <= end:
                    self.inside(i + 1, j - 1, 'arg' if flow == 'arg' else flow)
                    self.add('struct', j - 1, j, place, flow)
                    i = j
                else:
                    i += 1
            else:
                j = past(SIGN, s, i, end)
                self.add('struct' if s[i] in '}&#^_' else 'word', i, j, place, flow, s[i:j])
                i = j

    def command(self, i: int, end: int, place: int, flow: str) -> int:
        """Reads the command at i in the first of FORMS that fits, and returns the position after it."""
        m = NAME.match(self.s, i, end)
        if not m:
            self.add('struct', i, i + 1, place, flow)
            return i + 1
        name, after = m[1] or m[2], m.end()
        if m[2]:
            return self.symbol(name, i, after, end, place, flow)
        after = self.overlay(after, end, OVERLAY_OF_ITEM if name == 'item' else OVERLAY)
        return next(j for form in FORMS if (j := form(self, name, i, after, end, place, flow)))

    def overlay(self, i: int, end: int, form: re.Pattern[str] = OVERLAY) -> int:
        """The position after an overlay specification at i, or i."""
        m = form.match(self.s, i, end) if self.overlays else None
        return m.end() if m else i

    def symbol(self, name: str, i: int, after: int, end: int, place: int, flow: str) -> int:
        r"""A backslash before a character that is no letter: \( and \[ open a formula, \\ ends a line, \% is a character."""
        s = self.s
        if name in '([':
            j = s.find('\\)' if name == '(' else '\\]', after, end)
            if j > 0:
                if name == '(' or not self.only_drawn(i, after, j, j + 2, place, flow):
                    self.add('math' if name == '(' else 'display', i, j + 2, place, flow, symbolic(s[after:j]))
                return j + 2
        if name == '\\':
            j = past(r'\*?(?:\[[^\]]*\])?', s, after, end)
            self.add('struct', i, j, place, flow, '\\\\', 0)
            return j
        self.add('word' if name in '%&$#_{}' else 'struct', i, after, place, flow, s[i:after], 0)
        self.par = self.lines == 'end' and name == ';'
        return after

    # The forms of a command. Each reads the command if it is of its kind and written as it expects, and returns the
    # position after it; otherwise it returns 0 and the next form is tried. FORMS, after the class, gives their order.

    def begin(self, name: str, i: int, after: int, end: int, place: int, flow: str) -> int:
        return self.environment(i, after, end, place, flow) if name == 'begin' else 0

    def closes(self, name: str, i: int, after: int, end: int, place: int, flow: str) -> int:
        r"""\end{name}, met where no \begin of this reading opened it."""
        if name != 'end':
            return 0
        if i >= self.open and re.compile(r'\{document\}(?![|"])').match(self.s, after):  # not between the bars of \MakeShortVerb
            self.stop = i
        j = group_end(self.s, after)
        j = j if 0 < j <= end else after
        self.add('struct', i, j, place, flow, None, 0)
        return j

    def plain_end(self, name: str, i: int, after: int, end: int, place: int, flow: str) -> int:
        r"""\endproof, where the document also writes \proof."""
        if not (name[:3] == 'end' and name[3:] in self.plain):
            return 0
        self.add('struct', i, after, place, flow, f'\\end{{{name[3:]}}}', 0)
        return after

    def plain_begin(self, name: str, i: int, after: int, end: int, place: int, flow: str) -> int:
        r"""\proof of \proof ... \endproof. With an argument, as in \proof{Proof of the lemma.}, the argument is its title."""
        if name not in self.plain:
            return 0
        s = self.s
        j = past(r'[^\S\n]*', s, after, end)
        k = group_end(s, j) if j < end and s[j] == '{' else -1
        if not 0 < k <= end:
            self.add('struct', i, after, place, flow, f'\\begin{{{name}}}', 0)
            return after
        self.add('struct', i, j + 1, place, flow, f'\\begin{{{name}}}[', 0)
        self.inside(j + 1, k - 1, 'arg')
        self.add('struct', k - 1, k, place, 'arg')
        return k

    def verbatim(self, name: str, i: int, after: int, end: int, place: int, flow: str) -> int:
        """Code in a line. A percent sign in it is a character."""
        if name not in VERBATIM or not (stop := code_end(self.s, name, after, end)):
            return 0
        self.add('call', i, stop, place, flow, self.s[i:stop])
        return stop

    def conditional(self, name: str, i: int, after: int, end: int, place: int, flow: str) -> int:
        r"""\ifx and its like. A short conditional is left alone; of a long one, only its test."""
        if not name.startswith('if') or name == 'iff':
            return 0
        s = self.s
        j = conditional_end(s, after, end, name == 'iffalse')
        if j < 0 or name != 'iffalse' and '\n' in s[i:j]:
            self.open = max(self.open, j, *(y for _, y in self.groups(after, 3)))  # \iftoggle{...}{...}{...} has no \fi
            j = past(r'(?:\s*(?:\\csname[^\\{}]*\\endcsname|\\[A-Za-z@]+)){0,2}', s, after, end) if name in TESTS else after
        self.add('struct', i, j, place, flow, 'comment' if name == 'iffalse' and j > after else None, 0)
        return j

    def definition(self, name: str, i: int, after: int, end: int, place: int, flow: str) -> int:
        r"""\newcommand, \def and their like, with what they define."""
        if not DEFINE.fullmatch(name):
            return 0
        s = self.s
        j = past(r'\s*(?:\{?\\[A-Za-z@]+\}?|\{\w+\})?(?:\s*\[[^\]]*\])*[^{\n]*', s, after, end)
        while j < end and s[j] == '{' and (k := group_end(s, j)) > 0:
            j = k
        self.add('struct', i, j, place, flow, None, 0)
        return j

    def hidden(self, name: str, i: int, after: int, end: int, place: int, flow: str) -> int:
        """A command of HIDDEN with the arguments that belong to it."""
        if name not in HIDDEN:
            return 0
        found = self.groups(after, HIDDEN[name]) if HIDDEN[name] or name in OPTION_ONLY else []
        j, begins = min(found[-1][1], end) if found else after, self.par and self.lines == 'end'
        self.add('struct', i, j, place, flow, '\\label' if name == 'label' else None, 0)
        self.par = begins  # it prints nothing, so a line still begins
        return j

    def csname(self, name: str, i: int, after: int, end: int, place: int, flow: str) -> int:
        if name == 'csname' and (j := self.s.find('\\endcsname', after, end)) > 0:
            self.add('struct', i, j + 10, place, flow, None, 0)
            return j + 10
        return 0

    def length(self, name: str, i: int, after: int, end: int, place: int, flow: str) -> int:
        r"""\vskip 3pt, and an assignment such as \parindent=0pt."""
        s = self.s
        if (name in LENGTHS or re.match(r'\s*=', s[after:after + 20])) and (m := LENGTH.match(s, after, end)):
            self.add('struct', i, m.end(), place, flow, None, 0)
            return m.end()
        return 0

    def item(self, name: str, i: int, after: int, end: int, place: int, flow: str) -> int:
        r"""\item, whose label in brackets is text, and \bibitem with its label and its key."""
        if name not in ('item', 'bibitem'):
            return 0
        s = self.s
        j = past(r'\s*', s, after, end)
        # An entry of the bibliography is known by its key, and what its label prints is in its text too.
        if name == 'bibitem' and (entry := ENTRY.match(s, i, end)):
            self.add('struct', i, entry.end(), place, flow, f'\\bibitem{{{entry[1]}}}', 0)
            return entry.end()
        found = self.groups(j, 0) if j < end and s[j] == '[' else []
        if name == 'item' and found:
            self.add('struct', i, found[0][0] + 1, place, flow, '\\item[', 0)
            self.inside(found[0][0] + 1, found[0][1] - 1, 'arg')
            self.add('struct', found[0][1] - 1, found[0][1], place, 'arg')
            return found[0][1]
        j = found[-1][1] if found else after
        self.add('struct', i, j, place, flow, None, 0)
        return j

    def graphics(self, name: str, i: int, after: int, end: int, place: int, flow: str) -> int:
        """A picture from a file, of which the name counts as its content. \\includepdf has pages and no picture."""
        if name not in GRAPHICS:
            return 0
        found = self.groups(after, 1)
        j = found[-1][1] if found else after
        self.add('struct' if name == 'includepdf' else 'picture', i, j, place, flow, None, weigh(self.s[found[-1][0]:j]) if found else 0)
        return j

    def line(self, name: str, i: int, after: int, end: int, place: int, flow: str) -> int:
        """A command that begins a line of an algorithm, or a block of lines. What its arguments hold is text. Its key says that
        it is an item, since each line is one. `par` says where a line begins."""
        if not self.lines or name in TEXT or name in self.macros or REFERENCE.fullmatch(name):
            return 0
        s, held = self.s, list[tuple[int, int]]()
        if self.lines == 'begin':
            if name.lower() in ('comment', 'lcomment') and (held := self.groups(after, 1)) and s[held[-1][0]] == '{':
                self.add('struct', i, held[-1][0], place, flow, f'\\{name}', 0)
                self.grouped(held[-1:], [False], place, flow, name)
                return held[-1][1]
            if name.lower() not in LINES and name not in CAPITALS and name not in self.items:
                return 0
            held = self.groups(after, 0 if name.lower() in ('state', 'statex') else 2)
            blocks = [False] * len(held)
        else:
            if name.startswith(('Set', 'Reset', 'Dont')):
                return 0
            j = after
            while found := self.groups(past(r'[^\S\n]*(?:%[^\n]*)?\n?[^\S\n]*', s, j, end), 1):
                held += found
                j = found[-1][1]
            blocks = [ends_lines(s[a:b]) for a, b in held]
            comment = s[after - 1] == '*'  # it stands behind a line and ends it
            alone = not comment and self.par and not s.startswith('\\;', past(r'\s*', s, j, end))
            if not held or not (any(blocks) or comment or alone) or any(IN_MATH.search(without_formulas(s[a:b])) for a, b in held):
                return 0
            if comment and not any(blocks):
                self.add('struct', i, held[-1][0], place, flow, None, 0)
                self.grouped(held[-1:], [False], place, flow, name)
                self.par = True
                return held[-1][1]
        self.par = True
        self.add('struct', i, after, place, flow, f'\\item\\{name}', 0)
        self.grouped(held, blocks, place, flow, name)
        self.par = self.lines == 'end'
        return held[-1][1] if held else after

    def grouped(self, held: list[tuple[int, int]], blocks: list[bool], place: int, flow: str, name: str) -> None:
        """Arguments and options that are text. Those that hold lines have braces that are lines of their own, and are known by
        the command."""
        for n, ((a, b), block) in enumerate(zip(held, blocks)):
            self.par = self.par or block
            if self.lines == 'end' and self.s[a] == '[':  # a setting
                self.add('struct', a, b, place, flow, None, 0)
                continue
            self.add('struct', a, a + 1, place, flow, f'\\item{{{name}{n}' if block else self.s[a], 0)
            self.par = block
            self.inside(a + 1, b - 1, flow if block else 'arg')
            self.par = block
            self.add('struct', b - 1, b, place, flow, f'\\item}}{name}{n}' if block else self.s[b - 1], 0)

    def arguments(self, name: str, i: int, after: int, end: int, place: int, flow: str) -> int:
        """Any other command. The last argument is read as text for a command of TEXT, and for an unknown one whose last
        argument looks like text; otherwise the command and its arguments are one atom."""
        s = self.s
        found = self.groups(after, 9)
        if REFERENCE.fullmatch(name):
            j = past(r'\s*(?=[\[{])|', s, after, end)
            found = self.groups(j, self.keys.get(name, 1), name in ADDRESS)
        elif name in TEXT:
            j = past(r'\s*', s, after, end)
            found = self.groups(j, TEXT[name] + 1)
        braces = [g for g in found if s[g[0]] == '{']
        # A setting or a caption has a line of an algorithm for itself.
        alone = self.lines == 'end' and self.par and re.match(r'[^\S\n]*(?:\\label\{[^}]*\}\s*)?(?:%[^\n]*)?(?:\n|$)', s[found[-1][1] if found else after:end])
        if not found:
            self.add('struct' if alone else 'call', i, after, place, flow, None, 0 if alone else None)
            self.par = bool(alone)
            return after
        if name in TEXT and len(braces) == TEXT[name] + 1 or name not in TEXT and not REFERENCE.fullmatch(name) and braces and self.is_text(braces[-1]):
            a, b = braces[-1]
            for x, y in found[:found.index((a, b))] if name not in TEXT and HOLDS_PICTURE.search(s, a, b) else []:
                said = re.sub(r'\$[^$]*\$', '$', s[x:y])  # the caption of a \subfloat, or settings such as those of \adjustbox
                if '=' not in said and (self.is_text((x, y)) or re.match(r'\[(?:[^\\]*[A-Za-z]{3}|[^$]*\$)', said)):
                    self.add('struct', i, x + 1, place, flow, None, weigh(s[after:x]))
                    self.inside(x + 1, y - 1, 'arg')
                    i, after, flow = y - 1, y, 'arg'
            self.add('struct', i, a + 1, place, flow, None, 0 if name in TEXT else weigh(s[after:a]))
            self.inside(a + 1, b - 1, 'arg')
            self.add('struct', b - 1, b, place, 'arg')
            self.par = bool(alone)
            return b
        self.add('call', i, found[-1][1], place, flow, as_printed(self.s[i:found[-1][1]]))
        self.par = bool(alone)
        return found[-1][1]

    def is_text(self, span: tuple[int, int]) -> bool:
        """Whether the argument of an unknown command reads as running text: some words, with blanks between them, or some
        Chinese or Japanese characters. One that holds a picture is read too, since no mark goes around a picture."""
        if HOLDS_PICTURE.search(self.s, *span) or len(re.findall(f'[{CJK}]', self.s[span[0]:span[1]])) >= 4:
            return True
        return len(re.findall(r'\s', self.s[span[0] + 1:span[1] - 1].strip())) >= 2 and len(re.findall(r'(?<![\\\w])[A-Za-z]{2,}(?=[\s,.;:])', re.sub(r'\$[^$]*\$', '', self.s[span[0] + 1:span[1] - 1]))) >= 3

    def environment(self, i: int, after: int, end: int, place: int, flow: str) -> int:
        s = self.s
        j = group_end(s, after) if after < end and s[after] == '{' else -1
        if not 0 < j <= end:
            self.add('struct', i, after, place, flow)
            return after
        name = s[after + 1:j - 1]
        bare = name.rstrip('*')
        if bare in MATH_ENV or bare in CLOSED_ENV or bare in self.code or bare == 'comment':
            stop = s.find(f'\\end{{{name}}}', j, end) if bare in self.code else self.closing(name, j, end)
            if stop > 0:
                stop += len(name) + 6
                if bare == 'comment':
                    self.add('struct', i, stop, place, flow, 'comment', 0)
                elif bare in self.code:
                    self.add('block', i, stop, place, flow, re.sub(r'[^\S\n]+(?=\n)', '', s[j:stop]))
                elif bare not in MATH_ENV or not self.only_drawn(i, j, stop - len(name) - 6, stop, place, flow):
                    inner = s[j:stop - len(name) - 6]
                    inner = symbolic(re.sub(r'^\{\d+\}', '', inner)) if bare in MATH_ENV else plain(inner)
                    self.add('display' if bare in MATH_ENV else 'picture' if bare in DRAWN else 'block', i, stop, place, flow, inner)
                return stop
        j, first_atom = self.overlay(j, end), len(self.atoms)
        if bare in CELL_ENV:
            found, inner_flow = self.groups(j, CELL_ENV[bare]), 'cell'
        else:
            found, inner_flow = self.groups(j, ENV_ARGS.get(bare, 1)), flow
        title = next((g for g in found if s[g[0]] == '['), None)
        if title and (bare in PLAIN_OPTION or bare in CELL_ENV or '=' in s[title[0]:title[1]] or weigh(s[title[0]:title[1]]) <= 2):
            title = None
        # The argument of an environment that no table knows is read by its looks, as that of an unknown command is. After
        # a title it is left to the body, where it is read as well.
        first = next((g for g in found if s[g[0]] == '{'), None)
        if first and (bare in TITLED_ENV or (not title or first < title) and bare not in ENV_ARGS and bare not in CELL_ENV and self.is_text(first)):
            self.add('struct', i, first[0] + 1, place, flow, f'\\begin{{{name}}}{{', 0)
            self.inside(first[0] + 1, first[1] - 1, 'arg')
            self.add('struct', first[1] - 1, first[1], place, 'arg')
            j = first[1]
        elif title:
            self.add('struct', i, title[0] + 1, place, flow, f'\\begin{{{name}}}[', 0)
            self.inside(title[0] + 1, title[1] - 1, 'arg')
            self.add('struct', title[1] - 1, title[1], place, 'arg')
            j = title[1]
        else:
            j = found[-1][1] if found else j
            self.add('struct', i, j, place, flow, f'\\begin{{{name}}}', 0)
        stop = self.closing(name, j, end)
        if stop < 0:
            return j
        home, was = self.places + 1, self.lines
        self.lines = 'begin' if bare == 'algorithmic' else 'end' if bare in ALGORITHM and '\\begin{algorithmic}' not in s[j:stop] and ends_lines(s[j:stop]) else was
        algorithm = self.lines != was
        self.par = self.par or self.lines == 'end'
        self.inside(j, stop, inner_flow)
        self.lines = was
        self.add('struct', stop, stop + len(name) + 6, place, flow, f'\\end{{{name}}}', 0)
        # What has cells and rows is a table, whatever its name is.
        held = self.atoms[first_atom:]
        if algorithm:
            self.atoms[first_atom:] = [Atom('lines', with_formulas(s[j:stop]), i, stop + len(name) + 6, place, flow, held[0].par, sum(a.weight for a in held), tuple(held), labels_in(s[j:stop]))]
        elif bare != 'tabbing' and {'&', '\\\\'} <= {a.key for a in held if a.place == home}:
            self.atoms[first_atom:] = [Atom('table', with_formulas(s[j:stop]), i, stop + len(name) + 6, place, flow, held[0].par, sum(a.weight for a in held), tuple(held), labels_in(s[j:stop]))]
        return stop + len(name) + 6

    def only_drawn(self, i: int, a: int, b: int, stop: int, place: int, flow: str) -> bool:
        """A displayed formula from i to stop that holds, from a to b, one drawn picture and nothing else, as a diagram of
        arrows. The picture is then what it says, and the rest is structure."""
        m = ONLY_DRAWN.match(self.s, a, b)
        shut = self.closing(m[1], m.end(), b) if m else -1
        if not m or shut < 0:
            return False
        end = shut + len(m[1]) + 6
        if not re.fullmatch(r'\s*[.,;]?\s*(?:\\label\{[^{}]*\}\s*)?', without_comments(self.s[end:b])):
            return False
        first = m.start(1) - len('\\begin{')
        self.add('struct', i, first, place, flow, None, 0)
        self.add('picture', first, end, place, flow, plain(self.s[m.end():shut]))
        self.add('struct', end, stop, place, flow, plain(self.s[b:stop]), 0)
        return True

    def closing(self, name: str, i: int, end: int) -> int:
        depth = 1
        for m in re.compile(COMMENT + rf'|\\(begin|end)\{{{re.escape(name)}\}}').finditer(self.s, i, end):
            depth += {'begin': 1, 'end': -1}.get(m[1], 0)
            if depth == 0:
                return m.start()
        return -1


FORMS = (Reader.begin, Reader.closes, Reader.plain_end, Reader.plain_begin, Reader.verbatim, Reader.conditional, Reader.definition, Reader.hidden, Reader.csname, Reader.length, Reader.item, Reader.graphics, Reader.line, Reader.arguments)


BODY = re.compile(r'(?m)^(?:[^%\n]|\\%)*?(\\begin\s*\{document\})')


TITLE = re.compile(r'(?m)^[^\S\n]*(\\(?:title|author|date|address|thanks|keywords|abstract)\s*(?:\[[^\]]*\])?\{)')


def title_commands(text: str, end: int) -> list[tuple[int, int]]:
    """Where the title, the authors and so on stand in the preamble."""
    out: list[tuple[int, int]] = []
    for t in TITLE.finditer(text, 0, end):
        before = re.sub(r'\\.|%[^\n]*', '', text[:t.start(1)])
        if before.count('{') == before.count('}') and (not out or t.start(1) >= out[-1][1]) and (e := group_end(text, t.end(1) - 1)) > 0:
            out.append((t.start(1), e))
    return out


class Failure(Exception):
    """The input cannot be worked on. The message is for the person who gave it. Every error that amendiff raises by
    itself is one of these."""


def begin_document(text: str) -> re.Match[str]:
    """The \\begin{document} of a source: the command is at start(1), and the body begins at end()."""
    m = BODY.search(text)
    if not m:
        raise Failure('no \\begin{document}')
    return m


@lru_cache(maxsize=8)
def end_document(text: str) -> int:
    """Where TeX stops: at the first \\end{document} of the body that is no comment, no code and no part of a definition. What
    stands behind it, such as an old draft, is not part of the document. One in a conditional is passed over, since only TeX
    knows whether it is read."""
    reader = Reader(text)
    reader.read(begin_document(text).end(1), len(text), 0, 'text')
    return len(text) if reader.stop < 0 else reader.stop


def read(text: str) -> tuple[list[Atom], int]:
    """The atoms of the title commands of the preamble and of the body, and the position of \\begin{document}."""
    m = begin_document(text)
    reader = Reader(text)
    for a, b in title_commands(text, m.start(1)):
        reader.par = True
        reader.read(a, b, 0, 'arg')
    reader.par = True
    reader.read(m.end(1), end_document(text), 0, 'text')
    return reader.atoms, m.start(1)
