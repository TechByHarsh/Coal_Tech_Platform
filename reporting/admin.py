from django.contrib import admin

from .models import AnalysisResult, ChatMessage, Dataset, GeneratedReport


@admin.register(Dataset)
class DatasetAdmin(admin.ModelAdmin):
    list_display = ("name", "user", "file_type", "record_count", "analysis_status", "uploaded_at")
    list_filter = ("file_type", "analysis_status")
    search_fields = ("name", "user__username")


@admin.register(AnalysisResult)
class AnalysisResultAdmin(admin.ModelAdmin):
    list_display = ("dataset", "ai_status", "analysis_method", "analyzed_at")
    list_filter = ("ai_status", "analysis_method")


@admin.register(GeneratedReport)
class GeneratedReportAdmin(admin.ModelAdmin):
    list_display = ("title", "user", "dataset", "report_type", "generated_at")
    list_filter = ("report_type",)
    search_fields = ("title", "user__username")


@admin.register(ChatMessage)
class ChatMessageAdmin(admin.ModelAdmin):
    list_display = ("user", "dataset", "timestamp")
    search_fields = ("message", "user__username")
