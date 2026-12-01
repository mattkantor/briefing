from django.urls import path, re_path

from . import accounts, views

app_name = "app"
urlpatterns = [
    path("", views.home, name="home"),
    path("login/", accounts.login_view, name="login"),
    path("login/<uidb64>/<token>/", accounts.login_link, name="login_link"),
    path("logout/", accounts.logout_view, name="logout"),
    path("subscribe/", accounts.subscribe, name="subscribe"),
    path("clients/new/", views.client_new, name="client_new"),
    path("clients/<int:pk>/settings/", views.client_settings, name="client_settings"),
    path("clients/<int:pk>/profile/", views.profile_box, name="profile_box"),
    path("clients/<int:pk>/profile/research/", views.profile_research, name="profile_research"),
    path("clients/<int:pk>/profile/discard/", views.profile_discard, name="profile_discard"),
    path("clients/<int:pk>/collect/", views.collect_now, name="collect_now"),
    path("clients/<int:pk>/recipients/", views.recipients, name="recipients"),
    path("recipients/<int:pk>/", views.recipient_edit, name="recipient_edit"),
    path("clients/<int:pk>/articles/", views.library, name="library"),
    path("clients/<int:pk>/past/", views.past, name="past"),
    path("editions/<int:pk>/", views.edition_detail, name="edition"),
    path("activity/", views.activity, name="activity"),
    path("issues/<int:pk>/save/", views.save, name="save"),
    path("issues/<int:pk>/checklist/", views.checklist, name="checklist"),
    path("issues/<int:pk>/action/<str:name>/", views.action, name="action"),
    path("issues/<int:pk>/fields/", views.fields, name="fields"),
    path("issues/<int:pk>/articles/", views.articles, name="articles"),
    path("issues/<int:pk>/read/", views.reader, name="reader"),
    path("issues/<int:pk>/preview/", views.preview, name="preview"),
    path("articles/<int:pk>/tick/", views.tick, name="tick"),
    path("articles/<int:pk>/notes/", views.article_notes, name="article_notes"),
    re_path(r"^(?P<month>\d{4}-\d{2})/(?P<pk>\d+)/start/$", views.start, name="start"),
    re_path(r"^(?P<month>\d{4}-\d{2})/(?P<pk>\d+)/$", views.issue, name="issue"),
]
