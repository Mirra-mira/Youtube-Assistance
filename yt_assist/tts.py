"""
tts.py — Đọc to tin chat bằng Edge TTS (giọng neural Microsoft, miễn phí, cần mạng).

Luồng:  push tin chat → lọc + làm sạch chữ → hàng đợi → thread phát:
          edge-tts tạo mp3 (file tạm) → phát bằng MCI của Windows (winmm, có sẵn) → xoá file
Dùng MCI qua ctypes thay vì pygame → chỉ cần thêm đúng 1 thư viện (edge-tts).

Quy tắc đọc:
  - KHÔNG đọc: dòng hệ thống, tin của chủ kênh (chính streamer gõ), tin cũ có sẵn lúc mới
    bắt đầu đọc chat (backlog — tránh đọc dồn cả chục tin cũ).
  - Hàng đợi tối đa MAX_PENDING tin: chat nhanh hơn tốc độ đọc → bỏ tin CŨ NHẤT, luôn đọc
    tin mới (đọc tin cách đây 1 phút thì vô nghĩa với streamer).
  - Bỏ emoji, mã emoji ":face-blue-smiling:", link → đọc "link"; cắt tin dài.
  - Tin chờ quá MAX_AGE_S giây thì bỏ. Lý do: dịch vụ Edge TTS thỉnh thoảng chập chờn phía
    Microsoft (đo 2026-12-14: có lúc ~50% request lỗi ConnectionClosedBeforeAudio, mỗi lần
    lỗi mất ~11s dù thư viện đã tự thử lại) → không để voice đọc tin đã cũ cả phút.
"""
import asyncio
import collections
import ctypes
import glob
import os
import re
import tempfile
import threading
import time
import unicodedata

MAX_PENDING = 4      # số tin chờ đọc tối đa
MAX_CHARS   = 200    # cắt tin quá dài
MAX_AGE_S   = 20     # tin chờ lâu hơn N giây (do TTS chậm/lỗi) → bỏ, không đọc nữa

# Giọng gợi ý cho combobox (ô vẫn cho gõ tên giọng khác — xem `edge-tts --list-voices`)
VOICES = [
    "vi-VN-HoaiMyNeural",
    "vi-VN-NamMinhNeural",
    "en-US-EmmaMultilingualNeural",
    "en-US-AndrewMultilingualNeural",
    "ja-JP-NanamiNeural",
]

_EMOJI_CODE = re.compile(r":[\w-]+:")           # emoji tuỳ chỉnh của YouTube
_URL        = re.compile(r"https?://\S+|www\.\S+")


def clean_text(text: str) -> str:
    """Làm sạch chữ trước khi đọc: bỏ emoji / ký hiệu, link → 'link', gọn khoảng trắng."""
    text = _URL.sub(" link ", text or "")
    text = _EMOJI_CODE.sub(" ", text)
    # Bỏ ký tự emoji/ký hiệu (So, Sk), ký tự điều khiển, surrogate
    text = "".join(ch for ch in text
                   if unicodedata.category(ch) not in ("So", "Sk", "Cs", "Cc", "Cf"))
    text = " ".join(text.split())
    if len(text) > MAX_CHARS:
        text = text[:MAX_CHARS].rsplit(" ", 1)[0] + "..."
    return text


# ── Phát mp3 bằng MCI (winmm.dll) ─────────────────────────────────────────────

def _mci(cmd: str) -> str:
    buf = ctypes.create_unicode_buffer(256)
    err = ctypes.windll.winmm.mciSendStringW(cmd, buf, 255, 0)
    if err:
        raise RuntimeError(f"MCI lỗi {err}: {cmd.split()[0]}")
    return buf.value


def _play_mp3(path: str, volume: int, should_stop) -> None:
    """Phát file mp3, chặn tới khi phát xong hoặc should_stop() trả True."""
    alias = f"yta{threading.get_ident()}"
    _mci(f'open "{path}" type mpegvideo alias {alias}')
    try:
        _mci(f"setaudio {alias} volume to {max(0, min(100, volume)) * 10}")  # MCI: 0..1000
        _mci(f"play {alias}")
        while _mci(f"status {alias} mode") == "playing":
            if should_stop():
                _mci(f"stop {alias}")
                break
            time.sleep(0.1)
    finally:
        _mci(f"close {alias}")


