from django.contrib import admin, messages
from django.contrib.auth.admin import GroupAdmin as BaseGroupAdmin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import Group, User
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html
from unfold.admin import ModelAdmin, TabularInline
from unfold.decorators import display
from unfold.forms import AdminPasswordChangeForm, UserChangeForm, UserCreationForm

from . import notion, sending, workflow
from .models import (Article, Client, Delivery, Edition, Recipient, Run,
                     UnmatchedNotionRow, next_send_at)

EDITION_LABELS = {
    "planning": "info",
    "drafting": "warning",
    "draft_failed": "danger",
    "awaiting_approval": "warning",
    "sending": "warning",
    "sent": "success",
    "partial": "danger",
}


def notion_link(url):
    return format_html('<a href="{}" target="_blank">open ↗</a>', url) if url else "-"


def label(text, variant):
    return render_to_string("unfold/helpers/label.html", {"text": text, "variant": variant})


# Users and groups, restyled to match
admin.site.unregister(User)
admin.site.unregister(Group)


@admin.register(User)
class UserAdmin(BaseUserAdmin, ModelAdmin):
    form, add_form, change_password_form = UserChangeForm, UserCreationForm, AdminPasswordChangeForm


@admin.register(Group)
class GroupAdmin(BaseGroupAdmin, ModelAdmin):
    pass


class RecipientInline(TabularInline):
    model = Recipient
    extra = 0


@admin.register(Client)
class ClientAdmin(ModelAdmin):
    list_display = ("name", "send_weekday", "send_time", "next_send", "active")
    inlines = [RecipientInline]

    @display(description="next send")
    def next_send(self, o):
        return timezone.localtime(next_send_at(o, timezone.now())).strftime("%a %b %-d, %H:%M")


class ReadOnly:
    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Article)
class ArticleAdmin(ReadOnly, ModelAdmin):
    list_display = ("title", "client", "status", "published", "source", "link_", "notion")
    list_filter = ("client", "notion_status", "category", "missing_in_notion")
    search_fields = ("title", "source", "summary")

    @display(description="status", ordering="notion_status",
             label={"New": "info", "Reviewed": "warning", "Shared": "success"})
    def status(self, o):
        return o.notion_status

    @display(description="link")
    def link_(self, o):
        return format_html('<a href="{}" target="_blank">{}</a>', o.link, o.source or "link") if o.link else "-"

    @display(description="notion")
    def notion(self, o):
        return notion_link(o.notion_url)


class DeliveryInline(TabularInline):
    model = Delivery
    extra = 0
    can_delete = False
    fields = readonly_fields = ("recipient", "status", "opened", "clicked")

    def has_add_permission(self, request, obj=None):
        return False

    @display(boolean=True)
    def opened(self, o):
        return o.event_set.filter(type="open").exists()

    @display(boolean=True)
    def clicked(self, o):
        return o.event_set.filter(type="click").exists()


@admin.register(Edition)
class EditionAdmin(ModelAdmin):
    list_display = ("title", "client", "send_at", "status_", "notion_status", "notion")
    list_filter = ("client", "status", "missing_in_notion")
    search_fields = ("title", "subject", "theme")
    inlines = [DeliveryInline]
    fields = ("client", "title", "subject", "theme", "intro", "signoff", "notion_status", "status", "send_at", "sent_at", "notion_url")
    change_form_before_template = "admin/edition_workflow.html"  # the dashboard's checklist card, inside the form

    def change_view(self, request, object_id, form_url="", extra_context=None):
        e = self.get_object(request, object_id)
        extra_context = {**(extra_context or {}), "cl": workflow.card(e) if e else None}
        return super().change_view(request, object_id, form_url, extra_context)

    @display(description="status", ordering="status", label=EDITION_LABELS)
    def status_(self, o):
        return o.status, o.get_status_display()

    @display(description="notion")
    def notion(self, o):
        return notion_link(o.notion_url)

    def get_readonly_fields(self, request, obj=None):
        ro = [f for f in self.fields if f != "send_at"]
        if obj and obj.status not in ("planning", "drafting", "awaiting_approval"):
            ro.append("send_at")
        return ro

    def has_add_permission(self, request):
        return False

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if "send_at" in form.changed_data and obj.notion_page_id:
            try:
                notion.update_page(obj.notion_page_id, {"Send at": notion.date_prop(obj.send_at)})
            except Exception as e:
                self.message_user(request, f"Send at saved here but not in Notion: {e}", messages.WARNING)

    @admin.action(description="Retry failed deliveries")
    def retry_failed_deliveries(self, request, queryset):
        blocked = sending.send_blocked()
        if blocked:
            self.message_user(request, f"Nothing retried: {blocked}", messages.WARNING)
            return
        n = sum(sending.retry_failed(e) for e in queryset)
        self.message_user(request, f"{n} failed deliveries resent")

    actions = ["retry_failed_deliveries"]


