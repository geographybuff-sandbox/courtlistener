"""Settings for django-pghistory tracking and its events admin."""

import json
from typing import TYPE_CHECKING, cast

import pghistory
from django.apps import apps
from django.contrib import admin
from django.utils.html import format_html
from pghistory.admin.core import (
    BackFilter,
    EventModelFilter,
    LabelFilter,
    MethodFilter,
    ObjFilter,
)
from pghistory.config import admin_model
lazy from django.http import HttpRequest
lazy from django.utils.safestring import SafeString

if TYPE_CHECKING:
    # Not a lazy import: the star import of this module in the settings would
    # load these models before the apps are ready.
    from pghistory.models import Events, EventsQuerySet


class EventsAdminNoFilters(pghistory.admin.EventsAdmin):
    """Disable filters, except when looking at the events of a single object.

    In combination with `PGHISTORY_ADMIN_ALL_EVENTS = False`
    it causes the Events admin page to make no queries, except
    when looking at a single object's history, preventing
    useless DB hits
    """

    def get_list_filter(self, request):
        """Show filters only when viewing a single object's events."""
        filters = []
        if "obj" in request.GET:
            filters = [
                LabelFilter,
                EventModelFilter,
                MethodFilter,
                ObjFilter,
                BackFilter,
            ]

        return filters

    def get_list_display(self, request: HttpRequest) -> list[str]:
        """Show the indented diff in place of the raw one."""
        return [
            "indented_diff" if column == "pgh_diff" else column
            for column in super().get_list_display(request)
        ]

    @admin.display(description="pgh diff", ordering="pgh_diff")
    def indented_diff(self, obj: Events) -> SafeString | None:
        """Show the event's diff as indented JSON."""
        if not obj.pgh_diff:
            return None
        return format_html(
            '<pre style="white-space: pre-wrap; overflow-wrap: anywhere">{}</pre>',
            json.dumps(obj.pgh_diff, ensure_ascii=False, indent=4),
        )

    def get_queryset(self, request):
        """Get the events of the object named in the ``obj`` parameter, newest first, or no events."""
        # Run query only when we have a model name and object id in url. e.g.
        # obj=search.RECAPDocument:372557163
        if "obj" in request.GET and ":" in request.GET.get("obj", ""):
            model_name, obj_id = request.GET["obj"].split(":")
            model_class = apps.get_model(model_name)
            # Without an order, the admin sorts by pgh_slug. That is text, so
            # event 999 would be listed above the newer event 1000. Events of
            # one transaction share their date, so pgh_id breaks the tie.
            events = cast("EventsQuerySet", admin_model().objects.all())
            return events.tracks(model_class.objects.get(id=obj_id)).order_by(
                "-pgh_created_at", "-pgh_id"
            )

        # By default it won't perform any query
        return admin_model().objects.none()


# Default pghistory trackers for @pghistory.track()
PGHISTORY_DEFAULT_TRACKERS = (
    pghistory.UpdateEvent(
        condition=pghistory.AnyChange(exclude_auto=True), row=pghistory.Old
    ),
    pghistory.DeleteEvent(),
)

# Disable the page with all Pghistory events, this page
# will only be viewable with filters
PGHISTORY_ADMIN_ALL_EVENTS = False
PGHISTORY_ADMIN_CLASS = EventsAdminNoFilters
