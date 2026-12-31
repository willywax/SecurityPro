from middleware.site_scope import get_site_ids_for_user
# Employee Router - CRUD operations for HR Records module - Migrated to SQLAlchemy

from fastapi import APIRouter, HTTPException, status, Depends, UploadFile, File, Query
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, or_, and_
from sqlalchemy.orm import selectinload
from pydantic import BaseModel, EmailStr, Field, field_validator, computed_field
from typing import Optional, List
from datetime import datetime, timezone, date
from uuid import UUID
import uuid
import os
import shutil
from pathlib import Path
import re

from db.dependencies import get_db
from models.employee import (
    Employee, EmployeeBankAccount, EmployeeReferee, EmployeeNextOfKin,
    EmployeeContract, EmployeeDocument, EmploymentHistory, EmploymentPeriod, EmployeeStatusHistory
)
from models.enums import (
    Gender, MaritalStatus, EmploymentStatus, IDType, ContractStatus, Relationship, DepartureReason,
    AvailabilityStatus, EmployeeType, ACTIVE_EMPLOYMENT_STATUSES, FORMER_EMPLOYMENT_STATUSES,
)
from models.inventory import (
    InventoryIssuance, InventoryItem, AssetType, InventoryTransaction, WrittenOffRegister, GuardKitItem, AssetUnit, Store,
)
from models.allocation import EmployeeSiteAllocation
from middleware.store_scope import store_scope_condition
from utils.asset_unit_ops import ReturnEntry, abscond_units, held_unit_item_ids, return_units
from utils.asset_units import (
    ISSUE_ROLES, TRACKING_INDIVIDUAL, WRITE_ROLES, ensure_count_based, ensure_return_date_valid, require_abscond_role,
    require_issue_role,
)
from utils.auth import get_token_data
from services.employee_status import log_status_change, status_value
from routers.guard_kit import build_kit_summary, GUARD_KIT_MANAGE_ROLES

router = APIRouter(prefix="/employees", tags=["Employees"])

# Roles allowed to see former (resigned/terminated/absconded/inactive) employees.
FORMER_EMPLOYEE_ROLES = {"admin", "director", "hr"}


# Ensure uploads directories exist
UPLOAD_DIR = Path("/app/backend/uploads")
PHOTOS_DIR = UPLOAD_DIR / "photos"
DOCUMENTS_DIR = UPLOAD_DIR / "documents"
PHOTOS_DIR.mkdir(parents=True, exist_ok=True)
DOCUMENTS_DIR.mkdir(parents=True, exist_ok=True)


# ============ SCHEMAS ============

class EmployeeCreate(BaseModel):
    first_name: str = Field(..., min_length=1)
    middle_name: Optional[str] = None
    last_name: str = Field(..., min_length=1)
    gender: Optional[Gender] = None
    date_of_birth: Optional[date] = None
    marital_status: Optional[MaritalStatus] = None
    nationality: str = Field(..., min_length=1)  # Made required
    nin: Optional[str] = None
    phone_1: str = Field(..., min_length=1)
    phone_2: Optional[str] = None
    email: Optional[EmailStr] = None
    physical_address: str = Field(..., min_length=5)
    region: Optional[str] = None
    region_id: Optional[UUID] = None
    # postal_address is replaced by region_id and kept for backward compatibility
    postal_address: Optional[str] = None
    education_background: Optional[str] = None
    job_title: str = Field(..., min_length=1)
    employee_type: EmployeeType = EmployeeType.GUARD
    employment_status: EmploymentStatus = EmploymentStatus.ACTIVE
    hire_date: Optional[date] = None
    date_joined: Optional[date] = None
    termination_date: Optional[date] = None
    notes: Optional[str] = None

    @field_validator('nin')
    @classmethod
    def validate_nin(cls, v):
        if v is not None and (not v.isdigit() or len(v) != 20):
            raise ValueError('NIN must be exactly 20 digits')
        return v

    @field_validator('phone_1', 'phone_2')
    @classmethod
    def validate_phone(cls, v):
        if v is not None:
            # Tanzanian phone number validation: +255XXXXXXXXX or 0XXXXXXXXX
            pattern = r'^(\+255|0)[67]\d{8}$'
            if not re.match(pattern, v):
                raise ValueError('Phone number must be a valid Tanzanian number (+255XXXXXXXXX or 0XXXXXXXXX)')
        return v

    @field_validator('nationality')
    @classmethod
    def validate_nationality(cls, v):
        # For now, just ensure it's not empty, but could add country validation later
        return v


class EmployeeUpdate(BaseModel):
    first_name: Optional[str] = None
    middle_name: Optional[str] = None
    last_name: Optional[str] = None
    gender: Optional[Gender] = None
    date_of_birth: Optional[date] = None
    marital_status: Optional[MaritalStatus] = None
    nationality: Optional[str] = None
    nin: Optional[str] = None
    phone_1: Optional[str] = None
    phone_2: Optional[str] = None
    email: Optional[EmailStr] = None
    physical_address: Optional[str] = None
    region: Optional[str] = None
    region_id: Optional[UUID] = None
    postal_address: Optional[str] = None
    education_background: Optional[str] = None
    job_title: Optional[str] = None
    employee_type: Optional[EmployeeType] = None
    employment_status: Optional[EmploymentStatus] = None
    hire_date: Optional[date] = None
    termination_date: Optional[date] = None
    notes: Optional[str] = None


class EmployeeResponse(BaseModel):
    id: UUID
    org_id: UUID
    employee_id: str
    guard_no: Optional[str] = None
    profile_photo: Optional[str] = None
    photo_path: Optional[str] = None
    photo_url: Optional[str] = None
    first_name: str
    middle_name: Optional[str] = None
    last_name: str
    gender: Optional[Gender] = None
    date_of_birth: Optional[date] = None
    marital_status: Optional[MaritalStatus] = None
    nationality: Optional[str] = None
    nin: Optional[str] = None
    phone_1: str
    phone_2: Optional[str] = None
    email: Optional[EmailStr] = None
    physical_address: str
    region: Optional[str] = None
    region_id: Optional[UUID] = None
    region_name: Optional[str] = None
    zone_name: Optional[str] = None
    postal_address: Optional[str] = None
    education_background: Optional[str] = None
    job_title: Optional[str] = None
    employee_type: EmployeeType = EmployeeType.GUARD
    employment_status: EmploymentStatus
    on_leave: bool = False
    overdue_return: bool = False
    display_status: Optional[str] = None
    hire_date: Optional[date] = None
    termination_date: Optional[date] = None
    notes: Optional[str] = None
    total_employment_periods: int = 1
    original_hire_date: Optional[date] = None
    current_period_id: Optional[UUID] = None
    current_site_id: Optional[UUID] = None
    current_site_name: Optional[str] = None
    availability_status: AvailabilityStatus = AvailabilityStatus.AVAILABLE
    kit_score: Optional[str] = None
    kit_complete: Optional[bool] = None
    completion_percent: Optional[int] = None
    created_at: datetime
    updated_at: Optional[datetime] = None
    created_by: Optional[UUID] = None

    class Config:
        from_attributes = True


class EmployeeCounts(BaseModel):
    total_active: int
    active_guards: int
    active_staff: int
    unallocated_guards: int
    # Separate from the active totals; null for roles that can't see former employees.
    former_total: Optional[int] = None

    @computed_field
    @property
    def total_guards(self) -> int:
        return self.active_guards

    @computed_field
    @property
    def total_staff(self) -> int:
        return self.active_staff


class FormerEmployeeResponse(EmployeeResponse):
    departure_reason: Optional[str] = None
    last_working_date: Optional[date] = None


