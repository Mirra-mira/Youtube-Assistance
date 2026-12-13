"""
externals.py — Mở app bên ngoài (OBS, VNyan, Warudo, VSeeFace, ...).

Copy từ Yuhara `yuhara_app/control.py` (_is_process_running, _launch_external).
Khác Yuhara: danh sách app không cố định (VNyan/VoiceVox/OBS) mà do streamer tự
thêm trong panel → hỗ trợ bất kỳ app livestream nào.
"""
import os
import subprocess
import sys


def is_process_running(exe_name: str) -> bool:
    """Có process với tên exe này đang chạy không. Windows: dùng tasklist (built-in,
    không cần psutil). So sánh không phân biệt hoa thường."""
    if not exe_name:
        return False
    if sys.platform != "win32":
        try:
            out = subprocess.check_output(["pgrep", "-x", os.path.splitext(exe_name)[0]],
                                          stderr=subprocess.DEVNULL, timeout=2)
            return bool(out.strip())
        except Exception:
            return False
    try:
        out = subprocess.check_output(
            ["tasklist", "/FI", f"IMAGENAME eq {exe_name}", "/FO", "CSV", "/NH"],
            stderr=subprocess.DEVNULL, timeout=3,
            creationflags=0x08000000,  # CREATE_NO_WINDOW
        )
        return exe_name.lower().encode("utf-8", errors="ignore") in out.lower()
    except Exception:
        return False


def launch_external(path: str, name: str) -> tuple[bool, str]:
    """Mở app detached. Trả (thành công, message).
    Bỏ qua nếu app đã chạy (tránh 2 instance giành camera/port).
    `cwd` = thư mục chứa exe — quan trọng cho OBS (plugin load theo đường dẫn tương đối)."""
    if not path:
        return False, f"{name}: path rỗng"
    if not os.path.exists(path):
        return False, f"{name}: không tìm thấy {path}"

    exe_name = os.path.basename(path)
    if is_process_running(exe_name):
        return True, f"{name} đã chạy (skip)"

    try:
        cwd = os.path.dirname(path)
        if sys.platform == "win32":
            # os.startfile = giống double-click: tự hiện UAC nếu exe cần admin
            # (Popen sẽ lỗi WinError 740 với OBS).
            os.startfile(path, cwd=cwd)
        else:
            subprocess.Popen([path], cwd=cwd, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
        return True, f"{name} OK"
    except Exception as e:
        return False, f"{name} lỗi: {type(e).__name__}: {e}"
