
from ortools.sat.python import cp_model


def optimize_substitutes(affected_slots, faculty, weekly_hours):
    """
    Recommend substitutes for classes affected by an absence.

    Optimization priorities:
    1. Maximize the number of covered classes.
    2. Balance the resulting weekly workload.

    Each slot contains:
      period, class_name, subject, available_substitutes

    weekly_hours maps faculty IDs to their current weekly hours.
    """
    if not affected_slots:
        return []

    model = cp_model.CpModel()
    choices = {}
    candidates_by_slot = []

    # Build eligible candidates for each affected class.
    for i, slot in enumerate(affected_slots):
        subject = (slot.get("subject") or "").strip().casefold()

        eligible = []

        for candidate in slot.get("available_substitutes", []):
            candidate_subject = (
                candidate.get("subject") or ""
            ).strip().casefold()

            if subject and candidate_subject == subject:
                eligible.append(candidate)

        candidates_by_slot.append(eligible)

        for candidate in eligible:
            fid = candidate["id"]

            choices[i, fid] = model.NewBoolVar(
                f"slot_{i}_faculty_{fid}"
            )

        # At most one substitute per class.
        model.Add(
            sum(choices[i, c["id"]] for c in eligible) <= 1
        )

    # Prevent a faculty member from covering two classes
    # during the same period.
    periods = {slot["period"] for slot in affected_slots}

    for period in periods:
        period_indices = [
            i for i, slot in enumerate(affected_slots)
            if slot["period"] == period
        ]

        faculty_ids = {
            candidate["id"]
            for i in period_indices
            for candidate in candidates_by_slot[i]
        }

        for fid in faculty_ids:
            variables = [
                choices[i, fid]
                for i in period_indices
                if (i, fid) in choices
            ]

            model.Add(sum(variables) <= 1)

    # Enforce weekly capacity and calculate total workload.
    faculty_by_id = {
        member["id"]: member for member in faculty
    }

    workload_squares = []

    for fid in {candidate_id for _, candidate_id in choices}:
        member = faculty_by_id.get(fid, {})
        maximum = int(member.get("max_hours", 18))
        current = int(weekly_hours.get(fid, 0))

        variables = [
            variable
            for (i, candidate_id), variable in choices.items()
            if candidate_id == fid
        ]

        if current > maximum:
            model.Add(sum(variables) == 0)
            continue

        total_hours = model.NewIntVar(
            current, maximum, f"total_hours_{fid}"
        )

        model.Add(
            total_hours == current + sum(variables)
        )

        squared_hours = model.NewIntVar(
            0, maximum * maximum, f"squared_hours_{fid}"
        )

        model.AddMultiplicationEquality(
            squared_hours,
            [total_hours, total_hours]
        )

        workload_squares.append(squared_hours)

    # Stage 1: Maximize the number of covered classes.
    coverage = sum(choices.values())
    model.Maximize(coverage)

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 5

    status = solver.Solve(model)

    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return []

    # Preserve the best coverage found in Stage 1.
    best_coverage = sum(
        solver.Value(variable) for variable in choices.values()
    )

    model.Add(coverage == best_coverage)

    # Stage 2: Minimize total squared weekly workloads.
    # This prefers a more balanced distribution.
    if workload_squares:
        model.Minimize(sum(workload_squares))

        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = 5

        status = solver.Solve(model)

        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            return []

    # Build recommendations using the existing API format.
    recommendations = []

    for i, slot in enumerate(affected_slots):
        selected = None

        for candidate in candidates_by_slot[i]:
            key = (i, candidate["id"])

            if key in choices and solver.Value(choices[key]):
                selected = candidate
                break

        recommendations.append({
            "class_name": slot["class_name"],
            "subject": slot.get("subject"),
            "period": slot["period"],
            "room": slot.get("room"),
            "date": slot["date"],
            "substitute": (
                {
                    "faculty_id": selected["id"],
                    "faculty_name": selected["name"]
                }
                if selected else None
            ),
            "status": "recommended" if selected else "uncovered"
        })

    return recommendations
