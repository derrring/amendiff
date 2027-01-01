# Roadmap

What is to be built, in this order (decided 2026-12-30). `docs/architecture.md` describes what exists, and the known limits
are in the README. What was done, or given up, is in the history of this file.

Two rules keep it short. A fault is taken up when it is met in use, or when it has a wide effect. A new item says how often its
case occurs, counted on documents, before it is built.

## Next

**CTAN**, with what it asks for and no more. Version 0.3.0 was sent as `amentex`. CTAN found the package ready and asked for
another name, since the ending `tex` is kept for engines and distributions, and for a contact in the README (2027-01-01). Version
0.4.0 is the same program as `amendiff`. When it is accepted, GitHub Actions is set up before a later one goes there. Until then
`ctan/make.py` makes the archive by hand.

What changes the output or the command line is kept small from now on, since it reaches people who rely on the old form.

**0.4.1**, repairs only, after CTAN has accepted 0.4.0 and the upload runs from GitHub Actions, which it is the first to use
(decided 2027-01-01). A fault that is met in use before then goes first.

- **Messages about text behind the references.** With `biblatex`, what follows the last entry, as an appendix, is read as part of
  it, and words that are there are told as wrong: 13 messages on a made-up document. 19 of the 71 papers have text behind their
  references. One of them uses `biblatex`, and it has no such message.
- **Short deletions in Japanese with `luatexja`** have no mark and no message, and are in the list only: all 6 of a made-up
  document. With XeLaTeX and with `CJKutf8` they are marked.
- **A random test that failed once** (`test_a_change_that_is_neither_marked_nor_listed_is_found`, 2027-01-01): the document had no
  mark of one kind. About 10 000 others did not do so. It names its seed now, so the next failure can be run again.

Left as they are: a year at another place in two references of 2603.01331, whose cause 60 trials did not find; a right mark that
stays out where three causes meet, since a mark comes back once; numbers that a document counts with `\newcount`.

## What CTAN asks for

Through CTAN the tool comes into TeX Live. Read on 2026-12-27 from `ctan.org/help/upload-pkg`, `ctan.org/license` and
`tug.org/texlive/pkgcontrib.html`:

| asked | where amendiff stands |
|---|---|
| a name that says what the program does, and does not end in `tex` | `amendiff`, not yet judged |
| a contact in the README | met: `ctan/README.md` |
| a free licence, stated in the README | met: MIT |
| as few modules beyond the language's own as possible | met: the standard library only |
| `--help` and `--version` that do something reasonable, and a man page | met: `ctan/amendiff.1` |
| one archive with every file in a directory named after the package, and no file that can be generated from another | `ctan/make.py` makes it |
| documentation beyond the README as a PDF, with its source | met: `ctan/amendiff-doc.tex`, with the example that is in `examples/` |
| the script itself, with `#!/usr/bin/env` in its first line and no step such as `setup.py`, which finds its own files from `texmf-dist/scripts/amendiff/` behind a link in `bin/` | met on macOS: `ctan/amendiff.py`. TeX Live on Windows starts it in another way, which was not tried |
| auxiliary files with the name of the package as a prefix | met: the modules are in a wheel beside the script, as in `scripts/minted/` |

TeX Live brings no Python, so on Windows amendiff needs one that the user installed. Neither
TeX Live 2026 nor the catalogue of CTAN has a package named `amendiff` (2027-01-01).

## After it, when it is met in use

- **Text that moved** is shown as deleted in one place and added in another. In 20 of the 71 papers of the evaluation whole
  sentences of 30 words or more in all stand unchanged in another place, 3.5% of all deleted words (2026-12-30). latexdiff
  issues #162 and #259 ask for it.
- **The answer to the referees**: a comment in the source, such as `% R1.3`, names what a change answers, and the list gives the
  page and the line of each. Only the author knows which change answers which comment.
- **The line numbers of `lineno` in the list.** 13 of the 71 papers load it, and the list gives them the page and the section only.
- **Regions that the user chooses**, where the comparison is off, or whole.
- **Bibliographies of `biblatex` for each chapter** (`refsection`), and with `defernumbers`. None of the 71 papers has one.
