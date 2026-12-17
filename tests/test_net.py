"""net.fetch(), the only way out: what it refuses to talk to and what it refuses to swallow."""
import http.server
import threading

import pytest

from promptempo import net


@pytest.fixture
def site():
    """A little web server on this computer. site.answers = {path: (status, headers, body)}."""
    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            s = self.server
            s.seen.append((self.command, self.path, dict(self.headers)))
            n = int(self.headers.get("Content-Length") or 0)
            self.rfile.read(n)
            status, headers, body = s.answers[self.path]
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except ConnectionError:
                pass
        do_POST = do_GET
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    s.answers, s.seen, s.url = {}, [], f"http://127.0.0.1:{s.server_address[1]}"
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.shutdown()
    s.server_close()


@pytest.mark.parametrize("url", ["http://promptempo.example", "ftp://promptempo.example", "file:///home/me/.ssh/id_rsa", "//promptempo.example", "https://",
                                 "https://me:secret@promptempo.example", "http://localhost@evil.example", "http://localhost.evil.example",
                                 "http://127.0.0.1.evil.example/", "https://promptempo.example/\r\nX-Other: 1", "https://[::1", "https://x:notaport"])
def test_addresses_it_refuses(url):
    with pytest.raises(net.NetError):
        net.fetch(url)


def test_addresses_it_takes():
    for url in ("https://promptempo.example/api", "http://localhost:8787", "http://127.0.0.1:1/x", "http://[::1]:80"):
        net.check_url(url)


@pytest.mark.parametrize("url, name", [("https://Promptempo.example/api?x=1", "https://promptempo.example"), ("https://promptempo.example:443", "https://promptempo.example"),
                                       ("https://promptempo.example:8443/", "https://promptempo.example:8443"), ("http://localhost:8787", "http://localhost:8787"),
                                       ("http://[::1]:80/", "http://[::1]")])
def test_the_name_of_a_site(url, name):
    assert net.origin(url) == name


def test_redirects_stay_on_the_same_site(site):
    site.answers = {"/a": (302, {"Location": "/b"}, b""), "/b": (200, {}, b"here"), "/away": (302, {"Location": "https://evil.example/"}, b""),
                    "/down": (302, {"Location": "http://evil.example/"}, b""), "/file": (302, {"Location": "file:///home/me/x"}, b""), "/loop": (302, {"Location": "/loop"}, b"")}
    assert net.fetch(site.url + "/a").body == b"here"
    for path in ("/away", "/down", "/file", "/loop"):
        with pytest.raises(net.NetError):
            net.fetch(site.url + path)


def test_something_sent_is_never_sent_on(site):
    site.answers = {"/a": (307, {"Location": "/b"}, b""), "/b": (200, {}, b"")}
    with pytest.raises(net.NetError, match="another address"):
        net.fetch(site.url + "/a", body=b"{}", headers={"Authorization": "Bearer secret"})
    assert [p for _, p, _ in site.seen] == ["/a"]


def test_an_answer_can_not_fill_the_memory(site):
    site.answers = {"/big": (200, {}, b"x" * 3_000_000), "/error": (500, {}, b"broken")}
    with pytest.raises(net.NetError, match="bigger than"):
        net.fetch(site.url + "/big", limit=1 << 20)
    assert net.fetch(site.url + "/error").status == 500


def test_a_request_says_nothing_about_the_person(site):
    site.answers = {"/": (200, {}, b"")}
    net.fetch(site.url + "/")
    sent = site.seen[0][2]
    assert sent.pop("User-Agent") == net.USER_AGENT and net.USER_AGENT.startswith("promptempo/")
    assert set(sent) <= {"Host", "Accept", "Accept-Encoding", "Connection"}
