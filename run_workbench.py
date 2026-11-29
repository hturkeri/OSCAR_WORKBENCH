#!/usr/bin/env python
"""MTAG Workbench başlatıcı: python run_workbench.py [proje.wbpj] [-B] [-R betik.py] [--fake]."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from workbench.__main__ import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
