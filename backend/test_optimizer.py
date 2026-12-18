
from optimizer.substitute_solver import optimize_substitutes


def make_candidate(fid, name, subject="Python"):
    return {
        "id": fid,
        "name": name,
        "subject": subject
    }


def make_slot(period, candidates, subject="Python"):
    return {
        "period": period,
        "class_name": f"CSE-{period}",
        "subject": subject,
        "room": "R101",
        "date": "2026-10-26",
        "available_substitutes": candidates
    }


def test_optimizer_assigns_substitutes():
    candidate = make_candidate(1, "Alice")

    slots = [make_slot(1, [candidate])]
    faculty = [{"id": 1, "name": "Alice", "max_hours": 18}]

    result = optimize_substitutes(slots, faculty, {1: 5})

    assert len(result) == 1
    assert result[0]["status"] == "recommended"
    assert result[0]["substitute"]["faculty_id"] == 1


def test_optimizer_prevents_double_booking():
    alice = make_candidate(1, "Alice")
    bob = make_candidate(2, "Bob")

    slots = [
        make_slot(1, [alice, bob]),
        make_slot(1, [alice])
    ]

    faculty = [
        {"id": 1, "name": "Alice", "max_hours": 18},
        {"id": 2, "name": "Bob", "max_hours": 18}
    ]

    result = optimize_substitutes(slots, faculty, {1: 5, 2: 5})

    assigned_ids = [
        item["substitute"]["faculty_id"]
        for item in result
        if item["substitute"] is not None
    ]

    assert len(assigned_ids) == 2
    assert len(set(assigned_ids)) == 2


def test_optimizer_respects_weekly_capacity():
    alice = make_candidate(1, "Alice")
    bob = make_candidate(2, "Bob")

    slots = [make_slot(1, [alice, bob])]

    faculty = [
        {"id": 1, "name": "Alice", "max_hours": 5},
        {"id": 2, "name": "Bob", "max_hours": 10}
    ]

    result = optimize_substitutes(slots, faculty, {1: 5, 2: 4})

    assert result[0]["status"] == "recommended"
    assert result[0]["substitute"]["faculty_id"] == 2


def test_optimizer_leaves_class_uncovered_when_no_candidate():
    slots = [make_slot(1, [])]
    faculty = []

    result = optimize_substitutes(slots, faculty, {})

    assert len(result) == 1
    assert result[0]["status"] == "uncovered"
    assert result[0]["substitute"] is None



def test_optimizer_balances_weekly_workload():
    alice = make_candidate(1, "Alice")
    bob = make_candidate(2, "Bob")

    slots = [
        make_slot(1, [alice, bob]),
        make_slot(2, [alice, bob])
    ]

    faculty = [
        {"id": 1, "name": "Alice", "max_hours": 18},
        {"id": 2, "name": "Bob", "max_hours": 18}
    ]

    result = optimize_substitutes(
        slots,
        faculty,
        {1: 8, 2: 8}
    )

    assigned_ids = [
        item["substitute"]["faculty_id"]
        for item in result
    ]

    assert len(assigned_ids) == 2
    assert set(assigned_ids) == {1, 2}