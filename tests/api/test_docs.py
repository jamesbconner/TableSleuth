"""Tests that the page with the API's documentation only runs code that is known."""

import base64
import hashlib
import re
from html.parser import HTMLParser

from fastapi.testclient import TestClient

from tablesleuth.main import app


class _Page(HTMLParser):
    """Collects what a page loads from elsewhere, and the scripts inside of it."""

    def __init__(self, text: str) -> None:
        super().__init__()
        self.outside: list[dict[str, str | None]] = []
        self.inside: list[str] = []
        self._in_script = False
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        found = dict(attrs)
        address = found.get("src") or found.get("href") or ""
        if address.startswith("http"):
            self.outside.append({**found, "address": address})
        self._in_script = tag == "script" and "src" not in found

    def handle_endtag(self, tag):
        self._in_script = False

    def handle_data(self, data):
        if self._in_script:
            self.inside.append(data)


def test_the_page_allows_only_its_own_scripts(with_key):
    answer = TestClient(app, base_url="http://localhost", headers=with_key).get("/api/docs")
    assert answer.status_code == 200
    policy = answer.headers["content-security-policy"]
    page = _Page(answer.text)
    assert len(page.outside) == 2
    for each in page.outside:
        # An exact version, with a checksum that the browser compares.
        assert re.search(r"@\d+\.\d+\.\d+/", each["address"])
        assert re.fullmatch(r"sha384-[\w+/=]{64}", each["integrity"])
        assert each["crossorigin"] == "anonymous"
    [script] = page.inside
    checksum = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    assert f"'sha256-{checksum}'" in policy
    assert "'unsafe-inline'" not in policy.split("style-src")[0]
