"""存活探针不依赖模型与数据库，接口文档继续保持关闭。"""

from httpx import ASGITransport, AsyncClient

from app.main import app


async def test_health_route_exists():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/healthz")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
        assert (await client.get("/docs")).status_code == 404
        assert (await client.get("/openapi.json")).status_code == 404
