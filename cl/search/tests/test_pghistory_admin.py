from datetime import datetime, timedelta
from http import HTTPStatus

from django.apps import apps
from django.urls import reverse
from django.utils.timezone import make_aware
from lxml import html

from cl.search.factories import OpinionClusterWithParentsFactory
from cl.search.models import OpinionCluster
from cl.tests.cases import TestCase
from cl.users.factories import UserFactory


class ObjectHistoryAdminTest(TestCase):
    """The pghistory admin page with the history of a single object."""

    cluster: OpinionCluster

    @classmethod
    def setUpTestData(cls) -> None:
        cls.cluster = OpinionClusterWithParentsFactory.create(
            case_name="Name 0"
        )
        for i in range(1, 5):
            OpinionCluster.objects.filter(pk=cls.cluster.pk).update(
                case_name=f"Name {i} <i>é</i>"
            )

        # Number the events across a change in the count of digits, where
        # sorting the IDs as text goes wrong. The middle two share their date, as
        # events of the same transaction do.
        event_model = apps.get_model("search", "OpinionClusterEvent")
        events = event_model.objects.filter(pgh_obj_id=cls.cluster.pk)
        first_date = make_aware(datetime(2024, 11, 6))
        cls.event_ids = [999_999_998 + i for i in range(4)]
        days = [0, 1, 1, 2]
        for i, pgh_id in enumerate(
            events.order_by("pgh_id").values_list("pgh_id", flat=True)
        ):
            events.filter(pgh_id=pgh_id).update(
                pgh_id=cls.event_ids[i],
                pgh_created_at=first_date + timedelta(days=days[i]),
            )

    def setUp(self) -> None:
        super().setUp()
        self.client.force_login(
            UserFactory.create(is_staff=True, is_superuser=True)
        )
        self.response = self.client.get(
            reverse("admin:pghistory_events_changelist"),
            {
                "method": "tracks",
                "obj": f"search.OpinionCluster:{self.cluster.pk}",
            },
        )
        self.assertEqual(self.response.status_code, HTTPStatus.OK)

    def test_newest_events_come_first(self) -> None:
        """Are the events sorted from newest to oldest?"""
        self.assertEqual(
            [e.pgh_id for e in self.response.context["cl"].result_list],
            self.event_ids[::-1],
        )

    def test_diff_is_indented_and_escaped(self) -> None:
        """Is each diff shown as indented JSON, with its HTML escaped?"""
        cells = html.fromstring(self.response.content.decode()).xpath(
            "//td[contains(@class, 'diff')]"
        )
        self.assertEqual(
            [cell.text_content() for cell in cells],
            [
                '{\n    "case_name": [\n'
                '        "Name 2 <i>é</i>",\n'
                '        "Name 3 <i>é</i>"\n    ]\n}',
                '{\n    "case_name": [\n'
                '        "Name 1 <i>é</i>",\n'
                '        "Name 2 <i>é</i>"\n    ]\n}',
                '{\n    "case_name": [\n'
                '        "Name 0",\n'
                '        "Name 1 <i>é</i>"\n    ]\n}',
                # The oldest event has nothing to compare with.
                "-",
            ],
        )
