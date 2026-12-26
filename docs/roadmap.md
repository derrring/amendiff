# Roadmap

What is not built yet, by the part of the design it belongs to, and the order proposed for it. Nothing here is
decided. `docs/architecture.md` describes what exists.

## Proposed order

1. **A build that follows the document**: LuaLaTeX, biber, the number of passes. Papers that do not compile with
   pdfLaTeX and BibTeX cannot be marked at all today.
2. **Input from git**: two revisions of one repository in place of two files.
3. **Facts from one compile, and the user's own macros**: the engine, the loaded packages, the arity of the macros
   that the document defines, the line width.
4. **Tables** compared by rows and columns.
5. **Bibliography and figures** that changed.
6. **Moved text** as a kind of edit.

The first decides which papers can be marked at all. The second is the request with the most votes and touches only
what comes before the comparison. The third changes what the reader knows about a document, and the three after it
are easier to build on a reader that knows the macros of the document than before it.

## Open work on what exists

- **Pages of the new version in the list, for a document with a table of contents.** The run that takes these pages
  starts from the `.aux` file of the clean compile and not from its `.toc`, so it sets an empty table of contents and
  counts every later page too low. `python3 -m amentex` always works in a new folder and is affected. Of the 11 papers
  of the evaluation with a table of contents, 10 get other page numbers from a new folder than from a second run in the
  same folder, and nothing else in their output differs (2026-12-27). `report.finish()` has to carry over the `.toc`,
  or make that run twice.
- **The order of two repair steps.** An error that comes a third time is looked for through the whole file before the
  bisection gets its turn. When the place of the error holds no edit, the search finds nothing and the bisection starts
  late (`docs/architecture.md`, § *Lessons*). The search should run only when an edit stands at the place of the error.
  This changes behaviour, so it goes through `evaluate.py --against`.
- **An option after a command that takes no argument.** `\pagebreak[3]` and `\linebreak[4]` are read as the command
  and the three words `[`, `3`, `]`, so a changed option would get a mark where TeX wants a number (checked on
  2026-12-27). Such commands need an entry in `OPTION_ONLY` of `reader.py`.
- **XeLaTeX.** The wave under added text is a PDF literal, which XeLaTeX does not have, so every use of it is an
  error. It needs a `\special` in its place, or a straight line.
- **An `\item` added or removed alone.** When its text carries marks it is left out of the list, and the line that the
  command prints still counts it among the changes listed without a mark.
- **Seen on the pages and not in the counts.** A deleted heading runs into the paragraph after it. A changed
  environment, graphics file, `algorithmic` block or TikZ picture is listed or coloured whole.
- **Not decided**: the licence, the packaging (`pyproject.toml`, a console command), where the project is published.

## By part of the design

### Input

`cli.py` takes two files and flattens each with `latexpand`. The comparison itself takes two strings, so other inputs
are a matter of what comes before it.

- **Two git revisions.** Check both out to temporary folders and proceed as now. On TeX StackExchange "Using latexdiff
  with git" is the question with the most votes under the `latexdiff` tag, 171 (read on 2026-12-26).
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

The definitions in `marks.py` assume pdfLaTeX, `ulem` and `xcolor`. They become a choice by engine and loaded packages:
XeLaTeX, CJK text (where `ulem` breaks lines wrongly), and bars in the margin for journals that ask for them.

### Build

`tex.latex()` runs `pdflatex`. The build should be read from the document or
given on the command line: the engine, biber or BibTeX, and how many passes. Compiling the preamble once into a format
would shorten every round of the repair, since each round compiles the whole file.

### Output

- **`changes.json`** beside `changes.md`, for other tools.
- **Line numbers in the list**, when the document uses `lineno`, for the reply to referees. "How to create a 'summary of
  changes' with latexdiff" has 19 votes.
- **Changes tied to referee comments**: a marker in the source that names the comment a change answers, and the list
  grouped by comment.

### Packaging

`pyproject.toml` with a console command `amentex`, the three layers of tests as they are (`docs/architecture.md`,
§ *Checks*), and a CI run that has TeX for the build tests.

## Other tools

Two tools appeared in October 2026. texdiff compares syntax trees and replaces a changed formula whole. redlatex
compares two compiled PDFs and shows them side by side, so macros and environments do not matter to it. Their
descriptions and source were read on 2026-12-26. Neither was run on the papers of the evaluation, so nothing is known
here about how often their output compiles.
