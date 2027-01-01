#!/usr/bin/env python3
"""Start amendiff from the wheel that lies beside this file, as TeX Live installs the two."""
import glob
import os
import runpy
import sys

here = os.path.dirname(os.path.realpath(__file__))  # behind the link in bin/
sys.path.insert(0, glob.glob(os.path.join(here, 'amendiff-*.whl'))[0])  # before this folder, where this file has the same name
runpy.run_module('amendiff', run_name='__main__')  # which refuses a Python that is too old
