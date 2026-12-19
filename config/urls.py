from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("dispatch.urls")),
    path("", include("dispatch.web_urls")),
]
