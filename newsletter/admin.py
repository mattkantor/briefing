from django.contrib import admin, messages
from django.utils.html import format_html

from . import notion, sending
from .models import (Article, Client, Delivery, Edition, Event, Recipient,
                     UnmatchedNotionRow)


class RecipientInline(admin.TabularInline):
    model = Recipient
    extra = 0


@admin.register(Client)
class ClientAdmin(admin.ModelAdmin):
    list_display = ("name", "send_weekday", "send_time", "active")
    inlines = [RecipientInline]


class ReadOnly:
    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Article)
class ArticleAdmin(ReadOnly, admin.ModelAdmin):
    list_display = ("title", "client", "notion_status", "missing_in_notion", "link_", "notion_link")
    list_filter = ("client", "notion_status", "missing_in_notion")

    @admin.display(description="link")
    def link_(self, o):
        return format_html('<a href="{}" target="_blank">{}</a>', o.link, o.link) if o.link else ""

    @admin.display(description="notion")
    def notion_link(self, o):
        return format_html('<a href="{}" target="_blank">open</a>', o.notion_url) if o.notion_url else ""


class DeliveryInline(admin.TabularInline):
    model = Delivery
    extra = 0
    can_delete = False
    fields = readonly_fields = ("recipient", "status", "opened", "clicked")

    def has_add_permission(self, request, obj=None):
        return False

    @admin.display(boolean=True)
    def opened(self, o):
        return o.event_set.filter(type="open").exists()

    @admin.display(boolean=True)
    def clicked(self, o):
        return o.event_set.filter(type="click").exists()


@admin.register(Edition)
class EditionAdmin(admin.ModelAdmin):
    list_display = ("title", "client", "send_at", "status", "notion_status")
    inlines = [DeliveryInline]
    fields = ("client", "title", "subject", "notion_status", "status", "send_at", "sent_at", "notion_url")

    def get_readonly_fields(self, request, obj=None):
        ro = [f for f in self.fields if f != "send_at"]
        if obj and obj.status not in ("drafting", "awaiting_approval"):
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


class RecipientDeliveryInline(admin.TabularInline):
    model = Delivery
    extra = 0
    can_delete = False
    fields = readonly_fields = ("edition", "status", "sent_at")

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Recipient)
class RecipientAdmin(admin.ModelAdmin):
    """Recipients with deliveries can't be deleted (send history); untick active instead."""
    list_display = ("email", "name", "client", "active")
    list_filter = ("client", "active")
    inlines = [RecipientDeliveryInline]


@admin.register(Delivery)
class DeliveryAdmin(ReadOnly, admin.ModelAdmin):  # a pending flipped to failed would be resent
    list_display = ("edition", "recipient", "status", "sent_at")
    list_filter = ("status",)

    def get_queryset(self, request):
        return super().get_queryset(request).filter(status="pending")


@admin.register(UnmatchedNotionRow)
class UnmatchedNotionRowAdmin(ReadOnly, admin.ModelAdmin):
    list_display = ("title", "notion_url", "seen_at")
