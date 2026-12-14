"""
overlay.py — Cửa sổ chat nổi luôn trên cùng (always-on-top) cho streamer 1 màn hình.

Chuyển thể từ Yuhara `yuhara_app/overlay.py` (ChatOverlay). Khác Yuhara:
  - Tự ẩn sau N giây không có tin mới (mặc định 30s, 0 = không ẩn), có tin mới thì tự hiện
    lại. KHÔNG ẩn khi chuột đang đặt trên overlay (đang đọc/kéo). Bấm × = ẩn hẳn: tin mới
    không tự bật lên cho tới khi bấm Hiện trong panel.
  - Đổi kích thước bằng ô Rộng × Cao trong panel (set_size) hoặc kéo góc ◢.
  - Nút 🔊/🔇 trên header bật/tắt đọc to tin chat (voice).
  - Kéo được ở header + kéo góc dưới-phải để đổi kích thước; vị trí được lưu lại.
  - Tô màu theo vai trò (owner/mod/member) + khung nổi bật cho Super Chat / thành viên mới.
  - Chỉ tự cuộn xuống khi đang ở cuối — kéo lên đọc tin cũ thì không bị giật xuống.
  - Nút A− / A+ chỉnh cỡ chữ ngay trên overlay.

Thread-safety: push() gọi được từ bất kỳ thread nào (thread đọc chat). Mọi thao tác
widget được đẩy về main Tk thread qua root.after() — Tkinter không an toàn đa luồng.
"""
import time
import tkinter as tk

MAX_MESSAGES   = 300     # giữ tối đa N tin gần nhất (tránh Text widget phình to)
DEFAULT_GEOM   = "360x520"
MIN_W, MIN_H   = 220, 160

# Theme — đồng bộ với Yuhara Control Center (Catppuccin Mocha)
BG        = "#1e1e2e"
SURFACE   = "#313244"
TEXT      = "#cdd6f4"
SUBTEXT   = "#a6adc8"
TIME_FG   = "#6c7086"
AUTHOR_FG = "#89b4fa"    # viewer thường
OWNER_FG  = "#f9e2af"    # chủ kênh
MOD_FG    = "#89dceb"    # moderator
MEMBER_FG = "#a6e3a1"    # thành viên
SUPER_BG  = "#5c3b1e"    # nền Super Chat
SUPER_FG  = "#fab387"
CLOSE_FG  = "#f38ba8"


