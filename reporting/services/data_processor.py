"""Pandas/NumPy analysis engine.

The engine is schema-agnostic: it detects column roles from names *and* data,
computes explainable statistics and quality flags, adds mining-specific
intelligence only when the required columns actually exist, and emits compact
chart specifications for Chart.js.
"""
import math
import re

import numpy as np
import pandas as pd

# ---------------------------------------------------------------------------
# JSON-safe conversion helpers
# ---------------------------------------------------------------------------


def to_builtin(value):
    """Convert numpy/pandas scalars, timestamps and NaN into JSON-safe values."""
    if value is None:
        return None
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        f = float(value)
        return None if not math.isfinite(f) else round(f, 4)
    if isinstance(value, (np.bool_,)):
        return bool(value)
    if isinstance(value, float):
        return None if not math.isfinite(value) else round(value, 4)
    if value is pd.NaT:
        return None
    if isinstance(value, (pd.Timestamp,)):
        return value.isoformat()
    if isinstance(value, (np.datetime64,)):
        return str(value)
    if isinstance(value, (list, tuple)):
        return [to_builtin(v) for v in value]
    if isinstance(value, dict):
        return {str(k): to_builtin(v) for k, v in value.items()}
    if isinstance(value, (str, int, bool)):
        return value
    return str(value)


def clean_records(frame, limit=None):
    if limit is not None:
        frame = frame.head(limit)
    return to_builtin(frame.to_dict(orient="records"))


# ---------------------------------------------------------------------------
# Column classification
# ---------------------------------------------------------------------------

KEYWORDS = {
    "production": ("production", "produced", "output", "tonnes", "tonnage", "dispatch", "despatch", "target", "mines", "产量"),
    "quality": ("ash", "moisture", "sulphur", "sulfur", "calorific", "volatile", "grade", "quality", "cv"),
    "equipment": ("operating_hours", "downtime", "maintenance", "equipment", "availability", "utilisation", "utilization", "oee", "hours"),
    "geological": ("borehole", "bore_hole", "depth", "seam", "thickness", "core", "drill", "lithology", "strata", "geological"),
    "mine": ("mine", "colliery", "pit", "property"),
    "date": ("date", "month", "year", "period", "time", "quarter"),
    "percentage": ("percent", "percentage", "pct", "ash_", "moisture_", "sulphur_", "sulfur_", "recovery", "efficiency"),
    "sample": ("sample", "borehole_id", "sample_id"),
}


def normalise_name(name):
    return re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_")


def matches(name, group):
    n = normalise_name(name)
    return any(keyword in n for keyword in KEYWORDS.get(group, ()))


def numeric_series(series):
    """Return a numeric view of a Series and count unusable values.

    Non-numeric text and non-finite values (infinity / -infinity) are treated as
    invalid and excluded from every downstream statistic. Genuine missing cells
    are reported separately by the missing-values summary and are not double
    counted here.
    """
    if pd.api.types.is_numeric_dtype(series):
        converted = series.astype(float)
    else:
        converted = pd.to_numeric(
            series.astype(str).str.strip().replace({"": None, "nan": None, "None": None}),
            errors="coerce",
        ).astype(float)
    finite = np.isfinite(converted.to_numpy(dtype=float, na_value=np.nan))
    invalid_mask = series.notna() & ~pd.Series(finite, index=series.index)
    invalid = int(invalid_mask.sum())
    return converted.mask(invalid_mask).astype(float), invalid


