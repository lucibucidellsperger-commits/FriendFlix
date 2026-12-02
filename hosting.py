import os
from urllib.parse import urlsplit

if os.getenv("RENDER_EXTERNAL_URL"):
    os.environ.setdefault("FRIENDFLIX_ORIGIN", os.environ["RENDER_EXTERNAL_URL"])

from waitress import serve
from server import ORIGIN, app, initialize, MAX_FILE

origin = urlsplit(ORIGIN)
if origin.scheme != "https" or not origin.hostname or origin.path or origin.query or origin.fragment:
    raise SystemExit("FRIENDFLIX_ORIGIN muss eine HTTPS-Adresse ohne Pfad sein.")
initialize()
serve(app, host="0.0.0.0", port=int(os.getenv("PORT", "8080")), url_scheme="https",
      threads=8, connection_limit=48, channel_timeout=45,
      max_request_header_size=16384, max_request_body_size=MAX_FILE)
