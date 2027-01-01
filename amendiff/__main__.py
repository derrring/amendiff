import sys

# This file has to parse under an old Python, so that the refusal is a sentence and not a syntax error further in.
if sys.version_info < (3, 12):  # noqa: UP036 -- an older Python is whom this is for
    sys.stderr.write(f'amendiff needs Python 3.12 or later; this is Python {sys.version_info[0]}.{sys.version_info[1]}\n')
    raise SystemExit(2)

from .cli import main

raise SystemExit(main())
