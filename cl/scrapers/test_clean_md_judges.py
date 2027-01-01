from unittest import mock

from django.core.management import call_command

from cl.search.factories import (
    CourtFactory,
    DocketFactory,
    OpinionClusterFactory,
    OpinionFactory,
)
from cl.search.models import OpinionCluster
from cl.tests.cases import TestCase
lazy from cl.search.models import Court


class CleanMdJudgesTest(TestCase):
    """Are strings that aren't judges removed from Maryland opinions?"""

    @classmethod
    def setUpTestData(cls) -> None:
        cls.md = CourtFactory(id="md", jurisdiction="S")
        cls.mdctspecapp = CourtFactory(id="mdctspecapp", jurisdiction="SA")
        cls.mass = CourtFactory(id="mass", jurisdiction="S")

    def make_cluster(
        self, court: Court, judges: str, opinions: int = 1
    ) -> OpinionCluster:
        """Make a cluster with the given judges and number of opinions."""
        cluster = OpinionClusterFactory(
            docket=DocketFactory(court=court), judges=judges
        )
        OpinionFactory.create_batch(
            opinions, cluster=cluster, per_curiam=False
        )
        return cluster

    def assertCluster(
        self, cluster: OpinionCluster, judges: str, per_curiam: bool
    ) -> None:
        """Check the judges and the per curiam flag in the database."""
        cluster.refresh_from_db()
        self.assertEqual(cluster.judges, judges)
        self.assertEqual(
            set(cluster.sub_opinions.values_list("per_curiam", flat=True)),
            {per_curiam},
        )

    def test_strings_are_removed(self) -> None:
        """Are the strings removed, and per curiam decisions marked?"""
        for court in (self.md, self.mdctspecapp):
            for judges, per_curiam in (
                ("Order", False),
                ("PC Order", True),
                ("Per Curiam", True),
            ):
                with self.subTest(court=court.pk, judges=judges):
                    cluster = self.make_cluster(court, judges)
                    call_command("clean_md_judges", "--fix")
                    self.assertCluster(cluster, "", per_curiam)

    def test_others_stay(self) -> None:
        """Are judge names and other courts left alone?"""
        name = self.make_cluster(self.md, "Orderly")
        other_court = self.make_cluster(self.mass, "Per Curiam")
        call_command("clean_md_judges", "--fix")
        self.assertCluster(name, "Orderly", False)
        self.assertCluster(other_court, "Per Curiam", False)

    def test_several_opinions_are_not_marked(self) -> None:
        """Is no opinion marked per curiam if the cluster has several?"""
        cluster = self.make_cluster(self.md, "Per Curiam", opinions=2)
        call_command("clean_md_judges", "--fix")
        self.assertCluster(cluster, "", False)

    def test_report_changes_nothing(self) -> None:
        """Does the command leave the data alone without --fix?"""
        cluster = self.make_cluster(self.md, "Per Curiam")
        call_command("clean_md_judges")
        self.assertCluster(cluster, "Per Curiam", False)

    def test_concurrent_changes_are_kept(self) -> None:
        """Is a change that is saved while the command runs kept?"""
        cluster = self.make_cluster(self.md, "Per Curiam")

        def update_citation_count(message: str, *args: object) -> None:
            # Only for the line about the cluster, which comes before its save.
            if "cluster %s" in message:
                OpinionCluster.objects.filter(pk=cluster.pk).update(
                    citation_count=99
                )

        with mock.patch(
            "cl.scrapers.management.commands.clean_md_judges.logger.info",
            side_effect=update_citation_count,
        ):
            call_command("clean_md_judges", "--fix")
        self.assertCluster(cluster, "", True)
        self.assertEqual(cluster.citation_count, 99)
