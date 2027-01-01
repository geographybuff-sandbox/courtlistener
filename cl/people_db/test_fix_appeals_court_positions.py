import csv
import tempfile
from datetime import date
from pathlib import Path
from unittest import mock

from asgiref.sync import async_to_sync
from django.core.management import call_command

from cl.people_db.factories import PersonFactory, PositionFactory
from cl.people_db.lookup_utils import lookup_judge_by_last_name
from cl.people_db.management.commands import (
    fix_appeals_court_positions as command_module,
)
from cl.search.factories import CourtFactory
from cl.search.models import Court
from cl.tests.cases import TestCase
lazy from cl.people_db.models import Person, Position

CADC_NAME = "U.S. Court of Appeals for the District of Columbia Circuit"
DCD_NAME = "U.S. District Court for the District of Columbia"


class FixAppealsCourtPositionsTest(TestCase):
    """Are appeals court judges moved to the court that the FJC lists?"""

    @classmethod
    def setUpTestData(cls) -> None:
        cls.cadc = CourtFactory(
            id="cadc", jurisdiction=Court.FEDERAL_APPELLATE
        )
        cls.ca7 = CourtFactory(id="ca7", jurisdiction=Court.FEDERAL_APPELLATE)
        cls.dcd = CourtFactory(id="dcd", jurisdiction=Court.FEDERAL_DISTRICT)
        cls.com = CourtFactory(id="com", jurisdiction=Court.FEDERAL_SPECIAL)

    def make_judge(
        self, fjc_id: int, last_name: str, *positions: tuple[Court, date]
    ) -> tuple[Person, list[Position]]:
        """Make a judge with a position for each court and start date."""
        person = PersonFactory(name_last=last_name, fjc_id=fjc_id)
        return person, [
            PositionFactory(
                person=person,
                court=court,
                date_start=start,
                date_granularity_start="%Y-%m-%d",
            )
            for court, start in positions
        ]

    def run_command(
        self, *judges: tuple[int, list[tuple[str, str, str]]], fix: bool = True
    ) -> None:
        """Run the command on an FJC file.

        Args:
            judges: For each judge, the FJC ID and the appointments, each a
                court name, a commission date, and a recess appointment date.
            fix: Whether to pass ``--fix``.
        """
        columns = ("Court Name", "Commission Date", "Recess Appointment Date")
        rows = []
        for fjc_id, appointments in judges:
            row = {"jid": str(fjc_id)}
            for number in range(1, 7):
                values = ("", "", "")
                if number <= len(appointments):
                    values = appointments[number - 1]
                for column, value in zip(columns, values, strict=True):
                    row[f"{column} ({number})"] = value
            rows.append(row)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "judges.csv"
            with path.open("w", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=rows[0])
                writer.writeheader()
                writer.writerows(rows)
            args = ["--input-file", str(path)]
            if fix:
                args.append("--fix")
            call_command("fix_appeals_court_positions", *args)

    def assertCourts(self, positions: list[Position], *courts: str) -> None:
        """Check the courts of the positions in the database."""
        for position, court in zip(positions, courts, strict=True):
            position.refresh_from_db()
            self.assertEqual(position.court_id, court)

    def test_dc_circuit_judge_is_moved(self) -> None:
        """Is a D.C. Circuit judge moved, so that lookups find them there?"""
        person, positions = self.make_judge(
            820, "Garland", (self.dcd, date(1997, 3, 20))
        )
        lookup = async_to_sync(lookup_judge_by_last_name)
        self.assertIsNone(lookup("Garland", "cadc", date(2010, 1, 1)))

        self.run_command((820, [(CADC_NAME, "1997-03-20", "")]))

        self.assertCourts(positions, "cadc")
        self.assertEqual(lookup("Garland", "cadc", date(2010, 1, 1)), person)

    def test_report_changes_nothing(self) -> None:
        """Does the command leave the data alone without --fix?"""
        _, positions = self.make_judge(
            820, "Garland", (self.dcd, date(1997, 3, 20))
        )
        with mock.patch.object(command_module.logger, "info") as log:
            self.run_command((820, [(CADC_NAME, "1997-03-20", "")]), fix=False)
        self.assertEqual(log.call_args_list[0].args[-2:], ("dcd", "cadc"))
        self.assertCourts(positions, "dcd")

    def test_district_position_of_promoted_judge_stays(self) -> None:
        """Does a judge promoted from the district court keep that position?"""
        _, positions = self.make_judge(
            1,
            "Promoted",
            (self.dcd, date(1980, 1, 2)),
            (self.dcd, date(1990, 3, 4)),
        )
        self.run_command(
            (
                1,
                [
                    (DCD_NAME, "1980-01-02", ""),
                    (CADC_NAME, "1990-03-04", ""),
                ],
            )
        )
        self.assertCourts(positions, "dcd", "cadc")

    def test_recess_appointment_date(self) -> None:
        """Is the recess appointment date used if there's no commission?"""
        _, positions = self.make_judge(
            2, "Recess", (self.dcd, date(1949, 10, 21))
        )
        self.run_command((2, [(CADC_NAME, "", "1949-10-21")]))
        self.assertCourts(positions, "cadc")

    def test_second_court_on_the_same_date_stays(self) -> None:
        """Is a judge of two courts from the same date left alone?"""
        start = date(1911, 1, 31)
        _, positions = self.make_judge(
            3, "Mack", (self.com, start), (self.ca7, start)
        )
        appointments = [
            ("U.S. Commerce Court", "1911-01-31", ""),
            (
                "U.S. Court of Appeals for the Seventh Circuit",
                "1911-01-31",
                "",
            ),
        ]
        with mock.patch.object(command_module.logger, "warning") as log:
            self.run_command((3, appointments))
        log.assert_not_called()
        self.assertCourts(positions, "com", "ca7")

    def test_unclear_cases_are_only_logged(self) -> None:
        """Are positions left alone if it isn't clear which one is wrong?"""
        start = date(1990, 3, 4)
        _, duplicated = self.make_judge(
            4, "Duplicate", (self.dcd, start), (self.cadc, start)
        )
        _, two_courts = self.make_judge(5, "Two", (self.dcd, start))
        with mock.patch.object(command_module.logger, "warning") as log:
            self.run_command(
                (4, [(CADC_NAME, "1990-03-04", "")]),
                (
                    5,
                    [
                        (CADC_NAME, "1990-03-04", ""),
                        (DCD_NAME, "1990-03-04", ""),
                    ],
                ),
            )
        self.assertEqual(log.call_count, 2)
        self.assertCourts(duplicated, "dcd", "cadc")
        self.assertCourts(two_courts, "dcd")
