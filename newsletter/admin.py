from django.contrib import admin, messages
from django.contrib.auth.admin import GroupAdmin as BaseGroupAdmin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import Group, User
from django.utils import timezone
from django.utils.html import format_html
from unfold.admin import ModelAdmin, TabularInline
from unfold.decorators import display
from unfold.forms import AdminPasswordChangeForm, UserChangeForm, UserCreationForm

from . import sending
from .models import Article, Client, Delivery, Edition, Recipient, Run, next_send_at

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
    """Read-only: editions are written and sent in the app at /."""
    list_display = ("title", "client", "send_at", "status_", "approved_at", "sent_at")
    list_filter = ("client", "status", "missing_in_notion")
    search_fields = ("title", "subject", "theme")
    inlines = [DeliveryInline]
    fields = readonly_fields = ("client", "title", "subject", "preview_text", "status", "send_at", "approved_at",
                                "sent_at", "send_error", "theme", "intro", "signoff", "body")

    @display(description="status", ordering="status", label=EDITION_LABELS)
    def status_(self, o):
        return o.status, o.get_status_display()

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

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
