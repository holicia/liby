import pytest
from httpx import AsyncClient, ASGITransport
from main import app


@pytest.mark.asyncio
async def test_static_export_js_served():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        resp = await c.get("/static/export.js")
    assert resp.status_code == 200
    assert "function copyExport" in resp.text
    assert "function showToast" in resp.text
