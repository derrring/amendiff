# Roadmap

What is not built yet, by the part of the design it belongs to, and the order proposed for it. Nothing here is
decided. `docs/architecture.md` describes what exists.

## Proposed order

1. **A build that follows the document**: done on 2026-12-27 for the engine and the bibliography. The number of passes
   is fixed: two, and one more for a new bibliography.
2. **Input from git**: done on 2026-12-27.
3. **Facts from one compile, and the user's own macros**: the engine, the loaded packages, the arity of the macros
   that the document defines, the line width.
4. **Tables** compared by rows and columns.
5. **Bibliography and figures** that changed.
6. **Moved text** as a kind of edit.

The third changes what the reader knows about a document, and the three after it are easier to build on a reader that
knows the macros of the document than before it.

## Open work on what exists

- **A changed argument of `\begin{...}` that is not text is neither marked nor listed.** For an environment outside
  the tables of the reader, a braced group that follows `\begin{name}` directly is its argument. It is compared when it
  reads as running text, and for the titles of `beamer`. A width, a placement or a short title in a group of its own
  is left out, and a change in it does not show at all: `\begin{minipage}{0.4\textwidth}`, `\begin{figure}[ht]` and
  `\begin{center}{\Large Old Title Here}` (tried 2026-12-27). The same holds for a changed overlay of `beamer` on
  `\only` and on `\begin{frame}`, and for a title in brackets with an equals sign in it, `[The case $p=2$]`, which is
  taken for options. Not decided: whether such a change goes to the list of what is not marked.
- **An option of one word is taken for a title.** In an added `\begin{theo}[breakable]{Title}{label}` of `tcolorbox` the
  option gets a mark that does not compile, and the repair takes the mark of the title out with it. All of it is listed.
- **An absolute link in a git repository leads to the file of today.** For the main file it is refused. A file that the
  main file reads through such a link is taken as it is now, also for an old revision.
- **A code environment that a package of the author defines is read as text.** The marks then go between the words of the
  code and are printed as code (seen on 2026-12-27 with `\lstnewenvironment`, which is read when it stands in the
  document itself). `CODE_ENV` and `CODE_DEFINED` in `reader.py`.
- **An added block has no place in the list.** A code listing or a TikZ picture that changed is coloured whole, and its
  old form is listed as deleted, but no entry says on which page it stands (`report.Quotes.text()`).
- **An overlay written after a blank is read as words**: `\item <3-> Text`, which `beamer` accepts. The marked slide
  prints the specification, and the item shows on every slide. `OVERLAY` in `reader.py`.
- **The page in the list can be too low in a document with a list of algorithms.** `CARRIED` in `tex.py` names the
  contents and the lists of figures and tables only. With `\listofalgorithms` of 45 entries a change on p. 2 was given
  p. 1 (tried 2026-12-27).
- **`evaluate.py --against` leaves out a paper that crashed or was refused** in the new run, and can then print that no
  paper is worse. Only the count of papers used shows it.
- **Documents other than papers are not measured.** The 58 prepared sources of the evaluation all have a class for
  articles, and `tests/made.py` makes up papers only. A made-up book and a letter came out right on 2026-12-27.
- **Names of the work files.** The work folder is searched before the folder of the document, so a picture named like
  one of the files that amentex writes there is not found: with `\includegraphics{clean}` and a `clean.pdf` beside the
  source, the tool says that the new version does not compile by itself (tried 2026-12-27). The files of the work
  folder need names that a document does not use.
- **The order of two repair steps.** An error that comes a third time is looked for through the whole file before the
  bisection gets its turn. When the place of the error holds no edit, the search finds nothing and the bisection starts
  late (`docs/architecture.md`, § *Lessons*). The search should run only when an edit stands at the place of the error.
  This changes behaviour, so it goes through `evaluate.py --against`.
- **An option after a command that takes no argument.** `\pagebreak[3]` and `\linebreak[4]` are read as the command
  and the three words `[`, `3`, `]`, so a changed option would get a mark where TeX wants a number (checked on
  2026-12-27). Such commands need an entry in `OPTION_ONLY` of `reader.py`.
- **Pictures in `.eps` under pdfLaTeX.** pdfTeX converts them by a program that it calls, and amentex forbids it to call
  any (`-no-shell-escape`), so a document with such a picture is refused as one that does not compile. 2603.03498 is left
  out of the evaluation for this. TeX Live allows this program by default (`-shell-restricted`). Not decided: whether
  amentex does too, or converts the picture itself.
- **A deleted citation under `biblatex` prints its key.** The old number is read from `\bibcite` in the `.aux` file, which
  `biblatex` does not write; its label is in the `.bbl` file. In the list such a citation is `[?]`. In 2603.04365 this
  concerns 17 citations.
- **pdfLaTeX, XeLaTeX and LuaLaTeX only.** Documents for upLaTeX, or for LaTeX with `dvips`, are not supported. The two
  engines beside pdfLaTeX were tried on made-up documents only.
- **An `\item` added or removed alone.** When its text carries marks it is left out of the list, and the line that the
  command prints still counts it among the changes listed without a mark.
- **Seen on the pages and not in the counts.** A deleted heading runs into the paragraph after it. A changed
  environment, graphics file, `algorithmic` block or TikZ picture is listed or coloured whole.
- **Not decided**: the licence, and for the release on CTAN the layout of the modules (§ *Packaging*).

## By part of the design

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
- how many arguments each macro of the document takes, read from `\meaning`, so that `\norm{x}` and `\pair{a}{b}` are
  read as commands with arguments and not guessed by their looks,
- and the line width, which the check for formulas that became too wide needs.

This is where "the script finds out by itself, without a list" lands. Conjecture: with these facts, more than half of
the entries in the tables of `reader.py` are no longer needed. It is refuted if common packages still need their
commands entered one by one after the change.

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
| A free licence, stated in the README. CTAN's list has the LPPL, the MIT and BSD licences, Apache 2.0 and the GPL family | not decided |
| One archive with every file in a directory named after the package, a `README.md` in English, and no file that can be generated from another | to do at a release |
| Documentation beyond the README as a PDF, with its source | `docs/` is Markdown; a manual in LaTeX is to write |
| A Unix man page, and `--help` and `--version` that do something reasonable | `--help` exists; there is no version and no man page |
| The runnable script itself in the upload, with no step such as `setup.py`, and `#!/usr/bin/env` in its first line | to do: a script `amentex` |
| A script that finds its own files from where it is installed, which is `texmf-dist/scripts/amentex/` behind a link in `bin/` | to do in that script |
| Auxiliary files with the name of the package as a prefix | the modules are `reader.py`, `engine.py` and so on |
| As few modules beyond the language's own as possible | met: the standard library only |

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
