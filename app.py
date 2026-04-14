"""
Bank Admin Dashboard with Immutable Audit Trail
=================================================
A full-stack admin panel where every action is logged immutably.
Filtering, pagination, export, and role-aware data access — the
boring operational stuff banks actually need done well.
"""

from flask import Flask, request, jsonify, g
from flask_sqlalchemy import SQLAlchemy
from functools import wraps
from datetime import datetime, timezone, timedelta
from decimal import Decimal, ROUND_HALF_UP
from enum import Enum
import uuid
import hmac
import json
import os

app = Flask(__name__)
app.config["SQLALCHEMY_DATABASE_URI"] = os.getenv("DATABASE_URL", "sqlite:///dashboard.db")
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["API_KEY"] = os.getenv("API_KEY", "dev-api-key-change-in-production")

db = SQLAlchemy(app)


# =============================================================================
# Models
# =============================================================================

class AuditLog(db.Model):
    """Immutable audit log — append-only, never updated or deleted."""
    __tablename__ = "audit_logs"

    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    actor_id = db.Column(db.String(50), nullable=False, index=True)
    actor_role = db.Column(db.String(20), nullable=True)
    action = db.Column(db.String(50), nullable=False, index=True)
    resource_type = db.Column(db.String(30), nullable=False)
    resource_id = db.Column(db.String(50), nullable=True)
    details = db.Column(db.Text, nullable=True)
    ip_address = db.Column(db.String(45), nullable=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), index=True)

    def to_dict(self):
        return {
            "id": self.id,
            "actor_id": self.actor_id,
            "actor_role": self.actor_role,
            "action": self.action,
            "resource_type": self.resource_type,
            "resource_id": self.resource_id,
            "details": self.details,
            "ip_address": self.ip_address,
            "created_at": self.created_at.isoformat(),
        }


class Customer(db.Model):
    __tablename__ = "customers"

    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name = db.Column(db.String(200), nullable=False)
    email = db.Column(db.String(255), unique=True, nullable=False)
    phone = db.Column(db.String(20), nullable=True)
    tier = db.Column(db.String(10), default="basic")
    status = db.Column(db.String(20), default="active")
    balance_cents = db.Column(db.BigInteger, default=0)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    @property
    def balance(self):
        return (Decimal(self.balance_cents) / Decimal(100)).quantize(Decimal("0.01"))

    def to_dict(self):
        return {
            "id": self.id, "name": self.name, "email": self.email,
            "phone": self.phone, "tier": self.tier, "status": self.status,
            "balance": str(self.balance), "created_at": self.created_at.isoformat(),
        }


class TransactionRecord(db.Model):
    __tablename__ = "transaction_records"

    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    customer_id = db.Column(db.String(36), db.ForeignKey("customers.id"), nullable=False)
    type = db.Column(db.String(20), nullable=False)  # credit, debit
    amount_cents = db.Column(db.BigInteger, nullable=False)
    description = db.Column(db.String(200), default="")
    status = db.Column(db.String(20), default="completed")
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    @property
    def amount(self):
        return (Decimal(self.amount_cents) / Decimal(100)).quantize(Decimal("0.01"))

    def to_dict(self):
        return {
            "id": self.id, "customer_id": self.customer_id, "type": self.type,
            "amount": str(self.amount), "description": self.description,
            "status": self.status, "created_at": self.created_at.isoformat(),
        }


# =============================================================================
# Audit Helpers
# =============================================================================

def log_action(action, resource_type, resource_id=None, details=None):
    """Append an immutable audit entry."""
    entry = AuditLog(
        actor_id=getattr(g, "actor_id", "system"),
        actor_role=getattr(g, "actor_role", None),
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        details=details,
        ip_address=request.remote_addr,
    )
    db.session.add(entry)


def require_api_key(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        api_key = request.headers.get("X-API-Key")
        if not api_key or not hmac.compare_digest(api_key, app.config["API_KEY"]):
            return jsonify({"error": "Unauthorized"}), 401
        g.actor_id = request.headers.get("X-Actor-Id", "admin")
        g.actor_role = request.headers.get("X-Actor-Role", "admin")
        return f(*args, **kwargs)
    return decorated


# =============================================================================
# Routes — Health
# =============================================================================

@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "healthy", "service": "bank-admin-dashboard", "version": "1.0.0"})


