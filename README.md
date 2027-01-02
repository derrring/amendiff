# amendiff

*A modern LaTeX diff tool to amend your manuscripts—and pray Reviewer #2 says Amen.*

amendiff compares two versions of a LaTeX document and writes a PDF of the new one with the changes marked in it. The
marked document compiles, its equations, theorems and references keep the numbers of the new version, and a list of the
changes stands at its end.

![A marked document of three pages, and the list of changes: added text in blue with a wavy line, deleted text in red and struck out, formulas, an algorithm, a table and the references marked where they changed, a bar where a paragraph was split or joined, and a picture that changed in its old and its new form](examples/marked.png)

This is version 0.5. It does much and has been used by few: read [Known limits](#known-limits) before you
send a marked PDF to somebody.

## Installation

```bash
uv tool install git+https://github.com/derrring/amendiff    # or: pipx install git+https://github.com/derrring/amendiff
```

It needs Python 3.12 or later, no further Python packages, and a TeX Live with the engine that the
document is written for. Without installing, `python3 -m amendiff` does the same from a copy of this repository.
Until version 0.3.1 its name was amentex: remove that one with `uv tool uninstall amentex`.

## Usage

```bash
amendiff examples/old.tex examples/new.tex -o out
```

writes `out/marked.pdf`, `out/marked.tex` and `out/changes.md`. Without `-o` the folder is `amendiff-out`. A file
of one of these names that is there already is replaced. The picture above is from these two files. If a picture
changed or was deleted, there are also `out/pictures-old.pdf` and `out/pictures-new.pdf`, which `marked.tex` reads. With
`biblatex` there is also `out/marked.bbl`, which has the old references beside the new ones: biber would write it without them.

The results are in `examples/` as well, beside the two versions ([old](examples/old.pdf), [new](examples/new.pdf)):

| PDF | options |
|---|---|
| [every change, and the list](examples/marked.pdf) | none |
| [only what is new, without the list](examples/marked-only-new.pdf) | `--only-new --no-list` |
| [also the changes that only the source shows](examples/marked-source-changes.pdf) | `--source-changes` |

A version can be a file of a revision in git, by its path from the current folder:

```bash
amendiff HEAD~3:paper.tex paper.tex -o out
```

- **Text.** Added text is blue with a wavy line under it, deleted text is red and struck out. Where a paragraph was split
  in two, a blue bar stands in the margin, and a red one where two were joined. The list says it too.
- **Formulas.** Where a part of a formula changed, that part is marked. A deleted displayed formula is crossed by one
  line, and an added one has a bar at its left. `--shade` puts both on a pale background as well.
- **Tables and algorithms.** They are marked cell by cell and line by line. Where the new one has no place for what is
  gone, as after a column or an `\If` was deleted, the old one stands below it, crossed out.
- **References.** The entries of the bibliography are marked as text is. With `biblatex` they are marked author by author and
  field by field, and an entry that went keeps its old number, and a deleted citation leads to it.
- **Numbers.** Deleted text keeps the numbers that it had: a reference to an equation of the old version prints the old
  number. Its link leads to where the new version has that label, and there is none when the label is gone.
  In `beamer` it leads nowhere.
- **Text that TeX does not read is no change**: a comment, text inside a `comment` environment or `\iffalse`, and what stands
  behind `\end{document}`. In the preamble only a comment is left out. An accent or a letter that is only written in another
  way, as `\"{e}` for `ë` or `\ss{}` for `ß`, is no change either.
- **The list** stands at the end of the PDF, and in `changes.md`. The PDF gives the page and the line of each change in
  the marked PDF, and a click opens the page. For this the lines of each page are numbered in the margin, in two columns
  at the left and at the right. A displayed formula has one number, and an `align` one for each row. The numbers move
  nothing in the text. A document that numbers its lines itself, as with `lineno`, gets no others, and the list gives
  the section there. `changes.md` gives the page in the new version, as for a letter to a referee, and the number of the
  section, if it has one. An entry of the references that `biblatex` prints has its own number there, and no page. For a
  document in several files it gives the file and the line of the source too. An entry quotes only what was added and
  what was deleted: `...` stands for the text between two changes, `[formula (2)]` for the formula that a change is in,
  as `[reference 3]` for an entry of `biblatex`. Changes that have no mark in the text, or only one as a whole, as a
  listing of code, are in `changes.md` under *Other changes, shown as LaTeX source*, with `-` and `+` as in a diff. With
  `--source-changes` the PDF has it as well. Some changes are not found at all: see the [Known limits](#known-limits).
- **The pages are read back.** Without the red text, the marked PDF prints what the new version prints, with the same signs in
  the same order, and red text is what the old version printed. Where a mark breaks this, amendiff takes a simpler one there,
  and at last none: then the change is in `changes.md` only. An entry of `biblatex` stays marked, at last with the old one
  whole in red and the new one whole in blue.
- **To check by eye.** Faults that no simpler mark can repair are told with their pages. amendiff also says which
  words differ between the two versions without a mark, as after a change of a macro, which references changed without
  a mark or are not defined, and on which pages of the marked PDF text runs off the page.
- **`--only-new`** marks what is new and leaves out what was deleted.
- **`--no-list`** ends the PDF with the last page of the document, without the list and the old pictures. `changes.md` has the
  list. With `--only-new` it gives the new version with its additions marked, and nothing else.
- **`--colors 274762,A56B7A`** gives the marks other colours, the first for what is new and the second for what was deleted.

The new version has to compile by itself. amendiff uses pdfLaTeX, XeLaTeX or LuaLaTeX: the one that a line
`% !TEX program = ...` names, or that wrote the `.log` file beside the document, or that its packages need. `--engine`
chooses one. A `.bbl` file beside each version is used, and without one BibTeX or biber is run. `--bbl`
names the file of the new version when it is somewhere else, as in a build folder. The `.aux` file and the others that
your last run left beside a version are used too, and save runs of TeX.

Your files are not changed. TeX runs in the folder of the document and writes to a temporary one. It may call three
programs only: `repstopdf` for `.eps` pictures, which needs Ghostscript, `latexminted` for the package `minted`, and
`kpsewhich`. A document that is written to do harm can still write files with Lua code or with `repstopdf`, as it can when
you compile it yourself.

The exit status is 0 when the marked file compiled, 1 when an error is left in it, 2 when the input could not be
worked on, and 130 when you stopped the run.

## Method

```text
      old version        new version
           │                  │
           ▼                  ▼
  1    compile it         compile it         both at the same time, until the numbers stay
           └────────┬─────────┘
                    ▼
  2     compare the two sources              without TeX
                    │
                    ▼
  3     compile the new version  ◄──────┐    beside it: a run for the page of each change,
        with the marks in it            │    and one of each version for changed pictures
                    │                   │
                    ▼                   │
  4     does it compile, with the       │
        numbers of the new version? ─no─┘    the mark at fault gets simpler, or is taken out
                    │ yes
                    ▼
  5     read the pages, compile once         changes without a mark go to the list, and
        more with the list of changes        doubtful places are told
                    │
                    ▼
      marked.pdf   marked.tex   changes.md
```

## Known limits

Wrong without a message, or with one under *to check by eye*:

- **Text runs off the page**, as a deleted address, or a line that cannot be broken there.
- **The bibliography of `biblatex` is not marked** when each chapter has one of its own (`refsection`), or with the option
  `defernumbers`: a message names the entries that are new, gone or changed. A deleted citation of an entry that is gone prints
  its key there, and with `defernumbers` it turns every number into [0].
- **A blank that came or went by itself**, as between `Oslo(N)` and `Oslo (N)`, is told nowhere.
- **A change in the preamble** other than the title, the authors and the date has no mark. Its lines are in `changes.md`, and a
  message gives the words that print differently for it, but not the symbols.
- Where a table or a figure follows a list of `biblatex`, a message can name words behind it that are there.
- A macro of yours prints in deleted text as the new version defines it, and else as the preamble of the old one did, also where a
  group of the old text gave it another meaning.
- **Packages of your own and files of data** are not compared: a message names the
  files that changed.
- In an environment for code that amendiff does not know, a change has no mark and is in `changes.md` only. It knows those of
  `listings`, `minted`, `fancyvrb`, `alltt`, `tcolorbox` and `showexpl`, and those that the document defines with a
  command of these packages. It does not know those defined with `\newenvironment`, or in a package or class of your own,
  and in a line of text neither `\mint` nor the characters of `\MakeShortVerb`.
- The label of an entry of `biblatex` is that of the new version. A deleted citation prints "et al." where the old one had all
  names, when the entry was cited before. With the option `backref` a message can call the "(cit. on p. 1)" of an entry missing
  or gone that is there.
- A number that the document counts by itself, with `\newcount`, goes on over deleted text. No message names it, since it is
  taken for the number of a page.

Shown less well than one would like:

- A listing that changed is coloured whole, and the lines that changed are in the list.
- A picture that changed has no mark inside, since it has colours of its own. It has a bar in the margin, and the old
  and the new one stand side by side at the end. One in a turned box or on a turned page has no bar. In a row of a table
  that came or went, and in a macro of your own, a picture is marked as the words around it are, and one there or in a
  cell whose file changed under the same name is only named in the list.
- A page has no line numbers where something else stands in the margin beside the text, as a note, or where the margin is
  too narrow, as on most slides. The list names the page and the section there. In a document that is set from right to left
  the numbers are printed off the page, and with XeLaTeX a mark over the end of a line colours words that did not change.
- A table whose rows a macro makes, or that a package reads from a file of data, has no marks inside.
- Text that moved is deleted in one place and added in another.
- The old and the new text of a slide that was rewritten can be more than the slide holds. A message names the pages.
- A change in the paragraph at which a page breaks can be listed under the page before.
- With LuaLaTeX and `luatexja` a short deletion in Japanese can have no mark, and is in the list only.
- With `\DocumentMetadata{tagging=on}` a marked passage that holds a formula or a citation has its colour and no line.
- In the references of `biblatex` a changed DOI or address shows only its new form. In the list only are a changed
  language, an address, a date, an edition or the like that is gone, and any field that went when the entry got another
  type. The list tells a change also when the style does not print that field, or prints it in a way of its own, as the
  year in `phys`. It does not have an "and others" that came or went, a date that became "circa" or uncertain, key
  words, nor what few styles print, as an annotation or an abstract: where such a change prints other words, a message
  names them, but no number and no word of one or two letters, as in "et al." In a citation with several keys in braces
  of their own, as `\textcites{b}{c}`, a change behind the first one prints the keys as text. A document that looks into
  a field with `\AtEveryBibitem`, or gives it another format there, meets the marks in it.

Tried little or not at all:

- It was developed on macOS with TeX Live 2026. All tests also run on Linux at each push, and on Windows for each version, there all but
  the one with an `.eps` picture, which needs Ghostscript. No document of ours was compared there.
- The evaluation is on papers in English for pdfLaTeX, most of them in mathematics. LuaLaTeX was tried on three documents of our
  own: a manuscript, lecture notes in eight files, and slides in `beamer`. XeLaTeX, and documents in Chinese or Japanese, were tried
  on made-up examples only. Documents that go through `dvips` or upLaTeX are not supported.
- The marks in the references of `biblatex` were tried on versions of a manuscript of our own in which entries came and went. An
  entry that changed was tried on made-up examples only.
- From git, only tracked files come with a revision: a new version given in this way does not compile when its pictures
  are not tracked. A file that it reads through an absolute link is taken as it is today.

The plan is in [`docs/roadmap.md`](docs/roadmap.md).

## Reliability

It was developed on papers from arXiv with two versions each, most of them in mathematics and some from ten other fields.

- **The marked file compiles, with every labelled number right.** This is by design: a mark that does not compile, or that
  shifts a number, is taken out, and the change is listed.
- **The pages can still be wrong.** A few words can be missing, the name of a command printed, or text run off the page.
  amendiff says which words, and on which pages. It does not see text that runs over the other column of a page.

[`docs/evaluation.md`](docs/evaluation.md) is the record of these runs: the rules, the results with their dates, and a comparison
with latexdiff.

## Repository layout

- `amendiff/`: the tool. [`docs/architecture.md`](docs/architecture.md) says how it works and how a change to it is
  checked.
- `tests/`: `python3 -m unittest discover -s tests`. They make papers up, and need `mutool` to read the PDFs back, and biber
  for the references of `biblatex`.
- `ctan/`: the manual, the man page and the script for CTAN. `python3 ctan/make.py FOLDER` makes the archive.
- `bench/`: the evaluation on arXiv papers, whose sources are not here since they belong to their authors.
  [`docs/evaluation.md`](docs/evaluation.md) has its rules and results.

## Licence

MIT, see [`LICENSE`](LICENSE). amendiff shares no code with latexdiff, which gave the idea.

The code and the documents were written with the help of Claude Code (Anthropic).
