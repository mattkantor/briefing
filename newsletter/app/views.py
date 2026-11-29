"""The newsletter app: one client at a time, within a month. Staff only; the admin stays for users and setup."""
from datetime import date, timedelta

from django import forms
from django.contrib.admin.views.decorators import staff_member_required
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .. import workflow
from ..models import Client, Delivery, Edition, Recipient, Run, next_send_at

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


def next_label(e):
    if not e:
        return "Start this issue"
    if e.status in SENT:
        return "Sent"
    nxt = next((s for s in workflow.steps(e) if s.get("next")), None)
    return nxt["label"] if nxt else "Done"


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

class ClientForm(Styled, forms.ModelForm):
    class Meta:
        model = Client
        fields = ["name", "send_weekday", "send_time", "notion_page_id", "articles_db_id", "notion_option", "active"]
        labels = {"notion_page_id": "Notion client page id", "articles_db_id": "Notion articles database id",
                  "notion_option": "Notion option name"}
        widgets = {"send_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M")}


@staff_member_required
def client_new(request):
    form = ClientForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        c = form.save()
        return redirect("app:client_settings", c.pk)
    return render(request, "app/client_settings.html", frame(request, form=form, tab="settings", new=True))


@staff_member_required
def client_settings(request, pk):
    c = get_object_or_404(Client, pk=pk)
    form = ClientForm(request.POST or None, instance=c)
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect("app:client_settings", c.pk)
    return render(request, "app/client_settings.html", frame(request, client=c, form=form, tab="settings"))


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


# --- the issue page (Task 7 fills it in) ---

@staff_member_required
def issue(request, month, pk):
    m = parse_month(month)
    c = get_object_or_404(Client, pk=pk)
    e = workflow.issue(c, m)
    return render(request, "app/issue.html", frame(request, month=m, client=c, e=e, tab="issue"))
