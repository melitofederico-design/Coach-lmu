"""Entry point of the Windows executable (PyInstaller).

Double-click (no arguments) starts the live coach; otherwise the arguments
are the usual CLI commands (``CoachLMU.exe report 3``).
"""

import sys

from coach_lmu.cli import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:] or ["live"]))