def classify_columns(df):
    """Return {column: semantic_type} using names plus data characteristics."""
    result = {}
    for col in df.columns:
        series = df[col]
        non_null = series.dropna()
        n = normalise_name(col)

        if pd.api.types.is_datetime64_any_dtype(series):
            result[col] = "date"
            continue
        if pd.api.types.is_bool_dtype(series):
            result[col] = "categorical"
            continue
        if pd.api.types.is_numeric_dtype(series):
            if matches(col, "percentage") or (
                non_null.between(0, 100).mean() > 0.95 and non_null.nunique() <= 100
            ):
                result[col] = "percentage"
            else:
                result[col] = "numeric"
            continue

        # Object / string columns: look at the data.
        if non_null.empty:
            result[col] = "empty"
            continue
        sample = non_null.astype(str).head(200)
        converted, invalid = numeric_series(sample)
        numeric_ratio = 1 - (invalid / max(len(sample), 1))
        name_hints_numeric = any(
            matches(col, group) for group in ("production", "quality", "equipment", "geological", "date")
        )
        if numeric_ratio > 0.85 or (name_hints_numeric and numeric_ratio > 0.4):
            result[col] = (
                "percentage" if matches(col, "percentage") else "numeric_like"
            )
            continue
        parsed_dates = pd.to_datetime(sample, errors="coerce", format="mixed")
        date_ratio = parsed_dates.notna().mean()
        if date_ratio > 0.8 and (matches(col, "date") or date_ratio > 0.95):
            result[col] = "date"
            continue
        if matches(col, "date"):
            result[col] = "date_like"
            continue
        unique_ratio = non_null.nunique() / max(len(non_null), 1)
        if unique_ratio < 0.05 and non_null.nunique() <= 20:
            result[col] = "categorical"
        elif matches(col, "mine") or matches(col, "sample") or matches(col, "equipment"):
            result[col] = "categorical"
        else:
            result[col] = "text"
    return result


# ---------------------------------------------------------------------------
# Statistics and quality
# ---------------------------------------------------------------------------


def statistical_summary(df, semantics):
    numeric_cols = [c for c in df.columns if semantics[c] in ("numeric", "numeric_like", "percentage")]
    per_column = {}
    for col in numeric_cols:
        values, invalid = numeric_series(df[col])
        valid = values.dropna()
        entry = {
            "count": int(valid.size),
            "missing": int(df[col].isna().sum()),
            "invalid_values": invalid,
            "mean": to_builtin(valid.mean()) if not valid.empty else None,
            "median": to_builtin(valid.median()) if not valid.empty else None,
            "min": to_builtin(valid.min()) if not valid.empty else None,
            "max": to_builtin(valid.max()) if not valid.empty else None,
            "sum": to_builtin(valid.sum()) if not valid.empty else None,
            "std": to_builtin(valid.std()) if valid.size > 1 else None,
            "unique": int(valid.nunique()),
        }
        per_column[col] = entry

    categorical_cols = [c for c in df.columns if semantics[c] in ("categorical", "text", "date_like")]
    categorical = {}
    for col in categorical_cols:
        counts = df[col].dropna().astype(str).value_counts().head(10)
        categorical[col] = {
            "unique": int(df[col].nunique(dropna=True)),
            "top_values": [{"value": str(k), "count": int(v)} for k, v in counts.items()],
        }

    return {
        "rows": int(df.shape[0]),
        "columns": int(df.shape[1]),
        "numeric_columns": len(numeric_cols),
        "categorical_columns": len(categorical_cols),
        "date_columns": sum(1 for c in df.columns if semantics[c] in ("date", "date_like")),
        "total_cells": int(df.shape[0] * df.shape[1]),
        "numeric_stats": per_column,
        "categorical_stats": categorical,
    }


def column_information(df, semantics):
    info = []
    for col in df.columns:
        series = df[col]
        non_null = series.dropna()
        invalid = 0
        if semantics[col] in ("numeric", "numeric_like", "percentage"):
            _, invalid = numeric_series(series)
        info.append(
            {
                "name": str(col),
                "dtype": str(series.dtype),
                "semantic_type": semantics[col],
                "missing_count": int(series.isna().sum()),
                "missing_pct": round(float(series.isna().mean() * 100), 2),
                "unique_count": int(series.nunique(dropna=True)),
                "invalid_numeric": invalid,
                "is_empty": bool(series.isna().all()),
                "sample": [to_builtin(v) for v in non_null.head(3).tolist()],
            }
        )
    return info


def missing_values_summary(df):
    per_col = {}
    for col in df.columns:
        count = int(df[col].isna().sum())
        if count:
            per_col[col] = {
                "count": count,
                "percentage": round(float(df[col].isna().mean() * 100), 2),
            }
    total = int(df.isna().sum().sum())
    cells = max(df.shape[0] * df.shape[1], 1)
    return {
        "total_missing_cells": total,
        "total_cells": cells,
        "missing_percentage": round(total / cells * 100, 2),
        "columns_with_missing": per_col,
        "empty_columns": [str(c) for c in df.columns if df[c].isna().all()],
        "complete": total == 0,
    }


