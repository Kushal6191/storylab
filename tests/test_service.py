import json
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from service import MAX_REQUEST, ThreadingHTTPServer, dispatch, handler_for


def test_dispatch_errors(room):
    app, _ = room
    for payload in [b"{}", b"no", b"[]", b"x" * (MAX_REQUEST + 1), b'{"action":"missing"}']:
        status, result = dispatch(app, payload)
        assert status == 400 and result["error"]


def test_http_ui_and_api(room):
    app, _ = room
    with ThreadingHTTPServer(("127.0.0.1", 0), handler_for(app, demo=True)) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            url = f"http://127.0.0.1:{server.server_port}"
            for path in ("/", "/style.css", "/app.js", "/config"):
                with urlopen(url + path, timeout=5) as response:
                    assert response.status == 200 and response.read()
            for path in ("/storylab.py", "/data/demo.sqlite3", "/../service.py"):
                with pytest.raises(HTTPError) as error:
                    urlopen(url + path, timeout=5)
                assert error.value.code == 404
            body = {"action": "login", "data": {"username": "mina", "password": "paperboats"}}
            request = Request(url + "/api/v1", data=json.dumps(body).encode(),
                              headers={"Content-Type": "application/json"})
            with urlopen(request, timeout=5) as response:
                assert json.load(response)["data"]["token"]
        finally:
            server.shutdown()
            thread.join()