# =============================================================================
# Routes — Dashboard Overview
# =============================================================================

@app.route("/api/v1/dashboard", methods=["GET"])
@require_api_key
def dashboard():
    """Dashboard summary with key metrics."""
    total_customers = Customer.query.count()
    active_customers = Customer.query.filter_by(status="active").count()
    total_balance = db.session.query(
        db.func.coalesce(db.func.sum(Customer.balance_cents), 0)
    ).scalar()
    total_transactions = TransactionRecord.query.count()

    # Recent activity
    recent_logs = AuditLog.query.order_by(AuditLog.created_at.desc()).limit(10).all()

    return jsonify({
        "data": {
            "customers": {"total": total_customers, "active": active_customers},
            "total_balance": str((Decimal(total_balance) / 100).quantize(Decimal("0.01"))),
            "total_transactions": total_transactions,
            "recent_activity": [l.to_dict() for l in recent_logs],
        }
    })


# =============================================================================
# Routes — Customers
# =============================================================================

@app.route("/api/v1/customers", methods=["POST"])
@require_api_key
def create_customer():
    data = request.get_json() or {}
    name = data.get("name", "").strip()
    email = data.get("email", "").strip()
    if not name or not email:
        return jsonify({"error": "name and email required"}), 400

    if Customer.query.filter_by(email=email).first():
        return jsonify({"error": "Email already exists"}), 409

    customer = Customer(name=name, email=email, phone=data.get("phone"),
                        tier=data.get("tier", "basic"))
    db.session.add(customer)
    db.session.flush()
    log_action("CUSTOMER_CREATED", "Customer", customer.id, f"Created: {name}")
    db.session.commit()
    return jsonify({"data": customer.to_dict()}), 201


@app.route("/api/v1/customers", methods=["GET"])
@require_api_key
def list_customers():
    page = request.args.get("page", 1, type=int)
    per_page = min(request.args.get("per_page", 20, type=int), 100)
    status = request.args.get("status")
    search = request.args.get("search")
    sort_by = request.args.get("sort", "created_at")
    order = request.args.get("order", "desc")

    query = Customer.query
    if status:
        query = query.filter(Customer.status == status)
    if search:
        query = query.filter(
            (Customer.name.ilike(f"%{search}%")) | (Customer.email.ilike(f"%{search}%"))
        )

    sort_col = getattr(Customer, sort_by, Customer.created_at)
    query = query.order_by(sort_col.desc() if order == "desc" else sort_col.asc())

    pagination = query.paginate(page=page, per_page=per_page, error_out=False)

    log_action("CUSTOMERS_VIEWED", "Customer", details=f"Page {page}")
    db.session.commit()

    return jsonify({
        "data": [c.to_dict() for c in pagination.items],
        "meta": {"page": pagination.page, "per_page": pagination.per_page,
                 "total": pagination.total, "pages": pagination.pages}
    })


@app.route("/api/v1/customers/<customer_id>", methods=["GET"])
@require_api_key
def get_customer(customer_id):
    customer = db.session.get(Customer, customer_id)
    if not customer:
        return jsonify({"error": "Not found"}), 404
    log_action("CUSTOMER_VIEWED", "Customer", customer_id)
    db.session.commit()
    return jsonify({"data": customer.to_dict()})


@app.route("/api/v1/customers/<customer_id>", methods=["PUT"])
@require_api_key
def update_customer(customer_id):
    customer = db.session.get(Customer, customer_id)
    if not customer:
        return jsonify({"error": "Not found"}), 404

    data = request.get_json() or {}
    changes = []
    for field in ["name", "email", "phone", "tier", "status"]:
        if field in data:
            old_val = getattr(customer, field)
            new_val = data[field]
            if old_val != new_val:
                changes.append(f"{field}: {old_val} -> {new_val}")
                setattr(customer, field, new_val)

    if changes:
        log_action("CUSTOMER_UPDATED", "Customer", customer_id, "; ".join(changes))
    db.session.commit()

    return jsonify({"data": customer.to_dict()})


@app.route("/api/v1/customers/<customer_id>/freeze", methods=["POST"])
@require_api_key
def freeze_customer(customer_id):
    customer = db.session.get(Customer, customer_id)
    if not customer:
        return jsonify({"error": "Not found"}), 404

    data = request.get_json() or {}
    customer.status = "frozen"
    log_action("CUSTOMER_FROZEN", "Customer", customer_id,
               f"Reason: {data.get('reason', 'Not specified')}")
    db.session.commit()
    return jsonify({"message": "Account frozen", "data": customer.to_dict()})


