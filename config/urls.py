from django.contrib import admin
from django.urls import path

from newsletter.views import edition_action

urlpatterns = [
    path("admin/workflow/<int:pk>/<str:action>/", edition_action, name="edition_action"),
    path("admin/", admin.site.urls),
]
