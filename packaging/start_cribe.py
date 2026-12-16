"""What Cribe.app runs: the same entry point as the `cribe` command.

Without arguments that is the menu bar app; the app starts itself again with
`window` to show the window.
"""

import sys

from cribe.cli import app_main

sys.exit(app_main())
