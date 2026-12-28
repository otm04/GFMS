import csv
import io

from tests.conftest import sign_in
from tests.test_engine import order


def test_trade_export_private_and_exact(system, auth):
    client = system[0]
    assert client.get("/api/reports/trades.csv").status_code == 401
    order(client, auth, quantity=2)
    response = client.get("/api/reports/trades.csv", headers=auth)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    rows = list(csv.DictReader(io.StringIO(response.text)))
    assert len(rows) == 1
    assert rows[0]["symbol"] == "AAPL"
    assert rows[0]["quantity"] == "2"
    assert rows[0]["price"] == "100.000000"
    assert rows[0]["currency"] == "USD"
    assert rows[0]["executed_at_utc"].endswith("+00:00")
    other = sign_in(client, "report-other@example.com")
    response = client.get("/api/reports/trades.csv", headers=other)
    assert list(csv.DictReader(io.StringIO(response.text))) == []
