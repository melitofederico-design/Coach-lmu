"""Entry point of CoachLMU-cli.exe (console): the command line (``CoachLMU-cli.exe report 3``)."""

import sys

from coach_lmu.cli import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:] or ["--help"]))
