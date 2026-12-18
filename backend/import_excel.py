"""Loads the filled department workbook (dept_data_filled.xlsx) into dept.db.

Run from the backend folder:
    python import_excel.py path/to/dept_data_filled.xlsx
    python import_excel.py path/to/dept_data_filled.xlsx --force    # also wipes absences/exchanges/assignments

Sheets read: Teachers, Subjects, Expertise, Periods, Classes, Timetable.
WARNING: like seed.py, this REPLACES faculty, subjects, classes, periods and timetable.
Needs:   pip install openpyxl
"""
import argparse
import sys
from collections import Counter

import openpyxl

from main import db, init_db

DEFAULT_MAX_HOURS = 18   # used when "Max Weekly Hours" is blank in the sheet
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat")


def read_sheet(wb, name, ncols):
    """Rows from row 3 down (rows 1-2 are title + header). Blank first column = unused row."""
    out = []
    for r in wb[name].iter_rows(min_row=3, max_col=ncols, values_only=True):
        if r[0] is None or str(r[0]).strip() == "":
            continue
        out.append(tuple(v.strip() if isinstance(v, str) else v for v in r))
    return out


def text(v):
    v = None if v is None else str(v).strip()
    return v or None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("xlsx")
    ap.add_argument("--force", action="store_true",
                    help="also delete existing absences, exchanges and assignments")
    args = ap.parse_args()

    wb = openpyxl.load_workbook(args.xlsx, data_only=True)
    teachers = read_sheet(wb, "Teachers", 4)     # code, name, email, max hours
    subjects = read_sheet(wb, "Subjects", 5)     # code, name, credits, type, semester
    expertise = read_sheet(wb, "Expertise", 2)   # teacher code, subject code
    periods = read_sheet(wb, "Periods", 3)       # no, start, end
    classes = read_sheet(wb, "Classes", 5)       # name, semester, section, room, class teacher
    timetable = read_sheet(wb, "Timetable", 7)   # class, day, period, subject, teacher, batch, type

    # ---------- validate before touching the database ----------
    errors, warnings = [], []
    tcodes = [t[0] for t in teachers]
    scodes = {s[0] for s in subjects}
    ccodes = {c[0] for c in classes}
    errors += [f"Duplicate teacher code: {k}" for k, n in Counter(tcodes).items() if n > 1]
    tcodes = set(tcodes)

    for t, s in expertise:
        if t not in tcodes:
            errors.append(f"Expertise: unknown teacher {t}")
        if s not in scodes:
            errors.append(f"Expertise: unknown subject {s}")
    for i, (cls, day, per, sub, tea, batch, typ) in enumerate(timetable, start=3):
        where = f"Timetable row {i} ({cls} {day} P{per})"
        if cls not in ccodes:
            errors.append(f"{where}: unknown class")
        if day not in DAYS:
            errors.append(f"{where}: day must be one of {DAYS}")
        if sub not in scodes:
            errors.append(f"{where}: unknown subject {sub}")
        if tea and tea not in tcodes:
            errors.append(f"{where}: unknown teacher {tea}")
        if str(typ).lower() not in ("class", "lab", "free"):
            errors.append(f"{where}: type must be Class, Lab or Free")
        if str(typ).lower() != "free" and not tea:
            warnings.append(f"{where}: {sub} has no teacher (imported with no teacher)")

    busy = Counter((day, per, tea) for _c, day, per, _s, tea, _b, _t in timetable if tea)
    for (day, per, tea), n in sorted(busy.items()):
        if n > 1:
            warnings.append(f"Teacher {tea} is double-booked on {day} period {per} ({n} classes)")

    if errors:
        print("Cannot import - fix these in the workbook first:")
        for e in errors:
            print("  ERROR:", e)
        sys.exit(1)

    # ---------- write ----------
    init_db()
    with db() as c:
        extra = sum(c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                    for t in ("absences", "exchanges", "assignments"))
        if extra and not args.force:
            print(f"dept.db has {extra} absence/exchange/assignment rows that would point at "
                  "deleted teachers. Re-run with --force to delete them too.")
            sys.exit(1)
        for t in ("assignments", "exchanges", "absences", "updates",
                  "timetable", "periods", "classes", "subjects", "faculty"):
            c.execute(f"DELETE FROM {t}")
            c.execute("DELETE FROM sqlite_sequence WHERE name=?", (t,))

        ids = {}
        for code, name, email, max_h in teachers:
            cur = c.execute(
                "INSERT INTO faculty(name,email,abbrev,max_hours) VALUES(?,?,?,?)",
                (name, text(email), code, int(max_h) if max_h else DEFAULT_MAX_HOURS))
            ids[code] = cur.lastrowid

        sub_name = {}
        for code, name, credits, typ, sem in subjects:
            sub_name[code] = name
            c.execute("INSERT INTO subjects(code,name,credits,type,semester) VALUES(?,?,?,?,?)",
                      (code, name, credits, typ, sem))

        for no, start, end in periods:
            c.execute("INSERT INTO periods(period,start_time,end_time) VALUES(?,?,?)",
                      (int(no), start, end))

        room = {}
        for name, sem, sec, rm, ct in classes:
            room[name] = text(rm)
            c.execute("""INSERT INTO classes(name,semester,section,room,class_teacher_id)
                         VALUES(?,?,?,?,?)""", (name, sem, sec, text(rm), ids.get(ct)))

        # A teacher can cover what the HOD listed AND what they already teach.
        # main.qualified_for() reads this comma-separated list.
        can_cover = {code: set() for code in ids}
        for t, s in expertise:
            can_cover[t].add(s)
        for _c, _d, _p, sub, tea, _b, typ in timetable:
            if tea and str(typ).lower() != "free":
                can_cover[tea].add(sub)
        for code, fid in ids.items():
            c.execute("UPDATE faculty SET expertise=? WHERE id=?",
                      (",".join(sorted(can_cover[code])), fid))

        for cls, day, per, sub, tea, batch, typ in timetable:
            c.execute("""INSERT INTO timetable(day,period,class_name,subject,subject_code,room,
                         batch,slot_type,faculty_id) VALUES(?,?,?,?,?,?,?,?,?)""",
                      (day, int(per), cls, sub_name[sub], sub, room[cls], text(batch),
                       str(typ).lower(), ids.get(tea)))

    print(f"Imported: {len(teachers)} teachers, {len(subjects)} subjects, {len(expertise)} expertise rows, "
          f"{len(periods)} periods, {len(classes)} classes, {len(timetable)} timetable rows")
    if warnings:
        print(f"\n{len(warnings)} warning(s) - the data was imported, but check the workbook:")
        for w in warnings:
            print("  WARN:", w)


if __name__ == "__main__":
    main()
