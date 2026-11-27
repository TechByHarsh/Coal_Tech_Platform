"""File validation helpers for uploaded datasets.

Never trust the file extension alone: we check size, magic bytes, decoding and
the actual parseability of the CSV/XLSX content.
"""
import csv
import io
import os
import zipfile

ALLOWED_EXTENSIONS = {".csv", ".xlsx"}
XLSX_MAGIC = b"PK\x03\x04"


def get_extension(filename):
    return os.path.splitext(filename.lower())[1]


def detect_file_type(uploaded):
    """Return 'csv'/'xlsx' or None. Also used when naming stored files."""
    ext = get_extension(uploaded.name)
    if ext in (".csv", ".xlsx"):
        return ext.lstrip(".")
    return None


def _reset(uploaded):
    try:
        uploaded.seek(0)
    except (AttributeError, OSError, ValueError):
        pass


def validate_upload(uploaded, max_bytes):
    """Return an error string if invalid, otherwise None.

    Leaves the uploaded stream rewound so it can be read again afterwards.
    """
    ext = get_extension(uploaded.name)
    if ext not in ALLOWED_EXTENSIONS:
        return "Only CSV and XLSX files are supported."

    size = getattr(uploaded, "size", 0) or 0
    if size == 0:
        return "The uploaded file is empty."
    if size > max_bytes:
        mb = max_bytes // (1024 * 1024)
        return f"The file is too large. Maximum allowed size is {mb} MB."

    _reset(uploaded)
    head = uploaded.read(4)
    _reset(uploaded)

    if ext == ".xlsx":
        if not head.startswith(XLSX_MAGIC):
            return "The file does not appear to be a valid XLSX workbook."
        return _validate_xlsx(uploaded)

    # CSV: must be decodable text, not a binary/zip payload.
    if head.startswith(XLSX_MAGIC) or b"\x00" in head:
        return "The CSV file contains binary data and cannot be read."
    return _validate_csv(uploaded)


def _validate_csv(uploaded):
    raw = uploaded.read()
    _reset(uploaded)
    if not raw.strip():
        return "The CSV file contains no data."
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = raw.decode("latin-1")
        except UnicodeDecodeError:
            return "The CSV file uses an unsupported text encoding."
    sample = text[:8192]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    try:
        rows = list(csv.reader(io.StringIO(text), dialect))
    except csv.Error:
        return "The CSV file has an invalid structure."
    if not rows:
        return "The CSV file contains no data."
    header = rows[0]
    if len(header) == 0 or all(not str(cell).strip() for cell in header):
        return "The CSV file has no header row."
    if len(header) == 1 and len(rows) > 1 and "," not in text[:512]:
        # A single-column CSV is still valid; no error.
        pass
    return None


def _validate_xlsx(uploaded):
    try:
        from openpyxl import load_workbook

        _reset(uploaded)
        wb = load_workbook(filename=uploaded, read_only=True, data_only=True)
        try:
            ws = wb[wb.sheetnames[0]]
            rows = ws.iter_rows(min_row=1, max_row=2, values_only=True)
            first = next(rows, None)
            if first is None or all(cell is None for cell in first):
                return "The workbook's first sheet is empty."
            if all(not str(cell).strip() if cell is not None else True for cell in first):
                return "The workbook's first sheet has no header row."
        finally:
            wb.close()
    except (zipfile.BadZipFile, KeyError, IndexError, ValueError, OSError):
        return "The XLSX workbook is corrupt or cannot be read."
    except Exception:
        return "The XLSX workbook could not be validated."
    finally:
        _reset(uploaded)
    return None


def read_workbook(uploaded):
    """Read a validated uploaded file into a pandas DataFrame.

    Returns (DataFrame, error_message).
    """
    import pandas as pd

    file_type = detect_file_type(uploaded)
    _reset(uploaded)
    try:
        if file_type == "xlsx":
            df = pd.read_excel(uploaded, engine="openpyxl")
        else:
            try:
                df = pd.read_csv(uploaded, encoding="utf-8-sig")
            except UnicodeDecodeError:
                _reset(uploaded)
                df = pd.read_csv(uploaded, encoding="latin-1")
    except Exception as exc:
        return None, f"Unable to read the dataset: {exc}"
    finally:
        _reset(uploaded)

    if df is None or df.empty:
        return None, "The dataset contains no readable rows."
    if df.shape[1] == 0:
        return None, "The dataset contains no columns."

    df = df.dropna(how="all").dropna(axis=1, how="all")
    df = _normalise_columns(df)
    if df.shape[1] == 0 or df.shape[0] == 0:
        return None, "The dataset contains no usable data after cleaning."
    return df, None


def _normalise_columns(df):
    cols = []
    seen = {}
    for idx, col in enumerate(df.columns):
        name = str(col).strip() or f"Column_{idx + 1}"
        if name in seen:
            seen[name] += 1
            name = f"{name}_{seen[name]}"
        else:
            seen[name] = 1
        cols.append(name)
    df.columns = cols
    return df