class ChatVoice:
    """Đọc to tin chat. Thuộc tính cấu hình đổi trực tiếp từ panel (đọc ở thread phát)."""

    def __init__(self, on_status=None):
        self.enabled        = False
        self.voice          = VOICES[0]
        self.read_author    = True     # đọc tên người gửi trước nội dung
        self.superchat_only = False    # chỉ đọc Super Chat + thành viên mới
        self.rate           = 0        # tốc độ, % (-50..+50)
        self.volume         = 80       # âm lượng 0..100

        self._on_status = on_status or (lambda t, c: None)
        # Mỗi phần tử = (thời điểm xếp hàng, câu cần đọc)
        self._pending: collections.deque[tuple[float, str]] = collections.deque(maxlen=MAX_PENDING)
        self._cv = threading.Condition()
        self._last_error = 0.0
        self._generation = 0   # tăng mỗi lần stop_all → câu đang tạo/đang phát của "đời" cũ bị huỷ
        # Dọn file mp3 tạm sót lại nếu lần trước app bị tắt khi đang đọc
        for f in glob.glob(os.path.join(tempfile.gettempdir(), "yta_tts_*.mp3")):
            try:
                os.remove(f)
            except OSError:
                pass
        threading.Thread(target=self._worker, daemon=True).start()

    # ── API cho panel / thread đọc chat ──────────────────────────────────────

    def speak_message(self, msg: dict) -> None:
        """Nhận 1 tin chat chuẩn hoá (chat_sources) → lọc → xếp hàng đọc."""
        if not self.enabled:
            return
        kind = msg.get("kind", "text")
        if kind == "system" or msg.get("backlog") or msg.get("role") == "owner":
            return
        if self.superchat_only and kind not in ("superchat", "member"):
            return
        author = clean_text((msg.get("author") or "").lstrip("@"))
        body   = clean_text(msg.get("text", ""))
        if kind == "superchat":
            line = f"{author} gửi {msg.get('amount', '')}. {body}"
        elif kind == "member":
            line = f"{author} vừa trở thành thành viên. {body}"
        elif not body:
            return   # tin chỉ toàn emoji → không có gì để đọc
        else:
            line = f"{author}: {body}" if self.read_author else body
        self._enqueue(line)

    def speak_text(self, text: str) -> None:
        """Đọc thử 1 câu (nút 'Nghe thử') — bỏ qua cờ enabled."""
        self._enqueue(clean_text(text))

    def stop_all(self) -> None:
        """Xoá hàng đợi + dừng câu đang đọc (khi tắt voice)."""
        with self._cv:
            self._pending.clear()
            self._generation += 1

    # ── Nội bộ ───────────────────────────────────────────────────────────────

    def _enqueue(self, line: str) -> None:
        line = line.strip()
        if not line:
            return
        with self._cv:
            self._pending.append((time.time(), line))   # deque(maxlen) tự bỏ tin cũ nhất khi đầy
            self._cv.notify()

    def _worker(self) -> None:
        loop = asyncio.new_event_loop()   # loop riêng cho edge-tts (async) trong thread này
        while True:
            with self._cv:
                while not self._pending:
                    self._cv.wait()
                queued_at, line = self._pending.popleft()
                gen = self._generation
            if time.time() - queued_at > MAX_AGE_S:
                continue   # tin đã cũ (TTS chậm/lỗi trước đó) → bỏ qua
            path = None
            try:
                import edge_tts
                fd, path = tempfile.mkstemp(suffix=".mp3", prefix="yta_tts_")
                os.close(fd)
                comm = edge_tts.Communicate(line, self.voice, rate=f"{int(self.rate):+d}%")
                loop.run_until_complete(comm.save(path))
                # stop_all() được gọi trong lúc tạo audio → bỏ, không phát
                if gen == self._generation:
                    _play_mp3(path, self.volume,
                              lambda: gen != self._generation)
            except ImportError:
                self._report("Thiếu thư viện edge-tts (chạy lại setup.bat)")
            except Exception as e:
                self._report(f"Voice lỗi (Edge TTS có thể đang chập chờn, tin này bị bỏ qua): "
                             f"{type(e).__name__}")
            finally:
                if path:
                    try:
                        os.remove(path)
                    except OSError:
                        pass

    def _report(self, text: str) -> None:
        """Báo lỗi lên panel, tối đa 1 lần / 10s (mất mạng / Edge TTS chập chờn thì mỗi tin
        đều lỗi — không spam dòng trạng thái)."""
        if time.time() - self._last_error > 10:
            self._last_error = time.time()
            self._on_status(text, "orange")