def duplicate_summary(df):
    dupes = int(df.duplicated().sum())
    return {
        "duplicate_rows": dupes,
        "percentage": round(dupes / max(len(df), 1) * 100, 2),
        "complete": dupes == 0,
    }


def outlier_summary(df, semantics):
    flags = {}
    explanation = (
        "Outliers are flagged with the Interquartile Range (IQR) rule: values below "
        "Q1 − 1.5×IQR or above Q3 + 1.5×IQR. They are statistical observations that "
        "warrant review, not confirmed errors or operational failures."
    )
    for col in df.columns:
        if semantics[col] not in ("numeric", "numeric_like", "percentage"):
            continue
        values, _ = numeric_series(df[col])
        valid = values.dropna()
        if valid.size < 4:
            continue
        q1, q3 = valid.quantile(0.25), valid.quantile(0.75)
        iqr = q3 - q1
        if not np.isfinite(iqr) or iqr <= 0:
            continue
        lower, upper = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        mask = (valid < lower) | (valid > upper)
        count = int(mask.sum())
        if not count:
            continue
        flags[str(col)] = {
            "count": count,
            "percentage": round(count / max(valid.size, 1) * 100, 2),
            "lower_bound": to_builtin(lower),
            "upper_bound": to_builtin(upper),
            "examples": [to_builtin(v) for v in valid[mask].head(5).tolist()],
        }
    return {"flagged_columns": flags, "total_flagged": sum(v["count"] for v in flags.values()), "explanation": explanation, "complete": not flags}


def invalid_numeric_summary(df, semantics):
    result = {}
    for col in df.columns:
        if semantics[col] not in ("numeric", "numeric_like", "percentage"):
            continue
        _, invalid = numeric_series(df[col])
        if invalid:
            result[str(col)] = invalid
    return result


# ---------------------------------------------------------------------------
# Mining-specific intelligence (only when columns genuinely support it)
# ---------------------------------------------------------------------------


def _numeric_cols(df, semantics, group):
    return [
        c for c in df.columns
        if semantics[c] in ("numeric", "numeric_like", "percentage") and matches(c, group)
    ]


def _label_cols(df, semantics, group):
    return [
        c for c in df.columns
        if semantics[c] in ("categorical", "text", "date_like") and matches(c, group)
    ]


def _group_metric(df, label_col, value_col, how="sum", limit=10):
    values, _ = numeric_series(df[value_col])
    work = pd.DataFrame({"label": df[label_col].astype(str), "value": values}).dropna()
    if work.empty:
        return []
    grouped = work.groupby("label")["value"]
    result = grouped.sum() if how == "sum" else grouped.mean()
    result = result.sort_values(ascending=False).head(limit)
    return [
        {"label": str(k), "value": to_builtin(v)} for k, v in result.items()
    ]


