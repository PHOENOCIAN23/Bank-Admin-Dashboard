"""Test Suite for Bank Admin Dashboard with Audit Trail"""

import pytest
import json
from app import app, db, Customer, AuditLog


@pytest.fixture
def client():
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"
    app.config["TESTING"] = True
    app.config["API_KEY"] = "test-key"
    with app.app_context():
        db.create_all()
        with app.test_client() as client:
            yield client
        db.drop_all()


@pytest.fixture
def headers():
    return {"X-API-Key": "test-key", "Content-Type": "application/json",
            "X-Actor-Id": "admin-001", "X-Actor-Role": "admin"}


@pytest.fixture
def customer(client, headers):
    resp = client.post("/api/v1/customers", headers=headers, json={
        "name": "Alice Okoro", "email": "alice@bank.com", "phone": "+2348012345678"
    })
    return json.loads(resp.data)["data"]


class TestHealth:
    def test_health(self, client):
        assert client.get("/health").status_code == 200


class TestDashboard:
    def test_dashboard_metrics(self, client, headers, customer):
        resp = client.get("/api/v1/dashboard", headers=headers)
        data = json.loads(resp.data)["data"]
        assert data["customers"]["total"] == 1
        assert data["customers"]["active"] == 1

    def test_dashboard_shows_recent_activity(self, client, headers, customer):
        resp = client.get("/api/v1/dashboard", headers=headers)
        data = json.loads(resp.data)["data"]
        assert len(data["recent_activity"]) > 0


class TestCustomers:
    def test_create_customer(self, client, headers):
        resp = client.post("/api/v1/customers", headers=headers, json={
            "name": "Bob", "email": "bob@bank.com"
        })
        assert resp.status_code == 201

    def test_duplicate_email(self, client, headers, customer):
        resp = client.post("/api/v1/customers", headers=headers, json={
            "name": "Dupe", "email": "alice@bank.com"
        })
        assert resp.status_code == 409

    def test_list_customers(self, client, headers, customer):
        resp = client.get("/api/v1/customers", headers=headers)
        assert json.loads(resp.data)["meta"]["total"] == 1

    def test_search_customers(self, client, headers, customer):
        resp = client.get("/api/v1/customers?search=Alice", headers=headers)
        data = json.loads(resp.data)["data"]
        assert len(data) == 1
        assert data[0]["name"] == "Alice Okoro"

    def test_filter_by_status(self, client, headers, customer):
        resp = client.get("/api/v1/customers?status=active", headers=headers)
        assert json.loads(resp.data)["meta"]["total"] == 1

    def test_get_customer(self, client, headers, customer):
        resp = client.get(f"/api/v1/customers/{customer['id']}", headers=headers)
        assert resp.status_code == 200

    def test_update_customer(self, client, headers, customer):
        resp = client.put(f"/api/v1/customers/{customer['id']}", headers=headers,
                          json={"tier": "premium"})
        assert resp.status_code == 200
        assert json.loads(resp.data)["data"]["tier"] == "premium"

    def test_freeze_customer(self, client, headers, customer):
        resp = client.post(f"/api/v1/customers/{customer['id']}/freeze", headers=headers,
                           json={"reason": "Suspicious activity"})
        assert resp.status_code == 200
        assert json.loads(resp.data)["data"]["status"] == "frozen"


class TestTransactions:
    def test_create_transaction(self, client, headers, customer):
        resp = client.post("/api/v1/transactions", headers=headers, json={
            "customer_id": customer["id"], "type": "credit",
            "amount": "50000", "description": "Deposit"
        })
        assert resp.status_code == 201

    def test_list_customer_transactions(self, client, headers, customer):
        client.post("/api/v1/transactions", headers=headers, json={
            "customer_id": customer["id"], "type": "credit", "amount": "1000"
        })
        resp = client.get(f"/api/v1/customers/{customer['id']}/transactions", headers=headers)
        assert json.loads(resp.data)["meta"]["total"] == 1

    def test_balance_updates(self, client, headers, customer):
        client.post("/api/v1/transactions", headers=headers, json={
            "customer_id": customer["id"], "type": "credit", "amount": "5000"
        })
        client.post("/api/v1/transactions", headers=headers, json={
            "customer_id": customer["id"], "type": "debit", "amount": "2000"
        })
        resp = client.get(f"/api/v1/customers/{customer['id']}", headers=headers)
        assert json.loads(resp.data)["data"]["balance"] == "3000.00"


class TestAuditLogs:
    def test_actions_are_logged(self, client, headers, customer):
        resp = client.get("/api/v1/audit-logs", headers=headers)
        logs = json.loads(resp.data)["data"]
        actions = [l["action"] for l in logs]
        assert "CUSTOMER_CREATED" in actions

    def test_filter_by_action(self, client, headers, customer):
        resp = client.get("/api/v1/audit-logs?action=CUSTOMER_CREATED", headers=headers)
        logs = json.loads(resp.data)["data"]
        assert all(l["action"] == "CUSTOMER_CREATED" for l in logs)

    def test_filter_by_actor(self, client, headers, customer):
        resp = client.get("/api/v1/audit-logs?actor_id=admin-001", headers=headers)
        logs = json.loads(resp.data)["data"]
        assert all(l["actor_id"] == "admin-001" for l in logs)

    def test_update_logged_with_changes(self, client, headers, customer):
        client.put(f"/api/v1/customers/{customer['id']}", headers=headers,
                   json={"name": "Alice Updated"})
        resp = client.get("/api/v1/audit-logs?action=CUSTOMER_UPDATED", headers=headers)
        logs = json.loads(resp.data)["data"]
        assert len(logs) == 1
        assert "name:" in logs[0]["details"]

    def test_freeze_logged_with_reason(self, client, headers, customer):
        client.post(f"/api/v1/customers/{customer['id']}/freeze", headers=headers,
                    json={"reason": "Fraud"})
        resp = client.get("/api/v1/audit-logs?action=CUSTOMER_FROZEN", headers=headers)
        logs = json.loads(resp.data)["data"]
        assert "Fraud" in logs[0]["details"]

    def test_export_audit_logs(self, client, headers, customer):
        resp = client.get("/api/v1/audit-logs/export", headers=headers)
        data = json.loads(resp.data)
        assert data["total"] > 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
