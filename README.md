# amentex

*A modern LaTeX diff tool to amend your manuscripts—and pray Reviewer #2 says Amen.*

Compare two versions of a LaTeX document and get a marked PDF that compiles, keeps the numbers of the new version,
and lists the changes, the ones it could not mark included. Not published, and without a remote.

## Use

```bash
python3 -m amentex old.tex new.tex -o out
```

writes `out/marked.pdf`, `out/marked.tex` and `out/changes.md`. A version can be a file of a revision in git, by its
path from the current folder: `python3 -m amentex HEAD~3:paper.tex paper.tex`. Only tracked files come with it, so a new
version given in this way does not compile when git ignores its pictures.

- Added text is blue with a wavy line under it, deleted text red and struck out.
- A formula that changed in a part has only that part marked. A deleted displayed formula is crossed by one line,
  and an added one has a bar at its left. `--shade` puts both on a pale background as well.
- Deleted text keeps the numbers it had: a reference to a label of the old version prints the old number.
- The list of changes stands at the end of the PDF and in `changes.md`, by section and page. A change that could not be
  marked is listed under *Not marked in the PDF*.
- `--only-new` marks what is new and leaves out what was deleted.

The new version has to compile by itself. It is compiled with pdfLaTeX, XeLaTeX or LuaLaTeX: the one that a line
`% !TEX program = ...` in it names, or that wrote the `.log` file beside it, or that its packages need. `--engine` chooses one.
A `.bbl` file beside each main file is used, and without one BibTeX or biber is run. TeX runs in the folder of each file
and writes only to a temporary one; Lua code in a document can write elsewhere. Needs Python 3.12 or later with no
further packages, and a TeX Live with the engine and `latexpand`.

The exit status is 0 when the marked file compiled, 1 when an error is left in it, and 2 when the input could not be
worked on.

## What is here

- `amentex/`: the tool. `docs/architecture.md` says how it works and how a change to it is checked.
- `tests/`: tests on made-up papers, `python3 -m unittest discover -s tests`. `tests/made.py` makes the papers up and
  needs `mutool` to read the PDFs back.
- `bench/`: the evaluation on arXiv papers. `docs/evaluation.md` has its rules and results.
- `docs/roadmap.md`: what is not built, and the known faults.
- `data/`: not tracked. The downloaded sources belong to their authors.

## State on 2026-12-27

All 51 papers of the evaluation pass: the marked file compiles, every labelled number is right, and under a tenth of
the change is not shown (0.9% and 0.7% over the two sets). The tool was improved on these papers. On the 18 of them
that it had not seen before their first run, 16 passed. All of these are written for pdfLaTeX. XeLaTeX and LuaLaTeX were
tried on made-up papers only.
