def test_dashboard_and_assets_are_served(system):
    client = system[0]
    response = client.get("/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert 'id="order-form"' in response.text
    assert 'id="auth-dialog"' in response.text
    for asset, content_type in [
        ("app.js", "javascript"),
        ("styles.css", "text/css"),
        ("logo.svg", "image/svg+xml"),
    ]:
        result = client.get(f"/static/{asset}")
        assert result.status_code == 200
        assert content_type in result.headers["content-type"]
    assert client.get("/api/portfolio").status_code == 401
    assert client.get("/docs").status_code == 200
