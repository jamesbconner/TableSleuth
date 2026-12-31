"""Tests that the page with the API's documentation only runs code that is known."""

import base64
import hashlib
import re

from fastapi.testclient import TestClient

from tablesleuth.main import app


def test_the_page_allows_only_its_own_scripts():
    answer = TestClient(app, base_url="http://localhost").get("/api/docs")
    assert answer.status_code == 200
    policy = answer.headers["content-security-policy"]
    outside = re.findall(r"<(?:script|link)[^>]*https:[^>]*>", answer.text)
    assert len(outside) == 2
    for tag in outside:
        # An exact version, with a checksum that the browser compares.
        assert re.search(r"@\d+\.\d+\.\d+/", tag)
        assert re.search(r'integrity="sha384-[\w+/=]{64}"', tag)
        assert "crossorigin" in tag
    [inside] = re.findall(r"<script>(.*?)</script>", answer.text, re.DOTALL)
    checksum = base64.b64encode(hashlib.sha256(inside.encode()).digest()).decode()
    assert f"'sha256-{checksum}'" in policy
    assert "'unsafe-inline'" not in policy.split("style-src")[0]
