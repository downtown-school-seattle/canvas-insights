"""The Canvas client when the network or Canvas misbehaves."""

import pytest
import requests

from insights.canvas import CanvasClient, CanvasError


class Resp:
    def __init__(self, status=200, body=None, text=None):
        self.status_code, self._body, self.headers, self.links = status, body, {}, {}
        self.content = (text or "x").encode()

    def json(self):
        if self._body is None:
            raise ValueError("not JSON")
        return self._body


class Http:
    """Fails the first few calls with the given exception, then answers."""

    def __init__(self, fail_times, exc=requests.ConnectionError("dropped"), answer=None):
        self.fail_times, self.exc, self.calls = fail_times, exc, 0
        self.answer = answer or Resp(body=[{"id": 1}])

    def get(self, *a, **k):
        self.calls += 1
        if self.calls <= self.fail_times:
            raise self.exc
        return self.answer

    def request(self, *a, **k):
        self.calls += 1
        raise self.exc


def client(http):
    return CanvasClient("https://canvas.test", "token", http, sleep=lambda s: None)


def test_reads_try_again_after_a_dropped_connection():
    http = Http(fail_times=1)
    assert client(http).get_all("/courses") == [{"id": 1}]
    assert http.calls == 2


def test_reads_that_keep_failing_become_a_canvas_error():
    with pytest.raises(CanvasError, match="Couldn't reach Canvas"):
        client(Http(fail_times=99, exc=requests.Timeout("slow"))).get_all("/courses")


def test_writes_are_not_repeated():
    http = Http(fail_times=99)
    with pytest.raises(CanvasError, match="whether it went through"):
        client(http).post("/conversations", {})
    assert http.calls == 1


def test_an_html_error_page_is_a_canvas_error():
    with pytest.raises(CanvasError, match="other than JSON"):
        client(Http(0, answer=Resp(body=None, text="<html>Maintenance</html>"))).get("/courses/1")


def test_canvas_error_messages_in_every_shape():
    import json as _json

    from insights.canvas import _canvas_message

    class R:
        def __init__(self, body):
            self.text = body

        def json(self):
            return _json.loads(self.text)

    assert _canvas_message(R('[{"attribute": "recipients", "type": "invalid", "message": "Invalid recipients"}]')) \
        == "Invalid recipients"
    assert _canvas_message(R('{"errors": [{"message": "Not allowed"}]}')) == "Not allowed"
    assert _canvas_message(R('{"errors": {"recipients": [{"message": "blank"}]}}')) == "recipients: blank"
    assert _canvas_message(R('{"message": "Gone"}')) == "Gone"
    assert _canvas_message(R('"just a string"')) == "just a string"
    assert _canvas_message(R("<html>oops</html>")) == "<html>oops</html>"


def test_a_courses_default_due_time():
    from insights.canvas import CanvasError
    from insights.sources import default_due_time

    class Client:
        base_url = "https://canvas.test"

        def __init__(self, answer):
            self.answer, self.calls = answer, 0

        def get(self, path):
            self.calls += 1
            if isinstance(self.answer, Exception):
                raise self.answer
            return self.answer

    c = Client({"default_due_time": "09:00:00"})
    cache = {}
    assert default_due_time(c, 5, cache) == "09:00"
    assert default_due_time(c, 5, cache) == "09:00" and c.calls == 1  # kept for a while
    assert default_due_time(Client({"default_due_time": "8:30"}), 6) == "08:30"
    for odd in ({}, {"default_due_time": "noon"}, {"default_due_time": "25:00:00"}, CanvasError("nope", 403)):
        assert default_due_time(Client(odd), 7) == "23:59"