class RecipientDeliveryInline(TabularInline):
    model = Delivery
    extra = 0
    can_delete = False
    fields = readonly_fields = ("edition", "status", "sent_at")

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Recipient)
class RecipientAdmin(ModelAdmin):
    """Recipients with deliveries can't be deleted (send history); untick active instead."""
    list_display = ("email", "name", "client", "active")
    list_filter = ("client", "active")
    search_fields = ("email", "name")
    inlines = [RecipientDeliveryInline]


@admin.register(Delivery)
class DeliveryAdmin(ReadOnly, ModelAdmin):  # a pending flipped to failed would be resent
    list_display = ("edition", "recipient", "status", "sent_at")
    list_filter = ("status",)

    def get_queryset(self, request):
        return super().get_queryset(request).filter(status="pending")


def run_result(r):
    if r.finished is None:
        return "running", "Running"
    if r.output.startswith("skipped"):
        return "skipped", "Skipped"
    return ("ok", "OK") if r.exit_code == 0 else ("failed", f"Failed ({r.exit_code})")


RUN_LABELS = {"running": "warning", "skipped": "info", "ok": "success", "failed": "danger"}


@admin.register(Run)
class RunAdmin(ReadOnly, ModelAdmin):
    list_display = ("kind", "client", "started", "finished", "result")
    list_filter = ("kind", "client", "exit_code")
    fields = readonly_fields = ("kind", "client", "started", "finished", "exit_code", "output")

    @display(description="result", label=RUN_LABELS)
    def result(self, o):
        return run_result(o)


@admin.register(UnmatchedNotionRow)
class UnmatchedNotionRowAdmin(ReadOnly, ModelAdmin):
    list_display = ("title", "notion", "seen_at")

    @display(description="notion")
    def notion(self, o):
        return notion_link(o.notion_url)


def _ago(dt):
    return timezone.localtime(dt).strftime("%b %-d, %H:%M") if dt else "-"


def _run_cell(run):
    if not run:
        return "-"
    key, text = run_result(run)
    url = reverse("admin:newsletter_run_change", args=[run.pk])
    return format_html('<a href="{}">{}</a> <span class="text-subtle">{}</span>', url, label(text, RUN_LABELS[key]), _ago(run.finished or run.started))


def _filled(v):
    return label("Filled", "success") if v.strip() else label("Empty", "info")


def dashboard_callback(request, context):
    """One row per active client: what this month's issue needs from Matt."""
    now = timezone.now()
    last_collect = Run.objects.filter(kind="collect").order_by("-started").first()
    rows, checklists = [], []
    for c in Client.objects.filter(active=True).order_by("name"):
        e = workflow.dashboard_edition(c, now)
        send = e.send_at if e else next_send_at(c, now)
        if e and workflow.in_window(e, now):
            checklists.append(workflow.card(e, now))
        reviewed = c.article_set.filter(notion_status="Reviewed", missing_in_notion=False).count()
        if e:
            issue = format_html("{} {}", label(e.get_status_display(), EDITION_LABELS.get(e.status, "info")), notion_link(e.notion_url))
            theme, intro = _filled(e.theme), _filled(e.intro)
        else:
            issue, theme, intro = "-", "-", "-"
        rows.append([
            format_html('<a href="{}">{}</a>', reverse("admin:newsletter_client_change", args=[c.pk]), c.name),
            timezone.localtime(send).strftime("%a %b %-d, %H:%M"),
            issue, theme, intro, reviewed,
            _run_cell(Run.objects.filter(kind="draft", client=c).order_by("-started").first()),
        ])
    context["clients_table"] = {
        "headers": ["Client", "Next send", "Issue", "Theme", "Intro", "Reviewed", "Last draft"],
        "rows": rows,
    }
    context["checklists"] = checklists
    context["last_collect"] = _run_cell(last_collect)
    return context
