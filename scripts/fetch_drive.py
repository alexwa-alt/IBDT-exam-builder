"""Download the staff-only Google Drive folder (question source + strands workbook), or upload the review pack or
the question catalogue.

Signs in to Drive one of two ways:
  - as a person (preferred when set): GDRIVE_OAUTH_JSON holds {"client_id", "client_secret", "refresh_token"}
    from a one-off sign-in (see README, "Saving files as you"). New files then belong to that person, which is
    needed to create files in a My Drive folder.
  - as a Google service account (a robot Google account): GDRIVE_SERVICE_ACCOUNT_JSON. The robot can read and
    edit existing files, but Google does not let it create new files in a My Drive folder.
Every call passes supportsAllDrives, so the folder may also be in a Shared Drive.

Environment:
  GDRIVE_OAUTH_JSON             optional: sign in as a person (see above)
  GDRIVE_SERVICE_ACCOUNT_JSON   the service account's JSON key (the whole file's contents)
  DRIVE_FOLDER_ID               the id of the top Drive folder (the part of its link after /folders/)

Usage:
  python scripts/fetch_drive.py [--out source]                        download the folder into source/
  python scripts/fetch_drive.py --upload-review build/review_pack.pdf  replace review/DT_bank_review_pack.pdf
  python scripts/fetch_drive.py --upload-catalogue build/DT_question_catalogue.xlsx
                                                                      replace review/DT_question_catalogue.xlsx
"""
import argparse
import io
import json
import os
import sys
from pathlib import Path

from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload, MediaIoBaseDownload

