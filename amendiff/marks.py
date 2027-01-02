"""The LaTeX definitions of the marks. They go into the marked file before the first mark. Their names begin with \\TC, for
tracked changes.

ulem breaks lines at blanks only, so a marked passage without blanks, as Chinese is written, ran off the page. The
packages for Chinese bring a patch of ulem for that, and under LuaLaTeX lua-ul takes the place of ulem.

A macro that ends in \\xspace looks at what follows it, and sets a blank unless that is a full stop or the like, or a brace. It
expands a mark until it meets something that it knows, so \\TC@blank tells it at once which of the two follows.

A mark that begins a paragraph begins it before it sets its colour: TeX prints a heading that shares the line with its text
at that moment, and it would be printed as deleted or added with it.

ulem sets a formula or a command as one box, and no line can be broken in it. So each has a mark of its own, \\TCaddbox or
\\TCdelbox, which has the line of ulem when it is short, and only the colour when it is wider than three tenths of a line.
What prints nothing, as a setting, gives an empty box, and its effect ends with the box. The log tells it, and the next run has it
without a mark (repair.py). To carry it out once more here would do twice what is global.
To be measured, it is set as a paragraph of one endless line, where TeX puts the places for a break into a formula, and that
line goes into the text. Setting it a second time would step its counters twice. What is not one line, such as a displayed
formula in a command, is an error, so that the repair takes the simpler mark. A footnote is kept back until the line is out;
a second one is an error, since both would have its number.

The words that ulem sets cannot be hyphenated, so a line gets some more stretch where TeX would let it run too wide.

A link inside a mark has the colour of the mark and not its own, or a deleted citation would look like one that is there.

Every command that is written into a document is \\protected: a class that expands its title block, or a heading on its way to the table of contents,
leaves it alone.

A mark can have a number, as \\TCadd12{...}. When its page is shipped it writes there, into the log, where it stands, so that the
list can name the line; between two paragraphs it stands a little lower, or it would be at the end of the first one.
\\TCat{12} is the same for a mark that is only a colour. There are no brackets, which would end an optional argument that
the mark is in.
"""
from __future__ import annotations

import re

from .files import TELL_LIMITS

