"""The newsletter app: one client at a time, within a month. Staff only; the admin stays for users and setup."""
import logging
from datetime import date, datetime, time, timedelta

from django import forms
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required as _staff
from django.db.models import Count, Q
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_POST

from .. import emailhtml, harness, notion, postmark, profile, sending, sync, tasks, workflow
from ..models import Article, Client, Delivery, Edition, Recipient, Run, next_send_at

logger = logging.getLogger(__name__)


def staff_member_required(view):
    return _staff(view, login_url="app:login")

SENT = ("sent", "partial")


def parse_month(s):
    try:
        y, m = s.split("-")
        return date(int(y), int(m), 1)
    except (ValueError, AttributeError):
        raise Http404("bad month")


def mstr(d):
    return f"{d:%Y-%m}"


def current_month(now=None):
    """The month of the next send (the issue being worked on), else this month."""
    now = now or timezone.now()
    sends = [next_send_at(c, now) for c in Client.objects.filter(active=True)]
    return timezone.localtime(min(sends)).date().replace(day=1) if sends else timezone.localdate(now).replace(day=1)


TODO = {"articles": "Pick articles", "recipients": "Add recipients", "draft": "Draft the letter", "test": "Send a test",
        "test_ok": "Check the test", "approved": "Approve", "sent": "Waiting to send"}
FAILED = {"draft": "Draft failed", "sent": "Not sent"}


def next_label(e):
    """What to do next for this client, in the sidebar."""
    if not e:
        return "Start this issue"
    if e.status in SENT:
        return "Sent"
    if e.status == "drafting":
        return "Drafting…"
    nxt = next((s for s in workflow.steps(e) if s.get("next")), None)
    if not nxt:
        return "Done"
    return (FAILED if nxt["state"] == "failed" else TODO).get(nxt["key"], nxt["label"])


def frame(request, month=None, client=None, **ctx):
    """Context every page shares: the month picker and the client sidebar with each client's next step."""
    if month is None:
        month = parse_month(request.GET["month"]) if request.GET.get("month") else current_month()
    side = []
    for c in Client.objects.filter(active=True).order_by("name"):
        e = workflow.issue(c, month)
        side.append({"client": c, "label": next_label(e), "done": bool(e and e.status in SENT),
                     "url": reverse("app:issue", args=[mstr(month), c.pk])})
    months = workflow.months()
    if month not in months:
        months = sorted({*months, month})
    return {"month": month, "month_s": mstr(month), "months": [(mstr(m), f"{m:%b %Y}") for m in months],
            "sidebar": side, "client": client, **ctx}


@staff_member_required
def home(request):
    month = current_month()
    clients = list(Client.objects.filter(active=True).order_by("name"))
    if not clients:
        return redirect("app:client_new")
    first = next((c for c in clients if next_label(workflow.issue(c, month)) not in ("Sent", "Done")), clients[0])
    return redirect("app:issue", mstr(month), first.pk)