FOLDER = "application/vnd.google-apps.folder"
SHORTCUT = "application/vnd.google-apps.shortcut"
# Google-format files are exported; everything else is downloaded as it is.
EXPORTS = {"application/vnd.google-apps.spreadsheet":
           ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", ".xlsx")}
SKIP_FOLDERS = {"review", "reference", "generation-log", "photos"}   # outputs, generator inputs; not the build's
# The generator's running cost record (types, counts and dollars only; no question content) is the one file taken
# from a skipped folder: the site shows it as cost estimates in the Generate dialog.
KEEP_FROM_SKIPPED = {"generation-log": "costs.json"}
REVIEW_FOLDER, REVIEW_NAME = "review", "DT_bank_review_pack.pdf"
CATALOGUE_NAME = "DT_question_catalogue.xlsx"     # written by scripts/bank_catalogue.py
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
ALL = {"supportsAllDrives": True}
LIST = {"supportsAllDrives": True, "includeItemsFromAllDrives": True}


def fail(msg):
    print(f"::error::{msg}" if os.environ.get("GITHUB_ACTIONS") else f"error: {msg}", file=sys.stderr)
    sys.exit(1)


SCOPES = ["https://www.googleapis.com/auth/drive"]


def user_credentials(raw):
    """Credentials for a person, from GDRIVE_OAUTH_JSON (client id and secret plus a refresh token)."""
    from google.oauth2.credentials import Credentials
    try:
        info = json.loads(raw)
        missing = [k for k in ("client_id", "client_secret", "refresh_token") if not info.get(k)]
    except (json.JSONDecodeError, AttributeError):
        info, missing = None, ["valid JSON"]
    if missing:
        fail(f"GDRIVE_OAUTH_JSON needs {', '.join(missing)}. It should look like "
             '{"client_id": "...", "client_secret": "...", "refresh_token": "..."}.')
    return Credentials(None, refresh_token=info["refresh_token"], client_id=info["client_id"],
                       client_secret=info["client_secret"], token_uri="https://oauth2.googleapis.com/token",
                       scopes=SCOPES)


def service():
    folder = os.environ.get("DRIVE_FOLDER_ID", "").strip()
    if not folder:
        fail("DRIVE_FOLDER_ID is not set. Add the Drive folder id as a repository secret.")
    oauth = os.environ.get("GDRIVE_OAUTH_JSON", "").strip()
    if oauth:
        creds = user_credentials(oauth)
        return build("drive", "v3", credentials=creds, cache_discovery=False), folder, "your Google account"
    raw = os.environ.get("GDRIVE_SERVICE_ACCOUNT_JSON", "").strip()
    if not raw:
        fail("GDRIVE_SERVICE_ACCOUNT_JSON is not set. Add the service account's JSON key as a repository secret.")
    try:
        info = json.loads(raw)
    except json.JSONDecodeError:
        fail("GDRIVE_SERVICE_ACCOUNT_JSON is not valid JSON. Paste the whole key file, including the { }.")
    creds = service_account.Credentials.from_service_account_info(info, scopes=SCOPES)
    return build("drive", "v3", credentials=creds, cache_discovery=False), folder, info.get("client_email", "?")


def children(drive, folder_id):
    items, token = [], None
    while True:
        r = drive.files().list(q=f"'{folder_id}' in parents and trashed = false", pageToken=token,
                               fields="nextPageToken, files(id, name, mimeType, shortcutDetails)",
                               pageSize=1000, **LIST).execute()
        items += r.get("files", [])
        token = r.get("nextPageToken")
        if not token:
            return items


def open_folder(drive, folder_id, email):
    """Check the folder can be seen, with a clear message if it isn't shared with the robot account."""
    from google.auth.exceptions import RefreshError
    try:
        f = drive.files().get(fileId=folder_id, fields="id, name, mimeType", **ALL).execute()
    except RefreshError:
        fail("Google refused the saved sign-in in GDRIVE_OAUTH_JSON (it was revoked, expired, or the password "
             "changed). Make a new refresh token (README, 'Saving files as you') and update the secret.")
    except HttpError as e:
        if e.resp.status in (403, 404):
            fail(f"{email} cannot see Drive folder {folder_id}. Share the folder (or its Shared Drive) "
                 f"with {email}, then run the workflow again.")
        raise
    if f["mimeType"] != FOLDER:
        fail(f"DRIVE_FOLDER_ID points to {f['name']!r}, which is not a folder.")
    return f


def download(drive, file_id, dest, export=None):
    req = (drive.files().export_media(fileId=file_id, mimeType=export) if export
           else drive.files().get_media(fileId=file_id, **ALL))
    buf = io.BytesIO()
    dl = MediaIoBaseDownload(buf, req)
    done = False
    while not done:
        _, done = dl.next_chunk()
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(buf.getvalue())


def fetch_one(drive, folder_id, name, out):
    """Download the file `name` from the folder, if it is there, to out/name. Returns 1 or 0."""
    for f in children(drive, folder_id):
        if f["name"] == name and f["mimeType"] != FOLDER:
            download(drive, f["id"], out / name)
            return 1
    return 0


def fetch(drive, folder_id, out, top=True):
    count = 0
    for f in children(drive, folder_id):
        name, mime = f["name"], f["mimeType"]
        if mime == SHORTCUT:     # follow shortcuts to their target
            target = f.get("shortcutDetails", {})
            f = {"id": target.get("targetId"), "name": name, "mimeType": target.get("targetMimeType")}
            mime = f["mimeType"]
        if "/" in name or name in (".", ".."):
            print(f"skipping {name!r}: not a safe file name")
            continue
        if mime == FOLDER:
            if top and name in SKIP_FOLDERS:
                if name in KEEP_FROM_SKIPPED:     # one small file from a skipped folder
                    count += fetch_one(drive, f["id"], KEEP_FROM_SKIPPED[name], out)
                continue
            count += fetch(drive, f["id"], out / name, top=False)
        elif mime in EXPORTS:
            export, ext = EXPORTS[mime]
            download(drive, f["id"], out / (Path(name).stem + ext), export)
            count += 1
        elif mime.startswith("application/vnd.google-apps."):
            print(f"skipping {out / name}: Google-format file ({mime})")
        else:
            download(drive, f["id"], out / name)
            count += 1
    return count


def upload_review(drive, folder_id, path, name=REVIEW_NAME, mimetype="application/pdf"):
    """Replace review/<name> in Drive with the file at path (or create it the first time)."""
    if not path.exists():
        fail(f"{path} does not exist; run the build first.")
    sub = [f for f in children(drive, folder_id) if f["mimeType"] == FOLDER and f["name"] == REVIEW_FOLDER]
    if not sub:
        fail(f"There is no {REVIEW_FOLDER!r} folder in the Drive folder.")
    existing = [f for f in children(drive, sub[0]["id"]) if f["name"] == name]
    media = MediaFileUpload(str(path), mimetype=mimetype, resumable=True)
    try:
        if existing:   # replace the contents, keeping the same file (and its comments and link)
            drive.files().update(fileId=existing[0]["id"], media_body=media, **ALL).execute()
        else:
            drive.files().create(body={"name": name, "parents": [sub[0]["id"]]}, media_body=media,
                                 fields="id", **ALL).execute()
    except HttpError as e:
        if e.resp.status == 403 and not existing:
            fail(f"Could not create {REVIEW_FOLDER}/{name}. The service account can replace files but not create "
                 f"them in a My Drive folder: add the GDRIVE_OAUTH_JSON secret (README, \"Saving files as you\"), or "
                 f"upload any file named {name} to {REVIEW_FOLDER}/ once and the next build will replace it.")
        if e.resp.status == 403:
            fail(f"The service account may read the Drive folder but not edit {REVIEW_FOLDER}/. Give it "
                 f"Contributor (or Content manager) access to that folder to update {name}.")
        raise
    print(f"uploaded {path} to {REVIEW_FOLDER}/{name}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="source")
    ap.add_argument("--upload-review", metavar="PDF")
    ap.add_argument("--upload-catalogue", metavar="XLSX")
    args = ap.parse_args()
    drive, folder_id, email = service()
    top = open_folder(drive, folder_id, email)
    if args.upload_review:
        upload_review(drive, folder_id, Path(args.upload_review))
        return
    if args.upload_catalogue:
        upload_review(drive, folder_id, Path(args.upload_catalogue), CATALOGUE_NAME, XLSX)
        return
    out = Path(args.out)
    n = fetch(drive, folder_id, out)
    if not (out / "questions").is_dir() or not (out / "syllabus").is_dir():
        fail(f"Drive folder {top['name']!r} should contain 'questions' and 'syllabus' folders.")
    print(f"downloaded {n} files from {top['name']!r} into {out}/")


if __name__ == "__main__":
    main()
