"""Remove strings that aren't judge names from Maryland opinions."""

from typing import Any
lazy import argparse

from django.db import transaction

from cl.lib.command_utils import VerboseCommand, logger
from cl.search.models import OpinionCluster

# Both scrapers read the same kind of page. These are the strings that they
# have dropped since freelawproject/juriscraper#969.
COURTS = ("md", "mdctspecapp")
PER_CURIAM_STRINGS = ("PC Order", "Per Curiam")
NO_JUDGE_STRINGS = ("Order", *PER_CURIAM_STRINGS)


def clean_md_judges(fix: bool) -> int:
    """Empty ``judges`` where it holds one of the ``NO_JUDGE_STRINGS``.

    If the string says that the decision is per curiam, that is saved on the
    opinion, as the scrapers do now. Clusters with several opinions don't tell
    which of them is per curiam, so only ``judges`` is changed there.

    Args:
        fix: Whether to save the changes. Otherwise, only log them.

    Returns:
        The number of clusters cleaned, or that would be cleaned.
    """
    clusters = OpinionCluster.objects.filter(
        docket__court_id__in=COURTS, judges__in=NO_JUDGE_STRINGS
    )
    count = 0
    for cluster in clusters.iterator():
        logger.info(
            "%s cluster %s: %s",
            "Cleaning" if fix else "Would clean",
            cluster.pk,
            cluster.judges,
        )
        count += 1
        if not fix:
            continue

        per_curiam = cluster.judges in PER_CURIAM_STRINGS
        with transaction.atomic():
            cluster.judges = ""
            cluster.save(update_fields=["judges", "date_modified"])
            opinions = list(cluster.sub_opinions.all())
            if per_curiam and len(opinions) == 1:
                opinions[0].per_curiam = True
                opinions[0].save(update_fields=["per_curiam", "date_modified"])
    return count


class Command(VerboseCommand):
    """Report Maryland clusters without a judge name, cleaning them if requested."""

    help = (
        "Find Maryland opinions that have 'Order', 'PC Order' or 'Per "
        "Curiam' as their judge, and remove it."
    )

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        """Add the ``--fix`` flag."""
        parser.add_argument(
            "--fix",
            action="store_true",
            default=False,
            help="Clean the clusters. Without it, only report them.",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        """Find the clusters, cleaning them only with ``--fix``."""
        super().handle(*args, **options)
        count = clean_md_judges(options["fix"])
        logger.info(
            "%s %s clusters.",
            "Cleaned" if options["fix"] else "Would clean",
            count,
        )