class FormerEmployeeListResponse(BaseModel):
    employees: List[FormerEmployeeResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class EmployeeListResponse(BaseModel):
    employees: List[EmployeeResponse]
    total: int
    page: int
    page_size: int
    total_pages: int
    counts: EmployeeCounts

    @computed_field
    @property
    def data(self) -> List[EmployeeResponse]:
        # Keep the existing employees envelope for current clients.
        return self.employees


class IssuanceEmployeeResponse(BaseModel):
    id: UUID
    employee_id: str
    guard_no: Optional[str] = None
    photo_url: Optional[str] = None
    first_name: str
    last_name: str
    phone_1: Optional[str] = None
    region_id: Optional[UUID] = None
    region_name: Optional[str] = None
    zone_name: Optional[str] = None
    current_site_name: Optional[str] = None
    availability_status: AvailabilityStatus = AvailabilityStatus.AVAILABLE


class IssuanceEmployeeListResponse(BaseModel):
    employees: List[IssuanceEmployeeResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


# Bank Account Schemas
class BankAccountCreate(BaseModel):
    bank_name: str
    bank_branch: Optional[str] = None
    account_name: str
    account_number: str


class BankAccountResponse(BaseModel):
    id: UUID
    employee_id: UUID
    bank_name: str
    bank_branch: Optional[str] = None
    account_name: str
    account_number: str
    created_at: datetime

    class Config:
        from_attributes = True


# Referee Schemas
class RefereeCreate(BaseModel):
    full_name: str
    referee_relationship: Relationship
    phone_number: str
    alternate_phone: Optional[str] = None
    id_type: IDType
    id_number: str
    address: str
    occupation: str
    notes: Optional[str] = None


class RefereeResponse(BaseModel):
    id: UUID
    employee_id: UUID
    full_name: str
    referee_relationship: Relationship
    phone_number: str
    alternate_phone: Optional[str] = None
    id_type: IDType
    id_number: str
    address: str
    occupation: str
    notes: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True


# Next of Kin Schemas
class NextOfKinCreate(BaseModel):
    full_name: str
    kin_relationship: Relationship
    phone_1: str
    phone_2: Optional[str] = None
    address: str
    occupation: str
    id_type: IDType
    id_number: str
    notes: Optional[str] = None


class NextOfKinResponse(BaseModel):
    id: UUID
    employee_id: UUID
    full_name: str
    kin_relationship: Relationship
    phone_1: str
    phone_2: Optional[str] = None
    address: str
    occupation: Optional[str] = None
    id_type: IDType
    id_number: str
    notes: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True


# Contract Schemas
class ContractCreate(BaseModel):
    contract_type: str
    start_date: date
    end_date: Optional[date] = None
    salary: float
    allowances: float = 0.0
    status: ContractStatus = ContractStatus.DRAFT
    notes: Optional[str] = None


class ContractResponse(BaseModel):
    id: UUID
    employee_id: UUID
    contract_number: Optional[str] = None
    contract_type: Optional[str] = None
    start_date: date
    end_date: Optional[date] = None
    duration_months: Optional[int] = None
    salary_amount: Optional[float] = None
    job_title_on_contract: Optional[str] = None
    workstation_site: Optional[str] = None
    probation_months: Optional[int] = None
    signed_date: Optional[date] = None
    employee_signed: bool = False
    employer_signed: bool = False
    notes: Optional[str] = None
    status: ContractStatus
    termination_reason: Optional[str] = None
    termination_date: Optional[date] = None
    terminated_by: Optional[UUID] = None
    auto_expired: bool = False
    superseded_by: Optional[UUID] = None
    created_at: datetime

    class Config:
        from_attributes = True
        populate_by_name = True


# Document Schemas
class DocumentCreate(BaseModel):
    document_type: str
    document_name: str
    file_path: str
    notes: Optional[str] = None


class DocumentResponse(BaseModel):
    id: UUID
    employee_id: UUID
    document_type: str
    document_name: str
    file_path: str
    notes: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True


# Employment History Schemas
class EmploymentHistoryCreate(BaseModel):
    employer: str
    position: str
    start_date: date
    end_date: Optional[date] = None
    responsibilities: Optional[str] = None
    reason_for_leaving: Optional[str] = None


class EmploymentHistoryResponse(BaseModel):
    id: UUID
    employee_id: UUID
    employer: Optional[str] = Field(None, alias='employer_name')
    position: Optional[str] = Field(None, alias='job_title')
    start_date: date
    end_date: Optional[date] = None
    responsibilities: Optional[str] = Field(None, alias='notes')
    reason_for_leaving: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True
        populate_by_name = True


class MessageResponse(BaseModel):
    message: str


class EmployeeIssuedAssetResponse(BaseModel):
    id: UUID
    item_id: UUID
    item_name: Optional[str] = None
    asset_type_name: Optional[str] = None
    quantity_issued: int
    quantity_returned: int
    outstanding_quantity: int
    issue_date: date
    expected_return_date: Optional[date] = None
    actual_return_date: Optional[date] = None
    issue_condition: str
    return_condition: Optional[str] = None
    status: str
    notes: Optional[str] = None
    is_overdue: bool = False

    class Config:
        from_attributes = True


class EmploymentPeriodResponse(BaseModel):
    id: UUID
    employee_id: UUID
    period_number: int
    start_date: date
    end_date: Optional[date] = None
    departure_reason: Optional[DepartureReason] = None
    departure_notes: Optional[str] = None
    rehire_date: Optional[date] = None
    rehired_by: Optional[UUID] = None
    status: str
    created_at: datetime

    class Config:
        from_attributes = True


class AssetIssuanceResponse(BaseModel):
    issuance_id: UUID
    item_id: UUID
    item_name: Optional[str] = None
    asset_type_name: Optional[str] = None
    quantity_issued: int
    quantity_returned: int
    quantity_outstanding: int
    issue_date: date
    expected_return_date: Optional[date] = None
    issue_condition: str
    return_status: str
    is_overdue: bool
    unit_cost: Optional[float] = None
    is_kit_item: bool = False
    is_required_kit: bool = False

    class Config:
        from_attributes = True


class MissingKitItem(BaseModel):
    item_id: UUID
    item_name: str


class KitSummaryResponse(BaseModel):
    total_kit_items: int
    required_items: int
    issued_kit_items: int
    issued_required: int
    kit_score: str
    required_score: str
    kit_complete: bool
    missing_required: List[MissingKitItem]
    missing_optional: List[MissingKitItem]


class AvailableInventoryItemResponse(BaseModel):
    item_id: UUID
    item_name: str
    asset_type_name: Optional[str] = None
    available_count: int            # individual items: units currently in_store (zone managers: in their zones)
    unit_cost: Optional[float] = None
    is_kit_item: bool = False
    is_required_kit: bool = False
    already_issued_to_employee: bool = False
    tracking_mode: str = "bulk"     # individual items are issued by unit code (POST /asset-units/issue), not quantity
    short_code: Optional[str] = None


class HeldUnitResponse(BaseModel):
    """One individually tracked unit currently held (status issued) by the employee."""
    unit_id: UUID
    unit_code: str
    item_id: UUID
    item_name: Optional[str] = None
    asset_type_name: Optional[str] = None
    size: Optional[str] = None
    condition: str
    issue_date: Optional[date] = None
    store_id: UUID
    store_name: Optional[str] = None
    is_kit_item: bool = False
    is_required_kit: bool = False


class AssetsOverviewResponse(BaseModel):
    active_issuances: List[AssetIssuanceResponse]
    kit_summary: KitSummaryResponse
    available_inventory: List[AvailableInventoryItemResponse]
    active_units: List[HeldUnitResponse] = []


class IssueAssetToEmployeeRequest(BaseModel):
    item_id: UUID
    quantity: int
    issue_condition: str = "good"
    issue_date: date = Field(default_factory=date.today)
    expected_return_date: Optional[date] = None
    notes: Optional[str] = None


class CompletionSectionResponse(BaseModel):
    percent: int
    complete: bool
    missing_fields: Optional[List[str]] = None
    kit_score: Optional[str] = None


class CompletionResponse(BaseModel):
    overall_percent: int
    sections: dict[str, CompletionSectionResponse]


class ReturnItem(BaseModel):
    issuance_id: UUID
    quantity_returned: int
    return_condition: str
    notes: Optional[str] = None


class AbscondedItem(BaseModel):
    issuance_id: UUID
    quantity_absconded: int
    notes: Optional[str] = None


class UnitReturnItem(BaseModel):
    unit_id: UUID
    condition: str                  # good|fair|poor|damaged|lost
    notes: Optional[str] = None


class UnitAbscondedItem(BaseModel):
    unit_id: UUID
    notes: Optional[str] = None


class OffboardRequest(BaseModel):
    departure_reason: DepartureReason
    last_working_date: date
    departure_notes: Optional[str] = None
    end_active_contract: bool = True
    asset_returns: List[ReturnItem] = []
    asset_absconded: List[AbscondedItem] = []
    # Individually tracked units (Phase 2). Any unit action, including the automatic abscond of an absconded
    # departure, is admin/director/hr only. unit_return_date defaults to last_working_date; it is the client's local date.
    unit_returns: List[UnitReturnItem] = []
    unit_absconded: List[UnitAbscondedItem] = []
    unit_return_date: Optional[date] = None
    unit_receiving_store_id: Optional[UUID] = None


class BulkReturnRequest(BaseModel):
    returns: List[ReturnItem] = []
    absconded: List[AbscondedItem] = []
    # Individually tracked units (Phase 2). unit_return_date is required when any unit entry is present.
    unit_returns: List[UnitReturnItem] = []
    unit_absconded: List[UnitAbscondedItem] = []
    unit_return_date: Optional[date] = None
    unit_receiving_store_id: Optional[UUID] = None


class RehireRequest(BaseModel):
    rehire_date: date
    notes: Optional[str] = None


# ============ HELPERS ============

async def generate_employee_id(db: AsyncSession, org_id: UUID) -> str:
    """Generate auto-incrementing employee ID like EMP0001"""
    result = await db.execute(
        select(Employee.employee_id)
        .where(Employee.org_id == org_id)
        .where(Employee.employee_id.like("EMP%"))
        .order_by(Employee.employee_id.desc())
        .limit(1)
    )
    last_id = result.scalar_one_or_none()

    if last_id:
        try:
            num = int(last_id.replace("EMP", ""))
            return f"EMP{str(num + 1).zfill(4)}"
        except ValueError:
            return "EMP0001"
    return "EMP0001"


async def generate_guard_no(db: AsyncSession, org_id: UUID) -> str:
    """Generate auto-incrementing guard number like G0001"""
    result = await db.execute(
        select(Employee.guard_no)
        .where(Employee.org_id == org_id)
        .where(Employee.guard_no.like("G%"))
        .order_by(Employee.guard_no.desc())
        .limit(1)
    )
    last_id = result.scalar_one_or_none()

    if last_id:
        try:
            num = int(last_id.replace("G", ""))
            return f"G{str(num + 1).zfill(4)}"
        except ValueError:
            return "G0001"
    return "G0001"


async def build_employee_response(employee: Employee, db: AsyncSession) -> dict:
    """Enrich an employee with region and zone labels for API responses."""
    responses = await build_employee_responses([employee], db)
    return responses[0]


async def build_employee_responses(
    employees: list[Employee], db: AsyncSession,
    kit_by_employee_id: dict = None, completion_by_employee_id: dict = None,
) -> list[dict]:
    """Enrich employees with region, zone, and current site labels using batched lookups."""
    from models.zone import Region, Zone
    from models.site import Site

    region_ids = {employee.region_id for employee in employees if employee.region_id}
    # The current site comes from allocation rows dated today, so scheduled changes show on their date.
    from services.leave_service import current_allocations, employee_leave_flags
    current_by_id = {}
    for org_id in {employee.org_id for employee in employees}:
        current_by_id.update(await current_allocations(db, org_id,
            [employee for employee in employees if employee.org_id == org_id]))
    site_ids = {row.site_id for row in current_by_id.values()}
    regions_by_id = {}
    zones_by_id = {}
    sites_by_id = {}

    if region_ids:
        regions_result = await db.execute(select(Region).where(Region.id.in_(region_ids)))
        regions = regions_result.scalars().all()
        regions_by_id = {region.id: region for region in regions}

        zone_ids = {region.zone_id for region in regions if region.zone_id}
        if zone_ids:
            zones_result = await db.execute(select(Zone).where(Zone.id.in_(zone_ids)))
            zones_by_id = {zone.id: zone for zone in zones_result.scalars().all()}

    if site_ids:
        sites_result = await db.execute(select(Site).where(Site.id.in_(site_ids)))
        sites_by_id = {site.id: site for site in sites_result.scalars().all()}

    responses = []
    leave_by_id = {}
    for org_id in {employee.org_id for employee in employees}:
        leave_by_id.update(await employee_leave_flags(db, org_id,
            [employee.id for employee in employees if employee.org_id == org_id]))
    for employee in employees:
        responses.append(build_employee_response_from_maps(
            employee, regions_by_id, zones_by_id, sites_by_id,
            kit=(kit_by_employee_id or {}).get(employee.id),
            completion=(completion_by_employee_id or {}).get(employee.id),
        ))
        current = current_by_id.get(employee.id)
        site = sites_by_id.get(current.site_id) if current else None
        responses[-1].update(
            current_site_id=current.site_id if current else None,
            current_site_name=site.site_name if site else None,
            availability_status=AvailabilityStatus.ALLOCATED if current else AvailabilityStatus.AVAILABLE,
        )
        flags = leave_by_id.get(employee.id, {"on_leave": False, "overdue_return": False})
        responses[-1].update(flags)
        responses[-1]["display_status"] = "on_leave" if flags["on_leave"] else status_value(employee.employment_status)
    return responses


def build_employee_response_from_maps(
    employee: Employee, regions_by_id: dict, zones_by_id: dict, sites_by_id: dict = None,
    kit: dict = None, completion: dict = None,
) -> dict:
    """Build an employee response from already-loaded region, zone, and site maps."""
    emp_dict = {c.key: getattr(employee, c.key) for c in employee.__table__.columns}
    emp_dict["region_name"] = None
    emp_dict["zone_name"] = None
    emp_dict["current_site_name"] = None
    emp_dict["photo_url"] = None
    emp_dict["profile_photo"] = normalize_local_upload_url(employee.profile_photo)
    emp_dict["kit_score"] = kit["kit_score"] if kit else None
    emp_dict["kit_complete"] = kit["kit_complete"] if kit else None
    emp_dict["completion_percent"] = completion["overall_percent"] if completion else None

    if employee.photo_path:
        try:
            from services.storage_service import storage_service
            emp_dict["photo_url"] = storage_service.get_view_url(employee.photo_path, expiry_minutes=60)
        except Exception:
            emp_dict["photo_url"] = f"/api/employees/{employee.id}/photo/view"
    elif emp_dict["profile_photo"]:
        emp_dict["photo_url"] = emp_dict["profile_photo"]

    region = regions_by_id.get(employee.region_id)
    if region:
        emp_dict["region_name"] = region.region_name
        zone = zones_by_id.get(region.zone_id)
        emp_dict["zone_name"] = zone.zone_name if zone else None

    if sites_by_id and employee.current_site_id:
        site = sites_by_id.get(employee.current_site_id)
        emp_dict["current_site_name"] = site.site_name if site else None

    return emp_dict


def normalize_local_upload_url(file_path: Optional[str]) -> Optional[str]:
    """Convert stored local upload paths into URLs served by StaticFiles."""
    if not file_path:
        return None
    if file_path.startswith(("http://", "https://", "/uploads/")):
        return file_path

    try:
        path = Path(file_path)
        relative_path = path.resolve().relative_to(UPLOAD_DIR.resolve())
        return f"/uploads/{relative_path.as_posix()}"
    except Exception:
        filename = Path(file_path).name
        return f"/uploads/photos/{filename}" if filename else None


async def build_employee_issued_asset_response(issuance: InventoryIssuance, db: AsyncSession) -> dict:
    item = (await db.execute(select(InventoryItem).where(InventoryItem.id == issuance.item_id))).scalar_one_or_none()
    asset_type_name = None
    item_name = None
    if item:
        item_name = item.item_name
        asset_type = (await db.execute(select(AssetType).where(AssetType.id == item.asset_type_id))).scalar_one_or_none()
        asset_type_name = asset_type.type_name if asset_type else None

    outstanding_quantity = max(0, issuance.quantity_issued - issuance.quantity_returned)
    is_overdue = bool(
        issuance.expected_return_date
        and issuance.status in ("active", "partially_returned")
        and issuance.expected_return_date < date.today()
    )

    return {
        "id": issuance.id,
        "item_id": issuance.item_id,
        "item_name": item_name,
        "asset_type_name": asset_type_name,
        "quantity_issued": issuance.quantity_issued,
        "quantity_returned": issuance.quantity_returned,
        "outstanding_quantity": outstanding_quantity,
        "issue_date": issuance.issue_date,
        "expected_return_date": issuance.expected_return_date,
        "actual_return_date": issuance.actual_return_date,
        "issue_condition": issuance.issue_condition,
        "return_condition": issuance.return_condition,
        "status": issuance.status,
        "notes": issuance.notes,
        "is_overdue": is_overdue,
    }


async def build_employee_asset_issuances(db: AsyncSession, org_id: UUID, employee_id: UUID) -> List[AssetIssuanceResponse]:
    """All asset issuances (any status) for an employee, enriched with item/kit details."""
    result = await db.execute(
        select(InventoryIssuance)
        .where(
            InventoryIssuance.org_id == org_id,
            InventoryIssuance.issued_to_type == "employee",
            InventoryIssuance.issued_to_id == employee_id,
        )
        .order_by(InventoryIssuance.issue_date.desc(), InventoryIssuance.created_at.desc())
    )
    issuances = result.scalars().all()

    item_ids = {i.item_id for i in issuances}
    items_by_id: dict = {}
    asset_types_by_id: dict = {}
    kit_items_by_item_id: dict = {}
    if item_ids:
        items_result = await db.execute(select(InventoryItem).where(InventoryItem.id.in_(item_ids)))
        items = items_result.scalars().all()
        items_by_id = {i.id: i for i in items}
        at_ids = {i.asset_type_id for i in items}
        if at_ids:
            at_result = await db.execute(select(AssetType).where(AssetType.id.in_(at_ids)))
            asset_types_by_id = {at.id: at for at in at_result.scalars().all()}

        kit_result = await db.execute(
            select(GuardKitItem).where(GuardKitItem.org_id == org_id, GuardKitItem.item_id.in_(item_ids))
        )
        kit_items_by_item_id = {k.item_id: k for k in kit_result.scalars().all()}

    today = date.today()
    responses = []
    for issuance in issuances:
        item = items_by_id.get(issuance.item_id)
        asset_type = asset_types_by_id.get(item.asset_type_id) if item else None
        kit_item = kit_items_by_item_id.get(issuance.item_id)
        qty_outstanding = max(0, issuance.quantity_issued - issuance.quantity_returned)
        return_status = getattr(issuance, "return_status", None) or "pending"
        is_overdue = bool(
            issuance.expected_return_date
            and return_status in ("pending", "partially_returned")
            and issuance.expected_return_date < today
        )
        responses.append(AssetIssuanceResponse(
            issuance_id=issuance.id,
            item_id=issuance.item_id,
            item_name=item.item_name if item else None,
            asset_type_name=asset_type.type_name if asset_type else None,
            quantity_issued=issuance.quantity_issued,
            quantity_returned=issuance.quantity_returned,
            quantity_outstanding=qty_outstanding,
            issue_date=issuance.issue_date,
            expected_return_date=issuance.expected_return_date,
            issue_condition=issuance.issue_condition,
            return_status=return_status,
            is_overdue=is_overdue,
            unit_cost=item.unit_cost if item else None,
            is_kit_item=kit_item is not None,
            is_required_kit=bool(kit_item and kit_item.is_required),
        ))
    return responses


async def build_held_units(db: AsyncSession, org_id: UUID, employee_id: UUID) -> List[HeldUnitResponse]:
    """Individually tracked units the employee currently holds (status issued), enriched in batches."""
    units = (await db.execute(
        select(AssetUnit).where(
            AssetUnit.org_id == org_id, AssetUnit.holder_type == "employee", AssetUnit.holder_id == employee_id,
            AssetUnit.status == "issued",
        ).order_by(AssetUnit.unit_code)
    )).scalars().all()
    if not units:
        return []
    items = {i.id: i for i in (await db.execute(
        select(InventoryItem).where(InventoryItem.org_id == org_id, InventoryItem.id.in_({u.item_id for u in units}))
    )).scalars().all()}
    type_ids = {i.asset_type_id for i in items.values()}
    types = {}
    if type_ids:
        types = {t.id: t.type_name for t in (await db.execute(
            select(AssetType).where(AssetType.org_id == org_id, AssetType.id.in_(type_ids)))).scalars().all()}
    stores = {s.id: s.store_name for s in (await db.execute(
        select(Store).where(Store.org_id == org_id, Store.id.in_({u.store_id for u in units})))).scalars().all()}
    kit = {k.item_id: k for k in (await db.execute(
        select(GuardKitItem).where(GuardKitItem.org_id == org_id, GuardKitItem.item_id.in_({u.item_id for u in units})))).scalars().all()}
    out = []
    for u in units:
        item = items.get(u.item_id)
        k = kit.get(u.item_id)
        out.append(HeldUnitResponse(
            unit_id=u.id, unit_code=u.unit_code, item_id=u.item_id, item_name=item.item_name if item else None,
            asset_type_name=types.get(item.asset_type_id) if item else None, size=u.size, condition=u.condition,
            issue_date=u.issue_date, store_id=u.store_id, store_name=stores.get(u.store_id),
            is_kit_item=k is not None, is_required_kit=bool(k and k.is_required),
        ))
    return out


BASIC_DETAILS_FIELDS = [
    "first_name", "last_name", "gender", "date_of_birth", "nationality",
    "nin", "phone_1", "physical_address", "hire_date", "employment_status", "job_title",
]


async def compute_completion(db: AsyncSession, org_id: UUID, employees: List[Employee]) -> dict:
    """Batch-compute the 8-section profile completion score for a set of employees.

    No GCS calls (only checks `photo_path` presence, never signs a URL) and no N+1 —
    everything below is one aggregate query per child table regardless of employee count.
    """
    if not employees:
        return {}

    employee_ids = [e.id for e in employees]

    bank_rows = (await db.execute(
        select(EmployeeBankAccount.employee_id, EmployeeBankAccount.bank_name,
               EmployeeBankAccount.account_number, EmployeeBankAccount.account_name)
        .where(EmployeeBankAccount.employee_id.in_(employee_ids))
    )).all()
    bank_complete_ids = {r.employee_id for r in bank_rows if r.bank_name and r.account_number and r.account_name}

    referee_rows = (await db.execute(
        select(EmployeeReferee.employee_id, EmployeeReferee.full_name,
               EmployeeReferee.phone_number, EmployeeReferee.referee_relationship)
        .where(EmployeeReferee.employee_id.in_(employee_ids))
    )).all()
    referee_complete_ids = {r.employee_id for r in referee_rows if r.full_name and r.phone_number and r.referee_relationship}

    kin_rows = (await db.execute(
        select(EmployeeNextOfKin.employee_id, EmployeeNextOfKin.full_name,
               EmployeeNextOfKin.phone_1, EmployeeNextOfKin.kin_relationship)
        .where(EmployeeNextOfKin.employee_id.in_(employee_ids))
    )).all()
    kin_complete_ids = {r.employee_id for r in kin_rows if r.full_name and r.phone_1 and r.kin_relationship}

    active_contract_ids = {
        r.employee_id for r in (await db.execute(
            select(EmployeeContract.employee_id).where(
                EmployeeContract.employee_id.in_(employee_ids),
                EmployeeContract.status == ContractStatus.ACTIVE,
            ).distinct()
        )).all()
    }

    documented_ids = {
        r.employee_id for r in (await db.execute(
            select(EmployeeDocument.employee_id).where(
                EmployeeDocument.employee_id.in_(employee_ids)
            ).distinct()
        )).all()
    }

    kit_items = (await db.execute(select(GuardKitItem).where(GuardKitItem.org_id == org_id))).scalars().all()
    kit_item_ids = [k.item_id for k in kit_items]
    issued_by_employee: dict = {}
    if kit_item_ids:
        issuance_rows = (await db.execute(
            select(InventoryIssuance.issued_to_id, InventoryIssuance.item_id).where(
                InventoryIssuance.org_id == org_id,
                InventoryIssuance.issued_to_type == "employee",
                InventoryIssuance.issued_to_id.in_(employee_ids),
                InventoryIssuance.quantity_returned < InventoryIssuance.quantity_issued,
                InventoryIssuance.item_id.in_(kit_item_ids),
            )
        )).all()
        for issued_to_id, item_id in issuance_rows:
            issued_by_employee.setdefault(issued_to_id, set()).add(item_id)
        # Individually tracked kit items count as held when the guard holds at least one issued unit of the item.
        # Lost and absconded units are not held (status != issued), so they never count.
        for held_emp_id, held_items in (await held_unit_item_ids(db, org_id, employee_ids, kit_item_ids)).items():
            issued_by_employee.setdefault(held_emp_id, set()).update(held_items)

    results = {}
    for employee in employees:
        missing_basic = [f for f in BASIC_DETAILS_FIELDS if not getattr(employee, f, None)]
        basic_percent = round((len(BASIC_DETAILS_FIELDS) - len(missing_basic)) / len(BASIC_DETAILS_FIELDS) * 100)

        kit_score = None
        if not kit_items:
            assets_percent = 100  # N/A when the org hasn't defined a kit — not penalized
        else:
            kit_summary = build_kit_summary(kit_items, issued_by_employee.get(employee.id, set()))
            kit_score = kit_summary["kit_score"]
            required_items = kit_summary["required_items"]
            assets_percent = (
                round(kit_summary["issued_required"] / required_items * 100) if required_items > 0 else 100
            )

        sections = {
            "basic_details": {"percent": basic_percent, "complete": basic_percent == 100, "missing_fields": missing_basic},
            "photo": {"percent": 100 if employee.photo_path else 0, "complete": bool(employee.photo_path)},
            "bank_details": {"percent": 100 if employee.id in bank_complete_ids else 0, "complete": employee.id in bank_complete_ids},
            "referee": {"percent": 100 if employee.id in referee_complete_ids else 0, "complete": employee.id in referee_complete_ids},
            "next_of_kin": {"percent": 100 if employee.id in kin_complete_ids else 0, "complete": employee.id in kin_complete_ids},
            "contract": {"percent": 100 if employee.id in active_contract_ids else 0, "complete": employee.id in active_contract_ids},
            "assets": {"percent": assets_percent, "complete": assets_percent == 100, "kit_score": kit_score},
            "documents": {"percent": 100 if employee.id in documented_ids else 0, "complete": employee.id in documented_ids},
        }
        overall_percent = round(sum(section["percent"] / 100 * 12.5 for section in sections.values()))
        results[employee.id] = {"overall_percent": overall_percent, "sections": sections}

    return results


# ============ EMPLOYEE CRUD ENDPOINTS ============

@router.post("", response_model=EmployeeResponse, status_code=status.HTTP_201_CREATED)
async def create_employee(
    employee: EmployeeCreate,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data)
):
    """Create a new employee"""
    from models.zone import Region

    if employee.employment_status == EmploymentStatus.ON_LEAVE:
        raise HTTPException(400, "On leave is derived from approved leave; use the leave workflow")

    org_id = UUID(token_data.get("org_id"))
    user_id = UUID(token_data.get("sub"))

    # Generate employee ID and guard number
    employee_id = await generate_employee_id(db, org_id)
    guard_no = await generate_guard_no(db, org_id)

    # Map old inputs into the new hire_date semantics (date_joined is now used for join date)
    payload = employee.model_dump()

    if payload.get('date_joined'):
        payload['hire_date'] = payload['date_joined']
    payload.pop('date_joined', None)

    if payload.get('termination_date') and not payload.get('hire_date'):
        # legacy behavior: interpret termination_date as join date when used this way
        payload['hire_date'] = payload['termination_date']
        payload['termination_date'] = None

    payload.pop('date_left', None)

    if payload.get("region_id"):
        region_result = await db.execute(
            select(Region.id).where(Region.id == payload["region_id"], Region.org_id == org_id)
        )
        if not region_result.scalar_one_or_none():
            raise HTTPException(status_code=404, detail="Region not found")

    # Create employee
    new_employee = Employee(
        org_id=org_id,
        employee_id=employee_id,
        guard_no=guard_no,
        created_by=user_id,
        **payload
    )

    db.add(new_employee)
    await db.flush()
    await log_status_change(
        new_employee.id, org_id, None, new_employee.employment_status, user_id,
        reason="Employee created", period_number=new_employee.total_employment_periods or 1, db=db,
    )
    await db.commit()
    await db.refresh(new_employee)

    return await build_employee_response(new_employee, db)


async def zone_scoped_employee_query(org_id: UUID, user_id: UUID, role: str, db: AsyncSession):
    """select(Employee) limited to the caller's org and, for zone managers, their zones."""
    from models.zone import Region
    from middleware.zone_scope import get_zone_ids_for_user

    query = select(Employee).where(Employee.org_id == org_id)
    site_ids = await get_site_ids_for_user(user_id, role, org_id, db)
    if site_ids is not None:
        query = query.where(Employee.current_site_id.in_(site_ids), Employee.employment_status.in_(ACTIVE_EMPLOYMENT_STATUSES))
    allowed_zone_ids = await get_zone_ids_for_user(user_id, role, org_id, db)
    if allowed_zone_ids is not None:
        scoped_region_ids = select(Region.id).where(
            Region.zone_id.in_(allowed_zone_ids), Region.org_id == org_id
        )
        query = query.where(Employee.region_id.in_(scoped_region_ids))
    return query


async def compute_employee_counts(db: AsyncSession, scoped_query, role: str) -> EmployeeCounts:
    """Headline counts: active/rehired only; former employees counted separately (privileged roles only)."""
    is_active = Employee.employment_status.in_(ACTIVE_EMPLOYMENT_STATUSES)
    is_guard = Employee.employee_type == EmployeeType.GUARD
    row = (
        await db.execute(
            scoped_query.with_only_columns(
                func.count().filter(is_active),
                func.count().filter(and_(is_active, is_guard)),
                func.count().filter(and_(is_active, Employee.employee_type == EmployeeType.STAFF)),
                func.count().filter(and_(is_active, is_guard, Employee.availability_status == AvailabilityStatus.AVAILABLE)),
                func.count().filter(Employee.employment_status.in_(FORMER_EMPLOYMENT_STATUSES)),
            )
        )
    ).one()
    return EmployeeCounts(
        total_active=row[0],
        active_guards=row[1],
        active_staff=row[2],
        unallocated_guards=row[3],
        former_total=row[4] if role in FORMER_EMPLOYEE_ROLES else None,
    )


@router.get("/counts", response_model=EmployeeCounts)
async def get_employee_counts(
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    """Lightweight headline counts (sidebar badge, summary cards)."""
    org_id = UUID(token_data.get("org_id"))
    user_id = UUID(token_data.get("sub"))
    role = token_data.get("role", "")
    scoped_query = await zone_scoped_employee_query(org_id, user_id, role, db)
    return await compute_employee_counts(db, scoped_query, role)


@router.get("", response_model=EmployeeListResponse)
async def get_employees(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=500),
    search: Optional[str] = None,
    status_filter: Optional[EmploymentStatus] = None,
    status_in: Optional[str] = None,
    include_inactive: bool = False,
    availability_status: Optional[AvailabilityStatus] = None,
    region_id: Optional[UUID] = None,
    zone_id: Optional[UUID] = None,
    kit_status: Optional[str] = None,
    completion_status: Optional[str] = None,
    on_leave: Optional[bool] = None,
    employee_type: str = "all",
    sort_by: Optional[str] = None,
    sort_order: str = "desc",
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data)
):
    """Get employees with pagination and filters.

    Defaults to active/rehired employees. Former employees (resigned/terminated/absconded/inactive)
    are excluded unless include_inactive=true, which only admin/director/hr may use.
    """
    from models.zone import Region

    if kit_status and kit_status not in ("complete", "incomplete", "missing_required"):
        raise HTTPException(status_code=400, detail="kit_status must be one of complete, incomplete, missing_required")
    if completion_status and completion_status not in ("complete", "nearly_complete", "incomplete"):
        raise HTTPException(status_code=400, detail="completion_status must be one of complete, nearly_complete, incomplete")
    if sort_order not in ("asc", "desc"):
        raise HTTPException(status_code=400, detail="sort_order must be one of asc, desc")
    if employee_type not in ("all", "guard", "staff"):
        raise HTTPException(status_code=400, detail="employee_type must be one of guard, staff, all")

    org_id = UUID(token_data.get("org_id"))
    user_id = UUID(token_data.get("sub"))
    role = token_data.get("role", "")
    if include_inactive and role not in FORMER_EMPLOYEE_ROLES:
        raise HTTPException(status_code=403, detail="Not authorized to view former employees")

    # Base query (org + zone scoping)
    query = await zone_scoped_employee_query(org_id, user_id, role, db)

    # Headline counts within the caller's scope, ignoring the other filters, so the type tabs
    # and summary cards stay stable while the user filters the list.
    counts = await compute_employee_counts(db, query, role)

    # Former employees never appear in the list unless explicitly requested by a privileged role.
    # Without an explicit status filter, default to current (active/rehired) employees.
    if not include_inactive:
        query = query.where(Employee.employment_status.notin_(FORMER_EMPLOYMENT_STATUSES))
        if not status_filter and not status_in:
            query = query.where(Employee.employment_status.in_(ACTIVE_EMPLOYMENT_STATUSES))

    if employee_type != "all":
        query = query.where(Employee.employee_type == EmployeeType(employee_type))

    # Apply filters
    if search:
        query = query.where(
            or_(
                Employee.first_name.ilike(f"%{search}%"),
                Employee.last_name.ilike(f"%{search}%"),
                Employee.employee_id.ilike(f"%{search}%"),
                Employee.guard_no.ilike(f"%{search}%"),
                Employee.phone_1.ilike(f"%{search}%")
            )
        )
    if status_filter:
        query = query.where(Employee.employment_status == status_filter)
    elif status_in:
        raw_statuses = [s.strip() for s in status_in.split(',') if s.strip()]
        invalid_statuses = [s for s in raw_statuses if s not in EmploymentStatus._value2member_map_]
        if invalid_statuses:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid employment status: {', '.join(invalid_statuses)}",
            )
        statuses = [EmploymentStatus(s) for s in raw_statuses]
        if statuses:
            query = query.where(Employee.employment_status.in_(statuses))
    if availability_status:
        query = query.where(Employee.availability_status == availability_status)
    if on_leave is not None:
        # Away = approved leave started and not returned (includes overdue returns).
        from services.leave_service import away_employee_ids, local_today
        away = away_employee_ids(org_id, local_today())
        query = query.where(Employee.id.in_(away) if on_leave else Employee.id.notin_(away))
    if region_id:
        query = query.where(Employee.region_id == region_id)
    elif zone_id:
        region_ids = select(Region.id).where(Region.zone_id == zone_id, Region.org_id == org_id)
        query = query.where(Employee.region_id.in_(region_ids))

    # Guard kit completeness filter (only meaningful once the org has defined a kit)
    kit_items = (await db.execute(select(GuardKitItem).where(GuardKitItem.org_id == org_id))).scalars().all()
    total_kit_items = len(kit_items)
    kit_item_ids = [k.item_id for k in kit_items]
    required_kit_item_ids = [k.item_id for k in kit_items if k.is_required]
    required_items_count = len(required_kit_item_ids)

    def held_units_subq(item_ids):
        # Distinct kit items the employee holds as issued units. An item is either bulk or individual (never both),
        # so adding this to the issuance count cannot double count.
        return (
            select(func.count(func.distinct(AssetUnit.item_id)))
            .where(
                AssetUnit.org_id == org_id,
                AssetUnit.holder_type == "employee",
                AssetUnit.holder_id == Employee.id,
                AssetUnit.status == "issued",
                AssetUnit.item_id.in_(item_ids),
            )
            .correlate(Employee)
            .scalar_subquery()
        )

    if kit_status and total_kit_items > 0:
        issued_kit_count_subq = (
            select(func.count(func.distinct(InventoryIssuance.item_id)))
            .where(
                InventoryIssuance.org_id == org_id,
                InventoryIssuance.issued_to_type == "employee",
                InventoryIssuance.issued_to_id == Employee.id,
                InventoryIssuance.quantity_returned < InventoryIssuance.quantity_issued,
                InventoryIssuance.item_id.in_(kit_item_ids),
            )
            .correlate(Employee)
            .scalar_subquery()
        ) + held_units_subq(kit_item_ids)
        if kit_status == "complete":
            query = query.where(issued_kit_count_subq == total_kit_items)
        elif kit_status == "incomplete":
            query = query.where(issued_kit_count_subq < total_kit_items)
        elif kit_status == "missing_required":
            issued_required_count_subq = (
                select(func.count(func.distinct(InventoryIssuance.item_id)))
                .where(
                    InventoryIssuance.org_id == org_id,
                    InventoryIssuance.issued_to_type == "employee",
                    InventoryIssuance.issued_to_id == Employee.id,
                    InventoryIssuance.quantity_returned < InventoryIssuance.quantity_issued,
                    InventoryIssuance.item_id.in_(required_kit_item_ids),
                )
                .correlate(Employee)
                .scalar_subquery()
            ) + held_units_subq(required_kit_item_ids)
            query = query.where(issued_required_count_subq < required_items_count)

    # Fetch every matching employee (unpaginated) — needed because completion_status/sort_by
    # filter and sort on a value computed from 5 child tables, which can't be done with a plain
    # SQL OFFSET/LIMIT. Fine at this org's scale (hundreds of employees, a handful of queries
    # total, no per-row network calls); would need revisiting for a much larger roster.
    query = query.order_by(Employee.created_at.desc())
    all_employees = (await db.execute(query)).scalars().all()

    completion_by_employee_id = await compute_completion(db, org_id, all_employees)

    if completion_status:
        def matches_completion(employee: Employee) -> bool:
            percent = completion_by_employee_id[employee.id]["overall_percent"]
            if completion_status == "complete":
                return percent == 100
            if completion_status == "nearly_complete":
                return 75 <= percent < 100
            return percent < 75  # incomplete

        all_employees = [e for e in all_employees if matches_completion(e)]

    if sort_by == "completion_percent":
        all_employees = sorted(
            all_employees,
            key=lambda e: completion_by_employee_id[e.id]["overall_percent"],
            reverse=(sort_order == "desc"),
        )

    total = len(all_employees)
    start = (page - 1) * page_size
    employees = all_employees[start:start + page_size]

    # Batch-compute kit scores for this page only (avoids N+1; skipped entirely if no kit is defined)
    kit_by_employee_id: dict = {}
    if total_kit_items > 0 and employees:
        employee_ids = [e.id for e in employees]
        issuance_rows = (
            await db.execute(
                select(InventoryIssuance.issued_to_id, InventoryIssuance.item_id).where(
                    InventoryIssuance.org_id == org_id,
                    InventoryIssuance.issued_to_type == "employee",
                    InventoryIssuance.issued_to_id.in_(employee_ids),
                    InventoryIssuance.quantity_returned < InventoryIssuance.quantity_issued,
                    InventoryIssuance.item_id.in_(kit_item_ids),
                )
            )
        ).all()
        issued_by_employee: dict = {}
        for issued_to_id, item_id in issuance_rows:
            issued_by_employee.setdefault(issued_to_id, set()).add(item_id)
        for held_emp_id, held_items in (await held_unit_item_ids(db, org_id, employee_ids, kit_item_ids)).items():
            issued_by_employee.setdefault(held_emp_id, set()).update(held_items)
        for employee in employees:
            issued_ids = issued_by_employee.get(employee.id, set())
            issued_count = len(issued_ids)
            kit_by_employee_id[employee.id] = {
                "kit_score": f"{issued_count}/{total_kit_items}",
                "kit_complete": issued_count == total_kit_items,
            }

    # Enrich with region/zone names without N+1 lookups.
    enriched = await build_employee_responses(employees, db, kit_by_employee_id, completion_by_employee_id)

    return EmployeeListResponse(
        employees=enriched,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=(total + page_size - 1) // page_size,
        counts=counts,
    )


