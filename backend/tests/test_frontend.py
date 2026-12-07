from html.parser import HTMLParser

from fastapi.testclient import TestClient

from offershield.main import app


class PageAssets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.assets = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "script" and "src" in attributes:
            self.assets.append((attributes["src"], "javascript"))
        if tag == "link" and attributes.get("rel") == "stylesheet":
            self.assets.append((attributes["href"], "text/css"))


def test_homepage_and_assets_are_available_outside_the_source_directory(tmp_path, monkeypatch):
    """The same app serves the UI regardless of the process working directory."""
    monkeypatch.chdir(tmp_path)
    with TestClient(app) as client:
        response = client.get("/")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/html")
        assert response.headers["cache-control"] == "no-store"

        page = PageAssets()
        page.feed(response.text)
        assert {media_type for _, media_type in page.assets} == {"javascript", "text/css"}
        for path, media_type in page.assets:
            assert path.startswith("/static/")
            asset = client.get(path)
            assert asset.status_code == 200
            assert media_type in asset.headers["content-type"]
            assert asset.content


def test_static_route_cannot_serve_backend_source():
    with TestClient(app) as client:
        assert client.get("/static/%2e%2e/main.py").status_code == 404
        assert client.get("/static/missing.js").status_code == 404