class ChatOverlay:
    def __init__(self, root: tk.Tk, alpha: float = 0.85, font_size: int = 11,
                 geometry: str = "", on_change=None, auto_hide_s: int = 30,
                 on_voice_toggle=None):
        """on_change(alpha, font_size, geometry): gọi khi streamer đổi cỡ chữ / kéo /
        resize — panel dùng để lưu config + đồng bộ ô Rộng × Cao.
        on_voice_toggle(): gọi khi bấm nút 🔊/🔇 trên header."""
        self.root = root
        self._on_change = on_change
        self._on_voice_toggle = on_voice_toggle
        self._auto_hide_s = int(auto_hide_s)
        self._hide_timer = None    # id của root.after đang đếm ngược tự ẩn
        self._manual_hidden = False  # streamer bấm × → không tự hiện lại khi có tin
        self._font_size = int(font_size)
        self._alpha = float(alpha)
        self._drag = None          # (dx, dy) khi đang kéo header
        self._resize = None        # (x0, y0, w0, h0) khi đang kéo góc resize
        self._count = 0            # số tin hiện có (để cắt bớt khi > MAX_MESSAGES)

        self._win = tk.Toplevel(root)
        self._win.overrideredirect(True)              # bỏ titlebar → gọn, không che game
        self._win.wm_attributes("-topmost", True)
        self._win.wm_attributes("-alpha", self._alpha)
        self._win.configure(bg=BG, highlightthickness=1, highlightbackground=SURFACE)
        self._win.geometry(geometry or self._default_geometry())

        self._build_ui()
        self._apply_fonts()
        self._win.withdraw()       # ẩn tới khi panel gọi show()
        self._keep_on_top()

    def _default_geometry(self) -> str:
        """Mặc định: sát mép phải màn hình, chừa taskbar."""
        sw = self._win.winfo_screenwidth()
        w, h = (int(v) for v in DEFAULT_GEOM.split("x"))
        return f"{w}x{h}+{sw - w - 12}+80"

    # ── UI ───────────────────────────────────────────────────────────────────

    def _build_ui(self):
        header = tk.Frame(self._win, bg=SURFACE, height=26)
        header.pack(fill="x", side="top")
        header.pack_propagate(False)

        title = tk.Label(header, text="YouTube Chat", bg=SURFACE, fg=SUBTEXT,
                         font=("Segoe UI", 9, "bold"))
        title.pack(side="left", padx=8)

        def _btn(text, cmd, fg=SUBTEXT):
            b = tk.Label(header, text=text, bg=SURFACE, fg=fg, cursor="hand2",
                         font=("Segoe UI", 10, "bold"), padx=6)
            b.pack(side="right")
            b.bind("<Button-1>", lambda _e: cmd())
            return b

        _btn("×", self.hide, CLOSE_FG)
        _btn("A+", lambda: self.set_font_size(self._font_size + 1))
        _btn("A−", lambda: self.set_font_size(self._font_size - 1))
        self._voice_btn = None
        if self._on_voice_toggle:
            self._voice_btn = _btn("🔇", self._on_voice_toggle)

        # Kéo header để di chuyển
        for w in (header, title):
            w.bind("<Button-1>", self._drag_start)
            w.bind("<B1-Motion>", self._drag_move)
            w.bind("<ButtonRelease-1>", lambda _e: self._drag_end())

        body = tk.Frame(self._win, bg=BG)
        body.pack(fill="both", expand=True, padx=4, pady=(2, 0))
        sb = tk.Scrollbar(body, orient="vertical", width=8, borderwidth=0,
                          bg=SURFACE, troughcolor=BG)
        sb.pack(side="right", fill="y")
        self._text = tk.Text(body, bg=BG, fg=TEXT, wrap="word", borderwidth=0,
                             highlightthickness=0, padx=6, pady=4, cursor="arrow",
                             yscrollcommand=sb.set, state="disabled")
        self._text.pack(side="left", fill="both", expand=True)
        sb.config(command=self._text.yview)

        # Góc resize (dưới-phải) — vì overrideredirect nên không có viền resize của Windows
        grip = tk.Label(self._win, text="◢", bg=BG, fg=SURFACE, cursor="size_nw_se",
                        font=("Segoe UI", 9))
        grip.place(relx=1.0, rely=1.0, anchor="se")
        grip.bind("<Button-1>", self._resize_start)
        grip.bind("<B1-Motion>", self._resize_move)
        grip.bind("<ButtonRelease-1>", lambda _e: self._resize_end())

    def _apply_fonts(self):
        fs = self._font_size
        t = self._text
        t.configure(font=("Segoe UI", fs))
        t.tag_configure("time",   foreground=TIME_FG, font=("Segoe UI", max(fs - 3, 7)))
        t.tag_configure("author", foreground=AUTHOR_FG, font=("Segoe UI", fs, "bold"))
        t.tag_configure("owner",  foreground=OWNER_FG,  font=("Segoe UI", fs, "bold"))
        t.tag_configure("mod",    foreground=MOD_FG,    font=("Segoe UI", fs, "bold"))
        t.tag_configure("member", foreground=MEMBER_FG, font=("Segoe UI", fs, "bold"))
        t.tag_configure("body",   foreground=TEXT)
        t.tag_configure("amount", foreground=SUPER_FG, font=("Segoe UI", fs, "bold"))
        t.tag_configure("super",  background=SUPER_BG, spacing1=3, spacing3=3)
        t.tag_configure("newmember", foreground=MEMBER_FG, spacing1=2, spacing3=2)
        t.tag_configure("system", foreground=SUBTEXT, font=("Segoe UI", max(fs - 1, 7), "italic"))

    # ── Public API (thread-safe) ─────────────────────────────────────────────

    def push(self, msg: dict):
        """Thêm 1 tin chat (dict chuẩn hoá từ chat_sources). Gọi từ thread nào cũng được."""
        self._marshal(lambda: self._on_new(msg))

    def push_system(self, text: str):
        """Dòng thông báo (bắt đầu/dừng đọc chat...)."""
        self._marshal(lambda: self._on_new({"kind": "system", "text": text}))

    def show(self):
        """Hiện overlay (bỏ trạng thái 'ẩn hẳn' do bấm ×)."""
        def _f():
            self._manual_hidden = False
            self._do_show()
            self._reset_hide_timer()
        self._marshal(_f)

    def hide(self):
        """Ẩn hẳn (nút × / panel): tin mới KHÔNG tự bật overlay lên."""
        def _f():
            self._manual_hidden = True
            self._cancel_hide_timer()
            self._win.withdraw()
        self._marshal(_f)

    def set_auto_hide(self, seconds: int):
        """Đổi thời gian tự ẩn (0 = không bao giờ tự ẩn)."""
        self._auto_hide_s = max(int(seconds), 0)
        self._reset_hide_timer()

    def set_size(self, width: int, height: int):
        """Đổi kích thước (giữ nguyên vị trí góc trên-trái). Gọi từ panel."""
        self._win.geometry(f"{max(MIN_W, int(width))}x{max(MIN_H, int(height))}")
        self._win.update_idletasks()
        self._notify()

    def size(self) -> tuple[int, int]:
        """(rộng, cao) hiện tại — đọc từ wm_geometry nên đúng cả khi đang ẩn."""
        wh = self.geometry().split("+")[0]
        w, h = wh.split("x")
        return int(w), int(h)

    def set_voice_indicator(self, on: bool):
        """Cập nhật icon nút voice trên header (🔊 bật / 🔇 tắt)."""
        if self._voice_btn is not None:
            self._voice_btn.config(text="🔊" if on else "🔇")

    def is_visible(self) -> bool:
        return self._win.winfo_viewable() == 1

    def set_alpha(self, alpha: float):
        self._alpha = min(max(float(alpha), 0.3), 1.0)
        self._win.wm_attributes("-alpha", self._alpha)
        self._notify()

    def set_font_size(self, size: int):
        self._font_size = min(max(int(size), 8), 28)
        self._apply_fonts()
        self._notify()

    def clear(self):
        self._marshal(self._do_clear)

    # ── Internals (chỉ chạy trên main thread) ────────────────────────────────

    def _marshal(self, fn):
        try:
            self.root.after(0, fn)
        except (RuntimeError, tk.TclError):
            pass   # root đã destroy (đang thoát app)

    def _on_new(self, msg: dict):
        """Có tin mới: thêm vào khung, hiện lại nếu đang tự ẩn, đếm lại 30s."""
        self._append(msg)
        if not self._manual_hidden:
            if not self._win.winfo_viewable():
                self._do_show()
            self._reset_hide_timer()

    # ── Tự ẩn khi không có tin mới ───────────────────────────────────────────

    def _cancel_hide_timer(self):
        if self._hide_timer is not None:
            try:
                self.root.after_cancel(self._hide_timer)
            except tk.TclError:
                pass
            self._hide_timer = None

    def _reset_hide_timer(self):
        self._cancel_hide_timer()
        if self._auto_hide_s > 0:
            self._hide_timer = self.root.after(self._auto_hide_s * 1000, self._auto_hide)

    def _pointer_inside(self) -> bool:
        x, y = self._win.winfo_pointerxy()
        wx, wy = self._win.winfo_rootx(), self._win.winfo_rooty()
        return wx <= x < wx + self._win.winfo_width() and wy <= y < wy + self._win.winfo_height()

    def _auto_hide(self):
        self._hide_timer = None
        # Chuột đang ở trên overlay (đang đọc tin cũ / kéo / resize) → chưa ẩn, hỏi lại sau 5s
        if self._win.winfo_viewable() and (self._pointer_inside() or self._drag or self._resize):
            self._hide_timer = self.root.after(5000, self._auto_hide)
            return
        self._win.withdraw()   # tạm ẩn — tin mới sẽ hiện lại (_on_new)

    def _append(self, msg: dict):
        t = self._text
        # Đang ở cuối (hoặc gần cuối) → sau khi thêm sẽ tự cuộn; đang kéo lên đọc → giữ nguyên
        at_bottom = t.yview()[1] >= 0.999
        t.config(state="normal")
        if self._count > 0:
            t.insert("end", "\n")

        kind = msg.get("kind", "text")
        if kind == "system":
            t.insert("end", f"— {msg.get('text', '')} —", "system")
        else:
            start = t.index("end-1c")
            t.insert("end", time.strftime("%H:%M "), "time")
            role = msg.get("role") or ""
            t.insert("end", msg.get("author", "?"), role if role else "author")
            if kind == "superchat":
                t.insert("end", f"  {msg.get('amount', '')}", "amount")
            t.insert("end", ": ", "body")
            body = msg.get("text", "")
            if kind == "member":
                body = f"⭐ {body}" if body else "⭐ thành viên mới"
            t.insert("end", body, "body")
            if kind == "superchat":
                t.tag_add("super", start, "end-1c")
            elif kind == "member":
                t.tag_add("newmember", start, "end-1c")
        self._count += 1

        # Cắt tin cũ: mỗi tin = 1 dòng logic (wrap chỉ là hiển thị) → xoá dòng 1
        if self._count > MAX_MESSAGES:
            t.delete("1.0", "2.0")
            self._count -= 1

        t.config(state="disabled")
        if at_bottom:
            t.see("end")

    def _do_clear(self):
        self._text.config(state="normal")
        self._text.delete("1.0", "end")
        self._text.config(state="disabled")
        self._count = 0

    def _do_show(self):
        self._win.deiconify()
        self._win.lift()
        self._win.wm_attributes("-topmost", True)
        # KHÔNG focus_force — sẽ cướp focus khỏi game/app streamer đang dùng

    def _keep_on_top(self):
        """Windows đôi khi đẩy cửa sổ topmost xuống khi game fullscreen-borderless
        lấy focus → khẳng định lại topmost mỗi 2s."""
        try:
            if self._win.winfo_viewable():
                self._win.wm_attributes("-topmost", True)
            self.root.after(2000, self._keep_on_top)
        except tk.TclError:
            pass

    def geometry(self) -> str:
        # wm_geometry (không phải winfo_geometry) → vẫn đúng khi overlay đang bị ẩn
        return self._win.wm_geometry()

    def _notify(self):
        if self._on_change:
            self._on_change(self._alpha, self._font_size, self.geometry())

    # Kéo di chuyển
    def _drag_start(self, e):
        self._drag = (e.x_root - self._win.winfo_x(), e.y_root - self._win.winfo_y())

    def _drag_end(self):
        self._drag = None
        self._notify()

    def _drag_move(self, e):
        if self._drag:
            dx, dy = self._drag
            self._win.geometry(f"+{e.x_root - dx}+{e.y_root - dy}")

    # Kéo góc đổi kích thước
    def _resize_start(self, e):
        self._resize = (e.x_root, e.y_root, self._win.winfo_width(), self._win.winfo_height())

    def _resize_end(self):
        self._resize = None
        self._notify()

    def _resize_move(self, e):
        if self._resize:
            x0, y0, w0, h0 = self._resize
            w = max(MIN_W, w0 + e.x_root - x0)
            h = max(MIN_H, h0 + e.y_root - y0)
            self._win.geometry(f"{w}x{h}")