@router.get("/inactive", response_model=FormerEmployeeListResponse)
async def get_inactive_employees(
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    search: Optional[str] = None,
    departure_reason: Optional[str] = None,
    zone_id: Optional[UUID] = None,
    region_id: Optional[UUID] = None,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    """Former employees (resigned/terminated/absconded/inactive). admin/director/hr only."""
    from models.zone import Region

    org_id = UUID(token_data.get("org_id"))
    user_id = UUID(token_data.get("sub"))
    role = token_data.get("role", "")
    if role not in FORMER_EMPLOYEE_ROLES:
        raise HTTPException(status_code=403, detail="Not authorized to view former employees")

    reason_enum = None
    if departure_reason:
        if departure_reason not in DepartureReason._value2member_map_:
            raise HTTPException(status_code=400, detail=f"Invalid departure_reason: {departure_reason}")
        reason_enum = DepartureReason(departure_reason)

    # Latest employment period = the one the employee most recently left.
    def latest_period(column):
        return (
            select(column)
            .where(EmploymentPeriod.employee_id == Employee.id)
            .order_by(EmploymentPeriod.period_number.desc())
            .limit(1)
            .correlate(Employee)
            .scalar_subquery()
        )

    reason_sq = latest_period(EmploymentPeriod.departure_reason)
    last_date_expr = func.coalesce(latest_period(EmploymentPeriod.end_date), Employee.termination_date)

    query = await zone_scoped_employee_query(org_id, user_id, role, db)
    query = query.where(Employee.employment_status.in_(FORMER_EMPLOYMENT_STATUSES))

    if search:
        query = query.where(
            or_(
                Employee.first_name.ilike(f"%{search}%"),
                Employee.last_name.ilike(f"%{search}%"),
                Employee.employee_id.ilike(f"%{search}%"),
                Employee.guard_no.ilike(f"%{search}%"),
                Employee.phone_1.ilike(f"%{search}%"),
            )
        )
    if reason_enum:
        query = query.where(reason_sq == reason_enum)
    if region_id:
        query = query.where(Employee.region_id == region_id)
    elif zone_id:
        region_ids = select(Region.id).where(Region.zone_id == zone_id, Region.org_id == org_id)
        query = query.where(Employee.region_id.in_(region_ids))
    if date_from:
        query = query.where(last_date_expr >= date_from)
    if date_to:
        query = query.where(last_date_expr <= date_to)

    total = (await db.execute(select(func.count()).select_from(query.subquery()))).scalar() or 0

    rows = (
        await db.execute(
            query.add_columns(reason_sq.label("departure_reason"), last_date_expr.label("last_working_date"))
            .order_by(last_date_expr.desc().nullslast(), Employee.first_name)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()

    employees = [row[0] for row in rows]
    enriched = await build_employee_responses(employees, db)
    status_to_reason = {"resigned": "resigned", "terminated": "terminated", "absconded": "absconded", "inactive": "other"}
    for item, row in zip(enriched, rows):
        reason = row[1]
        item["departure_reason"] = reason.value if reason else status_to_reason.get(row[0].employment_status.value)
        item["last_working_date"] = row[2]

    return FormerEmployeeListResponse(
        employees=enriched,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=(total + page_size - 1) // page_size,
    )


@router.get("/for-issuance", response_model=IssuanceEmployeeListResponse)
async def get_employees_for_issuance(
    search: Optional[str] = None,
    zone_id: Optional[UUID] = None,
    region_id: Optional[UUID] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    """List employees eligible for issuance. Zone managers are scoped to their assigned zones."""
    from middleware.zone_scope import ALL_ACCESS_ROLES
    from models.site import Site
    from models.user_zone_assignment import UserZoneAssignment
    from models.zone import Region, Zone

    org_id = UUID(token_data.get("org_id"))
    user_id = UUID(token_data.get("sub"))
    role = token_data.get("role", "")

    query = (
        select(
            Employee,
            Region.region_name,
            Zone.zone_name,
            Site.site_name.label("current_site_name"),
        )
        .outerjoin(
            Region,
            (Region.id == Employee.region_id) & (Region.org_id == org_id),
        )
        .outerjoin(
            Zone,
            (Zone.id == Region.zone_id) & (Zone.org_id == org_id),
        )
        .outerjoin(
            Site,
            (Site.id == Employee.current_site_id) & (Site.org_id == org_id),
        )
        .where(
            Employee.org_id == org_id,
            Employee.employment_status.in_(
                [EmploymentStatus.ACTIVE, EmploymentStatus.REHIRED]
            ),
        )
    )

    if role not in ALL_ACCESS_ROLES and role != "site_manager":
        assigned_zone_ids = select(UserZoneAssignment.zone_id).where(
            UserZoneAssignment.user_id == user_id,
            UserZoneAssignment.org_id == org_id,
            UserZoneAssignment.status == "active",
        )
        query = query.where(Region.zone_id.in_(assigned_zone_ids))

    if search:
        query = query.where(
            or_(
                Employee.first_name.ilike(f"%{search}%"),
                Employee.last_name.ilike(f"%{search}%"),
                Employee.employee_id.ilike(f"%{search}%"),
                Employee.guard_no.ilike(f"%{search}%"),
                Employee.phone_1.ilike(f"%{search}%"),
            )
        )
    if region_id:
        query = query.where(Employee.region_id == region_id)
    elif zone_id:
        query = query.where(Region.zone_id == zone_id)

    site_ids = await get_site_ids_for_user(UUID(token_data["sub"]), token_data.get("role"), org_id, db)
    if site_ids is not None:
        query = query.where(Employee.current_site_id.in_(site_ids), Employee.employment_status.in_(ACTIVE_EMPLOYMENT_STATUSES))
    count_query = select(func.count()).select_from(query.subquery())
    total = (await db.execute(count_query)).scalar_one()

    query = query.order_by(Employee.first_name.asc(), Employee.last_name.asc())
    query = query.offset((page - 1) * page_size).limit(page_size)
    rows = (await db.execute(query)).all()
    employees = [
        IssuanceEmployeeResponse(
            id=employee.id,
            employee_id=employee.employee_id,
            guard_no=employee.guard_no,
            photo_url=(
                normalize_local_upload_url(employee.profile_photo)
                if employee.profile_photo
                else None
            ),
            first_name=employee.first_name,
            last_name=employee.last_name,
            phone_1=employee.phone_1,
            region_id=employee.region_id,
            region_name=region_name,
            zone_name=zone_name,
            current_site_name=current_site_name,
            availability_status=employee.availability_status,
        )
        for employee, region_name, zone_name, current_site_name in rows
    ]

    return IssuanceEmployeeListResponse(
        employees=employees,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=(total + page_size - 1) // page_size,
    )


@router.get("/{employee_id}", response_model=EmployeeResponse)
async def get_employee(
    employee_id: UUID,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data)
):
    """Get a single employee by ID"""
    org_id = UUID(token_data.get("org_id"))

    result = await db.execute(
        select(Employee).where(Employee.id == employee_id, Employee.org_id == org_id)
    )
    employee = result.scalar_one_or_none()

    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")

    return await build_employee_response(employee, db)


@router.get("/{employee_id}/completion", response_model=CompletionResponse)
async def get_employee_completion(
    employee_id: UUID,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    """Profile completion score: 8 equally-weighted sections, 12.5% each."""
    org_id = UUID(token_data.get("org_id"))

    employee = (
        await db.execute(select(Employee).where(Employee.id == employee_id, Employee.org_id == org_id))
    ).scalar_one_or_none()
    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")

    completion = (await compute_completion(db, org_id, [employee]))[employee.id]
    return CompletionResponse(**completion)


@router.get("/{employee_id}/issued-assets", response_model=List[EmployeeIssuedAssetResponse])
async def get_employee_issued_assets(
    employee_id: UUID,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    """Get inventory assets issued to a specific employee."""
    org_id = UUID(token_data.get("org_id"))

    employee_result = await db.execute(
        select(Employee).where(Employee.id == employee_id, Employee.org_id == org_id)
    )
    employee = employee_result.scalar_one_or_none()
    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")

    result = await db.execute(
        select(InventoryIssuance)
        .where(
            InventoryIssuance.org_id == org_id,
            InventoryIssuance.issued_to_type == "employee",
            InventoryIssuance.issued_to_id == employee_id,
        )
        .order_by(InventoryIssuance.issue_date.desc(), InventoryIssuance.created_at.desc())
    )
    issuances = result.scalars().all()
    return [await build_employee_issued_asset_response(issuance, db) for issuance in issuances]


@router.get("/{employee_id}/assets", response_model=List[AssetIssuanceResponse])
async def get_employee_assets(
    employee_id: UUID,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    """Get all outstanding asset issuances for an employee."""
    org_id = UUID(token_data.get("org_id"))

    employee_result = await db.execute(
        select(Employee).where(Employee.id == employee_id, Employee.org_id == org_id)
    )
    if not employee_result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Employee not found")

    return await build_employee_asset_issuances(db, org_id, employee_id)


@router.get("/{employee_id}/assets/overview", response_model=AssetsOverviewResponse)
async def get_employee_assets_overview(
    employee_id: UUID,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    """Composite view for the employee-centric asset page: current issuances, kit
    completeness, and the store's available inventory ready to issue."""
    org_id = UUID(token_data.get("org_id"))

    employee = (
        await db.execute(select(Employee).where(Employee.id == employee_id, Employee.org_id == org_id))
    ).scalar_one_or_none()
    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")

    all_issuances = await build_employee_asset_issuances(db, org_id, employee_id)
    # quantity_outstanding is the reliable "still issued" signal — return_status is only
    # kept in sync by the bulk-return/offboard flows, not the generic /issuances return endpoint.
    active_issuances = [i for i in all_issuances if i.quantity_outstanding > 0]
    role = token_data.get("role", "")
    # site_manager has no access to individually tracked units
    active_units = [] if role not in ISSUE_ROLES else await build_held_units(db, org_id, employee_id)
    # A kit item counts as held when the guard has an outstanding issuance of it (bulk) or holds at least one issued
    # unit of it (individual). Lost and absconded units are not held.
    issued_item_ids = {i.item_id for i in active_issuances} | {u.item_id for u in active_units}

    kit_items = (
        await db.execute(select(GuardKitItem).where(GuardKitItem.org_id == org_id))
    ).scalars().all()
    kit_summary = build_kit_summary(kit_items, issued_item_ids)
    kit_by_item_id = {k.item_id: k for k in kit_items}

    items_result = await db.execute(
        select(InventoryItem).where(InventoryItem.org_id == org_id, InventoryItem.status == "active")
    )
    items = items_result.scalars().all()
    type_ids = {i.asset_type_id for i in items}
    type_map = {}
    if type_ids:
        tr = await db.execute(select(AssetType).where(AssetType.id.in_(type_ids)))
        type_map = {t.id: t.type_name for t in tr.scalars().all()}

    # Individually tracked items are picked by unit: available = units in_store (zone managers: stores in their zones).
    individual_ids = [i.id for i in items if i.tracking_mode == TRACKING_INDIVIDUAL]
    in_store_by_item: dict = {}
    if individual_ids and role in ISSUE_ROLES:
        from middleware.zone_scope import get_zone_ids_for_user
        allowed = await get_zone_ids_for_user(UUID(token_data["sub"]), role, org_id, db)
        unit_query = (
            select(AssetUnit.item_id, func.count(AssetUnit.id))
            .join(Store, Store.id == AssetUnit.store_id)
            .where(AssetUnit.org_id == org_id, Store.org_id == org_id, AssetUnit.status == "in_store",
                   AssetUnit.item_id.in_(individual_ids))
        )
        scope = store_scope_condition(org_id, allowed)
        if scope is not None:
            unit_query = unit_query.where(scope)
        in_store_by_item = {i: n for i, n in (await db.execute(unit_query.group_by(AssetUnit.item_id))).all()}

    available_inventory = []
    for item in items:
        kit_item = kit_by_item_id.get(item.id)
        individual = item.tracking_mode == TRACKING_INDIVIDUAL
        available_inventory.append(AvailableInventoryItemResponse(
            item_id=item.id,
            item_name=item.item_name,
            asset_type_name=type_map.get(item.asset_type_id),
            available_count=in_store_by_item.get(item.id, 0) if individual else max(0, item.current_count - item.issued_count),
            unit_cost=item.unit_cost,
            is_kit_item=kit_item is not None,
            is_required_kit=bool(kit_item and kit_item.is_required),
            already_issued_to_employee=item.id in issued_item_ids,
            tracking_mode=item.tracking_mode or "bulk",
            short_code=item.short_code,
        ))
    available_inventory.sort(key=lambda i: i.item_name)

    return AssetsOverviewResponse(
        active_issuances=active_issuances,
        kit_summary=KitSummaryResponse(**kit_summary),
        available_inventory=[] if role == "site_manager" else available_inventory,
        active_units=active_units,
    )


@router.get("/{employee_id}/assets/units", response_model=List[HeldUnitResponse])
async def get_employee_held_units(
    employee_id: UUID,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    """Individually tracked units currently issued to the employee (the Assets tab and the offboard modal)."""
    org_id = UUID(token_data.get("org_id"))
    require_issue_role(token_data.get("role", ""))
    employee = (
        await db.execute(select(Employee).where(Employee.id == employee_id, Employee.org_id == org_id))
    ).scalar_one_or_none()
    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")
    return await build_held_units(db, org_id, employee_id)


@router.post("/{employee_id}/assets/issue", response_model=AssetIssuanceResponse, status_code=status.HTTP_201_CREATED)
async def issue_asset_to_employee(
    employee_id: UUID,
    data: IssueAssetToEmployeeRequest,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    """Issue an inventory item directly to an employee (the employee-centric issuance flow)."""
    org_id = UUID(token_data.get("org_id"))
    user_id = UUID(token_data.get("sub"))
    role = token_data.get("role", "")

    if role not in GUARD_KIT_MANAGE_ROLES | {"zone_manager"}:
        raise HTTPException(status_code=403, detail="Not authorized to issue assets")

    employee = (
        await db.execute(select(Employee).where(Employee.id == employee_id, Employee.org_id == org_id))
    ).scalar_one_or_none()
    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")
    if employee.employment_status not in (EmploymentStatus.ACTIVE, EmploymentStatus.REHIRED):
        raise HTTPException(status_code=400, detail="Assets can only be issued to active or rehired employees")

    if role == "zone_manager":
        from middleware.zone_scope import get_zone_ids_for_user
        from models.zone import Region
        allowed_zone_ids = await get_zone_ids_for_user(user_id, role, org_id, db)
        if employee.region_id is None:
            raise HTTPException(status_code=403, detail="You can only issue assets to guards in your assigned zones")
        region = (
            await db.execute(select(Region).where(Region.id == employee.region_id, Region.org_id == org_id))
        ).scalar_one_or_none()
        if region is None or region.zone_id not in allowed_zone_ids:
            raise HTTPException(status_code=403, detail="You can only issue assets to guards in your assigned zones")

    if data.quantity <= 0:
        raise HTTPException(status_code=400, detail="Quantity must be positive")

    item = (
        await db.execute(select(InventoryItem).where(InventoryItem.id == data.item_id, InventoryItem.org_id == org_id))
    ).scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=404, detail="Inventory item not found")
    ensure_count_based(item)

    available = item.current_count - item.issued_count
    if data.quantity > available:
        raise HTTPException(
            status_code=400,
            detail=f"Only {available} units available. Cannot issue {data.quantity}.",
        )

    item.issued_count += data.quantity

    issuance = InventoryIssuance(
        org_id=org_id,
        item_id=item.id,
        issued_to_type="employee",
        issued_to_id=employee.id,
        issued_to_name=f"{employee.first_name} {employee.last_name}",
        quantity_issued=data.quantity,
        quantity_returned=0,
        issue_date=data.issue_date,
        expected_return_date=data.expected_return_date,
        issue_condition=data.issue_condition,
        status="active",
        return_status="pending",
        notes=data.notes,
        created_by=user_id,
    )
    db.add(issuance)
    await db.flush()

    txn = InventoryTransaction(
        org_id=org_id,
        item_id=item.id,
        transaction_type="issue",
        quantity=data.quantity,
        direction="out",
        reference_type="employee",
        reference_id=employee.id,
        reference_name=issuance.issued_to_name,
        transaction_date=data.issue_date,
        notes=data.notes,
        created_by=user_id,
    )
    db.add(txn)
    await db.commit()

    enriched = await build_employee_asset_issuances(db, org_id, employee_id)
    return next(i for i in enriched if i.issuance_id == issuance.id)


@router.post("/{employee_id}/assets/bulk-return")
async def bulk_return_assets(
    employee_id: UUID,
    body: BulkReturnRequest,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    """Process bulk asset returns and absconded items in a single transaction."""
    org_id = UUID(token_data.get("org_id"))
    user_id = UUID(token_data.get("sub"))
    today = date.today()

    employee_result = await db.execute(
        select(Employee).where(Employee.id == employee_id, Employee.org_id == org_id)
    )
    if not employee_result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Employee not found")

    # Individually tracked units: roles and the client-local date are checked before ANY write, so a refused request
    # changes nothing (the count lines below are only flushed at the final commit).
    role = token_data.get("role", "")
    touches_units = bool(body.unit_returns or body.unit_absconded)
    if body.unit_returns:
        require_issue_role(role)
    if body.unit_absconded:
        require_abscond_role(role)
    if touches_units and body.unit_return_date is None:
        raise HTTPException(status_code=400, detail="unit_return_date is required when returning or absconding units")

    async def _get_issuance(issuance_id: UUID) -> InventoryIssuance:
        res = await db.execute(
            select(InventoryIssuance).where(
                InventoryIssuance.id == issuance_id,
                InventoryIssuance.issued_to_id == employee_id,
                InventoryIssuance.org_id == org_id,
            )
        )
        obj = res.scalar_one_or_none()
        if not obj:
            raise HTTPException(status_code=404, detail=f"Issuance {issuance_id} not found")
        return obj

    async def _get_item(item_id: UUID) -> InventoryItem:
        res = await db.execute(select(InventoryItem).where(InventoryItem.id == item_id))
        return res.scalar_one_or_none()

    for ret in body.returns:
        issuance = await _get_issuance(ret.issuance_id)
        item = await _get_item(issuance.item_id)

        if ret.quantity_returned <= 0:
            raise HTTPException(status_code=400, detail="quantity_returned must be positive")
        qty_outstanding = issuance.quantity_issued - issuance.quantity_returned
        if ret.quantity_returned > qty_outstanding:
            raise HTTPException(
                status_code=400,
                detail=f"Cannot return {ret.quantity_returned}, only {qty_outstanding} outstanding"
            )

        issuance.quantity_returned += ret.quantity_returned
        issuance.return_condition = ret.return_condition
        issuance.actual_return_date = today
        if issuance.quantity_returned >= issuance.quantity_issued:
            issuance.return_status = "fully_returned"
            issuance.status = "fully_returned"
        else:
            issuance.return_status = "partially_returned"
            issuance.status = "partially_returned"

        if item:
            item.issued_count = max(0, item.issued_count - ret.quantity_returned)

        db.add(InventoryTransaction(
            org_id=org_id,
            item_id=issuance.item_id,
            transaction_type="return",
            quantity=ret.quantity_returned,
            direction="in",
            reference_type="employee",
            reference_id=employee_id,
            reference_name=issuance.issued_to_name,
            transaction_date=today,
            notes=ret.notes,
            created_by=user_id,
        ))

    for absc in body.absconded:
        issuance = await _get_issuance(absc.issuance_id)
        item = await _get_item(issuance.item_id)

        qty_outstanding = issuance.quantity_issued - issuance.quantity_returned
        qty_absc = min(absc.quantity_absconded, qty_outstanding)
        if qty_absc <= 0:
            continue

        issuance.absconded = True
        issuance.absconded_notes = absc.notes
        issuance.return_status = "absconded"
        issuance.status = "lost"

        if item:
            item.issued_count = max(0, item.issued_count - qty_absc)
            item.current_count = max(0, item.current_count - qty_absc)
            item.written_off_count += qty_absc

        db.add(WrittenOffRegister(
            org_id=org_id,
            item_id=issuance.item_id,
            quantity=qty_absc,
            write_off_date=today,
            reason="absconded",
            reason_details="Guard absconded with asset",
            written_off_by=user_id,
            reference_issuance_id=issuance.id,
            created_by=user_id,
        ))

        db.add(InventoryTransaction(
            org_id=org_id,
            item_id=issuance.item_id,
            transaction_type="write_off",
            quantity=qty_absc,
            direction="out",
            reference_type="employee",
            reference_id=employee_id,
            reference_name=issuance.issued_to_name,
            transaction_date=today,
            notes=absc.notes or "Guard absconded with asset",
            created_by=user_id,
        ))

    units_returned = units_absconded = 0
    if touches_units:
        from middleware.zone_scope import get_zone_ids_for_user
        allowed = await get_zone_ids_for_user(user_id, role, org_id, db)
        holder = ("employee", employee_id)
        if body.unit_returns:
            returned = await return_units(
                db, org_id=org_id, actor_id=user_id, role=role, allowed_zone_ids=allowed,
                entries=[ReturnEntry(condition=r.condition, unit_id=r.unit_id, notes=r.notes) for r in body.unit_returns],
                return_date=body.unit_return_date, receiving_store_id=body.unit_receiving_store_id, expected_holder=holder,
            )
            units_returned = len(returned)
        if body.unit_absconded:
            marked = await abscond_units(
                db, org_id=org_id, actor_id=user_id, role=role, abscond_date=body.unit_return_date,
                ids=[a.unit_id for a in body.unit_absconded], notes={a.unit_id: a.notes for a in body.unit_absconded},
                default_note="Guard absconded with asset", expected_holder=holder,
            )
            units_absconded = len(marked)

    await db.commit()
    return {"message": "Asset return processed successfully", "units_returned": units_returned,
            "units_absconded": units_absconded}


@router.put("/{employee_id}", response_model=EmployeeResponse)
async def update_employee(
    employee_id: UUID,
    employee_update: EmployeeUpdate,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data)
):
    """Update an employee"""
    org_id = UUID(token_data.get("org_id"))
    if employee_update.employment_status == EmploymentStatus.ON_LEAVE:
        raise HTTPException(400, "On leave is derived from approved leave; use the leave workflow")

    result = await db.execute(
        select(Employee).where(Employee.id == employee_id, Employee.org_id == org_id)
    )
    employee = result.scalar_one_or_none()

    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")

    # Update fields
    update_data = employee_update.model_dump(exclude_unset=True)
    if update_data.get("employee_type") is None:
        update_data.pop("employee_type", None)  # NOT NULL column; ignore explicit nulls
    previous_status = employee.employment_status
    for field, value in update_data.items():
        setattr(employee, field, value)

    if "employment_status" in update_data and status_value(employee.employment_status) != status_value(previous_status):
        await log_status_change(
            employee.id, org_id, previous_status, employee.employment_status,
            UUID(token_data.get("sub")), reason="Status edited manually",
            period_number=employee.total_employment_periods, db=db,
        )

    await db.commit()
    await db.refresh(employee)

    return await build_employee_response(employee, db)


@router.delete("/{employee_id}", response_model=MessageResponse)
async def delete_employee(
    employee_id: UUID,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data)
):
    """Delete an employee"""
    org_id = UUID(token_data.get("org_id"))

    result = await db.execute(
        select(Employee).where(Employee.id == employee_id, Employee.org_id == org_id)
    )
    employee = result.scalar_one_or_none()

    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")

    await db.delete(employee)
    await db.commit()

    return MessageResponse(message="Employee deleted successfully")


# ============ BANK ACCOUNT ENDPOINTS ============

@router.post("/{employee_id}/bank-accounts", response_model=BankAccountResponse, status_code=status.HTTP_201_CREATED)
async def add_bank_account(
    employee_id: UUID,
    bank_account: BankAccountCreate,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data)
):
    """Add a bank account to an employee"""
    org_id = UUID(token_data.get("org_id"))
    user_id = UUID(token_data.get("sub"))

    # Verify employee exists
    emp_result = await db.execute(
        select(Employee).where(Employee.id == employee_id, Employee.org_id == org_id)
    )
    employee = emp_result.scalar_one_or_none()

    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")

    # Create bank account
    new_account = EmployeeBankAccount(
        org_id=org_id,
        employee_id=employee_id,
        created_by=user_id,
        **bank_account.model_dump()
    )

    db.add(new_account)
    await db.commit()
    await db.refresh(new_account)

    return new_account


@router.get("/{employee_id}/bank-accounts", response_model=List[BankAccountResponse])
async def get_bank_accounts(
    employee_id: UUID,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data)
):
    """Get all bank accounts for an employee"""
    org_id = UUID(token_data.get("org_id"))

    result = await db.execute(
        select(EmployeeBankAccount)
        .where(EmployeeBankAccount.employee_id == employee_id, EmployeeBankAccount.org_id == org_id)
        .order_by(EmployeeBankAccount.created_at.desc())
    )
    accounts = result.scalars().all()

    return accounts


@router.delete("/{employee_id}/bank-accounts/{account_id}", response_model=MessageResponse)
async def delete_bank_account(
    employee_id: UUID,
    account_id: UUID,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data)
):
    """Delete a bank account"""
    org_id = UUID(token_data.get("org_id"))

    result = await db.execute(
        select(EmployeeBankAccount).where(
            EmployeeBankAccount.id == account_id,
            EmployeeBankAccount.employee_id == employee_id,
            EmployeeBankAccount.org_id == org_id
        )
    )
    account = result.scalar_one_or_none()

    if not account:
        raise HTTPException(status_code=404, detail="Bank account not found")

    await db.delete(account)
    await db.commit()

    return MessageResponse(message="Bank account deleted successfully")


# ============ REFEREE ENDPOINTS ============

@router.post("/{employee_id}/referees", response_model=RefereeResponse, status_code=status.HTTP_201_CREATED)
async def add_referee(
    employee_id: UUID,
    referee: RefereeCreate,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data)
):
    """Add a referee to an employee"""
    org_id = UUID(token_data.get("org_id"))
    user_id = UUID(token_data.get("sub"))

    # Verify employee exists
    emp_result = await db.execute(
        select(Employee).where(Employee.id == employee_id, Employee.org_id == org_id)
    )
    employee = emp_result.scalar_one_or_none()

    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")

    # Create referee
    new_referee = EmployeeReferee(
        org_id=org_id,
        employee_id=employee_id,
        created_by=user_id,
        **referee.model_dump()
    )

    db.add(new_referee)
    await db.commit()
    await db.refresh(new_referee)

    return new_referee


@router.get("/{employee_id}/referees", response_model=List[RefereeResponse])
async def get_referees(
    employee_id: UUID,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data)
):
    """Get all referees for an employee"""
    org_id = UUID(token_data.get("org_id"))

    result = await db.execute(
        select(EmployeeReferee)
        .where(EmployeeReferee.employee_id == employee_id, EmployeeReferee.org_id == org_id)
        .order_by(EmployeeReferee.created_at.desc())
    )
    referees = result.scalars().all()

    return referees


@router.delete("/{employee_id}/referees/{referee_id}", response_model=MessageResponse)
async def delete_referee(
    employee_id: UUID,
    referee_id: UUID,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data)
):
    """Delete a referee"""
    org_id = UUID(token_data.get("org_id"))

    result = await db.execute(
        select(EmployeeReferee).where(
            EmployeeReferee.id == referee_id,
            EmployeeReferee.employee_id == employee_id,
            EmployeeReferee.org_id == org_id
        )
    )
    referee = result.scalar_one_or_none()

    if not referee:
        raise HTTPException(status_code=404, detail="Referee not found")

    await db.delete(referee)
    await db.commit()

    return MessageResponse(message="Referee deleted successfully")


# ============ NEXT OF KIN ENDPOINTS ============

@router.post("/{employee_id}/next-of-kin", response_model=NextOfKinResponse, status_code=status.HTTP_201_CREATED)
async def add_next_of_kin(
    employee_id: UUID,
    next_of_kin: NextOfKinCreate,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data)
):
    """Add next of kin to an employee"""
    org_id = UUID(token_data.get("org_id"))
    user_id = UUID(token_data.get("sub"))

    # Verify employee exists
    emp_result = await db.execute(
        select(Employee).where(Employee.id == employee_id, Employee.org_id == org_id)
    )
    employee = emp_result.scalar_one_or_none()

    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")

    # Create next of kin
    new_kin = EmployeeNextOfKin(
        org_id=org_id,
        employee_id=employee_id,
        created_by=user_id,
        **next_of_kin.model_dump()
    )

    db.add(new_kin)
    await db.commit()
    await db.refresh(new_kin)

    return new_kin


