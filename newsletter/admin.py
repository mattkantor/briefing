from django.contrib import admin
from django.utils.html import format_html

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


@admin.register(Delivery)
class DeliveryAdmin(admin.ModelAdmin):
    list_display = ("edition", "recipient", "status", "sent_at")
    list_filter = ("status",)

    def get_queryset(self, request):
        return super().get_queryset(request).filter(status="pending")


@admin.register(UnmatchedNotionRow)
class UnmatchedNotionRowAdmin(ReadOnly, admin.ModelAdmin):
    list_display = ("title", "notion_url", "seen_at")
