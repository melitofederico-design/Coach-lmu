"""Entry point of CoachLMU.exe (windowed): the main window."""

import sys

from coach_lmu.gui import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
