# tex-compare (working name)

Compare two versions of a LaTeX manuscript and produce a marked PDF that compiles, keeps the numbers of the new
version, and lists every change that it does not show. Not published; no remote.

## What is here

| path | what it does |
|---|---|
| `bench/select_papers.py` | picks 40 arXiv papers with a second version, ten from each of math.NA, AP, OC and PR, in listing order |
| `bench/papers.json` | the papers picked |
| `bench/download.py` | downloads the first and the latest source of each to `data/src/` |
| `bench/compare.py` | marks one paper three ways and compiles the results |
| `prototype/repair.py` | compiles a marked file and gives up the marks where it fails, until it compiles |
| `bench/run.py` | runs all of it: `python3 bench/run.py`, or with paper ids for a part |
| `bench/summary.py` | counts what passes |
| `bench/failures.py` | shows the first error of each output that fails |

`data/` is not tracked: the sources belong to their authors, and `bench/download.py` fetches them again.

Needs Python 3.12, a TeX Live with `latexdiff`, `latexpand` and `pdflatex`, and the rewriting in
`~/code/dotfiles/scripts/manuscript-rev.py`, which `bench/compare.py` loads (`MR` names another copy).

## Rules of the evaluation

- The papers are taken in listing order. None is dropped for its result. A paper is left out only when its new version
  does not compile cleanly here, its source did not change, or it has no TeX source.
- These 40 papers are for development. The decision to publish rests on papers not looked at before.
- A file passes when it compiles without an error, every labelled number is the one of the clean new version, and the
  repair gave up at most a tenth of the marked text.
- The count of unmarked changes reads latexdiff's own output, so it does not carry over to another engine.
- Sources are compiled with `-no-shell-escape`.

## What the evaluation of 2026-12-27 found

`bench/results-20261227.txt` has the counts, with latexdiff 1.4.0.

In five of the 33 papers latexdiff's output does not compile even with every mark taken out, so no choice of marks
can repair it. Four were traced in its output with default options:

| paper | what latexdiff did to text it should have left alone |
|---|---|
| 2603.02360 | left its internal token `\MATHBLOCKDOLLARDOLLAR` in place of some `$$` |
| 2603.03019 | replaced the `$$` before an unchanged `aligned` by a brace |
| 2603.02067 | moved a closing brace from after `\end{picture}` to before it |
| 2603.01430 | left a deleted footnote in the text, unmarked, with a macro that the new version no longer defines |

An engine that starts from the new source, only inserts marks, and can take each one out again cannot fail in this
way: with every mark out, the file is the new source.
