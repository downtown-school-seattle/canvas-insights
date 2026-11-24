"""Print the JSON to paste into a Canvas LTI developer key.

    python scripts/canvas_config.py https://insights.example.org [--hidden] [--new-tab]

Use this before the tool is deployed. Once it's running, Canvas can read the
same thing from https://<your tool>/lti/config.json instead.

--hidden makes the course tab start hidden, so teachers turn it on themselves.
--new-tab opens the tool in its own browser tab instead of inside Canvas.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from insights.lti import build_canvas_config  # noqa: E402

if len(sys.argv) < 2 or not sys.argv[1].startswith("https://"):
    sys.exit("Usage: python scripts/canvas_config.py https://your-tool-address [--hidden] [--new-tab]")

default = "disabled" if "--hidden" in sys.argv else "enabled"
print(json.dumps(build_canvas_config(sys.argv[1], default, "--new-tab" in sys.argv), indent=2))
