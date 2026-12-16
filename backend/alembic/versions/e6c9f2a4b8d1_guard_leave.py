"""Guard leave workflow; entitlement/payroll metadata only (expand-only)."""
from uuid import uuid4
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "e6c9f2a4b8d1"
down_revision = "d5b8e1f3a7c4"
branch_labels = None
depends_on = None


def common():
    return [sa.Column("id", UUID(as_uuid=True), primary_key=True),
            sa.Column("org_id", UUID(as_uuid=True), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.Column("created_by", UUID(as_uuid=True), nullable=True)]


def fk(name, target, ondelete="RESTRICT", nullable=False):
    return sa.Column(name, UUID(as_uuid=True), sa.ForeignKey(target, ondelete=ondelete), nullable=nullable)


def upgrade():
    types = op.create_table("leave_types", *common(),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("days_allowed", sa.Integer()), sa.Column("cycle_months", sa.Integer()),
        sa.Column("pay_rule", sa.String(), nullable=False, server_default="full"),
        sa.Column("full_pay_days", sa.Integer()),
        sa.Column("requires_document", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.UniqueConstraint("org_id", "name", name="uq_leave_types_org_name"),
        sa.CheckConstraint("pay_rule IN ('full','half','unpaid','tiered')", name="ck_leave_types_pay_rule"),
        sa.CheckConstraint("days_allowed IS NULL OR days_allowed >= 0", name="ck_leave_types_days"),
        sa.CheckConstraint("cycle_months IS NULL OR cycle_months > 0", name="ck_leave_types_cycle"),
        sa.CheckConstraint("full_pay_days IS NULL OR full_pay_days >= 0", name="ck_leave_types_full_days"),
    )
    op.create_table("leave_requests", *common(),
        fk("employee_id", "employees.id"), fk("leave_type_id", "leave_types.id"),
        sa.Column("start_date", sa.Date(), nullable=False), sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("days", sa.Integer(), nullable=False), sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("document_url", sa.String()), sa.Column("status", sa.String(), nullable=False, server_default="pending"),
        fk("requested_by", "users.id", "SET NULL", True), fk("decided_by", "users.id", "SET NULL", True),
        sa.Column("decided_at", sa.DateTime(timezone=True)), sa.Column("decision_note", sa.Text()),
        sa.Column("actual_return_date", sa.Date()),
        sa.CheckConstraint("end_date >= start_date AND days >= 0", name="ck_leave_requests_dates"),
        sa.CheckConstraint("actual_return_date IS NULL OR actual_return_date >= start_date", name="ck_leave_requests_return"),
        sa.CheckConstraint("status IN ('pending','approved','rejected','cancelled','completed')", name="ck_leave_requests_status"),
    )
    op.create_table("leave_relievers", *common(),
        fk("leave_request_id", "leave_requests.id", "CASCADE"), fk("reliever_employee_id", "employees.id"), fk("site_id", "sites.id"),
        sa.Column("start_date", sa.Date(), nullable=False), sa.Column("end_date", sa.Date(), nullable=False),
        sa.CheckConstraint("end_date >= start_date", name="ck_leave_relievers_dates"),
    )
    for table, columns in {
        "leave_types": ["org_id"],
        "leave_requests": ["org_id", "employee_id", "leave_type_id", "status"],
        "leave_relievers": ["org_id", "leave_request_id", "reliever_employee_id", "site_id"],
    }.items():
        for column in columns:
            op.create_index(f"ix_{table}_{column}", table, [column])
    op.create_index("ix_leave_requests_employee_dates", "leave_requests", ["org_id", "employee_id", "start_date", "end_date"])
    op.create_index("ix_leave_relievers_employee_dates", "leave_relievers", ["org_id", "reliever_employee_id", "start_date", "end_date"])
    # No application imports: this revision's seed values remain stable over time.
    seeds = [
        ("Annual", 28, 12, "full", None, False, True),
        ("Sick", 126, 36, "tiered", 63, True, True),
        ("Paternity", 3, 12, "full", None, False, True),
        ("Emergency", 30, 12, "unpaid", None, False, True),
        ("Maternity", None, None, "full", None, False, False),
        ("Compassionate", None, None, "full", None, False, False),
    ]
    organizations = op.get_bind().execute(sa.text("SELECT id FROM organizations")).scalars()
    from sqlalchemy.dialects.postgresql import insert
    for org in organizations:
        for name, days, cycle, rule, full, document, active in seeds:
            op.get_bind().execute(insert(types).values(id=uuid4(), org_id=org, name=name,
                days_allowed=days, cycle_months=cycle, pay_rule=rule, full_pay_days=full,
                requires_document=document, active=active).on_conflict_do_nothing(constraint="uq_leave_types_org_name"))


def downgrade():
    op.drop_table("leave_relievers")
    op.drop_table("leave_requests")
    op.drop_table("leave_types")
