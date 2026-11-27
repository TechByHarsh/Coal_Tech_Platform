"""Django views for all CoalReport AI pages.

Ownership is enforced on every dataset/report/chat lookup through filtered
querysets. Business logic lives in reporting.services.
"""
import logging
import os

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm
from django.db.models import Q, Sum
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .forms import ChatForm, DatasetUploadForm, ProfileForm, RegistrationForm
from .models import AnalysisResult, ChatMessage, Dataset, GeneratedReport
from .services import (
    ai_service,
    data_processor,
    data_validator,
    mongo_service,
    report_generator,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def user_dataset(request, pk):
    return get_object_or_404(Dataset, pk=pk, user=request.user)


def user_report(request, pk):
    return get_object_or_404(GeneratedReport, pk=pk, user=request.user)


def load_dataframe(dataset):
    try:
        with dataset.file.open("rb") as handle:
            return data_validator.read_workbook(handle)
    except Exception as exc:
        logger.exception("Could not open dataset file %s", dataset.pk)
        return None, f"The stored dataset file could not be opened: {exc}"


def run_analysis(dataset):
    """Compute, store and return the analysis for a dataset."""
    result_pair = load_dataframe(dataset)
    frame, error = result_pair
    if frame is None:
        dataset.analysis_status = Dataset.STATUS_FAILED
        dataset.save(update_fields=["analysis_status", "updated_at"])
        return None, error

    try:
        analysis = data_processor.analyse_dataframe(frame, dataset.name)
        insights, ai_status = ai_service.generate_insights(analysis.pop("ai_facts"))
        dataset.record_count = analysis["overview"]["rows"]
        dataset.column_count = analysis["overview"]["columns"]
        dataset.column_names = analysis["overview"]["column_names"]
        dataset.preview_data = analysis.pop("preview_data")
        analysis.pop("preview_columns", None)
        dataset.analysis_status = Dataset.STATUS_COMPLETED
        dataset.save()

        result, _ = AnalysisResult.objects.update_or_create(
            dataset=dataset,
            defaults={
                "statistical_summary": analysis["statistical_summary"],
                "column_information": analysis["column_information"],
                "missing_values_summary": analysis["missing_values_summary"],
                "duplicate_summary": analysis["duplicate_summary"],
                "outlier_summary": analysis["outlier_summary"],
                "chart_metadata": analysis["chart_metadata"],
                "mining_insights": analysis["mining_insights"],
                "ai_insights": insights,
                "ai_status": ai_status,
                "analysis_method": (
                    AnalysisResult.METHOD_PANDAS_AI
                    if ai_status == "ai" else AnalysisResult.METHOD_PANDAS
                ),
            },
        )
        mongo_service.record_event(
            "insights",
            dataset.user,
            dataset,
            (insights.get("executive_summary") or "")[:300],
            ai_status,
        )
        return result, None
    except Exception as exc:
        logger.exception("Analysis failed for dataset %s", dataset.pk)
        dataset.analysis_status = Dataset.STATUS_FAILED
        dataset.save(update_fields=["analysis_status", "updated_at"])
        return None, f"Analysis failed: {exc}"


def ensure_analysis(dataset):
    analysis = dataset.analysis
    if analysis is not None:
        return analysis, None
    return run_analysis(dataset)


def insight_sections(analysis_result):
    if not analysis_result:
        return {}
    return analysis_result.ai_insights or {}


def build_activity(user, limit=8):
    items = []
    for dataset in Dataset.objects.filter(user=user).order_by("-uploaded_at")[:limit]:
        items.append(
            {
                "icon": "file-spreadsheet", "colour": "accent",
                "title": f"Uploaded {dataset.name}",
                "detail": f"{dataset.record_count} records · {dataset.column_count} columns",
                "time": dataset.uploaded_at,
                "url": dataset.get_absolute_url() if hasattr(dataset, "get_absolute_url") else None,
            }
        )
    for report in (
        GeneratedReport.objects.filter(user=user)
        .select_related("dataset")
        .order_by("-generated_at")[:limit]
    ):
        items.append(
            {
                "icon": "file-text", "colour": "secondary",
                "title": f"Generated {report.title}",
                "detail": report.dataset.name,
                "time": report.generated_at,
                "url": None,
            }
        )
    for chat in (
        ChatMessage.objects.filter(user=user)
        .select_related("dataset")
        .order_by("-timestamp")[:limit]
    ):
        items.append(
            {
                "icon": "message-circle", "colour": "warning",
                "title": "Asked the AI assistant",
                "detail": f"{chat.dataset.name}: {chat.message[:60]}",
                "time": chat.timestamp,
                "url": None,
            }
        )
    items.sort(key=lambda item: item["time"], reverse=True)
    return items[:limit]


# ---------------------------------------------------------------------------
# Public and authentication
# ---------------------------------------------------------------------------


def landing(request):
    return render(request, "reporting/landing.html")


def register(request):
    if request.user.is_authenticated:
        return redirect("reporting:dashboard")
    if request.method == "POST":
        form = RegistrationForm(request.POST)
        if form.is_valid():
            user = form.save()
            messages.success(request, "Your account has been created. Welcome to CoalReport AI.")
            login(request, user)
            return redirect("reporting:dashboard")
        messages.error(request, "Please correct the highlighted errors.")
    else:
        form = RegistrationForm()
    return render(request, "registration/register.html", {"form": form})


def user_login(request):
    if request.user.is_authenticated:
        return redirect("reporting:dashboard")
    if request.method == "POST":
        form = AuthenticationForm(request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            login(request, user)
            messages.success(request, f"Welcome back, {user.username}.")
            next_url = request.POST.get("next") or request.GET.get("next")
            if next_url and next_url.startswith("/") and not next_url.startswith("//"):
                return redirect(next_url)
            return redirect("reporting:dashboard")
        messages.error(request, "Invalid username or password.")
    else:
        form = AuthenticationForm()
    return render(request, "registration/login.html", {"form": form, "next": request.GET.get("next", "")})


@login_required
@require_POST
def user_logout(request):
    logout(request)
    messages.info(request, "You have been signed out.")
    return redirect("reporting:landing")


# ---------------------------------------------------------------------------
# Dashboard and account
# ---------------------------------------------------------------------------


@login_required
def dashboard(request):
    datasets = Dataset.objects.filter(user=request.user)
    reports = GeneratedReport.objects.filter(user=request.user)
    total_records = datasets.aggregate(total=Sum("record_count"))["total"] or 0

    latest_analysis = (
        AnalysisResult.objects.filter(dataset__user=request.user)
        .order_by("-analyzed_at")
        .first()
    )
    production_highlight = None
    for result in AnalysisResult.objects.filter(dataset__user=request.user).order_by("-analyzed_at")[:20]:
        mining = result.mining_insights or {}
        if mining.get("production"):
            mines = (mining["production"].get("by_mine") or {}).get(
                next(iter(mining["production"].get("by_mine", {})), ""), []
            ) if mining["production"].get("by_mine") else []
            production_highlight = {
                "dataset": result.dataset,
                "versus_target": mining["production"].get("versus_target"),
                "top_mines": mines[:5],
                "metrics": mining["production"].get("metrics", {}),
            }
            break

    quality_overview = None
    if latest_analysis:
        missing = latest_analysis.missing_values_summary or {}
        quality_overview = {
            "dataset": latest_analysis.dataset,
            "missing_cells": missing.get("total_missing_cells", 0),
            "missing_percentage": missing.get("missing_percentage", 0),
            "duplicates": (latest_analysis.duplicate_summary or {}).get("duplicate_rows", 0),
            "outliers": (latest_analysis.outlier_summary or {}).get("total_flagged", 0),
        }

    context = {
        "total_datasets": datasets.count(),
        "total_records": total_records,
        "total_reports": reports.count(),
        "recent_datasets": datasets[:5],
        "recent_reports": reports[:5],
        "activity": build_activity(request.user),
        "production_highlight": production_highlight,
        "quality_overview": quality_overview,
        "ai_configured": bool(settings.GEMINI_API_KEY),
    }
    return render(request, "reporting/dashboard.html", context)


@login_required
def profile(request):
    if request.method == "POST":
        form = ProfileForm(request.POST, instance=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, "Profile updated successfully.")
            return redirect("reporting:profile")
        messages.error(request, "Please correct the highlighted errors.")
    else:
        form = ProfileForm(instance=request.user)
    return render(request, "reporting/profile.html", {"form": form})


@login_required
def settings_page(request):
    if request.method == "POST":
        form = PasswordChangeForm(request.user, request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, "Your password has been changed.")
            return redirect("reporting:settings")
        messages.error(request, "Please correct the highlighted errors.")
    else:
        form = PasswordChangeForm(request.user)
    for field in form.fields.values():
        field.widget.attrs.setdefault("class", "form-control")
    return render(
        request, "reporting/settings.html",
        {
            "form": form,
            "max_upload_mb": settings.MAX_UPLOAD_SIZE_MB,
            "ai_configured": bool(settings.GEMINI_API_KEY),
            "gemini_model": settings.GEMINI_MODEL,
        },
    )


# ---------------------------------------------------------------------------
# Dataset management
# ---------------------------------------------------------------------------


@login_required
def dataset_list(request):
    datasets = Dataset.objects.filter(user=request.user)
    query = request.GET.get("q", "").strip()
    file_type = request.GET.get("file_type", "")
    sort = request.GET.get("sort", "newest")
    if query:
        datasets = datasets.filter(name__icontains=query)
    if file_type in ("csv", "xlsx"):
        datasets = datasets.filter(file_type=file_type)
    if sort == "oldest":
        datasets = datasets.order_by("uploaded_at")
    elif sort == "name":
        datasets = datasets.order_by("name")
    else:
        datasets = datasets.order_by("-uploaded_at")
    return render(
        request, "reporting/dataset_list.html",
        {"datasets": datasets, "query": query, "file_type": file_type, "sort": sort},
    )


@login_required
def dataset_upload(request):
    if request.method == "POST":
        form = DatasetUploadForm(request.POST, request.FILES)
        if form.is_valid():
            uploaded = form.cleaned_data["file"]
            file_type = data_validator.detect_file_type(uploaded)
            safe_ext = "xlsx" if file_type == "xlsx" else "csv"
            dataset = Dataset(
                user=request.user,
                name=form.cleaned_data["name"],
                file_type=file_type,
                file_size=uploaded.size,
                analysis_status=Dataset.STATUS_ANALYZING,
            )
            dataset.file.save(f"dataset_{request.user.pk}_{os.urandom(6).hex()}.{safe_ext}", uploaded, save=True)
            result, error = run_analysis(dataset)
            if result:
                messages.success(
                    request,
                    f"'{dataset.name}' was uploaded and analysed successfully "
                    f"({dataset.record_count} records, {dataset.column_count} columns).",
                )
                return redirect("reporting:dataset_detail", pk=dataset.pk)
            messages.warning(
                request,
                f"The file was uploaded but could not be analysed: {error}. "
                "You can retry analysis from the dataset page.",
            )
            return redirect("reporting:dataset_detail", pk=dataset.pk)
        messages.error(request, "Upload failed. Please review the validation messages below.")
    else:
        form = DatasetUploadForm()
    return render(request, "reporting/dataset_upload.html", {"form": form})


@login_required
def dataset_detail(request, pk):
    dataset = user_dataset(request, pk)
    analysis = dataset.analysis
    if analysis is None:
        analysis, error = ensure_analysis(dataset)
        if error:
            messages.error(request, error)
    return render(request, "reporting/dataset_detail.html", {"dataset": dataset, "analysis": analysis})


@login_required
def dataset_preview(request, pk):
    dataset = user_dataset(request, pk)
    return render(request, "reporting/dataset_preview.html", {"dataset": dataset})


@login_required
@require_POST
def reanalyse(request, pk):
    dataset = user_dataset(request, pk)
    result, error = run_analysis(dataset)
    if result:
        messages.success(request, "Analysis refreshed successfully.")
    else:
        messages.error(request, error or "Analysis could not be refreshed.")
    return redirect("reporting:dataset_detail", pk=pk)


@login_required
@require_POST
def dataset_delete(request, pk):
    dataset = user_dataset(request, pk)
    name = dataset.name
    for report in dataset.reports.all():
        report.file.delete(save=False)
    dataset.reports.all().delete()
    dataset.chat_messages.all().delete()
    dataset.file.delete(save=False)
    dataset.delete()
    messages.success(request, f"'{name}' and its related records were deleted.")
    return redirect("reporting:dataset_list")


# ---------------------------------------------------------------------------
# Analytics, AI insights and assistant
# ---------------------------------------------------------------------------


@login_required
def analytics(request, pk):
    dataset = user_dataset(request, pk)
    analysis, error = ensure_analysis(dataset)
    if error:
        messages.error(request, error)
    chart_json = analysis.chart_metadata if analysis else []
    return render(
        request, "reporting/analytics.html",
        {"dataset": dataset, "analysis": analysis, "chart_json": chart_json},
    )


@login_required
def ai_insights(request, pk):
    dataset = user_dataset(request, pk)
    analysis, error = ensure_analysis(dataset)
    if error:
        messages.error(request, error)
    return render(
        request,
        "reporting/ai_insights.html",
        {
            "dataset": dataset,
            "analysis": analysis,
            "ai_activity": mongo_service.recent_events(
                request.user, limit=8, dataset_id=dataset.pk
            ),
        },
    )


@login_required
def analytics_index(request):
    return render(
        request, "reporting/picker.html",
        {
            "title": "Interactive Analytics",
            "subtitle": "Choose a dataset to explore charts and statistics.",
            "datasets": Dataset.objects.filter(user=request.user),
            "action": "analytics", "icon": "chart-no-axes-combined",
        },
    )


@login_required
def insights_index(request):
    return render(
        request, "reporting/picker.html",
        {
            "title": "AI Insights",
            "subtitle": "Choose a dataset to read its AI-assisted observations.",
            "datasets": Dataset.objects.filter(user=request.user),
            "action": "ai_insights", "icon": "scan-line",
        },
    )


@login_required
def assistant_index(request):
    return render(
        request, "reporting/picker.html",
        {
            "title": "AI Dataset Assistant",
            "subtitle": "Choose a dataset to ask questions about.",
            "datasets": Dataset.objects.filter(user=request.user),
            "action": "assistant", "icon": "message-square",
        },
    )


@login_required
def assistant(request, pk):
    dataset = user_dataset(request, pk)
    analysis, error = ensure_analysis(dataset)
    if error:
        messages.error(request, error)
    history = list(ChatMessage.objects.filter(user=request.user, dataset=dataset).order_by("timestamp"))
    form = ChatForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        question = form.cleaned_data["message"]
        facts = {}
        if analysis:
            stats = analysis.statistical_summary or {}
            mining = analysis.mining_insights or {}
            facts = {
                "rows": stats.get("rows", 0),
                "columns": stats.get("columns", 0),
                "column_semantics": {
                    c["name"]: c["semantic_type"]
                    for c in (analysis.column_information or [])
                },
                "numeric_stats": stats.get("numeric_stats", {}),
                "missing_values": analysis.missing_values_summary or {},
                "duplicates": (analysis.duplicate_summary or {}).get("duplicate_rows", 0),
                "outliers": {
                    c: v["count"] for c, v in
                    (analysis.outlier_summary or {}).get("flagged_columns", {}).items()
                },
                "invalid_numeric_values": stats.get("invalid_numeric_values", {}),
                "mining_insights": mining,
            }
        history_dicts = [{"message": h.message, "response": h.response} for h in history]
        answer, source = ai_service.chat_answer(question, facts, history_dicts)
        ChatMessage.objects.create(
            user=request.user, dataset=dataset, message=question, response=answer, source=source,
        )
        mongo_service.record_event("chat", request.user, dataset, answer[:300], source)
        messages.success(request, "Answer generated.")
        return redirect("reporting:assistant", pk=pk)
    return render(
        request, "reporting/assistant.html",
        {
            "dataset": dataset, "history": history, "form": form,
            "analysis": analysis,
        },
    )


@login_required
@require_POST
def chat_reset(request, pk):
    dataset = user_dataset(request, pk)
    count = ChatMessage.objects.filter(user=request.user, dataset=dataset).count()
    ChatMessage.objects.filter(user=request.user, dataset=dataset).delete()
    if count:
        messages.success(request, f"Conversation reset ({count} message(s) removed).")
    else:
        messages.info(request, "The conversation was already empty.")
    return redirect("reporting:assistant", pk=pk)


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------


@login_required
@require_POST
def generate_report(request, pk):
    dataset = user_dataset(request, pk)
    analysis, error = ensure_analysis(dataset)
    if not analysis:
        messages.error(request, error or "Analysis must succeed before generating a report.")
        return redirect("reporting:dataset_detail", pk=pk)

    report_type = request.POST.get("report_type", GeneratedReport.TYPE_FULL)
    valid_types = {choice[0] for choice in GeneratedReport.REPORT_TYPE_CHOICES}
    if report_type not in valid_types:
        report_type = GeneratedReport.TYPE_FULL
    insights = analysis.ai_insights or ai_service.fallback_insights({})
    try:
        path = report_generator.generate_report_pdf(
            dataset,
            {
                "overview": {
                    "rows": dataset.record_count,
                    "columns": dataset.column_count,
                    "numeric_columns": (analysis.statistical_summary or {}).get("numeric_columns", 0),
                    "categorical_columns": (analysis.statistical_summary or {}).get("categorical_columns", 0),
                    "date_columns": (analysis.statistical_summary or {}).get("date_columns", 0),
                    "column_names": dataset.column_names or [],
                },
                "statistical_summary": analysis.statistical_summary or {},
                "missing_values_summary": analysis.missing_values_summary or {},
                "duplicate_summary": analysis.duplicate_summary or {},
                "outlier_summary": analysis.outlier_summary or {},
                "mining_insights": analysis.mining_insights or {},
                "column_information": analysis.column_information or [],
                "chart_metadata": analysis.chart_metadata or [],
            },
            insights,
            analysis.ai_status,
            report_type,
        )
    except Exception as exc:
        logger.exception("PDF generation failed for dataset %s", dataset.pk)
        messages.error(request, f"Report generation failed: {exc}")
        return redirect("reporting:dataset_detail", pk=pk)

    report = GeneratedReport.objects.create(
        user=request.user,
        dataset=dataset,
        title=f"{dataset.name} — Analysis Report",
        file=path,
        file_size=_file_size(os.path.join(settings.MEDIA_ROOT, path)),
        report_type=report_type,
        ai_status=analysis.ai_status,
    )
    messages.success(request, "PDF report generated successfully.")
    return redirect("reporting:report_detail", pk=report.pk)


def _file_size(path):
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


@login_required
def report_list(request):
    reports = GeneratedReport.objects.filter(user=request.user).select_related("dataset")
    query = request.GET.get("q", "").strip()
    if query:
        reports = reports.filter(Q(title__icontains=query) | Q(dataset__name__icontains=query))
    return render(request, "reporting/report_list.html", {"reports": reports, "query": query})


@login_required
def report_detail(request, pk):
    report = user_report(request, pk)
    return render(request, "reporting/report_detail.html", {"report": report})


@login_required
def report_download(request, pk):
    report = user_report(request, pk)
    try:
        return FileResponse(
            report.file.open("rb"),
            as_attachment=True,
            filename=f"{report.dataset.name}_report.pdf",
            content_type="application/pdf",
        )
    except (OSError, ValueError):
        raise Http404("Report file is not available.")


@login_required
@require_POST
def report_delete(request, pk):
    report = user_report(request, pk)
    title = report.title
    report.file.delete(save=False)
    report.delete()
    messages.success(request, f"'{title}' was deleted.")
    return redirect("reporting:report_list")


# ---------------------------------------------------------------------------
# Demo data and error pages
# ---------------------------------------------------------------------------

SAMPLE_FILES = {
    "production": "coal_production_demo.csv",
    "quality": "coal_quality_demo.csv",
    "equipment": "equipment_performance_demo.csv",
}


def download_sample(request, key):
    filename = SAMPLE_FILES.get(key)
    if not filename:
        raise Http404("Unknown sample dataset.")
    path = os.path.join(settings.BASE_DIR, "sample_data", filename)
    if not os.path.exists(path):
        raise Http404("Sample dataset is not available.")
    return FileResponse(open(path, "rb"), as_attachment=True, filename=filename, content_type="text/csv")


def error_404(request, exception):
    return render(request, "reporting/404.html", status=404)


def error_500(request):
    return render(request, "reporting/500.html", status=500)
