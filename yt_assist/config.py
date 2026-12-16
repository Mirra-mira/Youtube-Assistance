"""
config.py — Đường dẫn + load/save config.json của Youtube Assistance.

Chuyển thể từ Yuhara `yuhara_app/control.py` (phần config), bỏ hết phần backend/STT/
VoiceVox/game plugins — project này độc lập, không cần backend Yuhara.
"""
import json
import os
import sys
from pathlib import Path


# ── Path constants ────────────────────────────────────────────────────────────
# BASE = gốc project (cha của yt_assist/). Khi build exe (PyInstaller) → thư mục chứa exe.
if getattr(sys, "frozen", False):
    BASE = os.path.dirname(sys.executable)
else:
    BASE = str(Path(__file__).resolve().parent.parent)

CONFIG_FILE = os.path.join(BASE, "config.json")

# OAuth YouTube (bắt buộc: đọc chat + "Chọn broadcast" đều dùng YouTube Data API v3).
# Folder secrets/ đã được .gitignore — KHÔNG commit 2 file này.
SECRETS_DIR       = os.path.join(BASE, "secrets")
YT_CLIENT_SECRET  = os.path.join(SECRETS_DIR, "client_secret.json")
YT_TOKEN_FILE     = os.path.join(SECRETS_DIR, "youtube_oauth_token.json")


# ── Default config ────────────────────────────────────────────────────────────

DEFAULTS = {
    # YouTube
    "video_id":     "",          # nhận cả video ID lẫn URL đầy đủ (tự parse)

    # OBS WebSocket (OBS → Tools → WebSocket Server Settings)
    "obs_path":     "",
    "obs_host":     "localhost",
    "obs_port":     "4455",
    "obs_password": "",

    # App livestream tuỳ chọn (VNyan, Warudo, VSeeFace, ...) — list {"name", "path"}.
    # Thay cho cấu hình cứng VNyan/VoiceVox của Yuhara: streamer tự thêm app mình dùng.
    "stream_apps":  [],

    # Overlay chat
    "overlay_alpha":     0.85,   # độ đục 0.3..1.0
    "overlay_font_size": 11,
    "overlay_geometry":  "",     # "WxH+X+Y" — lưu vị trí/kích thước lần trước
    "overlay_auto_hide_s": 30,   # không có tin mới sau N giây → tạm ẩn overlay (0 = không ẩn)

    # Voice — đọc to tin chat bằng Edge TTS
    "tts_enabled":        False,
    "tts_voice":          "vi-VN-HoaiMyNeural",
    "tts_read_author":    True,    # đọc tên người gửi trước nội dung
    "tts_superchat_only": False,   # chỉ đọc Super Chat + thành viên mới
    "tts_rate":           0,       # tốc độ, % (-50..+50)
    "tts_volume":         80,      # âm lượng 0..100
    "window_geometry":   "",     # vị trí cửa sổ panel điều khiển
    "open_sections":     [],     # các mục đang mở trên panel (youtube/obs/apps/overlay/voice)
}


def load_config() -> dict:
    """Đọc config.json, merge với DEFAULTS (key thiếu → lấy default)."""
    data = dict(DEFAULTS)
    try:
        with open(CONFIG_FILE, encoding="utf-8") as f:
            data.update(json.load(f))
    except FileNotFoundError:
        pass
    except Exception as e:
        print(f"[Config] đọc lỗi, dùng default: {e}", flush=True)
    return data


def save_config(data: dict) -> None:
    """Ghi config.json (ghi file tạm rồi replace để không hỏng file nếu crash giữa chừng)."""
    tmp = CONFIG_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, CONFIG_FILE)