@router.get("/{employee_id}/next-of-kin", response_model=List[NextOfKinResponse])
async def get_next_of_kin(
    employee_id: UUID,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data)
):
    """Get all next of kin for an employee"""
    org_id = UUID(token_data.get("org_id"))

    result = await db.execute(
        select(EmployeeNextOfKin)
        .where(EmployeeNextOfKin.employee_id == employee_id, EmployeeNextOfKin.org_id == org_id)
        .order_by(EmployeeNextOfKin.created_at.desc())
    )
    next_of_kin = result.scalars().all()

    return next_of_kin


@router.delete("/{employee_id}/next-of-kin/{kin_id}", response_model=MessageResponse)
async def delete_next_of_kin(
    employee_id: UUID,
    kin_id: UUID,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data)
):
    """Delete next of kin"""
    org_id = UUID(token_data.get("org_id"))

    result = await db.execute(
        select(EmployeeNextOfKin).where(
            EmployeeNextOfKin.id == kin_id,
            EmployeeNextOfKin.employee_id == employee_id,
            EmployeeNextOfKin.org_id == org_id
        )
    )
    kin = result.scalar_one_or_none()

    if not kin:
        raise HTTPException(status_code=404, detail="Next of kin not found")

    await db.delete(kin)
    await db.commit()

    return MessageResponse(message="Next of kin deleted successfully")


