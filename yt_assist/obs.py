"""
obs.py — Điều khiển OBS qua OBS WebSocket (start/stop stream, kiểm tra trạng thái).

Copy từ Yuhara `yuhara_app/stream.py` (phần OBS). Bản ở đây là hàm sync thuần —
GUI gọi trong worker thread nên không cần asyncio.
Yêu cầu: OBS → Tools → WebSocket Server Settings → Enable + đặt password.
"""
import time


def _client(host: str, port: int, password: str, timeout: int = 5):
    from obsws_python import ReqClient  # import lazy: thiếu lib chỉ lỗi khi dùng OBS
    return ReqClient(host=host, port=port, password=password, timeout=timeout)


def stop_stream(host: str, port: int, password: str) -> tuple[bool, str]:
    try:
        _client(host, port, password).stop_stream()
        return True, "OBS đã dừng stream"
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"


def stream_status(host: str, port: int, password: str) -> tuple[str, str]:
    """Trả ("streaming" | "idle" | "error", message). Phân biệt lỗi KẾT NỐI với idle
    để không bắt streamer chờ vô ích khi thật ra sai password / OBS chưa mở."""
    try:
        status = _client(host, port, password, timeout=3).get_stream_status()
        return ("streaming" if getattr(status, "output_active", False) else "idle"), ""
    except Exception as e:
        msg = str(e)
        if "no password provided" in msg or "authentication" in msg.lower():
            msg = "sai/thiếu OBS Password"
        elif isinstance(e, (ConnectionRefusedError, OSError)):
            msg = "không kết nối được OBS — đã mở OBS + bật WebSocket Server chưa?"
        return "error", f"{type(e).__name__}: {msg[:80]}"


def start_stream(host: str, port: int, password: str) -> tuple[bool, str]:
    """Start stream. Cần broadcast đã được chọn trong OBS (Manage Broadcast) hoặc
    Stream Key đã set trong Settings → Stream."""
    try:
        client = _client(host, port, password)
        # Đang stream rồi → coi như thành công (tránh lỗi 500 "already streaming")
        try:
            if getattr(client.get_stream_status(), "output_active", False):
                return True, "OBS đã stream sẵn"
        except Exception:
            pass
        client.start_stream()
        return True, "OBS bắt đầu stream"
    except Exception as e:
        msg = str(e)
        if "500" in msg:
            return False, "OBS từ chối (500) — chưa chọn broadcast?"
        return False, f"{type(e).__name__}: {msg[:60]}"


def wait_for_streaming(host: str, port: int, password: str, on_status,
                       timeout_s: float = 120.0, poll_s: float = 2.0,
                       retry_start_every_s: float = 6.0) -> tuple[bool, str]:
    """Chờ tới khi OBS stream được (streamer đang chọn broadcast trong OBS).
    Tự thử start lại định kỳ → streamer chỉ cần chọn broadcast, không phải bấm
    Start Streaming lần nữa. Lỗi kết nối → dừng ngay, báo đúng lỗi."""
    elapsed = since_retry = 0.0
    while elapsed < timeout_s:
        state, err = stream_status(host, port, password)
        if state == "streaming":
            return True, "OBS đang stream"
        if state == "error":
            return False, f"lỗi kết nối OBS: {err}"
        if since_retry >= retry_start_every_s:
            since_retry = 0.0
            ok, _ = start_stream(host, port, password)
            if ok:
                return True, "OBS bắt đầu stream (sau khi chọn broadcast)"
        on_status(f"Đợi bạn chọn broadcast trong OBS — chọn xong sẽ tự Start "
                  f"({int(timeout_s - elapsed)}s)", "orange")
        time.sleep(poll_s)
        elapsed += poll_s
        since_retry += poll_s
    return False, f"OBS timeout — chưa stream được sau {int(timeout_s)}s"
