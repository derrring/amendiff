# Roadmap

What is not built yet, by the part of the design it belongs to, and the order proposed for it. Only the third point of
the order is decided. `docs/architecture.md` describes what exists.

## Proposed order

1. **A build that follows the document**: done on 2026-12-27 for the engine and the bibliography. The number of passes
   is fixed: two, and one more for a new bibliography.
2. **Input from git**: done on 2026-12-27.
3. **Two checks in every run** (§ *Checks in every run*): the first work for 0.2, decided on 2026-12-27.
4. **Facts from one compile, and the user's own macros**: the engine, the loaded packages, the arity of the macros
   that the document defines, the line width.
5. **Tables** compared by rows and columns.
6. **Bibliography and figures** that changed.
7. **Moved text** as a kind of edit.

The fourth changes what the reader knows about a document, and the three after it are easier to build on a reader that
knows the macros of the document than before it.

## Open work on what exists

The items that give a wrong result without a word are not repaired one by one before the two checks exist. They are the
sample on which the checks are tried.

- **An option of one word is taken for a title.** In an added `\begin{theo}[breakable]{Title}{label}` of `tcolorbox` the
  option gets a mark that does not compile, and the repair takes the mark of the title out with it. All of it is listed.
- **An absolute link in a git repository leads to the file of today.** For the main file it is refused. A file that the
  main file reads through such a link is taken as it is now, also for an old revision.
- **A command around text that stayed is not compared.** With `\section` that became `\subsection`, `\textbf` that became
  `\emph`, or `equation` that became `equation*`, amentex says that there are no changes. Headings of 2603.03943 and
  2603.04104 are such cases (found by the review of 2026-12-27). `struct` atoms in `Marker.addition()` and `deletion()`.
- **Text in `<...>` right after a command is lost on slides.** In a `beamer` document `\hfill<name@example.org>` is read as an
  overlay, and a change in it is neither marked nor listed. After a blank it is text, also in `\only <2>{...}` and
  `\begin{block} <2>{...}`, where `beamer` takes an overlay (review of 2026-12-27).
- **What stands after the first `\end{document}` is read as text.** TeX stops there, and `reader.read()` and
  `report.finish()` take the last one. In 2603.04190 the changes in 59,000 letters of such text are marked and counted,
  and the PDF has no list, since the list stands behind the end. Nothing reports it (2026-12-27).
- **A document that ends by a macro of its own has no list in the PDF** (`\endddoc` in 2603.02459). The list is in
  `changes.md`. With the list in a file that `\AtEndDocument` reads, the place of the end would not matter.
- **Addresses in the title block can be printed without the colour of their mark**, as in 2603.01555, 2603.04724 and
  2603.05271, where the class sets them from its own store. The list has them.
- **A table that its marks make wider than the page runs off it.** A changed cell holds the old and the new number. In
  2603.02474 five columns of a table are not on the page, and nothing reports it (seen on the page, 2026-12-27).
- **An added command that sets something for the rest of the text loses its effect** when `HIDDEN` in `reader.py` does not
  name it, since the mark puts it in a group. With `\crefalias{section}{appendix}` added, the marked file prints
  "Section A" where the new version prints "Appendix A", and nothing reports it (2603.01367, 2026-12-27). The kind of a
  reference is the first field of its `@cref` entry.
- **Some environments for code are read as text**, and the marks are printed as code: those that a package of the author
  defines, and those that a document defines with `\newenvironment` around `Verbatim` or `verbatim` (seen on 2026-12-27).
  `CODE_ENV` and `CODE_DEFINED` in `reader.py`.
- **An added block has no place in the list.** A code listing or a TikZ picture that changed is coloured whole, and its
  old form is listed as deleted, but no entry says on which page it stands (`report.Quotes.text()`).
- **Many separate faults take long.** Each one is sifted by itself, and only the number of edits bounds the trials. A
  made-up deck of 40 slides, with new columns in 28 of them, took ten minutes where version 0.1.0 took one, and it keeps
  316 of 353 marks where that kept 195. A made-up paper of 300 paragraphs with `lineno` and `\linelabel` took 655 runs of
  TeX (2026-12-27).
- **Documents other than papers are not measured.** The 58 prepared sources of the evaluation all have a class for
  articles, and `tests/made.py` makes up papers only. A made-up book and a letter came out right on 2026-12-27.
- **Names of the work files.** The work folder is searched before the folder of the document, so a picture named like
  one of the files that amentex writes there is not found: with `\includegraphics{clean}` and a `clean.pdf` beside the
  source, the tool says that the new version does not compile by itself (tried 2026-12-27). The files of the work
  folder need names that a document does not use.
