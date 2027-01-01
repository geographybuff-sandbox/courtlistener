"""Find and fix judges of U.S. courts of appeals who are filed under another court."""

import csv
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any
lazy import argparse

from cl.corpus_importer.court_regexes import match_court_string
from cl.lib.command_utils import VerboseCommand, logger
from cl.people_db.models import Position


def get_appointments(row: dict[str, str]) -> dict[date, set[str | None]]:
    """Collect the courts a judge was appointed to, by start date.

    Args:
        row: A row of the FJC file, with empty strings for missing values.

    Returns:
        The courts for each start date: the CourtListener ID of a U.S. court
        of appeals, or None for any other court.
    """
    appointments = defaultdict(set)
    for number in range(1, 7):
        court_name = row[f"Court Name ({number})"].strip()
        # Same start date as in add_positions_from_row
        start = (
            row[f"Commission Date ({number})"].strip()
            or row[f"Recess Appointment Date ({number})"].strip()
        )
        if not court_name or not start:
            continue
        court_id = None
        if court_name.startswith("U.S. Court of Appeals for the "):
            court_id = match_court_string(court_name, federal_appeals=True)
        appointments[date.fromisoformat(start)].add(court_id)
    return appointments


def find_and_fix_appeals_court_positions(input_file: Path, fix: bool) -> int:
    """Compare judge positions with the FJC's list of appeals court judges.

    A position is moved only if the FJC lists exactly one appointment of that
    judge on its start date, to a court of appeals where the judge has no
    position from that date. Other differences are logged, to check by hand.

    Args:
        input_file: Path of the FJC's judges.csv.
        fix: Whether to save the changes. Otherwise, only log them.

    Returns:
        The number of positions moved, or that would be moved.
    """
    positions_by_start = defaultdict(list)
    for position in Position.objects.filter(
        person__fjc_id__isnull=False,
        position_type=Position.JUDGE,
        date_start__isnull=False,
        court__isnull=False,
    ).select_related("person"):
        if person := position.person:
            key = (person.fjc_id, position.date_start)
            positions_by_start[key].append(position)

    with input_file.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    moved = 0
    for row in rows:
        for start, courts in get_appointments(row).items():
            if courts == {None}:
                continue
            positions = positions_by_start[int(row["jid"]), start]
            wrong = [p for p in positions if p.court_id not in courts]
            missing = courts - {p.court_id for p in positions} - {None}
            if not wrong or (None in courts and not missing):
                continue
            if len(courts) > 1 or len(wrong) > 1 or not missing:
                logger.warning(
                    "Check by hand: %s, positions %s from %s",
                    wrong[0].person,
                    [(p.pk, p.court_id) for p in positions],
                    start,
                )
                continue

            position, court_id = wrong[0], missing.pop()
            logger.info(
                "%s position %s of %s from %s: %s -> %s",
                "Moving" if fix else "Would move",
                position.pk,
                position.person,
                start,
                position.court_id,
                court_id,
            )
            moved += 1
            if fix:
                position.court_id = court_id
                position.save()
    return moved


class Command(VerboseCommand):
    """Report appeals court judges under the wrong court, fixing them if requested."""

    help = (
        "Find judges of U.S. courts of appeals who are filed under another "
        "court, by the Federal Judicial Center's list, and fix them."
    )

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        """Add the input file and ``--fix`` options."""
        parser.add_argument(
            "--input-file",
            type=Path,
            required=True,
            help="Path of the FJC's list of judges, downloaded from "
            "https://www.fjc.gov/sites/default/files/history/judges.csv",
        )
        parser.add_argument(
            "--fix",
            action="store_true",
            default=False,
            help="Move the positions. Without it, only report them.",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        """Find wrong courts, fixing them only with ``--fix``."""
        super().handle(*args, **options)
        count = find_and_fix_appeals_court_positions(
            options["input_file"], options["fix"]
        )
        logger.info(
            "%s %s positions.",
            "Moved" if options["fix"] else "Would move",
            count,
        )
