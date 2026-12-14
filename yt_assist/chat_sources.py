"""
chat_sources.py — Đọc live chat YouTube qua YouTube Data API v3, chuẩn hoá message.

Chuyển thể từ Yuhara `src/backend/integrations/youtube_official_chat.py`.
CHỈ dùng API chính thức (cần OAuth, quota 10K/ngày ≈ 2-3h stream). Giống quyết định
bên Yuhara: KHÔNG fallback sang thư viện scraping — chat-downloader 0.2.8 và pytchat
đều hỏng do YouTube đổi internal API (đã thử 2026-12-13: chat-downloader lỗi
"Unable to parse initial video data"). Fallback giả chỉ gây hiểu lầm.

Khác Yuhara (vì mục đích ở đây là cho STREAMER ĐỌC, không phải cho AI trả lời):
  - KHÔNG lọc tin (Yuhara bỏ tin emoji-only, "!lệnh"...) — streamer cần thấy hết.
  - Lấy cả Super Chat / Super Sticker / thành viên mới + vai trò (owner/mod/member)
    để overlay tô màu nổi bật.
  - Thread thường + threading.Event thay vì asyncio (GUI Tkinter không cần async).
  - Bỏ bước resolve @handle qua channels.list (tốn quota) — hiện displayName là đủ đọc.

Message chuẩn hoá (dict):
  {"author": str, "text": str,
   "kind": "text" | "superchat" | "member",
   "amount": str,                 # "₫50.000", "$5.00"... (rỗng nếu không phải superchat)
   "role": "owner" | "mod" | "member" | "",
   "backlog": bool}               # True = tin cũ có sẵn ở lần lấy đầu tiên (voice bỏ qua)
"""
import threading
from typing import Callable

OnMessage = Callable[[dict], None]
OnStatus  = Callable[[str, str], None]

MIN_POLL_INTERVAL_S = 2.0   # sàn poll — tránh spam API cạn quota
BACKOFF_ON_ERROR_S  = 5.0

# Loại sự kiện API → kind "member"
_MEMBER_EVENTS = ("newSponsorEvent", "memberMilestoneChatEvent",
                  "membershipGiftingEvent", "giftMembershipReceivedEvent")


def _parse_item(item: dict) -> dict:
    """1 item liveChatMessages → message chuẩn hoá."""
    sn = item.get("snippet", {})
    au = item.get("authorDetails", {})
    mtype = sn.get("type", "textMessageEvent")
    text  = sn.get("displayMessage", "") or ""
    kind, amount = "text", ""
    if mtype == "superChatEvent":
        kind   = "superchat"
        amount = sn.get("superChatDetails", {}).get("amountDisplayString", "")
        text   = sn.get("superChatDetails", {}).get("userComment", "") or text
    elif mtype == "superStickerEvent":
        kind   = "superchat"
        amount = sn.get("superStickerDetails", {}).get("amountDisplayString", "")
        text   = text or "(Super Sticker)"
    elif mtype in _MEMBER_EVENTS:
        kind = "member"
    role = ("owner"  if au.get("isChatOwner") else
            "mod"    if au.get("isChatModerator") else
            "member" if au.get("isChatSponsor") else "")
    return {"author": au.get("displayName", "?") or "?", "text": text,
            "kind": kind, "amount": amount or "", "role": role}


def run_official(video_id: str, on_message: OnMessage, stop: threading.Event,
                 on_status: OnStatus) -> str:
    """Đọc chat tới khi `stop` được set hoặc chat kết thúc. BLOCK → gọi trong worker thread.
    Trả lý do thoát: "stopped" | "chat_ended" | "quota" | "auth_error" | "resolve_error"."""
    try:
        from googleapiclient.errors import HttpError
        from .youtube_auth import build_client
        youtube = build_client()
    except Exception as e:
        on_status(f"OAuth lỗi: {type(e).__name__}: {str(e)[:120]}", "red")
        return "auth_error"

    # videos.list (1 unit) → activeLiveChatId
    try:
        items = youtube.videos().list(part="liveStreamingDetails", id=video_id).execute().get("items", [])
        live_chat_id = items[0].get("liveStreamingDetails", {}).get("activeLiveChatId") if items else None
    except Exception as e:
        on_status(f"Không lấy được liveChatId: {str(e)[:120]}", "red")
        return "resolve_error"
    if not live_chat_id:
        return "resolve_error"

    on_status(f"Đang đọc chat — {video_id}", "green")
    page_token = None
    first_page = True   # lần lấy đầu trả về cả tin cũ trước khi bắt đầu đọc → đánh dấu backlog
    while not stop.is_set():
        try:
            params = {"liveChatId": live_chat_id, "part": "snippet,authorDetails"}
            if page_token:
                params["pageToken"] = page_token
            resp = youtube.liveChatMessages().list(**params).execute()  # 5 units/call
            page_token = resp.get("nextPageToken")
            for item in resp.get("items", []):
                if stop.is_set():
                    break
                on_message({**_parse_item(item), "backlog": first_page})
            first_page = False
            # Tôn trọng pollingIntervalMillis YouTube gợi ý; stop.wait trả sớm khi bấm dừng
            stop.wait(max(int(resp.get("pollingIntervalMillis", 5000)) / 1000.0, MIN_POLL_INTERVAL_S))
        except HttpError as e:
            status = e.resp.status if e.resp else 0
            if status == 403:       # hết quota / không có quyền
                return "quota"
            if status == 404:       # chat đã kết thúc
                return "chat_ended"
            on_status(f"API lỗi {status} — thử lại sau {BACKOFF_ON_ERROR_S:.0f}s", "orange")
            stop.wait(BACKOFF_ON_ERROR_S)
        except Exception as e:
            on_status(f"Lỗi đọc chat: {str(e)[:80]} — thử lại", "orange")
            stop.wait(BACKOFF_ON_ERROR_S)
    return "stopped"
