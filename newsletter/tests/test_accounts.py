import re
from unittest.mock import patch

import pytest
from django.contrib.auth.models import User

from newsletter.models import Client, Recipient

pytestmark = pytest.mark.django_db


@pytest.fixture
def acme():
    return Client.objects.create(name="Acme", email_domains="acme.com, @acme.ca")


def ask_link(client, email):
    with patch("newsletter.app.accounts.postmark.send_plain") as sp, patch("newsletter.app.accounts.settings.DEBUG", False):
        r = client.post("/login/", {"email": email})
    assert r.status_code == 200 and "a link is on its way" in r.content.decode()
    return re.search(r"https?://\S+", sp.call_args.args[2]).group(0) if sp.called else None


def test_reader_signs_in_and_joins(client, acme):
    Client.objects.create(name="Other", email_domains="other.com")
    link = ask_link(client, "Pat@Acme.ca")
    assert client.get(link).status_code == 200 and "_auth_user_id" not in client.session  # GET alone doesn't sign in
    r = client.post(link)
    assert r.url == "/subscribe/"
    body = client.get("/subscribe/").content.decode()
    assert "Acme" in body and "Other" not in body
    client.post("/subscribe/", {"name": "Pat Lee", "client": [acme.pk]})
    r = Recipient.objects.get(client=acme)
    assert (r.email, r.name, r.active) == ("pat@acme.ca", "Pat Lee", True)
    client.post("/subscribe/", {"name": "Pat Lee"})  # unticked: leaves, row kept
    assert not Recipient.objects.get(client=acme).active
    assert client.get("/").status_code == 302  # readers don't get the staff app


def test_link_works_once(client, acme):
    link = ask_link(client, "pat@acme.com")
    client.post(link)
    client.post("/logout/")
    assert "expired" in client.post(link).content.decode()


def test_unknown_address_gets_no_mail_and_no_account(client, acme):
    assert ask_link(client, "x@gmail.com") is None
    assert not User.objects.filter(username="x@gmail.com").exists()


def test_staff_sign_in_by_email(client, acme):
    User.objects.create_user("m", "m@studio.co", is_staff=True)
    r = client.post(ask_link(client, "M@studio.co"))
    assert r.url == "/"


def test_staff_pages_send_to_our_login(client, acme):
    assert client.get("/activity/").url.startswith("/login/")
