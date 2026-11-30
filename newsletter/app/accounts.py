"""Sign-in by emailed link, for staff and for readers. Readers only get the subscribe page: they join or leave
the letters of clients whose email domain matches theirs. Staff keep the whole app."""
import logging

from django.conf import settings
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib.auth.tokens import default_token_generator
from django.core.cache import cache
from django.core.validators import validate_email
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from django.views.decorators.http import require_POST

from .. import postmark
from ..models import Client, Recipient

logger = logging.getLogger(__name__)


def clients_for(email):
    domain = email.rpartition("@")[2].lower()
    return [c for c in Client.objects.filter(active=True).order_by("name") if domain in c.domains()]


def _home(user):
    return reverse("app:home") if user.is_staff else reverse("app:subscribe")


def _account(email):
    """The user this address signs in as: a staff user with that email, or a reader account (made on first sign-in)
    when the address matches a client's domain. None: nobody to sign in as."""
    staff = User.objects.filter(email__iexact=email, is_active=True, is_staff=True).first()
    if staff:
        return staff
    if not clients_for(email):
        return None
    user, made = User.objects.get_or_create(username=email, defaults={"email": email})
    if made:
        user.set_unusable_password()
        user.save()
    return user if user.is_active else None


def login_view(request):
    if request.user.is_authenticated:
        return redirect(_home(request.user))
    sent = False
    email = request.POST.get("email", "").strip().lower()
    error = ""
    if request.method == "POST":
        try:
            validate_email(email)
        except ValidationError:
            error = "That doesn't look like an email address."
        else:
            sent = True  # same answer whether or not the address can sign in: it doesn't tell who's on the list
            user = _account(email)
            # ponytail: per-process cache, so the 1-a-minute limit is per worker; a shared cache if it gets abused
            if user and cache.add(f"login-mail:{email}", 1, 60):
                link = request.build_absolute_uri(reverse("app:login_link", args=[
                    urlsafe_base64_encode(force_bytes(user.pk)), default_token_generator.make_token(user)]))
                if settings.DEBUG and not settings.POSTMARK_SERVER_TOKEN:
                    logger.warning("sign-in link for %s: %s", email, link)
                else:
                    try:
                        postmark.send_plain(email, "Your sign-in link",
                                            f"Sign in to The Briefing:\n\n{link}\n\nThe link works once, for 15 minutes. "
                                            "If you didn't ask for it, ignore this email.")
                    except Exception:
                        logger.exception("sign-in mail to %s failed", email)
                        sent, error = False, "We couldn't send the email just now. Try again in a minute."
                        cache.delete(f"login-mail:{email}")
    return render(request, "app/login.html", {"sent": sent, "email": email, "error": error})


def login_link(request, uidb64, token):
    """GET shows a button, POST signs in: mail scanners open links, and that would use up the one-time token."""
    try:
        user = User.objects.get(pk=urlsafe_base64_decode(uidb64).decode(), is_active=True)
    except (User.DoesNotExist, ValueError, TypeError):
        user = None
    ok = user is not None and default_token_generator.check_token(user, token)
    if ok and request.method == "POST":
        login(request, user)  # updates last_login, which retires the token
        return redirect(_home(user))
    return render(request, "app/login_link.html", {"ok": ok})


@require_POST
def logout_view(request):
    logout(request)
    return redirect("app:login")


@login_required
def subscribe(request):
    email = (request.user.email or "").lower()
    clients = clients_for(email)
    mine = {r.client_id: r for r in Recipient.objects.filter(email__iexact=email, client__in=clients)}
    if request.method == "POST":
        name = request.POST.get("name", "").strip()[:200]
        want = {int(x) for x in request.POST.getlist("client") if x.isdigit()}
        with transaction.atomic():
            for c in clients:
                r = mine.get(c.pk)
                if c.pk in want and not r:
                    Recipient.objects.create(client=c, email=email, name=name)
                elif r and (r.active != (c.pk in want) or (name and r.name != name)):
                    r.active = c.pk in want  # leaving keeps the row: past deliveries point at it
                    r.name = name or r.name
                    r.save(update_fields=["active", "name"])
        return redirect(reverse("app:subscribe") + "?saved=1")
    rows = [(c, c.pk in mine and mine[c.pk].active) for c in clients]
    name = next((r.name for r in mine.values() if r.name), "")
    return render(request, "app/subscribe.html", {"rows": rows, "name": name, "saved": "saved" in request.GET})
