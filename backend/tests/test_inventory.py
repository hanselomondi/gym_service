"""Inventory: equipment, repairs and their costs, and stock counts."""

from __future__ import annotations

from datetime import date

import pytest

from apps.core import tenant_context
from apps.expenses.models import Expense, ExpenseCategory, ExpenseSource
from apps.inventory import services
from apps.inventory.models import Equipment, Repair, StockItem, StockMovement
from apps.tenancy.models import Role

from .factories import EquipmentFactory, GymMembershipFactory, StockItemFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def gym(gym_a):
    with tenant_context.use_gym(gym_a):
        yield gym_a


@pytest.fixture
def admin(gym, admin_a, client_for):
    return client_for(admin_a, gym)


@pytest.fixture
def desk(gym, client_for):
    return client_for(GymMembershipFactory(gym=gym, role=Role.STAFF, user__first_name="Grace").user, gym)


@pytest.fixture
def coach(gym, client_for):
    return client_for(GymMembershipFactory(gym=gym, role=Role.INSTRUCTOR).user, gym)


@pytest.fixture
def member(gym, client_for):
    return client_for(GymMembershipFactory(gym=gym, role=Role.CLIENT).user, gym)


def code(res) -> str:
    return res.json()["type"].rsplit("/", 1)[-1]


def act(client, equipment, transition, **body):
    return client.post(f"/api/v1/equipment/{equipment.pk}/transitions/{transition}/", body, format="json")


# --- Equipment -----------------------------------------------------------------------------


def test_admins_add_equipment_and_a_purchase_can_be_an_expense(gym, admin):
    res = admin.post(
        "/api/v1/equipment/",
        {
            "name": "Spin bike 02",
            "area": "cardio",
            "serial": "SB-7710-02",
            "purchased_on": "2026-12-01",
            "purchase_price_kes": 85_000,
            "paid_with": "bank",
        },
        format="json",
    )
    assert res.status_code == 201, res.json()
    bike = res.json()
    assert (bike["state"], bike["open_repair"], bike["available_transitions"]) == (
        "in_service",
        None,
        ["report_fault", "retire"],
    )
    expense = Expense.all_tenants.get()
    assert (expense.category, expense.amount_kes, expense.method, expense.source, expense.spent_on) == (
        ExpenseCategory.EQUIPMENT,
        85_000,
        "bank",
        ExpenseSource.PURCHASE,
        date(2026, 12, 1),
    )
    assert expense.description == "Bought Spin bike 02"

    # A price without how it was paid is only noted: old equipment, bought before the app.
    admin.post("/api/v1/equipment/", {"name": "Old rack", "purchase_price_kes": 20_000}, format="json")
    assert Expense.all_tenants.count() == 1

    res = admin.patch(f"/api/v1/equipment/{bike['id']}/", {"notes": "Serviced Oct"}, format="json")
    assert res.json()["notes"] == "Serviced Oct"


def test_only_admins_add_or_edit_equipment(gym, desk, member):
    bike = EquipmentFactory(gym=gym)
    assert desk.post("/api/v1/equipment/", {"name": "Bench"}, format="json").status_code == 403
    assert desk.patch(f"/api/v1/equipment/{bike.pk}/", {"name": "x"}, format="json").status_code == 403
    assert desk.get("/api/v1/equipment/").status_code == 200
    assert member.get("/api/v1/equipment/").status_code == 403


