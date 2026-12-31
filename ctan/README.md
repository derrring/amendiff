# amentex

amentex compares two versions of a LaTeX document and writes a PDF of the new one with the changes marked in it, and a
list of them at its end. The marked document compiles, and its equations, theorems and references keep the numbers of the
new version.

    amentex old.tex new.tex -o out

It is a program in Python and needs Python 3.12 or later, which TeX Live does not bring, and no further Python packages.

- `amentex.py` is the program to run. It starts what is in the wheel (`.whl`), which has to lie in the same folder.
- `amentex-doc.pdf` is the manual, with its source `amentex-doc.tex`, and `amentex.1` the man page.
- `amentex-example-old.tex` and `amentex-example-new.tex` are the example of the manual, and `amentex-example.pdf` is
  what amentex makes of them.

Errors can be reported at <https://github.com/derrring/amentex/issues>, where the source with its tests is.

Author: Jeremy Jiongyi Wang. Licence: MIT, see `LICENSE`.