MARKS = r'''\makeatletter
\@ifpackageloaded{xcolor}{}{\RequirePackage{xcolor}}\@ifpackageloaded{graphicx}{}{\RequirePackage{graphicx}}
\@ifpackageloaded{ulem}{\normalem}{\RequirePackage[normalem]{ulem}}
\definecolor{tcadd}{RGB}{38,96,164}\definecolor{tcdel}{RGB}{176,58,72}\colorlet{TCADD}{tcadd}\colorlet{TCDEL}{tcdel}
\ifdefined\pdfextension\def\TC@pdf#1{\pdfextension literal{#1}}\else\ifdefined\pdfliteral\def\TC@pdf#1{\pdfliteral{#1}}\else\def\TC@pdf#1{\special{pdf:content #1}}\fi\fi
\newcommand{\TC@ripple}[1]{\lower#1\hbox to2.5\p@{\TC@pdf{q .4 w 0 0 m .6 .9 .6 .9 1.245 0 c 1.89 -.9 1.89 -.9 2.49 0 c S Q}\hss}}
\newcommand{\TC@low}{.35\dimexpr\f@size\p@\relax}
\newcommand{\TC@level}[1]{\ifdim#1>.33\dimexpr\f@size\p@\relax\edef\TC@low{\the\dimexpr#1+1.2\p@}\fi}
\newcommand{\TC@wavy}{\bgroup\markoverwith{\TC@ripple\TC@low}\ULon}
\newcommand{\TC@struck}{\bgroup\ULdepth=-.55ex \ULset}
\newcommand{\TC@fit}{\ifdim\wd\z@>\linewidth\setbox\z@\hbox{\resizebox{\linewidth}{!}{\box\z@}}\fi}
\ifdefined\pdfsavepos\else\let\pdfsavepos\savepos\let\pdflastxpos\lastxpos\let\pdflastypos\lastypos\fi
\ifdefined\pdfpageheight\else\let\pdfpageheight\pageheight\fi
\def\TClist{\clearpage\thispagestyle{empty}\write\m@ne{TCLIST \the\TC@sheet}}
\def\TC@onpage#1{\put(\strip@pt\dimexpr-\hoffset\relax,\strip@pt\voffset){#1}}
\newcount\TC@sheet\ifdefined\AddToHook\AddToHook{shipout/before}{\global\advance\TC@sheet\@ne''' + TELL_LIMITS + r'''}\AddToHook{enddocument/afterlastpage}{\immediate\write\m@ne{TCEND \the\TC@sheet}}\fi
\protected\def\TCat#1{\ifvmode\TC@at{#1}{+131072}\else\TC@at{#1}{}\fi}
\newcommand{\TC@at}[2]{\pdfsavepos\write\m@ne{TCAT #1 \the\TC@sheet\space\the\pdflastxpos\space\the\numexpr\pdfpageheight-\pdflastypos#2\relax}}
\newcommand{\TC@here}[1]{\ifx\relax#1\relax\else\TCat{#1}\fi}
\newsavebox{\TC@held}
\let\TC@notes\@empty
\def\TC@later#1#{\TC@keep{#1}}
\newcommand{\TC@keep}[2]{\ifx\TC@notes\@empty\else\@latex@error{A mark holds two notes}\@ehc\fi\g@addto@macro\TC@notes{\insert#1{#2}}}
\newcommand{\TC@boxed}[5]{{\let\TC@push\set@color\let\set@color\relax\color{#1}\let\set@color\TC@push\setbox\z@\vbox{\hsize\maxdimen\everypar{}\leftskip\z@skip\rightskip\z@skip\parfillskip\z@ plus1fil\relax\hbadness\@M\let\insert\TC@later\noindent\kern\z@{#4}\ifhmode\kern\z@\fi\endgraf
\setbox\z@\lastbox\ifnum\lastnodetype=\m@ne\else\@latex@error{A mark holds more than a line}\@ehc\fi\global\setbox\TC@held\hbox{\unhbox\z@\unskip\unskip\unpenalty}}}%
\@tempswafalse\ifx\TC@notes\@empty\ifdim\wd\TC@held=\z@\ifdim\ht\TC@held=\z@\ifdim\dp\TC@held=\z@\@tempswatrue\fi\fi\fi\fi
\if@tempswa\expandafter\@firstoftwo\else\expandafter\@secondoftwo\fi{\TC@here{#3}#5}{\TC@blank{#4}\ifvmode\leavevmode\fi\TC@here{#3}{\color{#1}\ifdim\wd\TC@held>.3\linewidth\unhbox\TC@held\else\TC@level{\dp\TC@held}#2{\usebox\TC@held}\fi\TC@notes\global\let\TC@notes\@empty}}}
\@ifpackageloaded{xeCJK}{\RequirePackage{xeCJKfntef}}{}\@ifpackageloaded{CJK}{\RequirePackage{CJKulem}}{}
\@ifpackageloaded{luatexja}{\RequirePackage{lua-ul}\newunderlinetype\TC@waveline{\cleaders\hbox{\TC@ripple\TC@low}}\renewcommand{\TC@wavy}[1]{{\TC@waveline#1}}\renewcommand{\TC@struck}{\strikeThrough}\renewcommand{\TC@boxed}[5]{\ifvmode\leavevmode\fi\TC@here{#3}{\color{#1}#2{#4}}}}{}
\def\TC@plainlink{\begingroup\let\Hy@endcolorlink\endgroup}
\def\TC@colorlink#1{\ifx\current@color\TC@came\TC@plainlink\else\ifx\current@color\TC@went\TC@plainlink\else\TC@link{#1}\fi\fi}
\AtBeginDocument{\ifdim\emergencystretch<.5\hsize\emergencystretch.5\hsize\fi}
\def\TC@nothing#1#{\@gobble}\ifdefined\AddToHook\AddToHook{build/page/reset}{\let\TCdel\TC@nothing\let\TCdelbox\TC@nothing}\fi
\def\TC@colorfootnote#1#2{\ifx\current@color\TC@went\TC@footnote{#1}{\color{tcdel}#2}\else\ifx\current@color\TC@came\TC@footnote{#1}{\color{tcadd}#2}\else\TC@footnote{#1}{#2}\fi\fi}
\AtBeginDocument{\ifdefined\blx@mkbibfootnote\let\TC@footnote\blx@mkbibfootnote\let\blx@mkbibfootnote\TC@colorfootnote\fi}
\AtBeginDocument{\begingroup\let\set@color\relax\color{tcadd}\global\let\TC@came\current@color\color{tcdel}\global\let\TC@went\current@color\endgroup\ifdefined\Hy@colorlink
\let\TC@link\Hy@colorlink\let\Hy@colorlink\TC@colorlink\fi}
\@tfor\TC@x:=,.'/?;:!~-)\do{\expandafter\let\csname TC@sign@\expandafter\detokenize\expandafter{\TC@x}\endcsname\@empty}
\long\def\TC@first#1#2\@nil{TC@sign@\detokenize{#1}}
\long\def\TC@blank#1{\ifcsname\TC@first#1\relax\@nil\endcsname\else\relax\fi}
\protected\def\TCadd#1#{\TC@words{#1}{tcadd}\TC@wavy}
\protected\def\TCdel#1#{\TC@words{#1}{tcdel}\TC@struck}
\newcommand{\TC@words}[4]{\TC@blank{#4}\ifvmode\leavevmode\fi{\color{#2}\TC@here{#1}#3{#4}}}
\newcommand{\TC@math}[1]{\ifnum\mathcode`\.="8000 \mathcode`\.="13A \fi\ifnum\mathcode`\,="8000 \mathcode`\,="613B \fi$#1$}
\newcommand{\TC@hold}{\begingroup\def\@elt##1{\global\csname c@##1\endcsname\the\csname c@##1\endcsname\relax}\xdef\TC@counts{\expandafter\@gobbletwo\cl@@ckpt}\endgroup}
\AtBeginDocument{\ifdefined\float@makebox\let\TC@makebox\float@makebox\def\TC@blackbox#1{\vbox{\color@begingroup\normalcolor\setbox\z@\TC@makebox{#1}\unvbox\z@\color@endgroup}}\def\float@makebox{\ifx\@currbox\float@box\expandafter\TC@makebox\else\expandafter\TC@blackbox\fi}\fi}
\AtBeginDocument{\let\TC@eqnnum\@eqnnum}\def\TC@goingnum{{\let\normalcolor\relax\TC@eqnnum}}
\protected\def\TCgoing{\TC@hold\global\let\TC@kept\TC@counts\aftergroup\TC@kept\color{tcdel}\let\@eqnnum\TC@goingnum}
\protected\def\TCaddbox#1#{\TC@addbox{#1}}
\protected\def\TCdelbox#1#{\TC@delbox{#1}}
\newcommand{\TC@addbox}[2]{\ifmmode\TC@boxed{tcadd}\TC@wavy{#1}{\TC@math{#2}}{}\else\TC@boxed{tcadd}\TC@wavy{#1}{#2}{\immediate\write\m@ne{TCEMPTY \detokenize{#2}}}\fi}
\newcommand{\TC@delbox}[2]{\TC@hold\ifmmode\TC@boxed{tcdel}\TC@struck{#1}{\TC@math{#2}}{}\else\TC@boxed{tcdel}\TC@struck{#1}{#2}{}\fi\TC@counts}
\protected\def\TCcell#1#{\ifvmode\leavevmode\fi\TC@here{#1}\TC@cell}
\newcommand{\TC@cell}[2]{\ifmmode\TC@over{\TCdelbox{\TC@math{#1}}}{\TCaddbox{\TC@math{#2}}}\else\TCswap{\TCdelbox{#1} }{\TCaddbox{#2}}\fi}
\protected\long\def\TCswap#1#2{\ifhmode\ifinner\TC@over{#1}{#2}\else#1#2\fi\else#1#2\fi}
\newcommand{\TC@over}[2]{\setbox\z@\hbox{#2}\setbox\tw@\hbox{\scriptsize#1\unskip}\@tempdima\wd\ifdim\wd\tw@>\wd\z@\tw@\else\z@\fi
\vbox{\kern2.5\p@\offinterlineskip\hbox to\@tempdima{\hfil\box\tw@}\kern1.2\p@\hbox to\@tempdima{\hfil\box\z@}}}
\newcommand{\TC@nocolor}[2][]{}
\protected\long\def\TColdplain#1{{\TC@hold\let\addcontentsline\@gobblethree\color{tcdel}#1\TC@counts}}
\protected\long\def\TColdtable#1{{\TC@hold\let\addcontentsline\@gobblethree\color{tcdel}\let\color\TC@nocolor\setbox\z@\hbox{#1}\TC@fit\TC@rule\box\z@\TC@counts}}
\protected\def\TCtables{\ifvmode\leavevmode\fi\vtop\bgroup\hbox\bgroup}
\protected\long\def\TCunder#1{\egroup\kern6\p@\hbox{\TColdtable{#1}}\egroup}
\protected\def\TCpush{{\let\aftergroup\@gobble\color{tcadd}}}
\protected\def\TCline{\let\TC@was\current@color\let\TC@after\aftergroup\let\aftergroup\@gobble\color{tcadd}\let\aftergroup\TC@after}
\protected\def\TCpop{\reset@color\ifdefined\TC@was\let\current@color\TC@was\let\TC@was\@undefined\fi}
\protected\long\def\TColdstep#1{\ifdefined\ALG@step\addtocounter{ALG@line}\m@ne\ifnum\ALG@numberfreq>\z@\addtocounter{ALG@rem}\m@ne\fi\State\else\item[]\fi\leavevmode{\color{tcdel}#1}}
\protected\long\def\TColdend#1{{\let\nl\relax\color{tcdel}#1\;}}
\protected\long\def\TColdfloat#1{\par{\TC@hold\let\addcontentsline\@gobblethree\color{tcdel}\let\color\TC@nocolor#1\TC@counts}}
\protected\long\def\TColdlines#1{\par{\TC@hold\color{tcdel}\let\color\TC@nocolor\setbox\z@\vbox{\hsize\linewidth\@parboxrestore#1}\kern6\p@\noindent\TC@rule\box\z@\par\TC@counts}}
\protected\def\TCcode{\begingroup\color{tcadd}\ifdefined\tcbset\tcbset{coltext=tcadd}\fi}
\protected\long\def\TCref#1{\@for\TC@x:=#1\do{\expandafter\ifx\csname r@\TC@x\endcsname\relax ??\@latex@warning{Reference `\TC@x' on page \thepage\space undefined}\else\expandafter\expandafter\expandafter\@car\csname r@\TC@x\endcsname\@nil\fi\space}\unskip}
\protected\def\TCname#1{\texttt{\char92 #1}}
\@ifpackageloaded{hyperref}{\pdfstringdefDisableCommands{\def\TCadd#1#{}\let\TCdel\TC@nothing\let\TCaddbox\TCadd\let\TCdelbox\TCdel\let\TCnew\TCadd\let\TCcut\TCdel\let\TCat\@gobble\def\TCref#1{}\def\TCname#1{#1}\def\color#1{}\def\TCgoing{}}}{}
\makeatother
'''
Colour = tuple[int, ...]  # red, green and blue, from 0 to 255
ADDED, DELETED = (tuple(int(x) for x in MARKS.partition(f'{{{name}}}{{RGB}}{{')[2].partition('}')[0].split(',')) for name in ('tcadd', 'tcdel'))