# ============ CONTRACT ENDPOINTS ============

@router.post("/{employee_id}/contracts", response_model=ContractResponse, status_code=status.HTTP_201_CREATED)
async def add_contract(
    employee_id: UUID,
    contract: ContractCreate,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data)
):
    """Add a contract to an employee"""
    org_id = UUID(token_data.get("org_id"))
    user_id = UUID(token_data.get("sub"))

    # Verify employee exists
    emp_result = await db.execute(
        select(Employee).where(Employee.id == employee_id, Employee.org_id == org_id)
    )
    employee = emp_result.scalar_one_or_none()

    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")

    # Generate contract number
    count_result = await db.execute(
        select(func.count()).select_from(EmployeeContract).where(EmployeeContract.org_id == org_id)
    )
    count = (count_result.scalar_one() or 0) + 1

    # Create contract (map schema fields to model columns)
    new_contract = EmployeeContract(
        org_id=org_id,
        employee_id=employee_id,
        created_by=user_id,
        contract_number=f"CON{count:04d}",
        contract_type=contract.contract_type,
        start_date=contract.start_date,
        end_date=contract.end_date,
        salary_amount=contract.salary,
        status=contract.status,
    )

    db.add(new_contract)
    await db.commit()
    await db.refresh(new_contract)

    return new_contract


