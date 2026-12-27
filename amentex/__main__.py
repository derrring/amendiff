import sys

# This file has to parse under an old Python, so that the refusal is a sentence and not a syntax error further in.
if sys.version_info < (3, 12):
    sys.stderr.write('amentex needs Python 3.12 or later; this is Python %d.%d\n' % sys.version_info[:2])
    raise SystemExit(2)

from .cli import main  # noqa: E402

raise SystemExit(main())
