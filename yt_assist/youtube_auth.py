"""
youtube_auth.py — OAuth YouTube Data API v3 + liệt kê broadcast + parse video ID.

Copy từ Yuhara `yuhara_app/stream.py` (_yt_get_credentials, _list_youtube_broadcasts).
Khác Yuhara: secrets nằm trong `secrets/` của project này (xem config.py).
"""
import os
import re

from .config import SECRETS_DIR, YT_CLIENT_SECRET, YT_TOKEN_FILE

SCOPES = ["https://www.googleapis.com/auth/youtube.readonly"]


def get_credentials():
    """Lấy credentials. Lần đầu → mở browser đăng nhập Google; sau đó dùng refresh token.
    Blocking — gọi từ worker thread."""
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError:
        raise RuntimeError("Thiếu google-api-python-client + google-auth-oauthlib "
                           "(chạy setup.bat)")

    creds = None
    if os.path.exists(YT_TOKEN_FILE):
        try:
            creds = Credentials.from_authorized_user_file(YT_TOKEN_FILE, SCOPES)
        except Exception:
            creds = None

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not os.path.exists(YT_CLIENT_SECRET):
                raise FileNotFoundError(
                    f"Thiếu {YT_CLIENT_SECRET} — tải OAuth client (Desktop app) từ "
                    "Google Cloud Console rồi đặt vào folder secrets/ (xem README)")
            flow = InstalledAppFlow.from_client_secrets_file(YT_CLIENT_SECRET, SCOPES)
            creds = flow.run_local_server(port=0, open_browser=True)
        os.makedirs(SECRETS_DIR, exist_ok=True)
        with open(YT_TOKEN_FILE, "w", encoding="utf-8") as f:
            f.write(creds.to_json())
    return creds


def build_client():
    from googleapiclient.discovery import build
    return build("youtube", "v3", credentials=get_credentials(), cache_discovery=False)


def list_broadcasts() -> list[dict]:
    """Broadcast của channel (upcoming + active) → list {id, title, status, scheduled}."""
    youtube = build_client()
    result = []
    for status_filter in ("active", "upcoming"):
        try:
            resp = youtube.liveBroadcasts().list(
                part="snippet,status", broadcastStatus=status_filter,
                broadcastType="all", maxResults=20,
            ).execute()
            for item in resp.get("items", []):
                result.append({
                    "id":        item["id"],
                    "title":     item["snippet"].get("title", "(không tên)"),
                    "status":    item["status"].get("lifeCycleStatus", "?"),
                    "scheduled": item["snippet"].get("scheduledStartTime", ""),
                })
        except Exception as e:
            print(f"[YT] list {status_filter} lỗi: {e}", flush=True)
    return result


# Video ID YouTube = 11 ký tự [A-Za-z0-9_-]
_ID_PATTERNS = [
    r"[?&]v=([A-Za-z0-9_-]{11})",          # youtube.com/watch?v=ID
    r"youtu\.be/([A-Za-z0-9_-]{11})",      # youtu.be/ID
    r"/(?:live|embed|shorts)/([A-Za-z0-9_-]{11})",  # youtube.com/live/ID, studio link...
    r"^([A-Za-z0-9_-]{11})$",              # chỉ ID
]


def parse_video_id(text: str) -> str:
    """Nhận video ID hoặc URL YouTube → trả video ID ("" nếu không nhận ra).
    Để streamer dán thẳng link live vào ô, không phải tự cắt ID."""
    text = (text or "").strip()
    for pat in _ID_PATTERNS:
        m = re.search(pat, text)
        if m:
            return m.group(1)
    return ""