def recoloured(added: Colour, deleted: Colour) -> str:
    """The definitions that give the marks other colours. They come after those of the styles, whose pale backgrounds follow."""
    return ''.join(f'\\definecolor{{tc{x}}}{{RGB}}{{{",".join(map(str, c))}}}\\colorlet{{TC{x.upper()}}}{{tc{x}}}\\colorlet{{tc{x}pale}}{{tc{x}!8}}\n'
                   for x, c in (('add', added), ('del', deleted)))


# Displayed formulas. A deleted one is drawn as one box, an added one keeps its source and its numbers inside a box as wide
# as the text. 'line': one slanted line through a deleted formula, a bar at the left of an added one. 'shade': a pale
# background under both, and the line. The line needs pict2e, which would redraw the pictures of a document that has its
# own; there a deleted formula gets a flat line. Inside a formula \\TCcut and \\TCnew mark a part. The line under \\TCnew is
# made of leaders, which TeX passes over when it sets the space between two symbols; a straight one would read as \\underline.
FORMULA = r'''\makeatletter
\newcommand{\TC@overfull}{\setbox\tw@\lastbox\ifvoid\tw@\else\setbox\tw@\hbox to\wd\tw@{\unhbox\tw@}\ifnum\badness>\@M\global\dimen@\maxdimen\fi\unskip\unpenalty\expandafter\TC@overfull\fi}
\newcommand{\TC@broken}[1]{\setbox\tw@\vbox{\hsize\linewidth\@parboxrestore\rightskip\z@\@plus1fil\relax\hbadness\@M\hfuzz\maxdimen\hangindent2em\noindent$\m@th\displaystyle#1$\par}%
\global\dimen@\z@\setbox\z@\copy\tw@\setbox\z@\vbox{\hbadness\@M\hfuzz\maxdimen\unvbox\z@\TC@overfull}\ifdim\dimen@>\z@\setbox\z@\hbox{$\m@th\displaystyle#1$}\TC@fit\else\setbox\z@\box\tw@\fi}
\protected\def\TCblock#1#{\TC@here{#1}\TC@block}
\newcommand{\TC@block}[1]{{\setbox\z@\hbox{$\m@th\displaystyle#1$}\ifdim\wd\z@>\linewidth\TC@broken{#1}\fi\TC@deleted{\TC@rule\box\z@}}}
\protected\def\TCcut#1#{\TC@out{#1}}
\newcommand{\TC@out}[2]{{\color{tcdel}\TC@here{#1}\mathchoice{\TC@cut\displaystyle{#2}}{\TC@cut\textstyle{#2}}{\TC@cut\scriptstyle{#2}}{\TC@cut\scriptscriptstyle{#2}}}}
\newcommand{\TC@cut}[2]{\setbox\z@\hbox{$\m@th#1#2$}\TC@rule\box\z@\kern.8\p@}
\protected\def\TCnew#1#{\TC@new{#1}}
\newcommand{\TC@new}[2]{\begingroup\color{tcadd}\TC@here{#1}\mathchoice{\TC@under\displaystyle\f@size{#2}}{\TC@under\textstyle\f@size{#2}}{\TC@under\scriptstyle\sf@size{#2}}{\TC@under\scriptscriptstyle\ssf@size{#2}}#2\endgroup}
\newcommand{\TC@under}[3]{\setbox\z@\hbox{$\m@th#1#3$}\let\f@size#2\TC@level{\dp\z@}\cleaders\hbox{\TC@ripple\TC@low}\hskip\wd\z@\kern-\wd\z@}
\protected\def\TCopen{\@ifnextchar\bgroup\TC@open{\TC@open{}}}
\def\TC@open#1{\ifvmode\noindent\fi$$\setbox\z@\vbox\bgroup\color@begingroup\hsize\linewidth\@parboxrestore\color{tcadd}\abovedisplayskip\z@skip\abovedisplayshortskip\z@skip\belowdisplayskip\z@skip\belowdisplayshortskip\z@skip\hrule\@height\z@\@width\hsize\kern\TC@room\ifx\relax#1\relax\else\TCat{#1}\fi\noindent\ignorespaces}
\protected\def\TCclose{\par\kern\TC@room\color@endgroup\egroup\TC@added$$}
'''
SLANTED = r'''\@ifpackageloaded{pict2e}{}{\RequirePackage{pict2e}}
\newcommand{\TC@rule}{\rlap{\lower\dp\z@\hbox{\unitlength\p@\@tempdima\ht\z@\advance\@tempdima\dp\z@\linethickness{.5\p@}\begin{picture}(0,0)\Line(0,0)(\strip@pt\wd\z@,\strip@pt\@tempdima)\end{picture}}}}
\makeatother
'''
FLAT = r'''\newcommand{\TC@rule}{\rlap{\raise\fontdimen22\textfont\tw@\hbox{\vrule\@height.3\p@\@depth.3\p@\@width\wd\z@}}}
\makeatother
'''
STYLES = {
    'line': r'''\newcommand{\TC@deleted}[1]{#1}
\newcommand{\TC@room}{\z@}
\newcommand{\TC@added}{\hbox{\llap{\color{tcadd}\vrule\@height\ht\z@\@depth\dp\z@\@width1.2\p@\kern5\p@}\box\z@}}
''',
    'shade': r'''\definecolor{tcdelpale}{RGB}{249,239,240}\definecolor{tcaddpale}{RGB}{236,242,248}
\newcommand{\TC@deleted}[1]{\setlength\fboxsep{4\p@}\colorbox{tcdelpale}{#1}}
\newcommand{\TC@room}{4\p@}
\newcommand{\TC@added}{\fboxsep\z@\colorbox{tcaddpale}{\box\z@}}
''',
}


def for_formulas(style: str, new_text: str) -> str:
    """The definitions for formulas in one of the STYLES. A document with pictures of its own gets the flat line."""
    return FORMULA + STYLES[style] + (FLAT if re.search(r'\\begin\{picture\}', new_text) else SLANTED)
