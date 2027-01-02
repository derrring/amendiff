# amendiff

amendiff compares two versions of a LaTeX document and writes a PDF of the new one with the changes marked in it, and a
list of them at its end. The marked document compiles, and its equations, theorems and references keep the numbers of the
new version.

    amendiff old.tex new.tex -o out

It is a program in Python and needs Python 3.12 or later, which TeX Live does not bring, and no further Python packages.

- `amendiff.py` is the program to run. It starts what is in the wheel (`.whl`), which has to lie in the same folder.
- `amendiff-doc.pdf` is the manual, with its source `amendiff-doc.tex`, and `amendiff.1` the man page.
- `amendiff-example-old.tex` and `amendiff-example-new.tex` are the example of the manual, and `amendiff-example.pdf` is
  what amendiff makes of them.

Contact: Jeremy Jiongyi Wang, <jiongyiwang@gmail.com>. Errors can also be reported at
<https://github.com/derrring/amendiff/issues>, where the source with its tests is.

Author: Jeremy Jiongyi Wang. Licence: MIT, see `LICENSE`.

The code and the documents were written with the help of Claude Code (Anthropic).
