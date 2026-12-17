import os
import sys
from contextlib import redirect_stdout

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
with redirect_stdout(sys.stderr):
    django.setup()
    from .server import server

server.run(transport="stdio")