def test_the_team_reports_a_fault_and_an_admin_records_the_repair(gym, admin, coach):
    treadmill = EquipmentFactory(gym=gym, name="Treadmill 03")

    assert code(act(coach, treadmill, "report_fault", reason="  ")) == "problem-required"
    res = act(coach, treadmill, "report_fault", reason="Belt slipping")
    assert res.status_code == 200, res.json()
    body = res.json()
    assert body["state"] == "under_maintenance"
    assert body["open_repair"]["problem"] == "Belt slipping"
    assert body["available_transitions"] == []  # the coach can't put it back or retire it

    # Admins see what they can do next.
    detail = admin.get(f"/api/v1/equipment/{treadmill.pk}/").json()
    assert sorted(detail["available_transitions"]) == ["retire", "return_to_service"]
    assert act(coach, treadmill, "return_to_service").status_code == 403

    no_method = act(admin, treadmill, "return_to_service", repair_cost_kes=4500)
    assert no_method.status_code == 400 and "paid_with" in no_method.json()["errors"]
    res = act(admin, treadmill, "return_to_service", repair_cost_kes=4500, paid_with="mpesa")
    assert (res.json()["state"], res.json()["open_repair"]) == ("in_service", None)

    repair = Repair.all_tenants.get()
    assert repair.closed_at and repair.cost_kes == 4500
    assert repair.expense.description == "Repair: Treadmill 03 (Belt slipping)"
    assert repair.expense.category == ExpenseCategory.REPAIRS

    summary = admin.get("/api/v1/equipment/summary/").json()
    assert summary == {
        "in_service": 1,
        "under_maintenance": 0,
        "retired": 0,
        "stock_to_reorder": 0,
        "repairs_this_month_kes": 4500,
    }
    assert coach.get("/api/v1/equipment/summary/").json()["repairs_this_month_kes"] is None


def test_a_free_repair_records_no_expense(gym, admin):
    cable = EquipmentFactory(gym=gym)
    act(admin, cable, "report_fault", reason="Frayed cable")
    act(admin, cable, "return_to_service")
    assert Repair.all_tenants.get().closed_at and not Expense.all_tenants.exists()


def test_back_in_service_without_an_open_repair(gym, admin, admin_a):
    """Faults reported before repairs were tracked have nothing to close."""
    bike = EquipmentFactory(gym=gym)
    bike.report_fault(by=admin_a)
    bike.save()
    services.return_to_service(bike, by=admin_a, cost_kes=100, paid_with="cash")
    assert Equipment.all_tenants.get().state == "in_service" and not Expense.all_tenants.exists()


def test_retiring_closes_the_repair_and_is_final(gym, admin):
    bench = EquipmentFactory(gym=gym)
    act(admin, bench, "report_fault", reason="Cracked frame")
    res = act(admin, bench, "retire", reason="Not worth fixing")
    assert (res.json()["state"], res.json()["available_transitions"]) == ("retired", [])
    assert Repair.all_tenants.get().closed_at is not None
    assert act(admin, bench, "report_fault", reason="x").status_code == 409


def test_equipment_filters(gym, admin):
    EquipmentFactory(gym=gym, area="strength", name="Rack")
    EquipmentFactory(gym=gym, area="cardio", name="Bike")
    assert [e["name"] for e in admin.get("/api/v1/equipment/?area=strength").json()] == ["Rack"]


# --- Stock ---------------------------------------------------------------------------------


def test_admins_add_stock_items_with_a_starting_count(gym, admin, desk):
    res = admin.post(
        "/api/v1/stock-items/",
        {"name": "Gym towels", "unit": "pieces", "on_hand": 14, "reorder_level": 30},
        format="json",
    )
    assert res.status_code == 201, res.json()
    assert (res.json()["on_hand"], res.json()["needs_reorder"]) == (14, True)
    assert StockMovement.all_tenants.get().kind == "counted"

    empty = admin.post("/api/v1/stock-items/", {"name": "Chalk"}, format="json").json()
    assert empty["on_hand"] == 0 and StockMovement.all_tenants.count() == 1

    twin = admin.post("/api/v1/stock-items/", {"name": " gym towels "}, format="json")
    assert twin.status_code == 400 and "name" in twin.json()["errors"]
    assert desk.post("/api/v1/stock-items/", {"name": "Mops"}, format="json").status_code == 403

    item = res.json()["id"]
    renamed = admin.patch(f"/api/v1/stock-items/{item}/", {"name": "Gym towels", "reorder_level": 10}, format="json")
    assert (renamed.json()["reorder_level"], renamed.json()["needs_reorder"]) == (10, False)
    assert desk.patch(f"/api/v1/stock-items/{item}/", {"reorder_level": 1}, format="json").status_code == 403


