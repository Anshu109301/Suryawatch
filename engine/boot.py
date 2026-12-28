"""Starts the SuryaWatch API inside the browser: the same code as on AWS, with web requests sent through the browser."""
import io
import json
import os
import sys
import urllib.request

os.environ["LOCAL_DATA_DIR"] = "/data"
sys.path.insert(0, "/backend")


def urlopen(req, timeout=12, **_):
    from js import XMLHttpRequest
    url = req if isinstance(req, str) else req.full_url
    x = XMLHttpRequest.new()
    x.open("GET", url, False)
    x.timeout = int(timeout * 1000)
    x.send()
    if x.status != 200:
        raise OSError(f"HTTP {x.status}")
    return io.BytesIO(x.responseText.encode())


urllib.request.urlopen = urlopen
import api  # noqa: E402


def call(method, path, body=None):
    from urllib.parse import parse_qs, urlparse
    u = urlparse(path)
    r = api.handler({"requestContext": {"http": {"method": method}}, "rawPath": u.path,
                     "queryStringParameters": {k: v[0] for k, v in parse_qs(u.query).items()} or None, "body": body}, None)
    return json.dumps({"status": r["statusCode"], "headers": r["headers"], "body": r["body"]})