- **An option after a command that takes no argument.** `\pagebreak[3]` and `\linebreak[4]` are read as the command
  and the three words `[`, `3`, `]`, so a changed option would get a mark where TeX wants a number (checked on
  2026-12-27). Such commands need an entry in `OPTION_ONLY` of `reader.py`.
- **A deleted citation under `biblatex` prints its key.** The old number is read from `\bibcite` in the `.aux` file, which
  `biblatex` does not write; its label is in the `.bbl` file. In the list such a citation is `[?]`. In 2603.04365 this
  concerns 17 citations.
- **pdfLaTeX, XeLaTeX and LuaLaTeX only.** Documents for upLaTeX, or for LaTeX with `dvips`, are not supported. The two
  engines beside pdfLaTeX were tried on made-up documents only.
- **Seen on the pages and not in the counts.** A deleted heading runs into the paragraph after it. A changed
  environment, graphics file, `algorithmic` block or TikZ picture is listed or coloured whole.
- **Not decided**: for the release on CTAN, the layout of the modules (§ *Packaging*).

## By part of the design

### Checks in every run

An error or a wrong number starts the repair, whatever its cause. A fault without either has had no such check, so each one
was found by a reader or by chance, and several were closed by a table entry or a special case in the reader. Two checks are to
report them, without a class or a package named:

- **The print.** The words of the marked PDF, without the deleted ones and without the list, are those of the clean PDF,
  and the list is there. A difference is reported first. Whether the repair can act on it, as on a wrong number, is to be
  tried.
- **The source.** The words of the new source, less the added, plus the deleted, are those of the old one. The evaluation
  has this check (`words_off()` in `bench/evaluate.py`), and a user of the tool never sees it.

Conjecture, written down before the work: they report more than half of the items above that are wrong without a word.

| item | expected |
|---|---|
| a table off the page; an added setting that loses its effect; marks printed as code; no list, for either reason | the print reports it |
| text in `<...>` on slides | the source reports it |
| a command around text that stayed; an address without its colour; an added block without a place in the list; the key of a deleted citation | neither does |

That is six of ten. With five or fewer the direction is wrong.

Open: a first comparison by words on 2026-12-27 found the first two in 2603.02474 and 2603.01367, but broken words, running
heads and numbers differ in every paper, and no threshold is set. It read the PDFs with `mutool`, and the tool needs only
Python and TeX today. TeX can write what it sets to its log, but that holds what runs off the page as well.

### Input

A version is a file, or a revision and a file in it (`git.py`), which is written to a temporary folder with all files of
that revision. The comparison itself takes two strings, so other inputs are a matter of what comes before it.

- **Documents in several files, reported by file.** The list of changes gives a page and a section today. With a map
  from the flattened source back to file and line it could give those too. "Latexdiff with subfiles" has 25 votes.
- **Changed figures.** A graphics file that kept its name and changed its content is not noticed. Comparing the bytes of
  the two files finds it, and the figure then gets a frame in the colour of an addition.
- **Bibliography.** The `.bbl` files of the two versions can be compared like any other text. "latexdiff doesn't mark
  changes in bibliography (BibTeX)" has 16 votes. With biber the `.bbl` has another format, which the reader does not
  know yet.

### Facts asked of TeX

`tex.undefined()` asks one question in one run of the preamble. The same run can answer more:

- which engine and which packages are loaded, so that the marks can use what is there (`lua-ul` under LuaLaTeX,
  `soul` when it is loaded) and avoid what conflicts,
- how many arguments a macro that the document defines takes, read from `\meaning`, so that `\norm{x}` and
  `\pair{a}{b}` are read as commands with arguments and not guessed by their looks,
- and the line width, which the check for formulas that became too wide needs.

The tables of `reader.py` stay. Of the 206 commands in `TEXT` and `HIDDEN`, 177 were defined in a test on 2026-12-27.
`\meaning` gives the right number of arguments for 117 of them and a wrong one for 21. The other 39 look for an option or a
star first, and their definition does not say. The macros of a document were not tried.

### Comparison