def mining_insights(df, semantics, stats):
    """Compute domain insights. Every metric is guarded by column availability."""
    insights = {"domains": [], "production": {}, "quality": {}, "equipment": {}, "geological": {}}

    # ---- Coal production -------------------------------------------------
    production_cols = _numeric_cols(df, semantics, "production")
    target_cols = [c for c in production_cols if matches(c, "production") and ("target" in normalise_name(c))]
    actual_cols = [c for c in production_cols if c not in target_cols]
    mine_cols = _label_cols(df, semantics, "mine")
    month_cols = [c for c in df.columns if "month" in normalise_name(c)]
    year_cols = [c for c in df.columns if "year" in normalise_name(c)]

    if production_cols:
        insights["domains"].append("Coal Production")
        metrics = {}
        for col in production_cols:
            s = stats["numeric_stats"].get(col, {})
            metrics[col] = {
                "total": s.get("sum"),
                "average": s.get("mean"),
                "maximum": s.get("max"),
                "minimum": s.get("min"),
            }
        insights["production"]["metrics"] = metrics
        if mine_cols and actual_cols:
            insights["production"]["by_mine"] = {
                col: _group_metric(df, mine_cols[0], col) for col in actual_cols[:3]
            }
        if actual_cols and target_cols:
            actual_total = stats["numeric_stats"].get(actual_cols[0], {}).get("sum") or 0
            target_total = stats["numeric_stats"].get(target_cols[0], {}).get("sum") or 0
            achievement = round(actual_total / target_total * 100, 2) if target_total else None
            insights["production"]["versus_target"] = {
                "actual_column": actual_cols[0],
                "target_column": target_cols[0],
                "actual_total": to_builtin(actual_total),
                "target_total": to_builtin(target_total),
                "achievement_percentage": achievement,
            }
        if actual_cols and month_cols:
            values, _ = numeric_series(df[actual_cols[0]])
            work = pd.DataFrame({"month": df[month_cols[0]].astype(str), "value": values}).dropna()
            if not work.empty:
                trend = work.groupby("month")["value"].sum()
                if year_cols:
                    work["year"] = df[year_cols[0]].astype(str)
                    trend = work.groupby(["year", "month"])["value"].sum()
                ordered = [{"label": " / ".join(k) if isinstance(k, tuple) else str(k), "value": to_builtin(v)} for k, v in trend.items()]
                insights["production"]["monthly_trend"] = ordered[:36]

    # ---- Coal quality ----------------------------------------------------
    quality_cols = _numeric_cols(df, semantics, "quality")
    if quality_cols:
        insights["domains"].append("Coal Quality")
        insights["quality"]["metrics"] = {
            col: {
                "average": stats["numeric_stats"].get(col, {}).get("mean"),
                "minimum": stats["numeric_stats"].get(col, {}).get("min"),
                "maximum": stats["numeric_stats"].get(col, {}).get("max"),
                "samples": stats["numeric_stats"].get(col, {}).get("count"),
            }
            for col in quality_cols
        }
        sample_cols = _label_cols(df, semantics, "sample")
        if sample_cols:
            insights["quality"]["sample_count"] = int(df[sample_cols[0]].nunique(dropna=True))
            insights["quality"]["sample_column"] = sample_cols[0]

    # ---- Equipment performance ------------------------------------------
    equipment_cols = _numeric_cols(df, semantics, "equipment")
    if equipment_cols:
        insights["domains"].append("Equipment Performance")
        insights["equipment"]["metrics"] = {
            col: {
                "total": stats["numeric_stats"].get(col, {}).get("sum"),
                "average": stats["numeric_stats"].get(col, {}).get("mean"),
            }
            for col in equipment_cols
        }
        eq_labels = [
            c for c in df.columns
            if semantics[c] in ("categorical", "text") and matches(c, "equipment")
        ]
        if eq_labels:
            insights["equipment"]["by_equipment"] = {
                col: _group_metric(df, eq_labels[0], col) for col in equipment_cols[:3]
            }
            insights["equipment"]["equipment_count"] = int(df[eq_labels[0]].nunique(dropna=True))

    # ---- Geological ------------------------------------------------------
    geo_cols = _numeric_cols(df, semantics, "geological")
    if geo_cols or any(matches(c, "geological") for c in df.columns):
        insights["domains"].append("Geological Data")
        insights["geological"]["metrics"] = {
            col: {
                "average": stats["numeric_stats"].get(col, {}).get("mean"),
                "minimum": stats["numeric_stats"].get(col, {}).get("min"),
                "maximum": stats["numeric_stats"].get(col, {}).get("max"),
                "missing": stats["numeric_stats"].get(col, {}).get("missing"),
            }
            for col in geo_cols
        }
        borehole_cols = [c for c in df.columns if "borehole" in normalise_name(c)]
        if borehole_cols:
            insights["geological"]["borehole_count"] = int(df[borehole_cols[0]].nunique(dropna=True))
        geological_missing = sum(
            int(df[c].isna().sum()) for c in df.columns if matches(c, "geological")
        )
        insights["geological"]["missing_observations"] = geological_missing

    if not insights["domains"]:
        insights["domains"].append("Generic Dataset")
    return insights


# ---------------------------------------------------------------------------
# Chart specification generation (Chart.js compatible)
# ---------------------------------------------------------------------------


def _chart(chart_id, chart_type, title, labels, datasets, **extra):
    spec = {
        "id": chart_id,
        "type": chart_type,
        "title": title,
        "labels": [to_builtin(x) for x in labels],
        "datasets": datasets,
    }
    spec.update(extra)
    return spec