def test_the_desk_records_stock_received_used_and_counted(gym, admin, desk):
    towels = StockItemFactory(gym=gym, name="Towels", on_hand=10, reorder_level=5)
    url = f"/api/v1/stock-items/{towels.pk}"

    assert desk.post(f"{url}/received/", {"quantity": 20}, format="json").json()["on_hand"] == 30
    priced = desk.post(f"{url}/received/", {"quantity": 1, "cost_kes": 500, "paid_with": "cash"}, format="json")
    assert priced.status_code == 403 and code(priced) == "costs-need-admin"

    assert desk.post(f"{url}/used/", {"quantity": 28, "note": "Laundry"}, format="json").json()["on_hand"] == 2
    too_many = desk.post(f"{url}/used/", {"quantity": 3}, format="json")
    assert too_many.status_code == 409 and code(too_many) == "not-enough-stock"
    assert "Only 2 pieces on hand." in too_many.json()["detail"]

    counted = desk.post(f"{url}/counted/", {"on_hand": 7}, format="json").json()
    assert (counted["on_hand"], counted["needs_reorder"]) == (7, False)

    history = desk.get(f"{url}/movements/").json()
    assert [(m["kind"], m["change"], m["on_hand_after"]) for m in history] == [
        ("counted", 5, 7),
        ("used", -28, 2),
        ("received", 20, 30),
    ]
    assert history[0]["by_name"].startswith("Grace")


def test_stock_bought_by_an_admin_is_an_expense(gym, admin):
    spray = StockItemFactory(gym=gym, name="Disinfectant", unit="bottles", on_hand=0)
    url = f"/api/v1/stock-items/{spray.pk}/received/"
    unpaid = admin.post(url, {"quantity": 12, "cost_kes": 3600}, format="json")
    assert unpaid.status_code == 400 and "paid_with" in unpaid.json()["errors"]

    admin.post(url, {"quantity": 12, "cost_kes": 3600, "paid_with": "mpesa"}, format="json")
    expense = Expense.all_tenants.get()
    assert (expense.category, expense.amount_kes, expense.description, expense.source) == (
        ExpenseCategory.SUPPLIES,
        3600,
        "Disinfectant: 12 bottles",
        ExpenseSource.STOCK,
    )
    assert StockMovement.all_tenants.get().expense == expense


def test_items_no_longer_stocked_take_no_changes(gym, admin):
    mops = StockItemFactory(gym=gym, name="Mops")
    admin.patch(f"/api/v1/stock-items/{mops.pk}/", {"is_active": False}, format="json")
    res = admin.post(f"/api/v1/stock-items/{mops.pk}/received/", {"quantity": 1}, format="json")
    assert res.status_code == 409 and code(res) == "stock-item-archived"
    assert [i["name"] for i in admin.get("/api/v1/stock-items/?is_active=false").json()] == ["Mops"]

    summary = admin.get("/api/v1/equipment/summary/").json()
    assert summary["stock_to_reorder"] == 0


def test_stock_and_expenses_read_well(gym, admin_a):
    item = StockItemFactory(gym=gym, name="Chalk")
    movement = services.receive(item, by=admin_a, quantity=3, cost_kes=900, paid_with="cash")
    assert str(item) == "Chalk" and str(movement) == "Chalk +3"
    assert str(movement.expense).startswith("Chalk: 3 pieces KES 900")
    repair_owner = EquipmentFactory(gym=gym, name="Rower")
    services.report_fault(repair_owner, by=admin_a, problem="Seat stuck")
    assert str(Repair.all_tenants.get()) == "Rower: Seat stuck"
    assert str(StockItem.all_tenants.get()) == "Chalk"


def test_a_repair_opened_by_the_system_has_no_name(gym, admin):
    rower = EquipmentFactory(gym=gym)
    services.report_fault(rower, by=None, problem="Found broken at opening")
    assert admin.get(f"/api/v1/equipment/{rower.pk}/").json()["open_repair"]["opened_by_name"] == ""