class Styled:
    """Give every widget the app's input style (checkboxes keep the browser's)."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        for f in self.fields.values():
            if not isinstance(f.widget, forms.CheckboxInput):
                f.widget.attrs.setdefault("class", "input")


# --- clients ---

PROFILE_HINT = """- Industry: …
- Reader: …
- What the client does: …
- Their clients: …
- Angle: …
- Topics: 4 to 6 news topics, comma-separated (become the Notion Categories)
- Journals: site1.com, site2.com (at most 20)
- Blocked domains: none yet"""


class ClientForm(Styled, forms.ModelForm):
    class Meta:
        model = Client
        fields = ["name", "profile", "email_domains", "send_weekday", "send_time", "notion_page_id", "articles_db_id", "active"]
        labels = {"notion_page_id": "Notion client page id", "articles_db_id": "Notion articles database id"}
        widgets = {"send_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
                   "profile": forms.Textarea(attrs={"rows": 14, "placeholder": PROFILE_HINT})}


def _sync_notion(request, form):
    """One way, app to Notion. A client without a page gets one under NewsBot (with its Profile); a Topics line
    creates the articles database, or adds new topics to its Categories. Collect and the Grok bot read the page."""
    c = form.instance
    done, step = [], "create its Notion page"
    try:
        if not c.notion_page_id:
            c.notion_page_id = profile.create_page(c)
            c.save(update_fields=["notion_page_id"])
            done.append("created its Notion page")
        elif c.profile or "profile" in form.changed_data:  # every save with a profile copies it, so "save again" retries
            step = "copy the profile to Notion"
            profile.push(c)
            done.append("copied the profile to Notion")
        topics = profile.topics(c.profile)
        if topics and not c.articles_db_id:
            step = "create the articles database"
            c.articles_db_id = profile.create_articles_db(c, topics)
            c.save(update_fields=["articles_db_id"])
            tasks.collect_client_task(c.pk)
            done.append("created the articles database (collecting its first articles now, about 10 minutes)")
        elif topics:
            step = "add the topics to the Notion categories"
            profile.add_topics(c, topics)
    except Exception as err:
        logger.exception("Notion step failed: %s", step)
        messages.error(request, f"Saved here, but couldn't {step} ({err}). Save again to retry.")
        return
    if done:
        messages.success(request, "Saved; " + " and ".join(done) + ".")


@staff_member_required
def client_new(request):
    form = ClientForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        c = form.save()
        _sync_notion(request, form)
        return redirect("app:client_settings", c.pk)
    return render(request, "app/client_settings.html", frame(request, form=form, tab="settings", new=True))


@staff_member_required
def client_settings(request, pk):
    c = get_object_or_404(Client, pk=pk)
    form = ClientForm(request.POST or None, instance=c)
    if request.method == "POST" and form.is_valid():
        form.save()
        _sync_notion(request, form)
        return redirect("app:client_settings", c.pk)
    return render(request, "app/client_settings.html", frame(request, client=c, form=form, tab="settings",
                                                              profile_box=_profile_box(request, c).content.decode(),
                                                              last_collect=c.run_set.filter(kind="collect").order_by("-started").first()))


def _profile_box(request, c, since=None):
    """The Research profile box: a suggestion to use, a run in progress, a failure, or the button."""
    run = c.run_set.filter(kind="profile").order_by("-started").first()
    state = "idle"
    if c.profile_suggestion:
        state = "suggestion"
    elif run and run.finished is None:
        state = "running"
    elif since and not (run and run.started.timestamp() >= since):
        state = "running"  # queued; the worker hasn't picked it up yet
    elif run and run.exit_code not in (0, None):
        state = "failed"
    elif since:
        state = "empty"  # finished fine but nothing came back
    return render(request, "app/profile_box.html", {"client": c, "state": state, "run": run, "since": since})


@staff_member_required
def profile_box(request, pk):
    c = get_object_or_404(Client, pk=pk)
    since = request.GET.get("since")
    return _profile_box(request, c, float(since) if since else None)


@staff_member_required
@require_POST
def profile_research(request, pk):
    c = get_object_or_404(Client, pk=pk)
    Client.objects.filter(pk=pk).update(profile_suggestion="")
    c.profile_suggestion = ""
    since = timezone.now().timestamp() - 1
    tasks.research_profile_task(c.pk, request.POST.get("profile", ""))
    return _profile_box(request, c, since)


@staff_member_required
@require_POST
def profile_discard(request, pk):
    c = get_object_or_404(Client, pk=pk)
    Client.objects.filter(pk=pk).update(profile_suggestion="")
    c.profile_suggestion = ""
    return _profile_box(request, c)


@staff_member_required
@require_POST
def collect_now(request, pk):
    c = get_object_or_404(Client, pk=pk)
    if not c.articles_db_id:
        messages.error(request, "This client has no articles database yet. Add a Topics line to the profile and save.")
    else:
        tasks.collect_client_task(c.pk)
        messages.success(request, f"Collecting articles for {c.name}. It takes about 10 minutes; new ones show in the issue's Articles tab.")
    return redirect("app:client_settings", c.pk)


# --- recipients ---

class RecipientForm(Styled, forms.ModelForm):
    class Meta:
        model = Recipient
        fields = ["name", "email", "reader_notes", "active"]
        widgets = {"reader_notes": forms.Textarea(attrs={"rows": 2})}

    def clean_email(self):
        # the (client, email) constraint isn't checked by the form: client isn't one of its fields
        email = self.cleaned_data["email"].strip().lower()
        dup = Recipient.objects.filter(client=self.instance.client, email__iexact=email).exclude(pk=self.instance.pk)
        if dup.exists():
            raise forms.ValidationError("This client already has that recipient.")
        return email


def _recipients(c):
    return c.recipient_set.annotate(n=Count("delivery")).order_by("-active", "email")


@staff_member_required
def recipients(request, pk):
    c = get_object_or_404(Client, pk=pk)
    form = RecipientForm(request.POST or None, instance=Recipient(client=c), initial={"active": True})
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect("app:recipients", c.pk)
    return render(request, "app/recipients.html", frame(request, client=c, form=form, rows=_recipients(c), tab="recipients"))


@staff_member_required
@require_POST
def recipient_edit(request, pk):
    r = get_object_or_404(Recipient, pk=pk)
    form = RecipientForm(request.POST, instance=r)
    if form.is_valid():
        form.save()
        r = _recipients(r.client).get(pk=r.pk)
    return render(request, "app/recipient_row.html", {"r": r, "form": form, "saved": form.is_valid()})


# --- past editions ---

def _counts(qs):
    return qs.annotate(
        delivered=Count("delivery", filter=Q(delivery__status="sent"), distinct=True),
        failed=Count("delivery", filter=~Q(delivery__status="sent"), distinct=True),
        opened=Count("delivery", filter=Q(delivery__event__type="open"), distinct=True),
        clicked=Count("delivery", filter=Q(delivery__event__type="click"), distinct=True),
        bounced=Count("delivery", filter=Q(delivery__event__type="bounce"), distinct=True),
    )


@staff_member_required
def past(request, pk):
    c = get_object_or_404(Client, pk=pk)
    now = timezone.now()
    eds = _counts(Edition.objects.filter(client=c, missing_in_notion=False).filter(
        Q(status__in=SENT) | Q(send_at__lt=now))).order_by("-send_at")
    return render(request, "app/past.html", frame(request, client=c, editions=eds, tab="past"))


@staff_member_required
def edition_detail(request, pk):
    e = get_object_or_404(_counts(Edition.objects.select_related("client")), pk=pk)
    rows = (Delivery.objects.filter(edition=e).select_related("recipient")
            .annotate(opens=Count("event", filter=Q(event__type="open")),
                      clicks=Count("event", filter=Q(event__type="click")),
                      bounces=Count("event", filter=Q(event__type="bounce")))
            .order_by("recipient__email"))
    month = timezone.localtime(e.send_at).date().replace(day=1)
    return render(request, "app/past_edition.html", frame(request, month=month, client=e.client, e=e, rows=rows, tab="past"))


# --- activity ---

@staff_member_required
def activity(request):
    since = timezone.now() - timedelta(days=30)
    runs = Run.objects.select_related("client").order_by("-started")[:60]
    problems = (Delivery.objects.filter(Q(status="failed") | Q(event__type="bounce"), edition__sent_at__gte=since)
                .select_related("recipient", "edition__client").distinct().order_by("-edition__sent_at")[:50])
    return render(request, "app/activity.html", frame(request, runs=runs, problems=problems))


# --- the issue page ---

ACTION_TEXT = {
    "draft_now": "Drafting in the background. The letter appears here when it's done.",
    "redraft": "Letter cleared, same articles. Redrafting in the background.",
    "repick": "Letter cleared and this issue's articles set back to New. Tick new ones, then Draft now.",
    "send_test": "Test sent to your inbox. Check it, then Mark test good.",
    "mark_good": "Test marked good.",
    "approve": "Approved. It goes out at the send time.",
    "unapprove": "Unapproved. Nothing will send until you approve again.",
}
REFRESH = {"draft_now", "redraft", "repick"}
TOOLBAR = [
    ("bold", "<b>B</b>", "Bold"), ("italic", "<i>I</i>", "Italic"), ("link", "Link", "Link"), ("|", "", ""),
    ("h2", "H2", "Heading"), ("h3", "H3", "Subheading"), ("bullet", "• List", "Bulleted list"),
    ("ordered", "1. List", "Numbered list"), ("quote", "Quote", "Quote"), ("callout", "Callout", "Callout box"),
    ("image", "Image", "Image from a link"), ("|", "", ""), ("undo", "Undo", "Undo"), ("redo", "Redo", "Redo"),
]  # the letter changes: reload the editor


def _month_start(month):
    return timezone.make_aware(datetime.combine(month, time(0))) - timedelta(minutes=1)


@staff_member_required
def issue(request, month, pk):
    m = parse_month(month)
    c = get_object_or_404(Client, pk=pk)
    e = workflow.issue(c, m)
    ctx = frame(request, month=m, client=c, e=e, tab="issue", toolbar=TOOLBAR)
    if e:
        ctx.update(_rail(e), locked=e.status in workflow.LOCKED,
                   send_at_local=timezone.localtime(e.send_at).strftime("%Y-%m-%dT%H:%M"),
                   send_at_editable=e.status not in ("sending", "sent", "partial"))
    else:
        ctx["first_send"] = next_send_at(c, _month_start(m))
    return render(request, "app/issue.html", ctx)


@staff_member_required
@require_POST
def start(request, month, pk):
    m = parse_month(month)
    c = get_object_or_404(Client, pk=pk)
    send = next_send_at(c, _month_start(m))  # the first send weekday of that month
    if timezone.localtime(send).date().replace(day=1) != m:
        raise Http404("no send that month")
    harness.edition_for(c, send)
    return redirect("app:issue", month, c.pk)


def _rail(e, **extra):
    e = Edition.objects.select_related("client").get(pk=e.pk)
    return {"e": e, "steps": workflow.steps(e), "a": workflow.actions(e), "has_body": bool(e.body.strip()), **extra}


def _checklist(request, e, **extra):
    return render(request, "app/checklist.html", _rail(e, **extra))


@staff_member_required
@require_POST
def save(request, pk):
    e = get_object_or_404(Edition, pk=pk)
    loaded = request.POST.get("status")
    if loaded and loaded != e.status:  # e.g. a draft landed since the page loaded: don't overwrite it
        return JsonResponse({"error": "the letter changed since this page loaded: reload"}, status=409)
    try:
        workflow.save_letter(e, request.POST.get("body", ""), request.POST.get("subject", ""), request.POST.get("preview", ""))
    except ValueError as ex:
        return JsonResponse({"error": str(ex)}, status=409)
    e.refresh_from_db(fields=["status"])
    return JsonResponse({"saved": timezone.localtime().strftime("%H:%M:%S"), "status": e.status})


@staff_member_required
def checklist(request, pk):
    e = get_object_or_404(Edition, pk=pk)
    resp = _checklist(request, e)
    if request.GET.get("was") == "drafting" and e.status != "drafting":
        resp["HX-Refresh"] = "true"  # the draft finished: load the new letter
    return resp


def _draft_now(e):
    sync.sync_articles(e.client)  # ticked in Notion a minute ago counts
    if not e.client.article_set.filter(notion_status="Reviewed", missing_in_notion=False).exists():
        raise ValueError("no Reviewed articles yet: tick the ones you want in Articles, then Draft now")
    tasks.draft_edition_task(e.pk)


def _redraft(e):
    workflow.reset(e, "Reviewed")
    tasks.draft_edition_task(e.pk)


ACTIONS = {
    "draft_now": _draft_now,
    "redraft": _redraft,
    "repick": lambda e: workflow.reset(e, "New"),
    "send_test": sending.send_test,
    "mark_good": workflow.mark_good,
    "approve": workflow.approve,
    "unapprove": workflow.unapprove,
}


@staff_member_required
@require_POST
def action(request, pk, name):
    if name not in ACTIONS:
        raise Http404
    e = get_object_or_404(Edition.objects.select_related("client"), pk=pk)
    if not workflow.actions(e).get(name):
        return _checklist(request, e, error=f"That isn't available right now (the issue is {e.get_status_display().lower()}).")
    try:
        ACTIONS[name](e)
    except ValueError as ex:
        return _checklist(request, e, error=str(ex))
    except Exception as ex:  # Notion or Postmark down
        logger.exception("%s failed for edition %s", name, e.pk)
        return _checklist(request, e, error=f"That didn't work ({type(ex).__name__}: {ex}). Try again.")
    resp = _checklist(request, e, note=ACTION_TEXT[name])
    if name in REFRESH:
        resp["HX-Refresh"] = "true"
    return resp


@staff_member_required
@require_POST
def fields(request, pk):
    e = get_object_or_404(Edition, pk=pk)
    upd = {k: request.POST.get(k, "").strip() for k in ("theme", "intro", "signoff")}
    error = ""
    raw = request.POST.get("send_at", "")
    if raw:
        try:
            when = timezone.make_aware(datetime.strptime(raw, "%Y-%m-%dT%H:%M"))
        except ValueError:
            when, error = None, "That send time isn't a date and time."
        if when and when != e.send_at:
            if e.status in ("sending", "sent", "partial"):
                error = "The send time can't change once sending has started."
            else:
                upd["send_at"] = when
    Edition.objects.filter(pk=e.pk).update(**upd)
    return _checklist(request, e, error=error, note="" if error else "Saved.")


ARTICLE_DAYS = 35  # same window as the theme ideas
ARTICLE_GROUPS = [("letter", "In the letter"), ("high", "High value"), ("medium", "Medium value"),
                  ("low", "Low value"), ("none", "Not rated yet"), ("used", "Already used")]


def _articles(client, e=None):
    """With an issue: recent articles to pick for its letter. Without: every article, to read and note (no picking)."""
    try:
        sync.sync_articles(client)
        error = ""
    except Exception as ex:
        logger.exception("article sync failed for client %s", client.pk)
        error = f"Couldn't refresh from Notion ({type(ex).__name__}); showing the last copy."
    linked = set(emailhtml.links(e.body)) if e else set()
    rows = client.article_set.filter(missing_in_notion=False)
    if e:
        since = timezone.localdate() - timedelta(days=ARTICLE_DAYS)
        rows = rows.filter(Q(link__in=linked) | Q(notion_status="Reviewed") | Q(notion_status="New", published__gte=since)
                           | Q(notion_status="Shared", published__gte=since))
    groups = {k: [] for k, _ in ARTICLE_GROUPS}
    for a in rows.order_by("-published", "-id"):  # newest first within each group
        if a.link in linked:
            groups["letter"].append(a)
        elif e and a.notion_status == "Shared":
            groups["used"].append(a)
        else:
            groups[a.impact_level or "none"].append(a)
    groups = [(k, label, groups[k]) for k, label in ARTICLE_GROUPS if groups[k]]
    return {"e": e, "groups": groups, "linked": linked, "error": error, "pick": bool(e)}


@staff_member_required
def articles(request, pk):
    e = get_object_or_404(Edition.objects.select_related("client"), pk=pk)
    return render(request, "app/articles.html", _articles(e.client, e))


@staff_member_required
def reader(request, pk):
    """The Articles tab on a page of its own: the list on the left, one article's analysis at reading size on the right."""
    e = get_object_or_404(Edition.objects.select_related("client"), pk=pk)
    m = timezone.localtime(e.send_at).date().replace(day=1)
    return render(request, "app/reader.html", frame(request, month=m, client=e.client, tab="issue", reading=True, **_articles(e.client, e)))