@router.get("/{employee_id}/contracts", response_model=List[ContractResponse])
async def get_contracts(
    employee_id: UUID,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data)
):
    """Get all contracts for an employee"""
    org_id = UUID(token_data.get("org_id"))

    result = await db.execute(
        select(EmployeeContract)
        .where(EmployeeContract.employee_id == employee_id, EmployeeContract.org_id == org_id)
        .order_by(EmployeeContract.start_date.desc())
    )
    contracts = result.scalars().all()

    return contracts


@router.put("/{employee_id}/contracts/{contract_id}", response_model=ContractResponse)
async def update_contract(
    employee_id: UUID,
    contract_id: UUID,
    contract_update: ContractCreate,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data)
):
    """Update a contract"""
    org_id = UUID(token_data.get("org_id"))

    result = await db.execute(
        select(EmployeeContract).where(
            EmployeeContract.id == contract_id,
            EmployeeContract.employee_id == employee_id,
            EmployeeContract.org_id == org_id
        )
    )
    contract = result.scalar_one_or_none()

    if not contract:
        raise HTTPException(status_code=404, detail="Contract not found")

    # Update fields (map schema names to model column names)
    contract.contract_type = contract_update.contract_type
    contract.start_date = contract_update.start_date
    contract.end_date = contract_update.end_date
    contract.salary_amount = contract_update.salary
    contract.status = contract_update.status

    await db.commit()
    await db.refresh(contract)

    return contract


@router.delete("/{employee_id}/contracts/{contract_id}", response_model=MessageResponse)
async def delete_contract(
    employee_id: UUID,
    contract_id: UUID,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data)
):
    """Delete a contract"""
    org_id = UUID(token_data.get("org_id"))

    result = await db.execute(
        select(EmployeeContract).where(
            EmployeeContract.id == contract_id,
            EmployeeContract.employee_id == employee_id,
            EmployeeContract.org_id == org_id
        )
    )
    contract = result.scalar_one_or_none()

    if not contract:
        raise HTTPException(status_code=404, detail="Contract not found")

    await db.delete(contract)
    await db.commit()

    return MessageResponse(message="Contract deleted successfully")


# ============ ACTIVE CONTRACT ENDPOINT ============

@router.get("/{employee_id}/active-contract")
async def get_active_contract(
    employee_id: UUID,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data)
):
    """Get the active contract for an employee (used by payroll to pull salary)."""
    org_id = UUID(token_data.get("org_id"))

    result = await db.execute(
        select(EmployeeContract).where(
            EmployeeContract.employee_id == employee_id,
            EmployeeContract.org_id == org_id,
            EmployeeContract.status == ContractStatus.ACTIVE,
        )
    )
    contract = result.scalar_one_or_none()
    if not contract:
        raise HTTPException(
            status_code=404,
            detail="No active contract found for this employee"
        )

    return {
        "id": str(contract.id),
        "contract_number": contract.contract_number,
        "salary_amount": contract.salary_amount,
        "start_date": str(contract.start_date),
        "end_date": str(contract.end_date) if contract.end_date else None,
        "duration_months": contract.duration_months,
        "job_title_on_contract": contract.job_title_on_contract,
        "status": contract.status.value,
    }


# ============ EMPLOYMENT HISTORY ENDPOINTS ============

@router.post("/{employee_id}/employment-history", response_model=EmploymentHistoryResponse, status_code=status.HTTP_201_CREATED)
async def add_employment_history(
    employee_id: UUID,
    history: EmploymentHistoryCreate,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data)
):
    """Add employment history to an employee"""
    org_id = UUID(token_data.get("org_id"))
    user_id = UUID(token_data.get("sub"))

    # Verify employee exists
    emp_result = await db.execute(
        select(Employee).where(Employee.id == employee_id, Employee.org_id == org_id)
    )
    employee = emp_result.scalar_one_or_none()

    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")

    # Create employment history (map schema fields to model columns)
    new_history = EmploymentHistory(
        org_id=org_id,
        employee_id=employee_id,
        created_by=user_id,
        employer_name=history.employer,
        job_title=history.position,
        start_date=history.start_date,
        end_date=history.end_date,
        notes=history.responsibilities,
        reason_for_leaving=history.reason_for_leaving,
    )

    db.add(new_history)
    await db.commit()
    await db.refresh(new_history)

    return new_history


