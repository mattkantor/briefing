from datetime import date, datetime, time, timedelta

from django.db import models
from django.utils import timezone


class Client(models.Model):
    name = models.CharField(max_length=200)
    notion_page_id = models.CharField(max_length=64, blank=True)
    articles_db_id = models.CharField(max_length=64, blank=True)
    WEEKDAYS = [(0, "Monday"), (1, "Tuesday"), (2, "Wednesday"), (3, "Thursday"), (4, "Friday"), (5, "Saturday"), (6, "Sunday")]
    send_weekday = models.IntegerField(default=1, choices=WEEKDAYS, help_text="Sends on the first one of each month")
    send_time = models.TimeField(default=time(9))
    active = models.BooleanField(default=True)
    profile = models.TextField(blank=True, help_text="Who the client is, for Claude and the Grok bot. Copied to the client's Notion page on save.")
    email_domains = models.CharField(max_length=500, blank=True,
                                     help_text="Comma-separated, e.g. acme.com. People with these addresses can sign in and join this letter.")
    profile_suggestion = models.TextField(blank=True, help_text="From Research profile; not used until you put it in the profile and save.")

    def __str__(self):
        return self.name

    def domains(self):
        return {d.strip().lstrip("@").lower() for d in self.email_domains.split(",") if d.strip()}


class Recipient(models.Model):
    client = models.ForeignKey(Client, on_delete=models.CASCADE)
    name = models.CharField(max_length=200, blank=True)
    email = models.EmailField()
    reader_notes = models.TextField(blank=True)
    active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["client", "email"], name="uniq_recipient_client_email")]

    def __str__(self):
        return self.email


class Article(models.Model):
    client = models.ForeignKey(Client, on_delete=models.CASCADE)
    notion_page_id = models.CharField(max_length=64, unique=True)
    notion_url = models.URLField(max_length=1000, blank=True)
    title = models.CharField(max_length=500, blank=True)
    link = models.URLField(max_length=2000, blank=True)
    source = models.CharField(max_length=200, blank=True)
    summary = models.TextField(blank=True)
    category = models.CharField(max_length=200, blank=True)
    published = models.DateField(null=True, blank=True)
    notion_status = models.CharField(max_length=50, blank=True)  # New, Reviewed, Shared
    last_synced = models.DateTimeField(null=True, blank=True)
    missing_in_notion = models.BooleanField(default=False)
    impact = models.TextField(blank=True)  # Claude's read of the full article: its value to the client's leadership
    impact_tries = models.PositiveSmallIntegerField(default=0)
    notes = models.TextField(blank=True)  # the reader's own notes; app-only, sync leaves it alone

    def __str__(self):
        return self.title

    @property
    def impact_parts(self):
        """The Value / Impact / Action lines of `impact` (prompts/impact.md), or {} if it isn't in that shape."""
        out = {}
        for line in self.impact.splitlines():
            key, sep, value = line.partition(":")
            if sep and key.strip().lower() in ("value", "impact", "action"):
                out[key.strip().lower()] = value.strip()
            elif line.strip():
                out["note"] = line.strip()
        if "value" not in out:
            return {}
        # Claude writes "High - why", "High – why", "High — why" or "High. Why": take the first word as the level
        level, _, reason = out["value"].partition(" ")
        out["level"], out["reason"] = level.strip(".,:;-–—").capitalize(), reason.strip(" .,:;-–—")
        if out.get("action", "").rstrip(".").lower() == "none":
            del out["action"]
        return out

    @property
    def impact_level(self):
        """high, medium, low, or "" when not rated."""
        level = self.impact_parts.get("level", "").lower()
        return level if level in ("high", "medium", "low") else ""


class Edition(models.Model):
    class Status(models.TextChoices):
        PLANNING = "planning"  # not drafted yet
        DRAFTING = "drafting"
        DRAFT_FAILED = "draft_failed"
        AWAITING_APPROVAL = "awaiting_approval"
        SENDING = "sending"
        SENT = "sent"
        PARTIAL = "partial"

    client = models.ForeignKey(Client, on_delete=models.CASCADE)
    title = models.CharField(max_length=500, blank=True)
    subject = models.CharField(max_length=500, blank=True)
    preview_text = models.CharField(max_length=500, blank=True)  # inbox preview line, from Notion
    theme = models.TextField(blank=True)
    intro = models.TextField(blank=True)
    signoff = models.TextField(blank=True)  # mirror of Notion's Signoff; Django appends it after the draft
    send_at = models.DateTimeField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFTING)
    articles = models.ManyToManyField(Article, blank=True)
    body = models.TextField(blank=True)  # the letter Matt edits (clean HTML); html/text below are the send snapshot
    theme_ideas = models.TextField(blank=True)  # from the weekly collect
    approved_at = models.DateTimeField(null=True, blank=True)  # set by Approve in the app; cleared by any letter edit
    send_error = models.TextField(blank=True)
    html = models.TextField(blank=True)
    text = models.TextField(blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    # a test counts only while fingerprint(body, subject, preview) still equals test_hash
    test_sent_at = models.DateTimeField(null=True, blank=True)
    test_ok_at = models.DateTimeField(null=True, blank=True)
    test_hash = models.CharField(max_length=64, blank=True)
    missing_in_notion = models.BooleanField(default=False)  # hidden: its Notion page was deleted before editions moved to Django

    def __str__(self):
        return self.title or f"Edition {self.pk}"


class Delivery(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending"
        SENT = "sent"
        FAILED = "failed"

    edition = models.ForeignKey(Edition, on_delete=models.CASCADE)
    recipient = models.ForeignKey(
        Recipient, on_delete=models.PROTECT,
        help_text="A recipient with deliveries can't be deleted (send history); deactivate them instead.",
    )
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    postmark_id = models.CharField(max_length=100, blank=True)
    error = models.TextField(blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name_plural = "deliveries"
        constraints = [models.UniqueConstraint(fields=["edition", "recipient"], name="uniq_delivery")]

    def __str__(self):
        return f"{self.edition_id} -> {self.recipient}"


class Event(models.Model):
    class Type(models.TextChoices):
        DELIVERED = "delivered"
        OPEN = "open"
        CLICK = "click"
        BOUNCE = "bounce"

    delivery = models.ForeignKey(Delivery, on_delete=models.CASCADE)
    type = models.CharField(max_length=10, choices=Type.choices)
    url = models.URLField(max_length=2000, blank=True)
    occurred_at = models.DateTimeField()
    postmark_key = models.CharField(max_length=200, unique=True)


class Run(models.Model):
    class Kind(models.TextChoices):
        COLLECT = "collect"
        DRAFT = "draft"
        THEMES = "themes"
        PROFILE = "profile"
        IMPACT = "impact"

    kind = models.CharField(max_length=10, choices=Kind.choices)
    client = models.ForeignKey(Client, null=True, blank=True, on_delete=models.SET_NULL)
    started = models.DateTimeField(default=timezone.now)
    finished = models.DateTimeField(null=True, blank=True)
    exit_code = models.IntegerField(null=True, blank=True)
    output = models.TextField(blank=True)


def next_send_at(client, now):
    """First send_weekday of the month at send_time, strictly after now, in local time."""
    now = timezone.localtime(now)
    y, m = now.year, now.month
    while True:  # at most two passes: this month, then next
        first = date(y, m, 1)
        d = first + timedelta(days=(client.send_weekday - first.weekday()) % 7)
        cand = datetime.combine(d, client.send_time, tzinfo=now.tzinfo)
        if cand > now:
            return cand
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