def build_charts(df, semantics, stats, mining, missing):
    charts = []
    numeric = [c for c in df.columns if semantics[c] in ("numeric", "numeric_like", "percentage")]
    categorical = [c for c in df.columns if semantics[c] in ("categorical", "text", "date_like")]

    # 1. Mining: production by mine (bar)
    by_mine = mining.get("production", {}).get("by_mine", {})
    for idx, (col, rows) in enumerate(list(by_mine.items())[:2]):
        if rows:
            charts.append(
                _chart(
                    f"mine-production-{idx}", "bar", f"{col} by Mine",
                    [r["label"] for r in rows],
                    [{"label": col, "data": [r["value"] for r in rows]}],
                    y_label=col, note="Grouped sum of reported values.",
                )
            )

    # 2. Production vs target
    vs = mining.get("production", {}).get("versus_target")
    if vs:
        charts.append(
            _chart(
                "production-target", "bar", "Production vs Target",
                ["Total"],
                [
                    {"label": "Actual", "data": [vs["actual_total"]]},
                    {"label": "Target", "data": [vs["target_total"]]},
                ],
                y_label="Tonnes (as recorded)",
                note=f"Achievement: {vs['achievement_percentage']}%" if vs["achievement_percentage"] is not None else "",
            )
        )

    # 3. Monthly trend
    trend = mining.get("production", {}).get("monthly_trend", [])
    if len(trend) >= 2:
        charts.append(
            _chart(
                "production-trend", "line", "Production Trend",
                [r["label"] for r in trend],
                [{"label": "Production", "data": [r["value"] for r in trend]}],
                x_label="Period", y_label="Production",
                note="Values grouped by the detected month/year columns.",
            )
        )

    # 4. Quality averages. Percentages and absolute measurements are never
    #    plotted on the same axis because their scales are not comparable.
    quality = mining.get("quality", {}).get("metrics", {})
    if quality:
        percentage_keys = ("ash", "moisture", "sulphur", "sulfur", "percentage", "pct", "volatile")
        percentage_cols = [
            c for c in quality
            if "%" in str(c) or any(k in normalise_name(c) for k in percentage_keys)
        ]
        measurement_cols = [c for c in quality if c not in percentage_cols]
        for group, chart_id, title, note in (
            (percentage_cols, "quality-percentages", "Average Quality Percentages",
             "Percentages as recorded in the dataset."),
            (measurement_cols, "quality-measurements", "Average Quality Measurements",
             "Values as recorded; units are not assumed."),
        ):
            cols = group[:6]
            values = [quality[c]["average"] for c in cols]
            if cols and any(v is not None for v in values):
                charts.append(
                    _chart(
                        chart_id, "bar", title, cols,
                        [{"label": "Average", "data": values}], note=note,
                    )
                )

    # 5. Equipment comparison
    by_equipment = mining.get("equipment", {}).get("by_equipment", {})
    for idx, (col, rows) in enumerate(list(by_equipment.items())[:2]):
        if rows:
            charts.append(
                _chart(
                    f"equipment-{idx}", "bar", f"{col} by Equipment",
                    [r["label"] for r in rows],
                    [{"label": col, "data": [r["value"] for r in rows]}],
                    note="Grouped values as recorded in the dataset.",
                )
            )

    # 6. Data quality doughnut
    charts.append(
        _chart(
            "data-quality", "doughnut", "Data Completeness",
            ["Complete cells", "Missing cells"],
            [{
                "label": "Cells",
                "data": [
                    missing["total_cells"] - missing["total_missing_cells"],
                    missing["total_missing_cells"],
                ],
            }],
            note="Share of populated versus missing cells across the whole dataset.",
        )
    )

    # 7. Categorical distributions
    for col in categorical:
        if len(charts) >= 9:
            break
        counts = df[col].dropna().astype(str).value_counts().head(10)
        if 1 < len(counts) <= 12 and int(counts.max()) > 1:
            charts.append(
                _chart(
                    f"category-{len(charts)}", "bar", f"Distribution of {col}",
                    [str(k) for k in counts.index],
                    [{"label": "Records", "data": [int(v) for v in counts.values]}],
                    y_label="Records",
                )
            )

    # 8. Numeric distributions (sampled histogram)
    for col in numeric:
        if len(charts) >= 11:
            break
        values, _ = numeric_series(df[col])
        valid = values.dropna()
        if valid.size < 5 or valid.nunique() < 3:
            continue
        if valid.nunique() <= 15:
            counts = valid.value_counts().sort_index()
            labels = [to_builtin(v) for v in counts.index]
            data = [int(v) for v in counts.values]
        else:
            try:
                counts, edges = np.histogram(valid, bins=8)
            except Exception:
                continue
            labels = [f"{to_builtin(edges[i])}–{to_builtin(edges[i + 1])}" for i in range(len(counts))]
            data = [int(v) for v in counts]
        charts.append(
            _chart(
                f"distribution-{len(charts)}", "bar", f"Distribution of {col}",
                labels,
                [{"label": "Frequency", "data": data}],
                x_label=col, y_label="Frequency",
                note="Binned frequencies for review, not a statistical test.",
            )
        )

    # 9. Numeric column means comparison (only when scales are comparable)
    if len(numeric) >= 2:
        means = [
            to_builtin(stats["numeric_stats"][c]["mean"])
            for c in numeric[:8]
        ]
        cols = numeric[:8]
        comparable = (
            all(m is not None and m > 0 for m in means)
            and max(means) / min(means) <= 10
        )
        if comparable:
            charts.append(
                _chart(
                    "numeric-means", "bar", "Column Averages", cols,
                    [{"label": "Mean", "data": means}],
                    note="Averages are only comparable when columns share a unit.",
                )
            )
    return charts[:12]