- **Tables.** A changed table is coloured whole. A table is a grid, as a formula in several lines is, so the two can
  share one comparison by rows and cells. In the latexdiff issue list "error with booktabs" (#111) has the most
  reactions, 11, and "Table layout breaks when removing a row" (#5) has 16 comments (read on 2026-12-26).
- **Moved text.** A paragraph that moved is shown as deleted in one place and added in another. Pairing a deleted block
  with an added one that reads the same gives a third kind of edit, with its own colour and a pointer to the other
  place. latexdiff issues #162 and #259 ask for it.
- **A sentence rewritten throughout.** When most words of a sentence changed, the word-by-word marks are harder to read
  than the old sentence crossed out and the new one after it. The threshold has to be found on examples.
- **Regions that the user chooses.** A comment in the source that switches the comparison off or to "whole" for a
  stretch, and a way to add entries to the tables from the command line. "Is there an option in latexdiff to ignore
  whole environments?" has 45 votes.

### Marks

Bars in the margin, for journals that ask for them. The definitions in `marks.py` assume `ulem` and `xcolor`. For Chinese
and Japanese they load what lets a marked passage break between characters: `xeCJKfntef`, `CJKulem`, or `lua-ul` under
LuaLaTeX. Thai, Lao and Khmer are written without blanks too and are not provided for: a clause is one word there, and a
marked one can run off the page.

### Build

The engine and the bibliography follow the document (`tex.engine_of()`, `Tex.bibliography()`). The number of passes does
not. Compiling the preamble once into a format would shorten every round of the repair, since each round compiles the
whole file. `latexmkrc` files are not read.

### Output

- **`changes.json`** beside `changes.md`, for other tools.
- **Line numbers in the list**, when the document uses `lineno`, for the reply to referees. "How to create a 'summary of
  changes' with latexdiff" has 19 votes.
- **Changes tied to referee comments**: a marker in the source that names the comment a change answers, and the list
  grouped by comment.

### Packaging

The aim is a release on CTAN, and through it in TeX Live (stated 2026-12-27). The lowest Python is 3.12 (decided the
same day): an older one is refused with one sentence and is not supported. The system Python of macOS was 3.9.6 on
that day, so a user there needs a newer one.

What CTAN and TeX Live ask of a package with a script was read on 2026-12-27 from `ctan.org/help/upload-pkg`,
`ctan.org/license` and `tug.org/texlive/pkgcontrib.html`:

| asked | where amentex stands |
|---|---|
| A free licence, stated in the README. CTAN's list has the LPPL, the MIT and BSD licences, Apache 2.0 and the GPL family | met: MIT |
| One archive with every file in a directory named after the package, a `README.md` in English, and no file that can be generated from another | to do at a release |
| Documentation beyond the README as a PDF, with its source | `docs/` is Markdown; a manual in LaTeX is to write, see below |
| A Unix man page, and `--help` and `--version` that do something reasonable | both exist; there is no man page |
| The runnable script itself in the upload, with no step such as `setup.py`, and `#!/usr/bin/env` in its first line | to do: a script `amentex` |
| A script that finds its own files from where it is installed, which is `texmf-dist/scripts/amentex/` behind a link in `bin/` | to do in that script |
| Auxiliary files with the name of the package as a prefix | the modules are `reader.py`, `engine.py` and so on |
| As few modules beyond the language's own as possible | met: the standard library only |

**The manual** (planned 2026-12-27, for the release on CTAN and not for 0.1). The class is `ltxdoc`, which puts the name
of a command in the margin beside its description, as the manuals of most packages have it. It works for a plain `.tex`
file: the `.dtx` format, which joins the code of a package with its description, is for LaTeX code and does not concern a
Python tool. `\NewDocElement` of the package `doc` makes a `\DescribeOption` for the options of the command line; `--` in
the margin has to be kept from becoming a dash. The examples use `tcolorbox`: the old source, the new one, and the marked
result.

The examples are our own, since the papers of the evaluation belong to their authors. Beside `examples/` there are to be
one of slides, one with code and one in Chinese. Each runs as a test, so that the manual shows what the tool does.

TeX Live provides Perl and texlua, on Windows too. For Python its page says that it is up to the users to install
what is needed, so on Windows amentex needs a Python that the user installed. `latexpand`, which amentex calls, is a
Perl script of TeX Live.

Two packages of TeX Live 2026 show how a Python tool of several files is laid out there. `scripts/minted/` holds
`latexminted.py` and the wheels that it puts on its path; `scripts/pythontex/` holds modules named with the prefix,
such as `pythontex_engines.py`. Which of the two amentex follows is not decided.

The marked file carries the definitions of its marks, so it compiles where amentex is not installed. No `.sty` goes
with the tool.

The package database of TeX Live 2026 on this machine has no package named `amentex`. CTAN's own catalogue was not
asked.

Before a release: `pyproject.toml` for the checks of the code, the three layers of tests as they are
(`docs/architecture.md`, § *Checks*), and a CI run that has TeX for the build tests.

## Other tools

Two tools appeared in October 2026. texdiff compares syntax trees and replaces a changed formula whole. redlatex
compares two compiled PDFs and shows them side by side, so macros and environments do not matter to it. Their
descriptions and source were read on 2026-12-26. Neither was run on the papers of the evaluation, so nothing is known
here about how often their output compiles.
