from __future__ import annotations

import http.client
import json
import time
import urllib.error
import urllib.request

import pytest

from practice.web.server import serve


@pytest.fixture
def url(app):
    srv = serve(app, 0)
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def ask(req):
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


def post(url, name, header="1", **body):
    return ask(urllib.request.Request(f"{url}/api/do/{name}", json.dumps(body).encode(), {"X-Practice": header}))


def test_every_page_of_data(url):
    for what in ("state", "clock", "home", "progress", "lessons", "lesson?id=steady-time", "chord?name=Bb&inversion=1", "history", "format"):
        assert ask(f"{url}/api/{what}")[0] == 200, what
    assert ask(f"{url}/api/run")[0] == 409 and ask(f"{url}/api/chord?name=H")[0] == 400 and ask(f"{url}/api/no")[0] == 404


def test_another_site_cannot_use_it(url):
    assert post(url, "stop", header="")[0] == 403
    c = http.client.HTTPConnection(url[7:])
    c.request("GET", "/api/state", headers={"Host": "evil.example"})
    assert c.getresponse().status == 403


def test_static_files_stay_in_their_folder(url):
    c = http.client.HTTPConnection(url[7:])
    c.request("GET", "/../server.py")
    assert c.getresponse().status == 404


def test_a_run_from_the_screen(url, app):
    code, d = post(url, "prepare", lesson="steady-time", step=0)
    assert code == 200 and d["run"]["state"] == "ready"
    r = ask(f"{url}/api/run")[1]
    assert post(url, "go", run=r["id"], t0=time.perf_counter() + 2)[1]["run"]["state"] == "playing"
    assert post(url, "stop")[1]["run"] is None


def test_problems_are_said_plainly(url):
    assert "no lesson called" in post(url, "prepare", lesson="nope")[1]["error"]
    code, d = post(url, "save_lesson", lesson={"title": "x"})
    assert code == 409 and d["error"]
    assert post(url, "prepare", lesson="steady-time", step=99)[0] == 409


def test_live_updates(url, app):
    with urllib.request.urlopen(f"{url}/api/events", timeout=5) as r:
        first = json.loads(r.readline()[6:])
        r.readline()
        app.hear("keys", 60, 80, time.perf_counter())
        assert json.loads(r.readline()[6:])["held"] == [60] and first["held"] == []