@router.get("/{employee_id}/employment-history", response_model=List[EmploymentHistoryResponse])
async def get_employment_history(
    employee_id: UUID,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data)
):
    """Get all employment history for an employee"""
    org_id = UUID(token_data.get("org_id"))

    result = await db.execute(
        select(EmploymentHistory)
        .where(EmploymentHistory.employee_id == employee_id, EmploymentHistory.org_id == org_id)
        .order_by(EmploymentHistory.start_date.desc())
    )
    history = result.scalars().all()

    return history


@router.delete("/{employee_id}/employment-history/{history_id}", response_model=MessageResponse)
async def delete_employment_history(
    employee_id: UUID,
    history_id: UUID,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data)
):
    """Delete employment history"""
    org_id = UUID(token_data.get("org_id"))

    result = await db.execute(
        select(EmploymentHistory).where(
            EmploymentHistory.id == history_id,
            EmploymentHistory.employee_id == employee_id,
            EmploymentHistory.org_id == org_id
        )
    )
    history = result.scalar_one_or_none()

    if not history:
        raise HTTPException(status_code=404, detail="Employment history not found")

    await db.delete(history)
    await db.commit()

    return MessageResponse(message="Employment history deleted successfully")


# ============ FILE UPLOAD ENDPOINTS ============

@router.post("/{employee_id}/upload-photo", response_model=EmployeeResponse)
async def upload_photo(
    employee_id: UUID,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data)
):
    """Upload employee profile photo"""
    org_id = UUID(token_data.get("org_id"))

    # Verify employee exists
    result = await db.execute(
        select(Employee).where(Employee.id == employee_id, Employee.org_id == org_id)
    )
    employee = result.scalar_one_or_none()

    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")

    # Validate file type
    allowed_types = ["image/jpeg", "image/png", "image/jpg"]
    if file.content_type not in allowed_types:
        raise HTTPException(status_code=400, detail="Only JPEG and PNG images are allowed")

    # Generate unique filename
    file_extension = file.filename.split(".")[-1]
    unique_filename = f"{employee_id}_{uuid.uuid4()}.{file_extension}"
    file_path = PHOTOS_DIR / unique_filename

    # Save file
    try:
        with file_path.open("wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error saving file: {str(e)}")

    # Delete old photo if exists
    if employee.profile_photo and os.path.exists(employee.profile_photo):
        try:
            os.remove(employee.profile_photo)
        except Exception:
            pass  # Continue even if old file deletion fails

    # Update employee
    employee.profile_photo = str(file_path)
    await db.commit()
    await db.refresh(employee)

    return await build_employee_response(employee, db)


@router.post("/{employee_id}/upload-document", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED)
async def upload_document(
    employee_id: UUID,
    document_type: str = Query(...),
    document_name: str = Query(...),
    notes: Optional[str] = Query(None),
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data)
):
    """Upload employee document"""
    org_id = UUID(token_data.get("org_id"))
    user_id = UUID(token_data.get("sub"))

    # Verify employee exists
    emp_result = await db.execute(
        select(Employee).where(Employee.id == employee_id, Employee.org_id == org_id)
    )
    employee = emp_result.scalar_one_or_none()

    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")

    # Generate unique filename
    file_extension = file.filename.split(".")[-1] if "." in file.filename else "pdf"
    unique_filename = f"{employee_id}_{uuid.uuid4()}.{file_extension}"
    file_path = DOCUMENTS_DIR / unique_filename

    # Save file
    try:
        with file_path.open("wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error saving file: {str(e)}")

    # Create document record
    new_document = EmployeeDocument(
        org_id=org_id,
        employee_id=employee_id,
        document_type=document_type,
        document_name=document_name,
        file_path=str(file_path),
        notes=notes,
        created_by=user_id
    )

    db.add(new_document)
    await db.commit()
    await db.refresh(new_document)

    return new_document


# ============ GCS PHOTO + DOCUMENT ENDPOINTS ============

VALID_PHOTO_CONTENT_TYPES = {"image/jpeg", "image/png", "image/webp"}
PHOTO_MAX_BYTES = 5 * 1024 * 1024  # 5 MB

VALID_DOC_CONTENT_TYPES = {"application/pdf", "image/jpeg", "image/jpg", "image/png", "image/webp"}
DOC_MAX_BYTES = 20 * 1024 * 1024  # 20 MB

VALID_DOCUMENT_TYPES = {
    "national_id", "referee_id", "next_of_kin_id",
    "contract", "certificate", "disciplinary_letter", "other",
}


class GCSDocumentResponse(BaseModel):
    id: UUID
    employee_id: UUID
    document_type: str
    title: Optional[str] = None
    original_filename: Optional[str] = None
    gcs_path: Optional[str] = None
    file_size_bytes: Optional[int] = None
    mime_type: Optional[str] = None
    uploaded_by: Optional[UUID] = None
    uploaded_by_name: Optional[str] = None
    uploaded_at: Optional[datetime] = None
    notes: Optional[str] = None
    created_at: datetime
    view_url: Optional[str] = None
    download_url: Optional[str] = None

    class Config:
        from_attributes = True


def _build_doc_response(doc: EmployeeDocument, uploaded_by_name: Optional[str] = None) -> dict:
    from services.storage_service import storage_service
    view_url = None
    download_url = None
    if doc.gcs_path:
        try:
            view_url = storage_service.get_signed_url(doc.gcs_path, expiry_minutes=60)
            download_url = storage_service.get_download_url(
                doc.gcs_path,
                original_filename=doc.original_filename or "document",
                expiry_minutes=60,
            )
        except Exception:
            pass

    return {
        "id": doc.id,
        "employee_id": doc.employee_id,
        "document_type": doc.document_type,
        "title": doc.title,
        "original_filename": doc.original_filename,
        "gcs_path": doc.gcs_path,
        "file_size_bytes": doc.file_size_bytes,
        "mime_type": doc.mime_type,
        "uploaded_by": doc.uploaded_by,
        "uploaded_by_name": uploaded_by_name,
        "uploaded_at": doc.uploaded_at,
        "notes": doc.notes,
        "created_at": doc.created_at,
        "view_url": view_url,
        "download_url": download_url,
    }


