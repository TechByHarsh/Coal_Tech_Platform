"""Tests for authentication, uploads, analysis, AI fallback, reports and ownership."""
import io
import shutil
import tempfile
from unittest import mock

from django.conf import settings
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from pathlib import Path

from .models import AnalysisResult, ChatMessage, Dataset, GeneratedReport
from .services import ai_service, data_processor, data_validator, mongo_service

MEDIA_ROOT = tempfile.mkdtemp(prefix="coalreport_tests_")


def csv_upload(name="test.csv", content=b"a,b\n1,2\n3,4\n", content_type="text/csv"):
    return SimpleUploadedFile(name, content, content_type=content_type)


def xlsx_upload():
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(["Mine_Name", "Production_Tonnes"])
    ws.append(["Alpha", 120])
    ws.append(["Beta", 180])
    stream = io.BytesIO()
    wb.save(stream)
    return SimpleUploadedFile(
        "mines.xlsx", stream.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@override_settings(MEDIA_ROOT=MEDIA_ROOT, MONGO_DB="", GEMINI_API_KEY="")
class AuthenticationTests(TestCase):
    def test_landing_page(self):
        response = self.client.get(reverse("reporting:landing"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Turn Mining Data Into")

    def test_registration_login_logout(self):
        response = self.client.post(
            reverse("reporting:register"),
            {
                "username": "engineer1",
                "email": "engineer1@example.in",
                "first_name": "Asha",
                "password1": "C0alReport!2024",
                "password2": "C0alReport!2024",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(User.objects.count(), 1)
        self.assertEqual(int(self.client.session["_auth_user_id"]), User.objects.first().pk)

        self.client.post(reverse("reporting:logout"))
        response = self.client.get(reverse("reporting:dashboard"))
        self.assertEqual(response.status_code, 302)

        response = self.client.post(
            reverse("reporting:login"),
            {"username": "engineer1", "password": "C0alReport!2024"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.get(reverse("reporting:dashboard")).status_code, 200)

    def test_protected_pages_redirect(self):
        for name in ("dashboard", "dataset_list", "dataset_upload", "report_list", "profile", "settings"):
            response = self.client.get(reverse(f"reporting:{name}"))
            self.assertEqual(response.status_code, 302, name)


@override_settings(MEDIA_ROOT=MEDIA_ROOT, MONGO_DB="", GEMINI_API_KEY="")
class UploadTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("uploader", password="TestPass!123")
        self.client.force_login(self.user)

    def test_csv_upload_and_analysis(self):
        content = (
            b"Mine_Name,Month,Production_Tonnes,Target_Tonnes,Ash_Percentage\n"
            b"Alpha,Jan,120,130,18.4\nBeta,Jan,180,170,21.0\n"
        )
        response = self.client.post(
            reverse("reporting:dataset_upload"),
            {"name": "Production demo", "file": csv_upload("prod.csv", content)},
        )
        self.assertEqual(response.status_code, 302)
        dataset = Dataset.objects.get()
        self.assertEqual(dataset.analysis_status, Dataset.STATUS_COMPLETED)
        self.assertEqual(dataset.record_count, 2)
        self.assertEqual(dataset.column_count, 5)
        self.assertIsNotNone(dataset.analysis)

    def test_xlsx_upload_and_analysis(self):
        response = self.client.post(
            reverse("reporting:dataset_upload"),
            {"name": "Excel dataset", "file": xlsx_upload()},
        )
        self.assertEqual(response.status_code, 302)
        dataset = Dataset.objects.get()
        self.assertEqual(dataset.file_type, "xlsx")
        self.assertEqual(dataset.record_count, 2)

    def test_invalid_extension_and_empty_file(self):
        response = self.client.post(
            reverse("reporting:dataset_upload"),
            {"file": csv_upload("notes.txt", b"hello")},
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Dataset.objects.exists())

        response = self.client.post(
            reverse("reporting:dataset_upload"),
            {"file": csv_upload("empty.csv", b"")},
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Dataset.objects.exists())

    @override_settings(MAX_UPLOAD_SIZE=50)
    def test_large_file_rejected(self):
        response = self.client.post(
            reverse("reporting:dataset_upload"),
            {"file": csv_upload("big.csv", b"a,b\n" + b"1,2\n" * 40)},
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Dataset.objects.exists())

    def test_fake_xlsx_rejected(self):
        response = self.client.post(
            reverse("reporting:dataset_upload"),
            {"file": csv_upload("fake.xlsx", b"PK\x03\x04garbage")},
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Dataset.objects.exists())

    def test_ownership_enforced(self):
        dataset = Dataset.objects.create(
            user=self.user, name="Mine", file=csv_upload(), file_type="csv"
        )
        other = User.objects.create_user("other", password="TestPass!123")
        self.client.force_login(other)
        for name in ("dataset_detail", "dataset_preview", "analytics", "ai_insights", "assistant"):
            response = self.client.get(reverse(f"reporting:{name}", args=[dataset.pk]))
            self.assertEqual(response.status_code, 404, name)


@override_settings(MEDIA_ROOT=MEDIA_ROOT, MONGO_DB="", GEMINI_API_KEY="")
class AnalysisTests(TestCase):
    def test_general_statistics_and_quality(self):
        import pandas as pd

        df = pd.DataFrame({"a": [1, 2, 3, 100], "b": ["x", "y", None, "x"]})
        result = data_processor.analyse_dataframe(df, "generic")
        self.assertEqual(result["overview"]["rows"], 4)
        self.assertEqual(result["statistical_summary"]["numeric_stats"]["a"]["sum"], 106)
        self.assertEqual(result["missing_values_summary"]["total_missing_cells"], 1)
        self.assertGreaterEqual(result["outlier_summary"]["total_flagged"], 1)
        self.assertIn("Generic Dataset", result["overview"]["detected_domains"])

    def test_duplicates(self):
        import pandas as pd

        df = pd.DataFrame({"a": [1, 1, 2], "b": ["x", "x", "y"]})
        result = data_processor.analyse_dataframe(df)
        self.assertEqual(result["duplicate_summary"]["duplicate_rows"], 1)

    def test_coal_production_detection(self):
        import pandas as pd

        df = pd.DataFrame(
            {
                "Mine_Name": ["A", "B"],
                "Month": ["Jan", "Feb"],
                "Production_Tonnes": [100, 200],
                "Target_Tonnes": [120, 180],
            }
        )
        result = data_processor.analyse_dataframe(df)
        self.assertIn("Coal Production", result["overview"]["detected_domains"])
        vs = result["mining_insights"]["production"]["versus_target"]
        self.assertEqual(vs["actual_total"], 300)
        self.assertEqual(vs["achievement_percentage"], 100.0)

    def test_coal_quality_detection(self):
        import pandas as pd

        df = pd.DataFrame(
            {"Sample_ID": ["S1", "S2"], "Ash_Percentage": [18.0, 20.0], "Calorific_Value": [6000, 6100]}
        )
        result = data_processor.analyse_dataframe(df)
        self.assertIn("Coal Quality", result["overview"]["detected_domains"])
        self.assertEqual(result["mining_insights"]["quality"]["sample_count"], 2)

    def test_invalid_numeric_values(self):
        import pandas as pd

        df = pd.DataFrame({"Production_Tonnes": [100, "abc", 200]})
        result = data_processor.analyse_dataframe(df)
        self.assertEqual(
            result["statistical_summary"]["invalid_numeric_values"]["Production_Tonnes"], 1
        )


@override_settings(MEDIA_ROOT=MEDIA_ROOT, MONGO_DB="", GEMINI_API_KEY="")
class AITests(TestCase):
    def setUp(self):
        import pandas as pd

        self.facts = data_processor.analyse_dataframe(
            pd.DataFrame({"Mine_Name": ["A", "B"], "Production_Tonnes": [100, 200]}),
            "demo",
        )["ai_facts"]

    def test_missing_api_key_fallback(self):
        insights, status = ai_service.generate_insights(self.facts, api_key="")
        self.assertEqual(status, "unavailable")
        self.assertIn("executive_summary", insights)
        self.assertIn("key_observations", insights)

    def test_api_error_uses_fallback(self):
        with mock.patch.object(ai_service, "call_gemini", side_effect=TimeoutError("timeout")):
            insights, status = ai_service.generate_insights(self.facts, api_key="fake-key")
        self.assertEqual(status, "fallback")
        self.assertTrue(insights["_fallback_note"])

    def test_invalid_ai_response_uses_fallback(self):
        with mock.patch.object(ai_service, "call_gemini", return_value="not json"):
            insights, status = ai_service.generate_insights(self.facts, api_key="fake-key")
        self.assertEqual(status, "fallback")

    def test_valid_ai_response(self):
        payload = {
            "executive_summary": "Summary.",
            "key_observations": ["Observation."],
            "important_trends": ["Trend."],
            "potential_anomalies": ["None noted."],
            "data_quality_observations": ["Complete."],
            "recommendations": ["Review sources."],
            "conclusion": "Conclusion.",
        }
        import json

        with mock.patch.object(ai_service, "call_gemini", return_value=json.dumps(payload)):
            insights, status = ai_service.generate_insights(self.facts, api_key="fake-key")
        self.assertEqual(status, "ai")
        self.assertEqual(insights["executive_summary"], "Summary.")

    def test_chat_answer_missing_column(self):
        answer, source = ai_service.compute_answer("What is the ash percentage?", self.facts)
        self.assertIn("no column matching", answer.lower())
        self.assertIn("ash", answer.lower())
        self.assertEqual(source if isinstance(source, str) else "statistical", "statistical")

    def test_chat_rejects_fabricated_numbers(self):
        import json

        deterministic, evidence = ai_service.compute_answer("What is the total production?", self.facts)
        with mock.patch.object(ai_service, "call_gemini", return_value=json.dumps({"answer": "Total is 99999 tonnes."})):
            answer, source = ai_service.chat_answer("What is the total production?", self.facts, api_key="fake-key")
        self.assertEqual(source, "statistical")
        self.assertEqual(answer, deterministic)


@override_settings(MEDIA_ROOT=MEDIA_ROOT, MONGO_DB="", GEMINI_API_KEY="")
class ReportTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("reporter", password="TestPass!123")
        self.client.force_login(self.user)
        self.dataset = Dataset.objects.create(
            user=self.user,
            name="Report data",
            file=csv_upload("data.csv", b"Mine,Output\nA,10\nB,20\n"),
            file_type="csv",
        )
        run_result, error = __import__("reporting.views", fromlist=["run_analysis"]).run_analysis(self.dataset)
        self.assertIsNone(error, msg=error)

    def test_generate_and_download_report(self):
        response = self.client.post(reverse("reporting:generate_report", args=[self.dataset.pk]))
        self.assertEqual(response.status_code, 302)
        report = GeneratedReport.objects.get()
        self.assertTrue(report.file.name.endswith(".pdf"))
        self.assertGreater(report.file.size, 1000)
        download = self.client.get(reverse("reporting:report_download", args=[report.pk]))
        self.assertEqual(download.status_code, 200)
        self.assertIn(b"%PDF", b"".join(download.streaming_content)[:200])

    def test_report_ownership(self):
        report = GeneratedReport.objects.create(
            user=self.user, dataset=self.dataset, title="Mine report", file="reports/missing.pdf"
        )
        other = User.objects.create_user("intruder", password="TestPass!123")
        self.client.force_login(other)
        self.assertEqual(self.client.get(reverse("reporting:report_detail", args=[report.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("reporting:report_download", args=[report.pk])).status_code, 404)


@override_settings(MEDIA_ROOT=MEDIA_ROOT, MONGO_DB="", GEMINI_API_KEY="")
class DashboardTests(TestCase):
    def test_empty_state(self):
        user = User.objects.create_user("empty", password="TestPass!123")
        self.client.force_login(user)
        response = self.client.get(reverse("reporting:dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No datasets yet")
        self.assertEqual(response.context["total_datasets"], 0)

    def test_dynamic_statistics(self):
        user = User.objects.create_user("active", password="TestPass!123")
        Dataset.objects.create(
            user=user, name="A", file=csv_upload("a.csv", b"x\n1\n2\n"), file_type="csv", record_count=2
        )
        Dataset.objects.create(
            user=user, name="B", file=csv_upload("b.csv", b"x\n1\n"), file_type="csv", record_count=1
        )
        self.client.force_login(user)
        response = self.client.get(reverse("reporting:dashboard"))
        self.assertEqual(response.context["total_datasets"], 2)
        self.assertEqual(response.context["total_records"], 3)


@override_settings(MEDIA_ROOT=MEDIA_ROOT, MONGO_DB="", GEMINI_API_KEY="")
class ValidatorTests(TestCase):
    def test_read_xlsx(self):
        uploaded = xlsx_upload()
        error = data_validator.validate_upload(uploaded, 10 * 1024 * 1024)
        self.assertIsNone(error)
        frame, error = data_validator.read_workbook(uploaded)
        self.assertIsNone(error)
        self.assertEqual(frame.shape, (2, 2))

    def test_single_column_csv_is_valid(self):
        uploaded = csv_upload("single.csv", b"value\n1\n2\n")
        self.assertIsNone(data_validator.validate_upload(uploaded, 10 * 1024 * 1024))


@override_settings(MEDIA_ROOT=MEDIA_ROOT, MONGO_DB="", GEMINI_API_KEY="")
class PageRenderingTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("browser", password="TestPass!123")
        self.client.force_login(self.user)

    def test_all_pages_render(self):
        self.assertEqual(self.client.get(reverse("reporting:dashboard")).status_code, 200)
        self.assertEqual(self.client.get(reverse("reporting:profile")).status_code, 200)
        self.assertEqual(self.client.get(reverse("reporting:settings")).status_code, 200)
        self.assertEqual(self.client.get(reverse("reporting:dataset_list")).status_code, 200)
        self.assertEqual(self.client.get(reverse("reporting:dataset_upload")).status_code, 200)
        self.assertEqual(self.client.get(reverse("reporting:analytics_index")).status_code, 200)
        self.assertEqual(self.client.get(reverse("reporting:insights_index")).status_code, 200)
        self.assertEqual(self.client.get(reverse("reporting:assistant_index")).status_code, 200)
        self.assertEqual(self.client.get(reverse("reporting:report_list")).status_code, 200)

        response = self.client.post(
            reverse("reporting:dataset_upload"),
            {
                "name": "Smoke data",
                "file": csv_upload(
                    "smoke.csv",
                    b"Mine_Name,Month,Production_Tonnes,Target_Tonnes,Ash_Percentage\n"
                    b"Alpha,Jan,10,12,18.0\nBeta,Feb,20,18,21.0\n",
                ),
            },
        )
        self.assertEqual(response.status_code, 302)
        dataset = Dataset.objects.get()

        for name in ("dataset_detail", "dataset_preview", "analytics", "ai_insights", "assistant"):
            page = self.client.get(reverse(f"reporting:{name}", args=[dataset.pk]))
            self.assertEqual(page.status_code, 200, name)

        response = self.client.post(reverse("reporting:generate_report", args=[dataset.pk]))
        self.assertEqual(response.status_code, 302)
        report = GeneratedReport.objects.get()
        self.assertEqual(self.client.get(reverse("reporting:report_detail", args=[report.pk])).status_code, 200)

    def test_sample_downloads(self):
        for key in ("production", "quality", "equipment"):
            response = self.client.get(reverse("reporting:download_sample", args=[key]))
            self.assertEqual(response.status_code, 200, key)
            self.assertIn(b",", b"".join(response.streaming_content))

    @override_settings(DEBUG=False)
    def test_error_pages(self):
        response = self.client.get("/this-page-does-not-exist/")
        self.assertEqual(response.status_code, 404)
        self.assertIn("404", response.content.decode())


@override_settings(MEDIA_ROOT=MEDIA_ROOT, MONGO_DB="", GEMINI_API_KEY="")
class RegressionTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("regression", password="TestPass!123")
        self.client.force_login(self.user)

    def upload(self, content, name="regression.csv", dataset_name="Regression data"):
        return self.client.post(
            reverse("reporting:dataset_upload"),
            {"name": dataset_name, "file": csv_upload(name, content)},
        )

    def test_preview_tables_render_persisted_column_names_and_values(self):
        self.assertEqual(
            self.upload(b"Mine_Name,Production_Tonnes\nAlpha,120\nBeta,180\n").status_code,
            302,
        )
        dataset = Dataset.objects.get()
        for url in (
            reverse("reporting:dataset_detail", args=[dataset.pk]),
            reverse("reporting:dataset_preview", args=[dataset.pk]),
            reverse("reporting:analytics", args=[dataset.pk]),
        ):
            html = self.client.get(url).content.decode()
            self.assertIn("<th>Mine_Name</th>", html, url)
            self.assertIn("<th>Production_Tonnes</th>", html, url)
            self.assertIn("Alpha", html, url)
            self.assertIn("120", html, url)

    def test_summary_report_type_is_stored(self):
        self.upload(b"Mine,Output\nA,10\nB,20\n")
        dataset = Dataset.objects.get()
        response = self.client.post(
            reverse("reporting:generate_report", args=[dataset.pk]),
            {"report_type": "summary"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(GeneratedReport.objects.get().report_type, "summary")

    def test_invalid_report_type_falls_back_to_full(self):
        self.upload(b"Mine,Output\nA,10\nB,20\n")
        dataset = Dataset.objects.get()
        self.client.post(
            reverse("reporting:generate_report", args=[dataset.pk]),
            {"report_type": "unknown"},
        )
        self.assertEqual(GeneratedReport.objects.get().report_type, "full")

    def test_chart_payload_is_a_json_array(self):
        import json as json_module
        import re

        self.upload(b"Mine,Production_Tonnes\nA,10\nB,20\n")
        dataset = Dataset.objects.get()
        response = self.client.get(reverse("reporting:analytics", args=[dataset.pk]))
        self.assertIsInstance(response.context["chart_json"], list)
        html = response.content.decode()
        match = re.search(r'<script id="chart-data"[^>]*>(.*?)</script>', html, re.S)
        self.assertIsNotNone(match)
        payload = json_module.loads(match.group(1))
        self.assertIsInstance(payload, list)
        self.assertTrue(payload)
        self.assertIn("id", payload[0])

    def test_missing_cell_total_is_available_to_insights_and_chat(self):
        import pandas as pd

        self.upload(b"Mine,Output\nA,10\nB,\n")
        analysis = AnalysisResult.objects.get()
        quality_notes = analysis.ai_insights["data_quality_observations"][0]
        self.assertIn("of 4", quality_notes)
        self.assertNotIn("of 0", quality_notes)

        facts = data_processor.analyse_dataframe(
            pd.DataFrame({"Mine": ["A", "B"], "Output": [10, None]}), "demo"
        )["ai_facts"]
        self.assertEqual(facts["missing_values"]["total_cells"], 4)
        answer, _ = ai_service.compute_answer("Are there missing values?", facts)
        self.assertIn("out of 4", answer)

    def test_infinity_is_invalid_and_excluded_from_statistics(self):
        import pandas as pd

        result = data_processor.analyse_dataframe(
            pd.DataFrame({"x": [1.0, float("inf"), float("nan"), 4.0]})
        )
        stats = result["statistical_summary"]["numeric_stats"]["x"]
        self.assertEqual(stats["count"], 2)
        self.assertEqual(stats["mean"], 2.5)
        self.assertEqual(stats["sum"], 5.0)
        self.assertEqual(stats["max"], 4.0)
        self.assertEqual(stats["invalid_values"], 1)
        self.assertEqual(
            result["statistical_summary"]["invalid_numeric_values"].get("x"), 1
        )

    def test_missing_values_and_duplicates_are_measured(self):
        self.upload(b"Mine,Output\nA,10\nA,10\nB,\n")
        analysis = AnalysisResult.objects.get()
        self.assertEqual(analysis.missing_values_summary["total_missing_cells"], 1)
        self.assertEqual(analysis.duplicate_summary["duplicate_rows"], 1)

    def test_chat_history_persists_and_stays_private(self):
        self.upload(b"Mine,Output\nA,10\nB,20\n")
        dataset = Dataset.objects.get()
        response = self.client.post(
            reverse("reporting:assistant", args=[dataset.pk]),
            {"message": "What is the total production?"},
        )
        self.assertEqual(response.status_code, 302)
        message = ChatMessage.objects.get()
        self.assertEqual(message.user, self.user)
        self.assertEqual(message.dataset, dataset)
        self.assertTrue(message.response)

        page = self.client.get(reverse("reporting:assistant", args=[dataset.pk]))
        self.assertContains(page, "What is the total production?")

        other = User.objects.create_user("outsider", password="TestPass!123")
        self.client.force_login(other)
        self.assertEqual(
            self.client.get(reverse("reporting:assistant", args=[dataset.pk])).status_code,
            404,
        )

    def test_reanalyse_keeps_single_analysis_record(self):
        self.upload(b"Mine,Output\nA,10\nB,20\n")
        dataset = Dataset.objects.get()
        response = self.client.post(reverse("reporting:reanalyse", args=[dataset.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(AnalysisResult.objects.filter(dataset=dataset).count(), 1)
        dataset.refresh_from_db()
        self.assertEqual(dataset.analysis_status, Dataset.STATUS_COMPLETED)

    def test_report_with_many_columns_missing_values_and_long_text(self):
        import pandas as pd

        frame = pd.DataFrame(
            {
                "Mine_Name": ["A very long mine name " * 20, "B"] * 25,
                "Production_Tonnes": [100, None] * 25,
                "Ash_Pct": [18.5, 20.0] * 25,
                "Notes": ["long descriptive text " * 30, ""] * 25,
            }
        )
        for index in range(12):
            frame[f"Extra_Metric_{index}"] = range(50)
        dataset = Dataset.objects.create(
            user=self.user,
            name="Wide dataset",
            file=csv_upload("wide.csv", b"Mine,Output\nA,1\n"),
            file_type="csv",
        )
        analysis = data_processor.analyse_dataframe(frame, dataset.name)
        from . import views

        views.run_analysis(dataset)
        response = self.client.post(reverse("reporting:generate_report", args=[dataset.pk]))
        self.assertEqual(response.status_code, 302)
        report = GeneratedReport.objects.get()
        with report.file.open("rb") as handle:
            self.assertEqual(handle.read(4), b"%PDF")
        self.assertGreater(report.file.size, 2000)
        self.assertTrue(analysis["statistical_summary"]["rows"] == 50)


@override_settings(MEDIA_ROOT=MEDIA_ROOT, MONGO_DB="", GEMINI_API_KEY="")
class BrandAndMongoTests(TestCase):
    def setUp(self):
        mongo_service._client = None

    def test_logo_assets_are_present_and_valid(self):
        image_dir = Path(settings.BASE_DIR) / "static" / "img"
        for name in (
            "favicon.svg", "logo-mark.svg", "logo-mark-dark.svg",
            "logo-full.svg", "logo-full-dark.svg",
        ):
            content = (image_dir / name).read_bytes()
            self.assertIn(b"<svg", content, name)
            self.assertIn(b"CoalReport AI", content, name)
        for name in ("logo-mark-light.png", "logo-mark-dark.png"):
            self.assertTrue((image_dir / name).read_bytes().startswith(b"\x89PNG"), name)

    def test_branding_rendered_on_public_and_private_pages(self):
        self.assertIn(b"favicon.svg", self.client.get(reverse("reporting:landing")).content)
        self.assertIn(b"logo-mark.svg", self.client.get(reverse("reporting:landing")).content)
        self.assertIn(b"logo-full.svg", self.client.get(reverse("reporting:login")).content)
        self.assertIn(b"logo-full.svg", self.client.get(reverse("reporting:register")).content)
        user = User.objects.create_user("branduser", password="TestPass!123")
        self.client.force_login(user)
        self.assertIn(
            b"logo-mark-dark.svg",
            self.client.get(reverse("reporting:dashboard")).content,
        )

    def test_mongo_disabled_degrades_gracefully(self):
        self.assertFalse(mongo_service.is_available())
        self.assertFalse(
            mongo_service.record_event("chat", User(pk=1, username="u"), Dataset(pk=1, name="d"), "x", "ai")
        )
        self.assertEqual(mongo_service.recent_events(User(pk=1)), [])

    @override_settings(MONGO_DB="mongodb://example.invalid", MONGO_DB_NAME="coalreport_test")
    def test_mongo_events_are_owner_scoped(self):
        inserted = []
        queries = []

        class Collection:
            def insert_one(self, doc):
                inserted.append(doc)

            def find(self, query):
                queries.append(query)
                return self

            def sort(self, *args):
                return self

            def limit(self, *args):
                return []

        class Database:
            def __getitem__(self, name):
                return Collection()

        class Client:
            def __getitem__(self, name):
                return Database()

        class Admin:
            def command(self, name):
                return {"ok": 1}

        fake = Client()
        fake.admin = Admin()
        with mock.patch.object(mongo_service, "_get_client", return_value=fake):
            user = User.objects.create_user("mongo_user", password="TestPass!123")
            dataset = Dataset.objects.create(
                user=user, name="Mongo data", file=csv_upload(), file_type="csv"
            )
            self.assertTrue(
                mongo_service.record_event("chat", user, dataset, "A grounded answer", "ai")
            )
            self.assertEqual(inserted[0]["user_id"], str(user.pk))
            self.assertEqual(inserted[0]["dataset_id"], str(dataset.pk))
            mongo_service.recent_events(user, dataset_id=dataset.pk)
            self.assertEqual(queries[0]["user_id"], str(user.pk))
            self.assertEqual(queries[0]["dataset_id"], str(dataset.pk))


def tearDownModule():
    shutil.rmtree(MEDIA_ROOT, ignore_errors=True)
