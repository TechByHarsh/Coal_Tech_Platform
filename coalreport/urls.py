"""Root URL configuration for CoalReport AI."""
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("reporting.urls")),
]

handler404 = "reporting.views.error_404"
handler500 = "reporting.views.error_500"
