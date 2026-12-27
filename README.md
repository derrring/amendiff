# amentex

*A modern LaTeX diff tool to amend your manuscripts—and pray Reviewer #2 says Amen.*

amentex compares two versions of a LaTeX document and writes a PDF of the new one with the changes marked in it. The
marked document compiles, its equations, theorems and references keep the numbers of the new version, and a list of the
changes stands at its end, with the ones that could not be marked.

![A marked page: added text in blue with a wavy line, deleted text in red and struck out](examples/marked.png)

This is version 0.1, the first one. It does much and has been used by few: read [Known limits](#known-limits) before you
send a marked PDF to somebody.

## Install

```bash
uv tool install git+https://github.com/derrring/amentex    # or: pipx install git+https://github.com/derrring/amentex
```

It needs Python 3.12 or later, no further Python packages, and a TeX Live with `latexpand` and the engine that the
document is written for. Without installing, `python3 -m amentex` does the same from a copy of this repository.

## Use

```bash
amentex examples/old.tex examples/new.tex -o out
```

writes `out/marked.pdf`, `out/marked.tex` and `out/changes.md`. The picture above is from these two files.

A version can be a file of a revision in git, by its path from the current folder:

```bash
amentex HEAD~3:paper.tex paper.tex -o out
```

- **Text.** What was added is blue with a wavy line under it, what was deleted is red and struck out.
- **Formulas.** Where a part of a formula changed, that part is marked. A deleted displayed formula is crossed by one
  line, and an added one has a bar at its left. `--shade` puts both on a pale background as well.
- **Numbers.** Deleted text keeps the numbers that it had: a reference to an equation of the old version prints the old
  number.
- **The list** gives the page and the section of each change. A change that was found and could not be marked is under
  *Not marked in the PDF*, in `changes.md`. Some changes are not found at all: they are the first of the
  [Known limits](#known-limits).
- **`--only-new`** marks what is new and leaves out what was deleted.

The new version has to compile by itself. amentex uses pdfLaTeX, XeLaTeX or LuaLaTeX: the one that a line
`% !TEX program = ...` names, or that wrote the `.log` file beside the document, or that its packages need. `--engine`
chooses one. A `.bbl` file beside each version is used, and without one BibTeX or biber is run.

Your files are not changed. TeX runs in the folder of the document and writes to a temporary one. It may call three
programs only: `repstopdf` for `.eps` pictures, which needs Ghostscript, `latexminted` for the package `minted`, and
`kpsewhich`. A document that is written to do harm can still write files with Lua code or with `repstopdf`, as it can when
you compile it yourself.

The exit status is 0 when the marked file compiled, 1 when an error is left in it, and 2 when the input could not be
worked on.

## Known limits

Wrong without a message:

- **The bibliography is not compared** when it comes from a `.bib` file. One that is written in the document is.
- **Commands around text that stayed** are not compared: a `\section` that became a `\subsection`, `\textbf` that became
  `\emph`, an `equation` that lost its number, a changed colour or space.
- A changed picture whose file kept its name is not noticed, and neither is a change in the preamble other than the
  title, the authors and the date.
- A table whose changed cells hold the old and the new number can become wider than the page and run off it.
- An added command that changes a setting for the text after it can lose its effect in the marked PDF, such as
  `\crefalias`, after which references print "Section A" for "Appendix A".
- In an environment for code that amentex does not know, the marks are printed as if they were code. It knows those of
  `listings`, `minted`, `fancyvrb`, `alltt`, `tcolorbox` and `showexpl`, and those that the document defines with a
  command of these packages. It does not know those defined with `\newenvironment`, or in a package or class of your own,
  and in a line of text neither `\mint` nor the characters of `\MakeShortVerb`.

Shown less well than one would like:

- A TikZ picture, an algorithm or a listing that changed is coloured whole, and its old form is only listed.
- A table is compared cell by cell in reading order, so that a new column gives many marks.
- Text that moved is deleted in one place and added in another.
- With `biblatex` a deleted citation prints its key and not its old number.

Tried little or not at all:

- It was developed on macOS with TeX Live 2026. Linux and Windows were not tried.
- The evaluation is on papers in English for pdfLaTeX, most of them in mathematics. XeLaTeX, LuaLaTeX, `beamer`, books, and
  documents in Chinese or Japanese were tried on made-up examples only. Documents that go through `dvips` or upLaTeX are
  not supported.
- From git, only tracked files come with a revision: a new version given in this way does not compile when its pictures
  are not tracked.

The full list, with what is planned, is in [`docs/roadmap.md`](docs/roadmap.md).

## How well it does

On 2026-12-27 it was run for the first time on twenty papers from arXiv that nobody had looked at, two from each of ten
fields such as machine learning, astronomy and economics. 19 of them can be used. The marked file compiles for all 19 with
every labelled number right, and for 17 of them at most a tenth of the change is not shown. In one of the other two no
change was marked at all: they were only listed. Version 0.1.1 was improved on these papers. Now 18 of the 19 are within
that tenth, and the last one shows two thirds of its change.

On 52 papers in mathematics, on which amentex was improved, the marked file compiles for all 52 with every labelled number
right, and 51 are within that tenth. For comparison, on 33 of these the output of latexdiff 1.4.0 with its default options
compiled for 14.
[`docs/evaluation.md`](docs/evaluation.md) has the rules, the results paper by paper, and what differs between the two.

## What is here

- `amentex/`: the tool. [`docs/architecture.md`](docs/architecture.md) says how it works and how a change to it is
  checked.
- `tests/`: `python3 -m unittest discover -s tests`. They make papers up, and need `mutool` to read the PDFs back.
- `bench/`: the evaluation on arXiv papers, whose sources are not here since they belong to their authors.
  [`docs/evaluation.md`](docs/evaluation.md) has its rules and results.

## Licence

MIT, see [`LICENSE`](LICENSE). amentex shares no code with latexdiff, which gave the idea.
