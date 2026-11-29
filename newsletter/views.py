import logging

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from . import sending, sync, tasks, workflow
from .models import Edition

logger = logging.getLogger(__name__)


def _draft_now(e):
    sync.sync_articles(e.client)  # ticked in Notion a minute ago counts
    if not e.client.article_set.filter(notion_status="Reviewed", missing_in_notion=False).exists():
        raise ValueError("no Reviewed articles in Notion yet: mark the ones you want Reviewed, then Draft now")
    if e.status == "planning":  # an empty page for the draft, even after a reset that failed halfway
        workflow.reset(e, "Reviewed")
    tasks.draft_edition_task(e.pk)
    return "Drafting in the background: refresh in a few minutes."


def _send_test(e):
    sending.send_test(e)
    return "Test sent. Check your inbox, then Mark test good."


def _mark_good(e):
    workflow.mark_good(e)
    return "Test marked good. Approve it in Notion."


def _redraft(e):
    workflow.reset(e, "Reviewed")
    tasks.draft_edition_task(e.pk)
    return "Letter cleared, same articles. Redrafting in the background."


def _repick(e):
    workflow.reset(e, "New")
    return "Letter cleared and this edition's articles set back to New. Pick again in Notion, then Draft now."


ACTIONS = {"draft_now": _draft_now, "send_test": _send_test, "mark_good": _mark_good,
           "redraft": _redraft, "repick": _repick}


def _back(request):
    """To the page the button was on (dashboard or Edition page)."""
    ref = request.META.get("HTTP_REFERER", "")
    ok = url_has_allowed_host_and_scheme(ref, {request.get_host()}, require_https=request.is_secure())
    return redirect(ref if ok else "admin:index")


@staff_member_required
@require_POST
def edition_action(request, pk, action):
    if action not in ACTIONS:
        raise Http404
    e = get_object_or_404(Edition.objects.select_related("client"), pk=pk)
    if not workflow.actions(e).get(action):
        messages.warning(request, f"{e.client}: that isn't available right now ({e.get_status_display()}).")
        return _back(request)
    try:
        messages.success(request, f"{e.client}: {ACTIONS[action](e)}")
    except ValueError as ex:
        messages.error(request, f"{e.client}: {ex}")
    except Exception as ex:  # Notion or Postmark down: say so, the claim already made it unsendable
        logger.exception("%s failed for edition %s", action, e.pk)
        messages.error(request, f"{e.client}: {action} failed ({type(ex).__name__}: {ex}). Try again.")
    return _back(request)
