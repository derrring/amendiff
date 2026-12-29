# Roadmap

What is to be built, in this order (decided 2026-12-30). `docs/architecture.md` describes what exists, and the known limits
are in the README. What was done, or given up, is in the history of this file.

Two rules keep it short. A fault is taken up when it is met in use, or when it has a wide effect. A new item says how often its
case occurs, counted on documents, before it is built.

## Before CTAN

1. **A file of data that changed is named.** A number that is read from a file, as from a `.csv` table, changes in the PDF
   without a word: the check compares words, since numbers move for many reasons. TeX says which files it read, so one that
   differs between the versions can be named, whatever package reads it. The second list of `multibib` is one of these files.
2. **No document is refused that compiles by itself.** Two are today: one with a picture named as a work file of ours is
   (`clean.pdf`, `marked.pdf`), and one with `\input{gen}` of a `gen.tex` that `filecontents` writes. The message says that the
   new version does not compile (both tried on 2026-12-30).
3. **Two trials, once each**: all tests on Windows, and slides and lecture notes of our own.
4. **CTAN**, with what it asks for and no more.

What changes the output or the command line comes before CTAN where it can, since a change after it reaches people who rely on
the old form.

## What CTAN asks for

Through CTAN the tool comes into TeX Live. Read on 2026-12-27 from `ctan.org/help/upload-pkg`, `ctan.org/license` and
`tug.org/texlive/pkgcontrib.html`:

| asked | where amentex stands |
|---|---|
| a free licence, stated in the README | met: MIT |
| as few modules beyond the language's own as possible | met: the standard library only |
| `--help` and `--version` that do something reasonable, and a man page | the options are there, the man page is to write |
| one archive with every file in a directory named after the package, and no file that can be generated from another | to do at a release |
| documentation beyond the README as a PDF, with its source | to write: a short manual in LaTeX, with the example that is in `examples/` |
| the script itself, with `#!/usr/bin/env` in its first line and no step such as `setup.py`, which finds its own files from `texmf-dist/scripts/amentex/` behind a link in `bin/` | to do: a script `amentex` |
| auxiliary files with the name of the package as a prefix | open: modules with the prefix as `scripts/pythontex/` has them, or a wheel beside the script as in `scripts/minted/` |

TeX Live brings no Python, so on Windows amentex needs one that the user installed. TeX Live 2026 has no package named
`amentex`; CTAN's own catalogue was not asked.

## After it, when it is met in use

- **Text that moved** is shown as deleted in one place and added in another. In 20 of the 71 papers of the evaluation whole
  sentences of 30 words or more in all stand unchanged in another place, 3.5% of all deleted words (2026-12-30). latexdiff
  issues #162 and #259 ask for it.
- **The answer to the referees**: a comment in the source, such as `% R1.3`, names what a change answers, and the list gives the
  page and the line of each. Only the author knows which change answers which comment.
- **The line numbers of `lineno` in the list.** 13 of the 71 papers load it, and the list gives them the page and the section only.
- **Regions that the user chooses**, where the comparison is off, or whole.
- **Bibliographies of `biblatex` for each chapter** (`refsection`), and with `defernumbers`. None of the 71 papers has one.
