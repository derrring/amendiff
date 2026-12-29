"""Changed pictures, the old and the new one beside each other at the end of the marked PDF.

No mark goes into a picture, since it has colours of its own. Each version is compiled once more and its pages are thrown
away; each picture that is asked for is a page there, as large as it is. So a drawn picture has the styles, the data and the
fonts of its own document, and nobody has to find it on a page. A picture that the document does not print has no page.
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from typing import NamedTuple

from .reader import begin_document
from .tex import Tex

# A page is thrown away by a hook of LaTeX, and \RawShipout has no hooks. The page is 2pt larger on each side, since a line of a
# drawing can reach out of its box. What sets a picture twice, as a table that tries its widths, makes two pages of it, and the
# last one counts.
ALONE = r'''\makeatletter
\ifdefined\pdfpagewidth\else\let\pdfpagewidth\pagewidth\let\pdfpageheight\pageheight\fi
\protected\def\TCalone#1{\begingroup\def\TC@n{#1}\setbox\z@\hbox\bgroup\color@begingroup}
\protected\def\TCshut{\color@endgroup\egroup\@tempdima\ht\z@\advance\@tempdima\dp\z@\ifdim\wd\z@>\z@\ifdim\@tempdima>\z@\begingroup\advance\@tempdima4\p@\pdfpageheight\@tempdima\pdfpagewidth\dimexpr\wd\z@+4\p@\relax
\hoffset\dimexpr2\p@-1in\relax\voffset\hoffset\ifdefined\pdfpageattr\pdfpageattr{}\else\ifdefined\pdfvariable\pdfvariable pageattr{}\fi\fi\RawShipout\vbox{\offinterlineskip\copy\z@}\immediate\write\m@ne{TCPICTURE \TC@n\space\the\pdfpagewidth\space\the\@tempdima}\endgroup\fi\fi\box\z@\endgroup}
\ifdefined\RawShipout\AddToHook{shipout/before}{\DiscardShipoutBox}\else\def\TCalone#1{}\def\TCshut{}\fi
\makeatother
'''
FOUND = re.compile(r'(?m)^TCPICTURE (\d+) ([\d.]+)pt ([\d.]+)pt$')

# What the marked file needs for its pictures.
#
# A picture that came or changed has a bar in the margin, as high as it is, and with it the page at the end of the file where the
# old and the new one are. \TCpicture and \TCpictured stand around the picture. They write its place on the page to the .aux
# file, and the next run draws the bar when it ships that page. In a scaled box TeX does not know how large the picture
# prints, so \Gscale@box, which all of these boxes use, writes its factor before and after. \Grot@box writes 0, since a picture that
# is turned, alone or with its page, has no bar: TeX tells its place as if it were not. In two columns, or two
# minipages, the bar of the right one is in the right margin.
#
# \TCbeside is for the end: number, title, and page, width and height of the old picture and of the new one; page 0 for none.
# They stand one above the other when they would have to shrink much. None is made larger.
PICTURES = r'''\makeatletter
\ifdefined\pdfsavepos\else\let\pdfsavepos\savepos\let\pdflastxpos\lastxpos\let\pdflastypos\lastypos\fi
\ifdefined\pdfpageheight\else\let\pdfpageheight\pageheight\fi
\newcount\TC@sheet\def\TC@factor{1}\def\TC@outer{}
\def\TCpage#1#2{\global\@namedef{TC@page@#1}{#2}}
\def\TCscale#1{\xdef\TC@outer{{\TC@factor}\TC@outer}\xdef\TC@factor{\strip@pt\dimexpr#1\dimexpr\TC@factor\p@\relax\relax}}
\def\TCscaled{\expandafter\TC@pop\TC@outer\@nil}
\def\TC@pop#1#2\@nil{\gdef\TC@factor{#1}\gdef\TC@outer{#2}}
\def\TCplace#1#2#3#4#5#6#7{\ifdim\TC@factor\p@=\z@\else\TC@place{#1}{#2}{#3}{#4}{#5}{#6}{#7}\fi}
\def\TC@place#1#2#3#4#5#6#7{\@ifundefined{TC@bars@#2}{\global\@namedef{TC@bars@#2}{}}{}\expandafter\xdef\csname TC@bars@#2\endcsname{\csname TC@bars@#2\endcsname
\TC@bar{#1}{#3sp}{#4sp}{\the\dimexpr\TC@factor\dimexpr#5\relax\relax}{\the\dimexpr\TC@factor\dimexpr#6\relax\relax}{#7}}}
\let\TC@Gscale\Gscale@box
\long\def\Gscale@box#1[#2]#3{\TC@Gscale{#1}[#2]{\protected@write\@auxout{}{\string\TCscale{#2}}#3\protected@write\@auxout{}{\string\TCscaled}}}
\let\TC@Grot\Grot@box\def\Grot@box{\setbox\z@\hbox{\protected@write\@auxout{}{\string\TCscale{0}}\box\z@\protected@write\@auxout{}{\string\TCscaled}}\TC@Grot}
\protected\def\TCpicture#1{\ifvmode\leavevmode\fi\begingroup\def\TC@n{#1}\setbox\z@\hbox\bgroup\color@begingroup}
\protected\def\TCpictured{\color@endgroup\egroup\pdfsavepos
\edef\TC@n{\write\@auxout{\string\TCplace{\TC@n}{\noexpand\the\TC@sheet}{\noexpand\the\pdflastxpos}{\noexpand\the\pdflastypos}{\the\ht\z@}{\the\dp\z@}{\the\columnwidth}}}\TC@n\box\z@\endgroup}
\protected\def\TCnopicture#1{\ifvmode\leavevmode\fi{\color{tcdel}\scriptsize[picture deleted\TC@there{: }{#1}]}}
\def\TC@there#1#2{\ifcsname TC@page@#2\endcsname#1p.~\csname TC@page@#2\endcsname\fi}
\protected\def\TC@bar#1#2#3#4#5#6{\@tempdima\dimexpr1in+\hoffset+\if@twoside\ifodd\c@page\oddsidemargin\else\evensidemargin\fi\else\oddsidemargin\fi\relax\@tempswatrue
\ifdim#6<.6\textwidth\ifdim#2>\dimexpr\@tempdima+.5\textwidth\relax\@tempswafalse\advance\@tempdima\textwidth\fi\fi
\if@tempswa\ifdim#2<\@tempdima\@tempdima#2\fi\fi
\@tempdimb\dimexpr\pdfpageheight-#3\relax
\put(\strip@pt\@tempdima,-\strip@pt\@tempdimb){\color{tcadd}\setbox\z@\hbox{\scriptsize\TC@there{}{#1}}%
\@tempdimc\if@tempswa\@tempdima\else\dimexpr\pdfpagewidth-\@tempdima\relax\fi\ifdim\@tempdimc<\dimexpr\wd\z@+8\p@\relax\setbox\z@\hbox{\rotatebox{90}{\tiny\TC@there{}{#1}}}\fi
\@tempdimc\dimexpr\@tempdimb-(#4-#5-\ht\z@+\dp\z@)/2\relax\if@tempswa\else\advance\@tempdimc\pdfpageheight\fi\ifx\TC@last\TC@none\else\ifdim\dimexpr\@tempdimc-\TC@last\relax<\ht\z@\ifdim\dimexpr\TC@last-\@tempdimc\relax<\ht\z@\setbox\z@\hbox{}\fi\fi\fi\xdef\TC@last{\the\@tempdimc}%
\setbox\tw@\hbox{\vrule\@height#4\@depth#5\@width1.2\p@}\setbox\z@\hbox{\raise\dimexpr(#4-#5-\ht\z@+\dp\z@)/2\relax\box\z@}%
\if@tempswa\llap{\box\z@\kern2\p@\box\tw@\kern4\p@}\else\rlap{\kern4\p@\box\tw@\kern2\p@\box\z@}\fi}}
\ifdefined\AddToHook\AddToHook{shipout/before}{\global\advance\TC@sheet\@ne}\AddToHook{shipout/foreground}{\global\let\TC@last\TC@none\csname TC@bars@\the\TC@sheet\endcsname}\fi
\protected\long\def\TC@half#1#2#3#4#5#6{\vtop{\hsize#6\relax\noindent{\scriptsize\color{#1}#2}\par\nobreak\kern2\p@
\@tempdima#4\p@\ifdim\@tempdima>\hsize\@tempdima\hsize\fi\@tempdimb#5\p@\ifdim\@tempdimb>.38\textheight\@tempdimb.38\textheight\fi
\noindent\includegraphics[page=#3,width=\@tempdima,height=\@tempdimb,keepaspectratio]{pictures-#2.pdf}}}
\protected\long\def\TCbeside#1#2#3#4#5#6#7#8{\par\bigskip\noindent\begin{minipage}{\linewidth}\protected@write\@auxout{}{\string\TCpage{#1}{\thepage}}\noindent#2\par\nobreak\smallskip\noindent
\ifnum#6=\z@\TC@half{tcdel}{old}{#3}{#4}{#5}{\linewidth}\else\ifdim\dimexpr#4\p@+#7\p@\relax>1.5\linewidth
\TC@half{tcdel}{old}{#3}{#4}{#5}{\linewidth}\par\nobreak\smallskip\noindent\TC@half{tcadd}{new}{#6}{#7}{#8}{\linewidth}\else
\TC@half{tcdel}{old}{#3}{#4}{#5}{.48\linewidth}\hfill\TC@half{tcadd}{new}{#6}{#7}{#8}{.48\linewidth}\fi\fi\end{minipage}\par}
\makeatother
'''


class Shot(NamedTuple):
    """A picture as a page of pictures-old.pdf or pictures-new.pdf, with its size in points."""
    page: int
    width: str
    height: str


def take(tex: Tex, text: str, version: str, like: str, wanted: Mapping[int, tuple[int, str]]) -> dict[int, Shot]:
    """Runs a version for its pictures: those of `wanted` by their numbers, each with its place in the source and its source.
    like: the job whose auxiliary files it starts with."""
    job, begin = f'pictures-{version}', begin_document(text).start(1)
    put = [(begin, '', ALONE)]
    for n, (at, source) in wanted.items():
        at = at if text.startswith(source, at) else text.find(source)
        if at >= 0:
            put.append((at, source, f'\\TCalone{{{n}}}{source}\\TCshut{{}}'))
    for at, source, new in sorted(put, reverse=True):
        text = text[:at] + new + text[at + len(source):]
    tex.start(job, like)
    (tex.d / f'{job}.tex').write_text(text, errors='surrogateescape')
    tex.run(job)
    found = FOUND.findall((tex.d / f'{job}.log').read_text(errors='replace')) if (tex.d / f'{job}.pdf').exists() else []
    return {int(n): Shot(page, width, height) for page, (n, width, height) in enumerate(found, 1)}
