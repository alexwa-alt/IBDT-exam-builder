"""Save photo-bank decisions made on the website (Approve, Reject, Retire) into the catalogue in Drive.

Called by review_apply.py when a review request holds "photos": [{"id", "status", "reason"}]. For each photo it
sets the catalogue row's status cell and fills in reviewed_by, reviewed_on and review_note (adding those columns
at the end of row 1 if the catalogue doesn't have them). Nothing else in the catalogue is touched.

A Google Sheet catalogue is edited cell by cell through the Google Sheets API, so other people's edits are kept.
That needs the Sheets API turned on in the robot account's Google Cloud project, and edit access to the Sheet
(README, "Photo bank"). A catalogue.xlsx or catalogue.csv is downloaded, edited and uploaded again.
"""
import csv
import datetime
import io
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "generator"))
import photos  # noqa: E402

STATUSES = {"approved", "rejected", "retired", "candidate"}
REVIEW_COLUMNS = ["status", "reviewed_by", "reviewed_on", "review_note"]
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def row_ids(table):
    """{photo id: row index in table} using the same ids as photos.check."""
    if not table:
        return {}
    heads = [photos._key(h) for h in table[0]]
    out = {}
    for i, row in enumerate(table[1:], start=1):
        r = {h: str(v).strip() for h, v in zip(heads, row) if h}
        if not any(r.values()):
            continue
        name = r.get("file", "")
        pid = photos.slug(r.get("id") or Path(name).stem) or f"row-{i + 1}"
        out.setdefault(pid, i)
    return out


def changes(table, decisions, by, when=None):
    """The cells to write: ({(row index, column index): value}, [ids not found]). Row 0 is the headings.

    decisions: [{"id", "status", "reason"}]. Missing review columns are added after the last heading."""
    when = (when or datetime.date.today()).isoformat()
    heads = [photos._key(h) for h in (table[0] if table else [])]
    cells, col = {}, {}
    for name in REVIEW_COLUMNS:
        if name in heads:
            col[name] = heads.index(name)
        else:
            col[name] = len(heads)
            heads.append(name)
            cells[(0, col[name])] = name
    ids, missing = row_ids(table), []
    for d in decisions:
        i = ids.get(photos.slug(d["id"]))
        if i is None:
            missing.append(d["id"])
            continue
        cells[(i, col["status"])] = d["status"]
        cells[(i, col["reviewed_by"])] = by[:60]
        cells[(i, col["reviewed_on"])] = when
        cells[(i, col["review_note"])] = " ".join(str(d.get("reason") or "").split())[:500]
    return cells, missing


def column_letter(n):
    s = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def apply_sheet(drive, file_id, decisions, by):
    from googleapiclient.discovery import build
    from googleapiclient.errors import HttpError
    sheets = build("sheets", "v4", credentials=drive.svc._http.credentials, cache_discovery=False)
    try:
        meta = sheets.spreadsheets().get(spreadsheetId=file_id, fields="sheets.properties.title").execute()
        title = meta["sheets"][0]["properties"]["title"]
        quoted = "'" + title.replace("'", "''") + "'"
        table = sheets.spreadsheets().values().get(spreadsheetId=file_id, range=quoted).execute().get("values", [])
        cells, missing = changes(table, decisions, by)
        data = [{"range": f"{quoted}!{column_letter(c)}{r + 1}", "values": [[v]]} for (r, c), v in cells.items()]
        if data:
            sheets.spreadsheets().values().batchUpdate(spreadsheetId=file_id, body={
                "valueInputOption": "RAW", "data": data}).execute()
    except HttpError as e:
        text = str(e)
        if "SERVICE_DISABLED" in text or "has not been used in project" in text or "it is disabled" in text:
            raise RuntimeError("the Google Sheets API is turned off for the robot account's Google Cloud project: "
                               "turn it on (README, 'Photo bank')") from e
        if e.resp.status in (403, 404):
            raise RuntimeError("the robot account can read the photos catalogue but not edit it: share the "
                               "catalogue Sheet with it as Editor (README, 'Photo bank')") from e
        raise
    return missing