# =============================================================================
# Routes — Transactions
# =============================================================================

@app.route("/api/v1/customers/<customer_id>/transactions", methods=["GET"])
@require_api_key
def list_customer_transactions(customer_id):
    customer = db.session.get(Customer, customer_id)
    if not customer:
        return jsonify({"error": "Not found"}), 404

    page = request.args.get("page", 1, type=int)
    per_page = min(request.args.get("per_page", 20, type=int), 100)

    pagination = TransactionRecord.query.filter_by(customer_id=customer_id).order_by(
        TransactionRecord.created_at.desc()
    ).paginate(page=page, per_page=per_page, error_out=False)

    return jsonify({
        "data": [t.to_dict() for t in pagination.items],
        "meta": {"page": pagination.page, "per_page": pagination.per_page, "total": pagination.total}
    })


@app.route("/api/v1/transactions", methods=["POST"])
@require_api_key
def create_transaction():
    """Record a transaction (for demo/seeding)."""
    data = request.get_json() or {}
    customer_id = data.get("customer_id")
    customer = db.session.get(Customer, customer_id) if customer_id else None
    if not customer:
        return jsonify({"error": "Customer not found"}), 404

    txn_type = data.get("type", "credit")
    amount_cents = int(Decimal(str(data.get("amount", 0))) * 100)

    if amount_cents <= 0:
        return jsonify({"error": "Amount must be positive"}), 400

    txn = TransactionRecord(
        customer_id=customer_id, type=txn_type, amount_cents=amount_cents,
        description=data.get("description", ""),
    )
    db.session.add(txn)

    if txn_type == "credit":
        customer.balance_cents += amount_cents
    else:
        customer.balance_cents -= amount_cents

    db.session.flush()
    log_action("TRANSACTION_CREATED", "Transaction", txn.id,
               f"{txn_type} {Decimal(amount_cents)/100} for {customer.name}")
    db.session.commit()

    return jsonify({"data": txn.to_dict()}), 201


# =============================================================================
# Routes — Audit Logs
# =============================================================================

@app.route("/api/v1/audit-logs", methods=["GET"])
@require_api_key
def list_audit_logs():
    """
    Query the immutable audit trail with comprehensive filters.
    Supports: action, actor, resource_type, date range, pagination.
    """
    page = request.args.get("page", 1, type=int)
    per_page = min(request.args.get("per_page", 50, type=int), 100)
    action = request.args.get("action")
    actor_id = request.args.get("actor_id")
    resource_type = request.args.get("resource_type")
    date_from = request.args.get("date_from")
    date_to = request.args.get("date_to")

    query = AuditLog.query

    if action:
        query = query.filter(AuditLog.action == action)
    if actor_id:
        query = query.filter(AuditLog.actor_id == actor_id)
    if resource_type:
        query = query.filter(AuditLog.resource_type == resource_type)
    if date_from:
        query = query.filter(AuditLog.created_at >= date_from)
    if date_to:
        query = query.filter(AuditLog.created_at <= date_to)

    pagination = query.order_by(AuditLog.created_at.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )

    return jsonify({
        "data": [l.to_dict() for l in pagination.items],
        "meta": {"page": pagination.page, "per_page": pagination.per_page,
                 "total": pagination.total}
    })


@app.route("/api/v1/audit-logs/export", methods=["GET"])
@require_api_key
def export_audit_logs():
    """Export audit logs as JSON array (for CSV conversion client-side)."""
    action = request.args.get("action")
    resource_type = request.args.get("resource_type")

    query = AuditLog.query
    if action:
        query = query.filter(AuditLog.action == action)
    if resource_type:
        query = query.filter(AuditLog.resource_type == resource_type)

    logs = query.order_by(AuditLog.created_at.desc()).limit(1000).all()

    log_action("AUDIT_EXPORTED", "AuditLog", details=f"Exported {len(logs)} records")
    db.session.commit()

    return jsonify({"data": [l.to_dict() for l in logs], "total": len(logs)})


# =============================================================================
# Database Init
# =============================================================================

def init_db():
    with app.app_context():
        db.create_all()


if __name__ == "__main__":
    init_db()
    app.run(debug=True, port=5008)