# ---------------------------------------------------------------------------
# Compact facts for the AI layer
# ---------------------------------------------------------------------------


def compact_facts(df, semantics, stats, mining, missing, duplicates, outliers, dataset_name):
    return to_builtin(
        {
            "dataset_name": dataset_name,
            "rows": stats["rows"],
            "columns": stats["columns"],
            "numeric_columns": stats["numeric_columns"],
            "categorical_columns": stats["categorical_columns"],
            "column_semantics": {str(c): semantics[c] for c in df.columns},
            "numeric_stats": stats["numeric_stats"],
            "categorical_summary": {
                c: v["top_values"][:5] for c, v in stats["categorical_stats"].items()
            },
            "missing_values": {
                "total": missing["total_missing_cells"],
                "total_cells": missing["total_cells"],
                "percentage": missing["missing_percentage"],
                "by_column": missing["columns_with_missing"],
                "empty_columns": missing["empty_columns"],
            },
            "duplicates": duplicates["duplicate_rows"],
            "outliers": {
                c: v["count"] for c, v in outliers["flagged_columns"].items()
            },
            "invalid_numeric_values": invalid_numeric_summary(df, semantics),
            "mining_insights": mining,
        }
    )


def analyse_dataframe(df, dataset_name="Dataset"):
    """Run the full analysis pipeline and return a JSON-serialisable dictionary."""
    df = df.copy()
    semantics = classify_columns(df)
    stats = statistical_summary(df, semantics)
    info = column_information(df, semantics)
    missing = missing_values_summary(df)
    duplicates = duplicate_summary(df)
    outliers = outlier_summary(df, semantics)
    mining = mining_insights(df, semantics, stats)
    charts = build_charts(df, semantics, stats, mining, missing)
    facts = compact_facts(
        df, semantics, stats, mining, missing, duplicates, outliers, dataset_name
    )

    invalid = invalid_numeric_summary(df, semantics)
    if invalid:
        stats["invalid_numeric_values"] = invalid

    return {
        "overview": {
            "rows": stats["rows"],
            "columns": stats["columns"],
            "numeric_columns": stats["numeric_columns"],
            "categorical_columns": stats["categorical_columns"],
            "date_columns": stats["date_columns"],
            "total_cells": stats["total_cells"],
            "column_names": [str(c) for c in df.columns],
            "detected_domains": mining["domains"],
        },
        "statistical_summary": stats,
        "column_information": info,
        "missing_values_summary": missing,
        "duplicate_summary": duplicates,
        "outlier_summary": outliers,
        "mining_insights": mining,
        "chart_metadata": charts,
        "ai_facts": facts,
        "preview_data": clean_records(df, 15),
        "preview_columns": [str(c) for c in df.columns],
    }