def apply_file(drive, cat, decisions, by, work):
    """A catalogue.xlsx or catalogue.csv: edit a downloaded copy and upload it again."""
    path = photos.download_catalogue(drive, cat, work)
    if path.suffix == ".csv":
        table = list(csv.reader(io.StringIO(path.read_text(encoding="utf-8-sig"))))
        cells, missing = changes(table, decisions, by)
        for (r, c), v in cells.items():
            while len(table) <= r:
                table.append([])
            table[r] += [""] * (c + 1 - len(table[r]))
            table[r][c] = v
        buf = io.StringIO()
        csv.writer(buf).writerows(table)
        data, mime = buf.getvalue().encode("utf-8"), "text/csv"
    else:
        import openpyxl
        wb = openpyxl.load_workbook(path)
        ws = wb.worksheets[0]
        table = [["" if v is None else str(v) for v in row] for row in ws.iter_rows(values_only=True)]
        cells, missing = changes(table, decisions, by)
        for (r, c), v in cells.items():
            ws.cell(row=r + 1, column=c + 1, value=v)
        buf = io.BytesIO()
        wb.save(buf)
        data, mime = buf.getvalue(), XLSX
    try:
        drive.update(cat["id"], data, mime)
    except Exception as e:  # noqa: BLE001
        if getattr(getattr(e, "resp", None), "status", None) == 403:
            raise RuntimeError("the robot account can read the photos catalogue but not edit it: give it Contributor "
                               "on the photos folder (README, 'Photo bank')") from e
        raise
    return missing


def apply(drive, decisions, by, work):
    """Save the decisions; returns the ids that aren't in the catalogue. Raises RuntimeError with a plain message."""
    decisions = [d for d in decisions if d.get("status") in STATUSES and d.get("id")]
    if not decisions:
        return []
    cat, _files = photos.find_drive(drive)
    if not cat:
        raise RuntimeError("there is no photos/catalogue in Drive")
    if cat["mimeType"] == photos.SHEET:
        return apply_sheet(drive, cat["id"], decisions, by)
    return apply_file(drive, cat, decisions, by, work)


# ---------------------------------------------------------------- adding rows (collect_photos.py)
def new_cells(table, records):
    """(new headings, rows to append) for records ({column name: value}) under the catalogue's headings.

    Columns the catalogue lacks are added after its last heading; the rows follow the (extended) headings."""
    heads = [photos._key(h) for h in (table[0] if table else [])]
    raw = list(table[0]) if table else []
    for rec in records:
        for k in rec:
            if k not in heads:
                heads.append(k)
                raw.append(k)
    rows = [[str(rec.get(h, "")) for h in heads] for rec in records]
    return raw, rows


def append_sheet(drive, file_id, records):
    from googleapiclient.discovery import build
    sheets = build("sheets", "v4", credentials=drive.svc._http.credentials, cache_discovery=False)
    meta = sheets.spreadsheets().get(spreadsheetId=file_id, fields="sheets.properties.title").execute()
    quoted = "'" + meta["sheets"][0]["properties"]["title"].replace("'", "''") + "'"
    table = sheets.spreadsheets().values().get(spreadsheetId=file_id, range=quoted).execute().get("values", [])
    heads, rows = new_cells(table, records)
    if not table or heads != table[0]:
        sheets.spreadsheets().values().update(spreadsheetId=file_id, range=f"{quoted}!A1",
                                              valueInputOption="RAW", body={"values": [heads]}).execute()
    sheets.spreadsheets().values().append(spreadsheetId=file_id, range=f"{quoted}!A1", valueInputOption="RAW",
                                          insertDataOption="INSERT_ROWS", body={"values": rows}).execute()


def append_file(drive, cat, records, work):
    path = photos.download_catalogue(drive, cat, work)
    if path.suffix == ".csv":
        table = list(csv.reader(io.StringIO(path.read_text(encoding="utf-8-sig"))))
        heads, rows = new_cells(table, records)
        buf = io.StringIO()
        csv.writer(buf).writerows([heads] + table[1:] + rows)
        data, mime = buf.getvalue().encode("utf-8"), "text/csv"
    else:
        import openpyxl
        wb = openpyxl.load_workbook(path)
        ws = wb.worksheets[0]
        table = [["" if v is None else str(v) for v in row] for row in ws.iter_rows(values_only=True)]
        heads, rows = new_cells(table, records)
        for c, h in enumerate(heads, start=1):
            ws.cell(row=1, column=c, value=h)
        for r in rows:
            ws.append(r)
        buf = io.BytesIO()
        wb.save(buf)
        data, mime = buf.getvalue(), XLSX
    drive.update(cat["id"], data, mime)


def append(drive, cat, records, work):
    """Add catalogue rows ({column: value}) at the end of the catalogue (a Google Sheet, .xlsx or .csv)."""
    if not records:
        return
    if cat["mimeType"] == photos.SHEET:
        append_sheet(drive, cat["id"], records)
    else:
        append_file(drive, cat, records, work)
