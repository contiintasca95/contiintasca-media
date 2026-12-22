#!/usr/bin/env python3
"""Conti in Tasca Publisher - upload one video to the user's own YouTube channel.

This is the complete upload script used by the "Conti in Tasca" channel owner.
It uploads a single video file to the channel of the Google account that
authorizes it (OAuth 2.0, scope youtube.upload), using the YouTube Data API v3
method videos.insert with a resumable upload.

The script does not read, collect or store any information about viewers or
about other channels. It only needs the permission to upload videos.

Setup
-----
1. pip install google-api-python-client google-auth-oauthlib
2. Create an OAuth client of type "Desktop app" in Google Cloud Console and save
   its JSON as client_secret.json next to this script. Never commit that file.
3. Run the script. The first run opens a browser window where the owner signs in
   and grants the youtube.upload permission. The resulting token is saved to
   token.json (keep it private, never commit it).

Example
-------
python upload_to_youtube.py --file video.mp4 \
    --title "Ferrari: i conti in tasca" \
    --description "Analisi dei bilanci pubblici. Non e consulenza finanziaria." \
    --tags "bilancio,ferrari,finanza" --privacy private
"""

import argparse
import os
import random
import sys
import time

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]
API_SERVICE_NAME = "youtube"
API_VERSION = "v3"

RETRIABLE_STATUS_CODES = (500, 502, 503, 504)
MAX_RETRIES = 8


def get_credentials(client_secret_file, token_file):
    """Return valid OAuth credentials, asking the owner to sign in if needed."""
    creds = None
    if os.path.exists(token_file):
        creds = Credentials.from_authorized_user_file(token_file, SCOPES)

    if creds and creds.valid:
        return creds

    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
            _save_token(creds, token_file)
            return creds
        except Exception:
            creds = None  # fall through to a new sign-in

    if not os.path.exists(client_secret_file):
        sys.exit(
            "Missing OAuth client file: %s\n"
            "Download it from Google Cloud Console (Desktop app client)." % client_secret_file
        )

    flow = InstalledAppFlow.from_client_secrets_file(client_secret_file, SCOPES)
    creds = flow.run_local_server(port=0)
    _save_token(creds, token_file)
    return creds


def _save_token(creds, token_file):
    with open(token_file, "w", encoding="utf-8") as handle:
        handle.write(creds.to_json())


def build_request_body(args):
    tags = [t.strip() for t in args.tags.split(",") if t.strip()] if args.tags else []
    status = {
        "privacyStatus": args.privacy,
        "selfDeclaredMadeForKids": False,
    }
    if args.synthetic:
        # Disclose that the video contains realistic altered or synthetic content.
        status["containsSyntheticMedia"] = True
    return {
        "snippet": {
            "title": args.title[:100],
            "description": args.description,
            "tags": tags,
            "categoryId": args.category,
            "defaultLanguage": "it",
        },
        "status": status,
    }


def resumable_upload(request):
    """Upload the file in chunks, retrying on transient errors."""
    response = None
    retry = 0
    while response is None:
        try:
            status, response = request.next_chunk()
            if status:
                print("Uploaded %d%%" % int(status.progress() * 100))
        except HttpError as err:
            if err.resp.status in RETRIABLE_STATUS_CODES:
                retry = _wait_before_retry(retry, "HTTP %d" % err.resp.status)
            else:
                raise
        except (ConnectionError, TimeoutError) as err:
            retry = _wait_before_retry(retry, err.__class__.__name__)

    if "id" not in response:
        sys.exit("Upload failed, unexpected response: %s" % response)
    return response


def _wait_before_retry(retry, reason):
    retry += 1
    if retry > MAX_RETRIES:
        sys.exit("Giving up after %d retries (%s)." % (MAX_RETRIES, reason))
    delay = random.random() * (2 ** retry)
    print("Transient error (%s). Retrying in %.1f s..." % (reason, delay))
    time.sleep(delay)
    return retry


def parse_args():
    parser = argparse.ArgumentParser(
        description="Upload one video to the authorizing user's own YouTube channel."
    )
    parser.add_argument("--file", required=True, help="Path of the video file to upload")
    parser.add_argument("--title", required=True, help="Video title (max 100 characters)")
    parser.add_argument("--description", default="", help="Video description")
    parser.add_argument("--tags", default="", help="Comma-separated tags")
    parser.add_argument("--category", default="27", help="YouTube category id (27 = Education)")
    parser.add_argument(
        "--privacy",
        default="private",
        choices=("public", "unlisted", "private"),
        help="Privacy status of the uploaded video (default: private)",
    )
    parser.add_argument(
        "--synthetic",
        action="store_true",
        help="Disclose that the video contains altered or synthetic content",
    )
    parser.add_argument("--client-secret", default="client_secret.json", help="OAuth client JSON")
    parser.add_argument("--token", default="token.json", help="Where the OAuth token is stored")
    return parser.parse_args()


def main():
    args = parse_args()

    if not os.path.isfile(args.file):
        sys.exit("Video file not found: %s" % args.file)

    creds = get_credentials(args.client_secret, args.token)
    youtube = build(API_SERVICE_NAME, API_VERSION, credentials=creds)

    media = MediaFileUpload(args.file, chunksize=8 * 1024 * 1024, resumable=True)
    request = youtube.videos().insert(
        part="snippet,status",
        body=build_request_body(args),
        media_body=media,
    )

    print("Uploading %s ..." % args.file)
    response = resumable_upload(request)
    print("Upload complete.")
    print("Video id: %s" % response["id"])
    print("Watch (owner view): https://www.youtube.com/watch?v=%s" % response["id"])


if __name__ == "__main__":
    main()
