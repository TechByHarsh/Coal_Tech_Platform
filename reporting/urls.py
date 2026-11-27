"""URL configuration for the reporting application."""
from django.urls import path

from . import views

app_name = "reporting"

urlpatterns = [
    # Public
    path("", views.landing, name="landing"),
    path("register/", views.register, name="register"),
    path("login/", views.user_login, name="login"),
    path("logout/", views.user_logout, name="logout"),

    # Account / dashboard
    path("dashboard/", views.dashboard, name="dashboard"),
    path("profile/", views.profile, name="profile"),
    path("settings/", views.settings_page, name="settings"),

    # Datasets
    path("datasets/", views.dataset_list, name="dataset_list"),
    path("datasets/upload/", views.dataset_upload, name="dataset_upload"),
    path("datasets/<int:pk>/", views.dataset_detail, name="dataset_detail"),
    path("datasets/<int:pk>/preview/", views.dataset_preview, name="dataset_preview"),
    path("datasets/<int:pk>/analytics/", views.analytics, name="analytics"),
    path("datasets/<int:pk>/ai-insights/", views.ai_insights, name="ai_insights"),
    path("datasets/<int:pk>/assistant/", views.assistant, name="assistant"),
    path("datasets/<int:pk>/chat/reset/", views.chat_reset, name="chat_reset"),
    path("datasets/<int:pk>/delete/", views.dataset_delete, name="dataset_delete"),
    path("datasets/<int:pk>/reanalyse/", views.reanalyse, name="reanalyse"),

    # Section landing pages
    path("analytics/", views.analytics_index, name="analytics_index"),
    path("ai-insights/", views.insights_index, name="insights_index"),
    path("assistant/", views.assistant_index, name="assistant_index"),

    # Reports
    path("reports/", views.report_list, name="report_list"),
    path("reports/<int:pk>/", views.report_detail, name="report_detail"),
    path("reports/<int:pk>/download/", views.report_download, name="report_download"),
    path("reports/<int:pk>/delete/", views.report_delete, name="report_delete"),
    path("datasets/<int:pk>/generate-report/", views.generate_report, name="generate_report"),

    # Demo files
    path("sample-data/<str:key>/", views.download_sample, name="download_sample"),
]
