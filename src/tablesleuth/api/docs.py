"""The page with the API's documentation.

FastAPI's own page loads whatever version a public server has at the moment, and that code could
then use the API. This one names an exact version with its checksum, and browsers refuse all else.
"""

import base64
import hashlib
from typing import Final

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

_SOURCE: Final = "https://cdn.jsdelivr.net/npm/swagger-ui-dist@5.36.0"
_SCRIPT_SUM: Final = "sha384-fUpRgC19yPykTqzdrUbdAg8NTiu16NEKf9U12J+IJWCg8/1mEI8f2+PEIz60Wyd+"
_STYLE_SUM: Final = "sha384-z/AtSaOHGn5MJ5auAHXUypohywlIWLBZo1jeGmhdpVIbCnFhxAH92cwdV41oyINc"
_START: Final = "SwaggerUIBundle({ url: '/api/openapi.json', dom_id: '#docs', deepLinking: true })"
_START_SUM: Final = base64.b64encode(hashlib.sha256(_START.encode()).digest()).decode()

_PAGE: Final = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>TableSleuth API</title>
<link rel="icon" href="data:,">
<link rel="stylesheet" href="{_SOURCE}/swagger-ui.css" integrity="{_STYLE_SUM}"
  crossorigin="anonymous">
</head>
<body>
<div id="docs"></div>
<script src="{_SOURCE}/swagger-ui-bundle.js" integrity="{_SCRIPT_SUM}"
  crossorigin="anonymous"></script>
<script>{_START}</script>
</body>
</html>
"""
_POLICY: Final = "; ".join(
    [
        "default-src 'none'",
        f"script-src {_SOURCE}/ 'sha256-{_START_SUM}'",
        f"style-src {_SOURCE}/ 'unsafe-inline'",
        "img-src 'self' data:",
        "connect-src 'self'",
        "base-uri 'none'",
        "frame-ancestors 'none'",
    ]
)

router = APIRouter()


@router.get("/docs", include_in_schema=False)
async def show_docs() -> HTMLResponse:
    """Return the page."""
    return HTMLResponse(_PAGE, headers={"Content-Security-Policy": _POLICY})