@staff_member_required
@require_POST
def tick(request, pk):
    a = get_object_or_404(Article, pk=pk)
    error = ""
    if a.notion_status == "Shared":
        error = "Already used in a sent letter."
    else:
        to = "New" if a.notion_status == "Reviewed" else "Reviewed"
        try:
            notion.update_page(a.notion_page_id, {"Status": notion.select_prop(to)})
            Article.objects.filter(pk=a.pk).update(notion_status=to)
            a.notion_status = to
        except Exception as ex:
            logger.exception("tick failed for article %s", a.pk)
            error = f"Notion didn't save it ({type(ex).__name__}). Try again."
    return render(request, "app/article_row.html", {"a": a, "error": error, "linked": set(), "pick": True})


@staff_member_required
def library(request, pk):
    """Every article the client has, whether or not an issue is under way: read, and keep notes."""
    c = get_object_or_404(Client, pk=pk)
    return render(request, "app/reader.html", frame(request, client=c, tab="articles", **_articles(c)))


@staff_member_required
@require_POST
def article_notes(request, pk):
    Article.objects.filter(pk=pk).update(notes=request.POST.get("notes", "").strip())
    return HttpResponse(status=204)


@staff_member_required
@xframe_options_sameorigin  # shown in the issue page's Preview frame
def preview(request, pk):
    e = get_object_or_404(Edition.objects.select_related("client"), pk=pk)
    copy = sending.preview_copy(e)
    r = e.client.recipient_set.filter(active=True).order_by("id").first()
    model = sending.briefing_model(copy, (r.name.strip() or r.email) if r else "Reader")
    try:
        return HttpResponse(postmark.render_preview(model))
    except Exception as ex:
        logger.warning("preview fell back for edition %s: %s", e.pk, ex)
        return render(request, "app/preview_fallback.html", {"html": copy.html, "why": str(ex)})