@router.post("/{employee_id}/photo")
async def upload_gcs_photo(
    employee_id: UUID,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    """Upload employee profile photo to GCS. Returns { photo_url }."""
    from services.storage_service import storage_service

    org_id = UUID(token_data.get("org_id"))

    result = await db.execute(select(Employee).where(Employee.id == employee_id, Employee.org_id == org_id))
    employee = result.scalar_one_or_none()
    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")

    if file.content_type not in VALID_PHOTO_CONTENT_TYPES:
        raise HTTPException(status_code=400, detail="Only jpg, png, webp photos are allowed")

    contents = await file.read()
    if len(contents) > PHOTO_MAX_BYTES:
        raise HTTPException(status_code=400, detail="Photo must be under 5 MB")

    if employee.photo_path:
        storage_service.delete_file(employee.photo_path)

    gcs_path = storage_service.upload_file(
        file_bytes=contents,
        folder="employees/photos",
        entity_id=str(employee_id),
        original_filename=file.filename or "profile.jpg",
        content_type=file.content_type,
        cache_control="public, max-age=31536000, immutable",
    )

    employee.photo_path = gcs_path
    await db.commit()

    photo_url = storage_service.get_view_url(gcs_path, expiry_minutes=60)
    return {"photo_url": photo_url, "gcs_path": gcs_path}


@router.get("/{employee_id}/photo")
async def get_gcs_photo(
    employee_id: UUID,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    """Return a fresh signed URL for the employee's current photo."""
    from services.storage_service import storage_service

    org_id = UUID(token_data.get("org_id"))

    result = await db.execute(select(Employee).where(Employee.id == employee_id, Employee.org_id == org_id))
    employee = result.scalar_one_or_none()
    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")

    if not employee.photo_path:
        return {"photo_url": None}

    try:
        photo_url = storage_service.get_view_url(employee.photo_path, expiry_minutes=60)
        return {"photo_url": photo_url, "gcs_path": employee.photo_path}
    except Exception:
        return {"photo_url": f"/api/employees/{employee_id}/photo/view", "gcs_path": employee.photo_path}


@router.get("/{employee_id}/photo/view")
async def view_employee_photo(
    employee_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    """Redirect browsers to a viewable employee photo URL."""
    from services.storage_service import storage_service

    result = await db.execute(select(Employee).where(Employee.id == employee_id))
    employee = result.scalar_one_or_none()
    if not employee or not employee.photo_path:
        raise HTTPException(status_code=404, detail="Photo not found")

    photo_url = storage_service.get_view_url(employee.photo_path, expiry_minutes=60)
    return RedirectResponse(photo_url, status_code=302)


@router.delete("/{employee_id}/photo")
async def delete_gcs_photo(
    employee_id: UUID,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    """Remove the employee's current profile photo from GCS."""
    from services.storage_service import storage_service

    org_id = UUID(token_data.get("org_id"))

    result = await db.execute(select(Employee).where(Employee.id == employee_id, Employee.org_id == org_id))
    employee = result.scalar_one_or_none()
    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")

    if employee.photo_path:
        storage_service.delete_file(employee.photo_path)
        employee.photo_path = None

    if employee.profile_photo and os.path.exists(employee.profile_photo):
        try:
            os.remove(employee.profile_photo)
        except OSError:
            pass
    employee.profile_photo = None

    await db.commit()
    return {"message": "Photo removed"}


@router.post("/{employee_id}/documents", response_model=GCSDocumentResponse, status_code=201)
async def upload_gcs_document(
    employee_id: UUID,
    file: UploadFile = File(...),
    document_type: str = Query(...),
    title: str = Query(...),
    notes: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    """Upload a document for an employee to GCS."""
    from services.storage_service import storage_service
    from datetime import timezone as tz

    org_id = UUID(token_data.get("org_id"))
    user_id = UUID(token_data.get("sub"))

    if document_type not in VALID_DOCUMENT_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid document_type. Must be one of: {', '.join(sorted(VALID_DOCUMENT_TYPES))}",
        )

    if file.content_type not in VALID_DOC_CONTENT_TYPES:
        raise HTTPException(status_code=400, detail="Allowed formats: pdf, jpg, jpeg, png, webp")

    emp_result = await db.execute(select(Employee).where(Employee.id == employee_id, Employee.org_id == org_id))
    if not emp_result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Employee not found")

    contents = await file.read()
    if len(contents) > DOC_MAX_BYTES:
        raise HTTPException(status_code=400, detail="File must be under 20 MB")

    gcs_path = storage_service.upload_file(
        file_bytes=contents,
        folder="employees/documents",
        entity_id=str(employee_id),
        original_filename=file.filename or "document",
        content_type=file.content_type,
    )

    doc = EmployeeDocument(
        org_id=org_id,
        employee_id=employee_id,
        document_type=document_type,
        title=title,
        original_filename=file.filename,
        gcs_path=gcs_path,
        file_size_bytes=len(contents),
        mime_type=file.content_type,
        uploaded_by=user_id,
        uploaded_at=datetime.now(tz=tz.utc),
        notes=notes,
        created_by=user_id,
    )
    db.add(doc)
    await db.commit()
    await db.refresh(doc)

    return _build_doc_response(doc)


@router.get("/{employee_id}/documents", response_model=List[GCSDocumentResponse])
async def list_gcs_documents(
    employee_id: UUID,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    """List all GCS documents for an employee with fresh signed URLs."""
    from models.auth import User

    org_id = UUID(token_data.get("org_id"))

    emp_result = await db.execute(select(Employee).where(Employee.id == employee_id, Employee.org_id == org_id))
    if not emp_result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Employee not found")

    docs_result = await db.execute(
        select(EmployeeDocument)
        .where(EmployeeDocument.employee_id == employee_id, EmployeeDocument.org_id == org_id)
        .where(EmployeeDocument.gcs_path.isnot(None))
        .order_by(EmployeeDocument.created_at.desc())
    )
    docs = docs_result.scalars().all()

    uploader_ids = {d.uploaded_by for d in docs if d.uploaded_by}
    name_map: dict = {}
    if uploader_ids:
        users_result = await db.execute(select(User).where(User.id.in_(uploader_ids)))
        for u in users_result.scalars().all():
            name_map[u.id] = f"{u.first_name} {u.last_name}".strip()

    return [_build_doc_response(d, name_map.get(d.uploaded_by)) for d in docs]


# ============ OFFBOARD / REHIRE / PERIODS ENDPOINTS ============

_DEPARTURE_TO_STATUS = {
    DepartureReason.RESIGNED: EmploymentStatus.RESIGNED,
    DepartureReason.TERMINATED: EmploymentStatus.TERMINATED,
    DepartureReason.CONTRACT_EXPIRED: EmploymentStatus.INACTIVE,
    DepartureReason.ABSCONDED: EmploymentStatus.ABSCONDED,
    DepartureReason.OTHER: EmploymentStatus.INACTIVE,
}


@router.post("/{employee_id}/offboard")
async def offboard_employee(
    employee_id: UUID,
    body: OffboardRequest,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    """Offboard an active employee: handle assets, close period, update status, terminate contract."""
    org_id = UUID(token_data.get("org_id"))
    user_id = UUID(token_data.get("sub"))
    today = date.today()

    from services.leave_service import lock_schedule, cancel_future_leave, close_allocation, local_today, open_allocations
    await lock_schedule(db, org_id)

    result = await db.execute(
        select(Employee).where(Employee.id == employee_id, Employee.org_id == org_id)
    )
    employee = result.scalar_one_or_none()
    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")

    if employee.employment_status not in (EmploymentStatus.ACTIVE, EmploymentStatus.REHIRED):
        raise HTTPException(
            status_code=400,
            detail=f"Cannot offboard employee with status '{employee.employment_status.value}'"
        )

    # ── Step 0: individually tracked units — permission and date are checked before ANY write ───────────
    # Any offboard that touches units (explicit returns/abscond, or the automatic abscond of an absconded departure)
    # is admin/director/hr only. A refused request changes nothing.
    role = token_data.get("role", "")
    held_units = list((await db.execute(
        select(AssetUnit).where(
            AssetUnit.org_id == org_id, AssetUnit.holder_type == "employee", AssetUnit.holder_id == employee_id,
            AssetUnit.status == "issued",
        ).order_by(AssetUnit.id)
    )).scalars().all())
    auto_abscond_units = body.departure_reason == DepartureReason.ABSCONDED and bool(held_units)
    touches_units = bool(body.unit_returns or body.unit_absconded or auto_abscond_units)
    if touches_units:
        require_abscond_role(role)
    unit_date = body.unit_return_date or body.last_working_date
    if touches_units:
        touched_ids = {r.unit_id for r in body.unit_returns} | {a.unit_id for a in body.unit_absconded}
        for u in held_units:
            if auto_abscond_units or u.id in touched_ids:
                ensure_return_date_valid(unit_date, u.issue_date, u.unit_code)

    # ── Step 1: fetch all outstanding issuances ─────────────────────────────
    outstanding_result = await db.execute(
        select(InventoryIssuance).where(
            InventoryIssuance.org_id == org_id,
            InventoryIssuance.issued_to_type == "employee",
            InventoryIssuance.issued_to_id == employee_id,
            InventoryIssuance.return_status.in_(["pending", "partially_returned"]),
        )
    )
    outstanding_issuances = outstanding_result.scalars().all()

    assets_returned = 0
    assets_absconded = 0

    async def _item(item_id: UUID):
        r = await db.execute(select(InventoryItem).where(InventoryItem.id == item_id))
        return r.scalar_one_or_none()

    # ── Step 2: process explicit returns ────────────────────────────────────
    processed_return_ids = set()
    for ret in body.asset_returns:
        issuance_map = {i.id: i for i in outstanding_issuances}
        issuance = issuance_map.get(ret.issuance_id)
        if not issuance:
            continue
        item = await _item(issuance.item_id)
        qty = min(ret.quantity_returned, issuance.quantity_issued - issuance.quantity_returned)
        if qty <= 0:
            continue

        issuance.quantity_returned += qty
        issuance.return_condition = ret.return_condition
        issuance.actual_return_date = today
        if issuance.quantity_returned >= issuance.quantity_issued:
            issuance.return_status = "fully_returned"
            issuance.status = "fully_returned"
        else:
            issuance.return_status = "partially_returned"
            issuance.status = "partially_returned"

        if item:
            item.issued_count = max(0, item.issued_count - qty)

        db.add(InventoryTransaction(
            org_id=org_id, item_id=issuance.item_id,
            transaction_type="return", quantity=qty, direction="in",
            reference_type="employee", reference_id=employee_id,
            reference_name=issuance.issued_to_name, transaction_date=today,
            notes=ret.notes, created_by=user_id,
        ))
        processed_return_ids.add(ret.issuance_id)
        assets_returned += 1

    # ── Step 3: abscond logic ───────────────────────────────────────────────
    # If departure is absconded: auto-abscond all remaining outstanding
    # Otherwise: process only explicitly listed absconded items
    if body.departure_reason == DepartureReason.ABSCONDED:
        to_abscond = [
            i for i in outstanding_issuances
            if i.return_status in ("pending", "partially_returned")
        ]
        abscond_note = "Guard absconded"
    else:
        abscond_id_map = {a.issuance_id: a for a in body.asset_absconded}
        to_abscond = [i for i in outstanding_issuances if i.id in abscond_id_map]
        abscond_note = None

    for issuance in to_abscond:
        item = await _item(issuance.item_id)
        if body.departure_reason == DepartureReason.ABSCONDED:
            note = abscond_note
        else:
            note = abscond_id_map[issuance.id].notes or "Guard absconded with asset"

        qty_absc = issuance.quantity_issued - issuance.quantity_returned
        if qty_absc <= 0:
            continue

        issuance.absconded = True
        issuance.absconded_notes = note
        issuance.return_status = "absconded"
        issuance.status = "lost"

        if item:
            item.issued_count = max(0, item.issued_count - qty_absc)
            item.current_count = max(0, item.current_count - qty_absc)
            item.written_off_count += qty_absc

        db.add(WrittenOffRegister(
            org_id=org_id, item_id=issuance.item_id, quantity=qty_absc,
            write_off_date=today, reason="absconded",
            reason_details="Guard absconded with asset",
            written_off_by=user_id, reference_issuance_id=issuance.id,
            created_by=user_id,
        ))
        db.add(InventoryTransaction(
            org_id=org_id, item_id=issuance.item_id,
            transaction_type="write_off", quantity=qty_absc, direction="out",
            reference_type="employee", reference_id=employee_id,
            reference_name=issuance.issued_to_name, transaction_date=today,
            notes=note, created_by=user_id,
        ))
        assets_absconded += 1

    # assets still outstanding after all processing
    assets_outstanding = sum(
        1 for i in outstanding_issuances
        if i.return_status in ("pending", "partially_returned")
    )

    # ── Step 3b: individually tracked units (returns first, then absconded; same transaction) ─────────
    units_returned = units_absconded = 0
    if touches_units:
        holder = ("employee", employee_id)
        if body.unit_returns:
            returned = await return_units(
                db, org_id=org_id, actor_id=user_id, role=role, allowed_zone_ids=None,
                entries=[ReturnEntry(condition=r.condition, unit_id=r.unit_id, notes=r.notes) for r in body.unit_returns],
                return_date=unit_date, receiving_store_id=body.unit_receiving_store_id, expected_holder=holder,
            )
            units_returned = len(returned)
        abscond_notes = {a.unit_id: a.notes for a in body.unit_absconded}
        abscond_ids = {a.unit_id for a in body.unit_absconded}
        if auto_abscond_units:
            abscond_ids |= {u.id for u in held_units if u.status == "issued"}
        if abscond_ids:
            marked = await abscond_units(
                db, org_id=org_id, actor_id=user_id, role=role, abscond_date=unit_date, ids=list(abscond_ids),
                notes=abscond_notes, default_note="Guard absconded" if auto_abscond_units else "Guard absconded with asset",
                expected_holder=holder,
            )
            units_absconded = len(marked)
    units_outstanding = sum(1 for u in held_units if u.status == "issued")

    # ── Step 4: existing offboard steps ────────────────────────────────────
    await cancel_future_leave(db, org_id, employee_id, body.last_working_date, user_id)
    if employee.current_period_id:
        period_result = await db.execute(
            select(EmploymentPeriod).where(EmploymentPeriod.id == employee.current_period_id)
        )
        period = period_result.scalar_one_or_none()
        if period:
            period.end_date = body.last_working_date
            period.departure_reason = body.departure_reason
            period.departure_notes = body.departure_notes
            period.status = "ended"

    previous_status = employee.employment_status
    employee.employment_status = _DEPARTURE_TO_STATUS[body.departure_reason]
    employee.termination_date = body.last_working_date
    await log_status_change(
        employee_id, org_id, previous_status, body.departure_reason.value, user_id,
        reason=body.departure_reason.value, notes=body.departure_notes,
        period_number=employee.total_employment_periods, db=db,
    )

    if body.end_active_contract:
        contract_result = await db.execute(
            select(EmployeeContract).where(
                EmployeeContract.employee_id == employee_id,
                EmployeeContract.org_id == org_id,
                EmployeeContract.status == ContractStatus.ACTIVE,
            )
        )
        active_contract = contract_result.scalar_one_or_none()
        if active_contract:
            active_contract.status = ContractStatus.TERMINATED
            active_contract.termination_date = body.last_working_date
            active_contract.termination_reason = body.departure_notes or body.departure_reason.value
            active_contract.terminated_by = user_id

    allocation_result = await db.execute(
        select(EmployeeSiteAllocation).where(
            EmployeeSiteAllocation.org_id == org_id,
            EmployeeSiteAllocation.employee_id == employee_id,
            open_allocations(local_today()),
        )
    )
    for allocation in allocation_result.scalars().all():
        close_allocation(allocation, local_today())

    employee.availability_status = AvailabilityStatus.AVAILABLE
    employee.current_site_id = None

    await db.commit()
    await db.refresh(employee)

    employee_dict = await build_employee_response(employee, db)
    employee_dict["assets_returned"] = assets_returned
    employee_dict["assets_absconded"] = assets_absconded
    employee_dict["assets_outstanding"] = assets_outstanding
    employee_dict["units_returned"] = units_returned
    employee_dict["units_absconded"] = units_absconded
    employee_dict["units_outstanding"] = units_outstanding
    return employee_dict


@router.post("/{employee_id}/rehire", response_model=EmployeeResponse)
async def rehire_employee(
    employee_id: UUID,
    body: RehireRequest,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    """Rehire a former employee: create new employment period, update status."""
    org_id = UUID(token_data.get("org_id"))
    user_id = UUID(token_data.get("sub"))

    result = await db.execute(
        select(Employee).where(Employee.id == employee_id, Employee.org_id == org_id)
    )
    employee = result.scalar_one_or_none()
    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")

    rehireable = (
        EmploymentStatus.RESIGNED,
        EmploymentStatus.TERMINATED,
        EmploymentStatus.ABSCONDED,
        EmploymentStatus.INACTIVE,
    )
    if employee.employment_status not in rehireable:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot rehire employee with status '{employee.employment_status.value}'"
        )

    new_period_number = employee.total_employment_periods + 1

    new_period = EmploymentPeriod(
        org_id=org_id,
        employee_id=employee_id,
        period_number=new_period_number,
        start_date=body.rehire_date,
        rehire_date=body.rehire_date,
        rehired_by=user_id,
        departure_notes=body.notes,
        status="active",
        created_by=user_id,
    )
    db.add(new_period)
    await db.flush()  # get new_period.id

    previous_status = employee.employment_status
    employee.employment_status = EmploymentStatus.REHIRED
    await log_status_change(
        employee_id, org_id, previous_status, EmploymentStatus.REHIRED, user_id,
        reason="Rehired", notes=body.notes, period_number=new_period_number, db=db,
    )
    employee.hire_date = body.rehire_date
    employee.termination_date = None
    employee.total_employment_periods = new_period_number
    employee.current_period_id = new_period.id

    await db.commit()
    await db.refresh(employee)
    return await build_employee_response(employee, db)


class StatusHistoryResponse(BaseModel):
    id: UUID
    previous_status: Optional[str] = None
    new_status: str
    changed_by: Optional[UUID] = None
    changed_by_name: Optional[str] = None  # None = system
    changed_at: datetime
    reason: Optional[str] = None
    notes: Optional[str] = None
    employment_period_number: Optional[int] = None


@router.get("/{employee_id}/status-history", response_model=List[StatusHistoryResponse])
async def get_status_history(
    employee_id: UUID,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    """All employment status transitions for an employee, newest first."""
    from models.auth import User

    org_id = UUID(token_data.get("org_id"))

    result = await db.execute(
        select(Employee.id).where(Employee.id == employee_id, Employee.org_id == org_id)
    )
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Employee not found")

    rows = (await db.execute(
        select(EmployeeStatusHistory)
        .where(EmployeeStatusHistory.employee_id == employee_id, EmployeeStatusHistory.org_id == org_id)
        .order_by(EmployeeStatusHistory.changed_at.desc(), EmployeeStatusHistory.created_at.desc())
    )).scalars().all()

    user_ids = {r.changed_by for r in rows if r.changed_by}
    names: dict = {}
    if user_ids:
        users = await db.execute(select(User).where(User.id.in_(user_ids), User.org_id == org_id))
        for u in users.scalars().all():
            names[u.id] = f"{u.first_name} {u.last_name}".strip()

    return [
        StatusHistoryResponse(
            id=r.id, previous_status=r.previous_status, new_status=r.new_status,
            changed_by=r.changed_by, changed_by_name=names.get(r.changed_by),
            changed_at=r.changed_at, reason=r.reason, notes=r.notes,
            employment_period_number=r.employment_period_number,
        )
        for r in rows
    ]


@router.get("/{employee_id}/employment-periods", response_model=List[EmploymentPeriodResponse])
async def get_employment_periods(
    employee_id: UUID,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    """Return all employment periods for an employee in chronological order."""
    org_id = UUID(token_data.get("org_id"))

    result = await db.execute(
        select(Employee).where(Employee.id == employee_id, Employee.org_id == org_id)
    )
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Employee not found")

    periods_result = await db.execute(
        select(EmploymentPeriod)
        .where(EmploymentPeriod.employee_id == employee_id)
        .order_by(EmploymentPeriod.period_number)
    )
    return periods_result.scalars().all()


@router.get("/{employee_id}/documents/{doc_id}", response_model=GCSDocumentResponse)
async def get_gcs_document(
    employee_id: UUID,
    doc_id: UUID,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    """Get a single document with fresh signed URLs."""
    from models.auth import User

    org_id = UUID(token_data.get("org_id"))

    result = await db.execute(
        select(EmployeeDocument).where(
            EmployeeDocument.id == doc_id,
            EmployeeDocument.employee_id == employee_id,
            EmployeeDocument.org_id == org_id,
        )
    )
    doc = result.scalar_one_or_none()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    uploader_name = None
    if doc.uploaded_by:
        u = (await db.execute(select(User).where(User.id == doc.uploaded_by))).scalar_one_or_none()
        if u:
            uploader_name = f"{u.first_name} {u.last_name}".strip()

    return _build_doc_response(doc, uploader_name)


@router.delete("/{employee_id}/documents/{doc_id}")
async def delete_gcs_document(
    employee_id: UUID,
    doc_id: UUID,
    db: AsyncSession = Depends(get_db),
    token_data: dict = Depends(get_token_data),
):
    """Delete a document from GCS and the database."""
    from services.storage_service import storage_service

    org_id = UUID(token_data.get("org_id"))

    result = await db.execute(
        select(EmployeeDocument).where(
            EmployeeDocument.id == doc_id,
            EmployeeDocument.employee_id == employee_id,
            EmployeeDocument.org_id == org_id,
        )
    )
    doc = result.scalar_one_or_none()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    if doc.gcs_path:
        storage_service.delete_file(doc.gcs_path)

    await db.delete(doc)
    await db.commit()

    return {"message": "Document deleted"}
