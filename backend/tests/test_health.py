async def test_healthz(make_client):
    async with make_client() as client:
        assert (await client.get("/healthz")).json() == {"status": "ok"}


async def test_readyz_pings_mongo(make_client):
    async with make_client() as client:
        resp = await client.get("/readyz")
    assert resp.status_code == 200
