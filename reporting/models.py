"""Database models for CoalReport AI.

All analytical payloads are stored as JSON so the analysis engine output can be
reused by the dashboard, analytics views, AI assistant and PDF renderer without
re-reading the original file.
"""
from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils.text import slugify


class Dataset(models.Model):
    STATUS_PENDING = "pending"
    STATUS_ANALYZING = "analyzing"
    STATUS_COMPLETED = "completed"
    STATUS_FAILED = "failed"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_ANALYZING, "Analyzing"),
        (STATUS_COMPLETED, "Analyzed"),
        (STATUS_FAILED, "Analysis failed"),
    ]

    FILE_CSV = "csv"
    FILE_XLSX = "xlsx"
    FILE_TYPE_CHOICES = [(FILE_CSV, "CSV"), (FILE_XLSX, "XLSX")]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="datasets"
    )
    name = models.CharField(max_length=255)
    slug = models.SlugField(max_length=255, blank=True)
    file = models.FileField(upload_to="datasets/")
    file_type = models.CharField(max_length=10, choices=FILE_TYPE_CHOICES)
    file_size = models.PositiveIntegerField(default=0)
    record_count = models.PositiveIntegerField(default=0)
    column_count = models.PositiveIntegerField(default=0)
    column_names = models.JSONField(default=list, blank=True)
    preview_data = models.JSONField(default=list, blank=True)
    analysis_status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING
    )
    uploaded_at = models.DateTimeField(auto_now_add=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-uploaded_at"]
        indexes = [
            models.Index(fields=["user", "-uploaded_at"]),
        ]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)[:200] or "dataset"
        super().save(*args, **kwargs)

    @property
    def filename(self):
        return self.file.name.split("/")[-1]

    def get_absolute_url(self):
        return reverse("reporting:dataset_detail", args=[self.pk])

    @property
    def analysis(self):
        if hasattr(self, "_analysis_cache"):
            return self._analysis_cache
        obj = AnalysisResult.objects.filter(dataset=self).first()
        self._analysis_cache = obj
        return obj


class AnalysisResult(models.Model):
    METHOD_PANDAS = "pandas"
    METHOD_PANDAS_AI = "pandas+gemini"
    METHOD_CHOICES = [
        (METHOD_PANDAS, "Statistical engine"),
        (METHOD_PANDAS_AI, "Statistical engine + Gemini"),
    ]

    AI_AI = "ai"
    AI_FALLBACK = "fallback"
    AI_UNAVAILABLE = "unavailable"
    AI_STATUS_CHOICES = [
        (AI_AI, "AI-generated"),
        (AI_FALLBACK, "Statistical fallback"),
        (AI_UNAVAILABLE, "Unavailable"),
    ]

    dataset = models.OneToOneField(
        Dataset, on_delete=models.CASCADE, related_name="analysis_result"
    )
    statistical_summary = models.JSONField(default=dict, blank=True)
    column_information = models.JSONField(default=dict, blank=True)
    missing_values_summary = models.JSONField(default=dict, blank=True)
    duplicate_summary = models.JSONField(default=dict, blank=True)
    outlier_summary = models.JSONField(default=dict, blank=True)
    chart_metadata = models.JSONField(default=list, blank=True)
    mining_insights = models.JSONField(default=dict, blank=True)
    ai_insights = models.JSONField(default=dict, blank=True)
    ai_raw_text = models.TextField(blank=True, default="")
    ai_status = models.CharField(
        max_length=20, choices=AI_STATUS_CHOICES, default=AI_FALLBACK
    )
    analysis_method = models.CharField(
        max_length=30, choices=METHOD_CHOICES, default=METHOD_PANDAS
    )
    analyzed_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-analyzed_at"]

    def __str__(self):
        return f"Analysis for {self.dataset.name}"


class GeneratedReport(models.Model):
    TYPE_FULL = "full"
    TYPE_SUMMARY = "summary"
    REPORT_TYPE_CHOICES = [
        (TYPE_FULL, "Full analysis report"),
        (TYPE_SUMMARY, "Summary report"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reports"
    )
    dataset = models.ForeignKey(
        Dataset, on_delete=models.CASCADE, related_name="reports"
    )
    title = models.CharField(max_length=255)
    file = models.FileField(upload_to="reports/")
    report_type = models.CharField(
        max_length=20, choices=REPORT_TYPE_CHOICES, default=TYPE_FULL
    )
    file_size = models.PositiveIntegerField(default=0)
    ai_status = models.CharField(max_length=20, default="fallback")
    generated_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-generated_at"]
        indexes = [models.Index(fields=["user", "-generated_at"])]

    def __str__(self):
        return self.title


class ChatMessage(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="chat_messages"
    )
    dataset = models.ForeignKey(
        Dataset, on_delete=models.CASCADE, related_name="chat_messages"
    )
    message = models.TextField()
    response = models.TextField()
    source = models.CharField(max_length=20, default="statistical")
    timestamp = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["timestamp"]
        indexes = [models.Index(fields=["dataset", "timestamp"])]

    def __str__(self):
        return f"{self.user.username}: {self.message[:40]}"
