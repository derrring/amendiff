# Roadmap

What is to be built, in this order (decided 2026-12-30). `docs/architecture.md` describes what exists, and the known limits
are in the README. What was done, or given up, is in the history of this file.

Two rules keep it short. A fault is taken up when it is met in use, or when it has a wide effect. A new item says how often its
case occurs, counted on documents, before it is built.

## Next

**Version 0.3.0**, which marks the references of `biblatex`, waits on the branch `next` (decided 2026-12-31). Four reviews in a
row found a fault in it, and the last three found theirs in the repair of the one before. Nearly all of that was on made-up
entries: four of the 71 papers of the evaluation load `biblatex`, and none of them tries it (two do not compile here, one kept
its references, one gave `biblatex` up), and a manuscript of our own had two new entries only. It is released when it has been
used on real revisions in which entries came, went and changed, and when somebody else has read what the last repair changed.

**CTAN**, with what it asks for and no more. The manual and the archive are in `ctan/`, with the number 0.3.0 in them.

What changes the output or the command line comes before CTAN where it can, since a change after it reaches people who rely on
the old form.

## What CTAN asks for

Through CTAN the tool comes into TeX Live. Read on 2026-12-27 from `ctan.org/help/upload-pkg`, `ctan.org/license` and
`tug.org/texlive/pkgcontrib.html`:

| asked | where amentex stands |
|---|---|
| a free licence, stated in the README | met: MIT |
| as few modules beyond the language's own as possible | met: the standard library only |
| `--help` and `--version` that do something reasonable, and a man page | met: `ctan/amentex.1` |
| one archive with every file in a directory named after the package, and no file that can be generated from another | `ctan/make.py` makes it |
| documentation beyond the README as a PDF, with its source | met: `ctan/amentex-doc.tex`, with the example that is in `examples/` |
| the script itself, with `#!/usr/bin/env` in its first line and no step such as `setup.py`, which finds its own files from `texmf-dist/scripts/amentex/` behind a link in `bin/` | met on macOS: `ctan/amentex.py`. TeX Live on Windows starts it in another way, which was not tried |
| auxiliary files with the name of the package as a prefix | met: the modules are in a wheel beside the script, as in `scripts/minted/` |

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
