"""
gui.py — Panel điều khiển Youtube Assistance (Tkinter).

Chuyển thể từ Yuhara `yuhara_app/gui.py` (Control Center), chỉ giữ phần phục vụ stream:
  - YouTube: nhập Video ID / dán link, chọn broadcast qua OAuth, đọc chat (YouTube Data API v3)
  - OBS: launch + Go Live / Stop Stream qua OBS WebSocket
  - App livestream tuỳ chọn (VNyan, Warudo, VSeeFace, ...) — streamer tự thêm/xoá
  - Overlay chat luôn nổi trên cùng (overlay.py): chỉnh Rộng × Cao, tự ẩn khi không có tin
  - Voice: đọc to tin chat bằng Edge TTS (tts.py)
  - Đóng tất cả app ngoài (OBS + app livestream) bằng 1 nút
Đã BỎ so với Yuhara: backend/relay/VoiceVox/STT/mic/game plugins/tray/subtitle.

Luồng chính:
  Go Live  → OBS start stream (chờ chọn broadcast nếu cần) → bắt đầu đọc chat
  Stop     → OBS stop stream + dừng đọc chat
  Đọc chat / Dừng đọc → dùng riêng khi không cần điều khiển OBS
"""
import os
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from . import obs
from .chat_sources import run_official
from .config import load_config, save_config
from .externals import close_external, launch_external
from .overlay import ChatOverlay
from .tts import VOICES, ChatVoice
from .youtube_auth import list_broadcasts, parse_video_id

# ── Theme (giống Yuhara Control Center) ───────────────────────────────────────
BG      = "#1e1e2e"
SURFACE = "#313244"
TEXT    = "#cdd6f4"
SUBTEXT = "#a6adc8"
GREEN   = "#a6e3a1"
ORANGE  = "#fab387"
PEACH   = "#eba0ac"
RED     = "#f38ba8"
GRAY    = "#585b70"
PALETTE = {"green": GREEN, "orange": ORANGE, "red": RED, "gray": GRAY}

# Lý do thoát của thread đọc chat → (thông báo, màu)
EXIT_MESSAGES = {
    "stopped":       ("Đã dừng đọc chat", "gray"),
    "chat_ended":    ("Stream/chat đã kết thúc", "orange"),
    "quota":         ("Hết quota YouTube API (reset ~14:00 giờ VN)", "red"),
    "auth_error":    ("Lỗi OAuth YouTube", "red"),
    "resolve_error": ("Video chưa live hoặc chat bị tắt", "red"),
}


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Youtube Assistance")
        self.root.configure(bg=BG)
        self.root.minsize(560, 820)

        self._cfg = load_config()
        self._q: queue.Queue = queue.Queue()      # status từ worker thread → main thread

        # Thread đọc chat — mỗi lần bắt đầu tạo Event mới để thread cũ không bị lẫn
        self._chat_thread: threading.Thread | None = None
        self._chat_stop: threading.Event | None = None

        # Voice (đọc to tin chat) — thread phát chạy nền, chỉ đọc khi enabled
        self._voice = ChatVoice(on_status=self._post)

        self._overlay = ChatOverlay(
            root,
            alpha=self._cfg.get("overlay_alpha", 0.85),
            font_size=self._cfg.get("overlay_font_size", 11),
            geometry=self._cfg.get("overlay_geometry", ""),
            on_change=self._on_overlay_change,
            auto_hide_s=self._cfg.get("overlay_auto_hide_s", 30),
            on_voice_toggle=self._toggle_voice,
        )

        self._build()
        self._apply_voice()   # đẩy cấu hình voice từ form xuống ChatVoice + icon 🔊/🔇
        geom = self._cfg.get("window_geometry", "")
        if geom:
            try:
                self.root.geometry(geom)
            except tk.TclError:
                pass

        self._overlay.show()   # overlay hiện sẵn — tin đầu tiên vào là thấy ngay
        self.root.protocol("WM_DELETE_WINDOW", self._quit)
        self.root.after(120, self._poll)

    # ── Config ────────────────────────────────────────────────────────────────

    def _save(self) -> dict:
        """Đọc form → cập nhật self._cfg → ghi config.json → trả cfg."""
        self._cfg.update({
            "video_id":     self.v_video.get().strip(),
            "obs_path":     self.v_obs_path.get().strip(),
            "obs_host":     self.v_obs_host.get().strip() or "localhost",
            "obs_port":     self.v_obs_port.get().strip() or "4455",
            "obs_password": self.v_obs_pass.get(),
            "window_geometry": self._window_geometry(),
            "overlay_auto_hide_s": self._int_var(self.v_auto_hide, 30, 0, 3600),
            "tts_enabled":        self.v_tts_on.get(),
            "tts_voice":          self.v_tts_voice.get().strip() or VOICES[0],
            "tts_read_author":    self.v_tts_author.get(),
            "tts_superchat_only": self.v_tts_super.get(),
            "tts_rate":           int(self.v_tts_rate.get()),
            "tts_volume":         int(self.v_tts_vol.get()),
        })
        # stream_apps + overlay_* được cập nhật trực tiếp vào self._cfg khi thay đổi
        try:
            save_config(self._cfg)
        except Exception as e:
            self._post(f"Không lưu được config: {e}", "red")
        return self._cfg

    def _window_geometry(self) -> str:
        if self.root.state() == "iconic":   # đang thu nhỏ → giữ giá trị cũ
            return self._cfg.get("window_geometry", "")
        return self.root.winfo_geometry()

    @staticmethod
    def _int_var(var: tk.StringVar, default: int, lo: int, hi: int) -> int:
        """Đọc số nguyên từ ô nhập; sai định dạng → default; kẹp trong [lo, hi]."""
        try:
            return min(max(int(var.get().strip()), lo), hi)
        except ValueError:
            return default

    def _on_overlay_change(self, alpha: float, font_size: int, geometry: str):
        self._cfg.update(overlay_alpha=alpha, overlay_font_size=font_size,
                         overlay_geometry=geometry)
        # Kéo góc ◢ trên overlay → cập nhật ô Rộng × Cao cho khớp
        if hasattr(self, "v_ov_w"):
            w, h = self._overlay.size()
            self.v_ov_w.set(str(w))
            self.v_ov_h.set(str(h))

    # ── UI ────────────────────────────────────────────────────────────────────

    def _build(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TFrame", background=BG)
        style.configure("TLabelframe", background=BG, bordercolor=GRAY)
        style.configure("TLabelframe.Label", background=BG, foreground=SUBTEXT,
                        font=("Segoe UI", 9, "bold"))
        style.configure("TLabel", background=BG, foreground=TEXT, font=("Segoe UI", 10))
        style.configure("TEntry", fieldbackground=SURFACE, foreground=TEXT, insertcolor=TEXT,
                        bordercolor=GRAY, lightcolor=SURFACE, darkcolor=SURFACE)
        style.configure("TCombobox", fieldbackground=SURFACE, background=SURFACE,
                        foreground=TEXT, arrowcolor=TEXT, bordercolor=GRAY,
                        lightcolor=SURFACE, darkcolor=SURFACE)
        style.map("TCombobox", fieldbackground=[("readonly", SURFACE)],
                  foreground=[("readonly", TEXT)])
        # Danh sách xổ xuống của Combobox là widget Tk thường → chỉnh qua option database
        self.root.option_add("*TCombobox*Listbox.background", SURFACE)
        self.root.option_add("*TCombobox*Listbox.foreground", TEXT)
        style.configure("TCheckbutton", background=BG, foreground=SUBTEXT, font=("Segoe UI", 9))
        style.configure("TButton", background=SURFACE, foreground=TEXT, relief="flat")
        style.map("TButton", background=[("active", "#45475a")])
        for name, color, active in (("Start", GREEN, "#8ecf8a"), ("Stop", RED, "#d97a94"),
                                    ("Launch", "#cba6f7", "#b48ce0"), ("Close", PEACH, "#d68a96")):
            style.configure(f"{name}.TButton", background=color, foreground=BG,
                            font=("Segoe UI", 10, "bold"), relief="flat")
            style.map(f"{name}.TButton", background=[("disabled", GRAY), ("active", active)])

        c = self._cfg
        self.v_video    = tk.StringVar(value=c.get("video_id", ""))
        self.v_obs_path = tk.StringVar(value=c.get("obs_path", ""))
        self.v_obs_host = tk.StringVar(value=c.get("obs_host", "localhost"))
        self.v_obs_port = tk.StringVar(value=c.get("obs_port", "4455"))
        self.v_obs_pass = tk.StringVar(value=c.get("obs_password", ""))
        ow, oh = self._overlay.size()
        self.v_ov_w      = tk.StringVar(value=str(ow))
        self.v_ov_h      = tk.StringVar(value=str(oh))
        self.v_auto_hide = tk.StringVar(value=str(c.get("overlay_auto_hide_s", 30)))
        self.v_tts_on     = tk.BooleanVar(value=c.get("tts_enabled", False))
        self.v_tts_voice  = tk.StringVar(value=c.get("tts_voice", VOICES[0]))
        self.v_tts_author = tk.BooleanVar(value=c.get("tts_read_author", True))
        self.v_tts_super  = tk.BooleanVar(value=c.get("tts_superchat_only", False))
        self.v_tts_rate   = tk.IntVar(value=c.get("tts_rate", 0))
        self.v_tts_vol    = tk.IntVar(value=c.get("tts_volume", 80))

        # ── Bottom bar (status + nút chính) — pack trước để luôn hiện ──────────
        bottom = tk.Frame(self.root, bg=BG)
        bottom.pack(side="bottom", fill="x", padx=14, pady=(0, 14))

        srow = tk.Frame(bottom, bg=BG)
        srow.pack(fill="x", pady=(0, 8))
        self._dot = tk.Label(srow, text="●", fg=GRAY, bg=BG, font=("Segoe UI", 16))
        self._dot.pack(side="left")
        self._status = tk.StringVar(value="Sẵn sàng")
        tk.Label(srow, textvariable=self._status, bg=BG, fg=SUBTEXT, font=("Segoe UI", 10),
                 wraplength=480, justify="left").pack(side="left", padx=8)

        brow = ttk.Frame(bottom)
        brow.pack()
        ttk.Button(brow, text="🚀  Mở app", style="Launch.TButton", width=12,
                   command=self.launch_apps).pack(side="left", padx=4)
        self._btn_close_apps = ttk.Button(brow, text="⛔  Đóng app", style="Close.TButton", width=13,
                                          command=self.close_apps)
        self._btn_close_apps.pack(side="left", padx=4)
        self._btn_live = ttk.Button(brow, text="▶  Go Live", style="Start.TButton", width=12,
                                    command=self.go_live)
        self._btn_live.pack(side="left", padx=4)
        self._btn_stop = ttk.Button(brow, text="⏹  Stop Stream", style="Stop.TButton", width=15,
                                    command=self.stop_stream)
        self._btn_stop.pack(side="left", padx=4)

        outer = ttk.Frame(self.root, padding=(14, 14, 14, 6))
        outer.pack(fill="both", expand=True)

        # ── YouTube ──────────────────────────────────────────────────────────
        yt = ttk.LabelFrame(outer, text="YouTube", padding=10)
        yt.pack(fill="x", pady=(0, 10))
        yt.columnconfigure(1, weight=1)
        ttk.Label(yt, text="Video ID / Link").grid(row=0, column=0, sticky="w")
        ttk.Entry(yt, textvariable=self.v_video).grid(row=0, column=1, sticky="ew", padx=6)
        ttk.Button(yt, text="📋 Chọn broadcast", command=self._browse_broadcasts).grid(row=0, column=2)

        ttk.Label(yt, text="Đọc chat qua YouTube Data API (cần OAuth · quota ≈ 2-3h stream/ngày)",
                  foreground=SUBTEXT, font=("Segoe UI", 8)).grid(row=1, column=1, columnspan=2,
                                                                  sticky="w", padx=6)
        crow = ttk.Frame(yt)
        crow.grid(row=2, column=0, columnspan=3, sticky="w", pady=(8, 0))
        self._btn_chat = ttk.Button(crow, text="▶ Đọc chat", command=self.toggle_chat, width=14)
        self._btn_chat.pack(side="left")

        # ── OBS ──────────────────────────────────────────────────────────────
        ob = ttk.LabelFrame(outer, text="OBS (WebSocket)", padding=10)
        ob.pack(fill="x", pady=(0, 10))
        ob.columnconfigure(1, weight=1)
        ttk.Label(ob, text="OBS exe").grid(row=0, column=0, sticky="w")
        ttk.Entry(ob, textvariable=self.v_obs_path).grid(row=0, column=1, columnspan=3,
                                                         sticky="ew", padx=6)
        ttk.Button(ob, text="…", width=3,
                   command=lambda: self._pick_exe(self.v_obs_path)).grid(row=0, column=4)
        ttk.Label(ob, text="Host").grid(row=1, column=0, sticky="w", pady=(6, 0))
        ttk.Entry(ob, textvariable=self.v_obs_host, width=14).grid(row=1, column=1, sticky="w",
                                                                   padx=6, pady=(6, 0))
        ttk.Label(ob, text="Port").grid(row=1, column=2, sticky="e", pady=(6, 0))
        ttk.Entry(ob, textvariable=self.v_obs_port, width=8).grid(row=1, column=3, sticky="w",
                                                                  padx=6, pady=(6, 0))
        ttk.Label(ob, text="Password").grid(row=2, column=0, sticky="w", pady=(6, 0))
        ttk.Entry(ob, textvariable=self.v_obs_pass, show="•").grid(row=2, column=1, columnspan=3,
                                                                   sticky="ew", padx=6, pady=(6, 0))

        # ── App livestream (VNyan / Warudo / VSeeFace / ...) ─────────────────
        ap = ttk.LabelFrame(outer, text="App livestream (VNyan, Warudo, VSeeFace, ...)", padding=10)
        ap.pack(fill="x", pady=(0, 10))
        self._apps_list = tk.Listbox(ap, height=4, bg=SURFACE, fg=TEXT, borderwidth=0,
                                     highlightthickness=0, selectbackground=GREEN,
                                     selectforeground=BG, font=("Segoe UI", 10),
                                     activestyle="none")
        self._apps_list.pack(side="left", fill="both", expand=True)
        abtn = ttk.Frame(ap)
        abtn.pack(side="left", padx=(8, 0), anchor="n")
        ttk.Button(abtn, text="+ Thêm", width=8, command=self._add_app).pack(pady=(0, 4))
        ttk.Button(abtn, text="− Xoá", width=8, command=self._remove_app).pack()
        self._refresh_apps()

        # ── Overlay ──────────────────────────────────────────────────────────
        ovf = ttk.LabelFrame(outer, text="Overlay chat", padding=10)
        ovf.pack(fill="x", pady=(0, 10))
        ov = ttk.Frame(ovf)
        ov.pack(fill="x")
        ttk.Button(ov, text="👁 Hiện/Ẩn", command=self._toggle_overlay).pack(side="left")
        ttk.Button(ov, text="🗑 Xoá chat", command=self._overlay.clear).pack(side="left", padx=6)
        ttk.Label(ov, text="Độ đục").pack(side="left", padx=(12, 4))
        alpha = tk.Scale(ov, from_=0.3, to=1.0, resolution=0.05, orient="horizontal",
                         length=140, bg=BG, fg=TEXT, troughcolor=SURFACE, highlightthickness=0,
                         borderwidth=0, showvalue=False,
                         command=lambda v: self._overlay.set_alpha(float(v)))
        alpha.set(self._cfg.get("overlay_alpha", 0.85))
        alpha.pack(side="left")

        # Hàng 2: kích thước + tự ẩn. Enter trong ô hoặc bấm Áp dụng đều được.
        ov2 = ttk.Frame(ovf)
        ov2.pack(fill="x", pady=(8, 0))
        ttk.Label(ov2, text="Rộng").pack(side="left")
        e_w = ttk.Entry(ov2, textvariable=self.v_ov_w, width=5)
        e_w.pack(side="left", padx=(4, 2))
        ttk.Label(ov2, text="× Cao").pack(side="left")
        e_h = ttk.Entry(ov2, textvariable=self.v_ov_h, width=5)
        e_h.pack(side="left", padx=(4, 0))
        ttk.Label(ov2, text="px").pack(side="left", padx=(2, 12))
        ttk.Label(ov2, text="Tự ẩn sau").pack(side="left")
        e_hide = ttk.Entry(ov2, textvariable=self.v_auto_hide, width=4)
        e_hide.pack(side="left", padx=4)
        ttk.Label(ov2, text="giây (0 = không ẩn)").pack(side="left")
        ttk.Button(ov2, text="Áp dụng", command=self._apply_overlay).pack(side="right")
        for e in (e_w, e_h, e_hide):
            e.bind("<Return>", lambda _e: self._apply_overlay())

        # ── Voice (đọc to tin chat) ──────────────────────────────────────────
        vf = ttk.LabelFrame(outer, text="Voice — đọc to tin chat (Edge TTS, cần mạng)", padding=10)
        vf.pack(fill="x")
        v1 = ttk.Frame(vf)
        v1.pack(fill="x")
        ttk.Checkbutton(v1, text="Bật đọc tin", variable=self.v_tts_on).pack(side="left")
        ttk.Label(v1, text="Giọng").pack(side="left", padx=(16, 4))
        ttk.Combobox(v1, textvariable=self.v_tts_voice, values=VOICES, width=28).pack(side="left")
        ttk.Button(v1, text="🔈 Nghe thử", command=self._test_voice).pack(side="right")
        v2 = ttk.Frame(vf)
        v2.pack(fill="x", pady=(6, 0))
        ttk.Checkbutton(v2, text="Đọc tên người gửi", variable=self.v_tts_author).pack(side="left")
        ttk.Checkbutton(v2, text="Chỉ đọc Super Chat / thành viên mới",
                        variable=self.v_tts_super).pack(side="left", padx=16)
        v3 = ttk.Frame(vf)
        v3.pack(fill="x", pady=(6, 0))
        for label, var, lo, hi in (("Tốc độ %", self.v_tts_rate, -50, 50),
                                   ("Âm lượng", self.v_tts_vol, 0, 100)):
            ttk.Label(v3, text=label).pack(side="left", padx=(0, 4))
            tk.Scale(v3, from_=lo, to=hi, orient="horizontal", variable=var, length=150,
                     bg=BG, fg=TEXT, troughcolor=SURFACE, highlightthickness=0, borderwidth=0,
                     font=("Segoe UI", 8)).pack(side="left", padx=(0, 16))
        # Đổi bất kỳ tuỳ chọn voice nào → áp dụng ngay (không cần bấm lưu)
        for var in (self.v_tts_on, self.v_tts_voice, self.v_tts_author, self.v_tts_super,
                    self.v_tts_rate, self.v_tts_vol):
            var.trace_add("write", lambda *_a: self._apply_voice())

    # ── App livestream list ──────────────────────────────────────────────────

    def _refresh_apps(self):
        self._apps_list.delete(0, "end")
        for a in self._cfg.get("stream_apps", []):
            self._apps_list.insert("end", f"{a['name']}  —  {a['path']}")

    def _add_app(self):
        path = filedialog.askopenfilename(title="Chọn exe app livestream",
                                          filetypes=[("Executable", "*.exe"), ("All files", "*.*")])
        if not path:
            return
        default = os.path.splitext(os.path.basename(path))[0]
        name = simpledialog.askstring("Tên app", "Tên hiển thị:", initialvalue=default,
                                      parent=self.root) or default
        self._cfg.setdefault("stream_apps", []).append({"name": name, "path": path})
        self._refresh_apps()
        self._save()

    def _remove_app(self):
        sel = self._apps_list.curselection()
        if not sel:
            return
        del self._cfg["stream_apps"][sel[0]]
        self._refresh_apps()
        self._save()

    def _pick_exe(self, var: tk.StringVar):
        path = filedialog.askopenfilename(title="Chọn file exe",
                                          filetypes=[("Executable", "*.exe"), ("All files", "*.*")])
        if path:
            var.set(path)

    # ── Broadcast picker (OAuth) — copy từ Yuhara gui._browse_broadcasts ─────

    def _browse_broadcasts(self):
        popup = tk.Toplevel(self.root)
        popup.title("Chọn YouTube Broadcast")
        popup.configure(bg=BG)
        popup.geometry("620x380")
        popup.transient(self.root)

        status = tk.StringVar(value="Đang tải danh sách broadcast... (lần đầu sẽ mở trình duyệt đăng nhập)")
        tk.Label(popup, textvariable=status, bg=BG, fg=SUBTEXT, font=("Segoe UI", 10),
                 wraplength=580).pack(pady=8)
        lb = tk.Listbox(popup, bg=SURFACE, fg=TEXT, selectbackground=GREEN, selectforeground=BG,
                        font=("Segoe UI", 10), activestyle="none")
        lb.pack(fill="both", expand=True, padx=12, pady=4)
        ids: list[str] = []

        def _select():
            sel = lb.curselection()
            if sel:
                self.v_video.set(ids[sel[0]])
                self._save()
                popup.destroy()

        brow = tk.Frame(popup, bg=BG)
        brow.pack(pady=8)
        ttk.Button(brow, text="Chọn", command=_select, width=12).pack(side="left", padx=4)
        ttk.Button(brow, text="Huỷ", command=popup.destroy, width=12).pack(side="left", padx=4)
        lb.bind("<Double-Button-1>", lambda _e: _select())

        def _worker():   # OAuth + API call block → chạy thread phụ
            try:
                items = list_broadcasts()
            except Exception as e:
                msg = f"Lỗi: {type(e).__name__}: {e}"
                self.root.after(0, lambda: status.set(msg))
                return

            def _fill():
                if not popup.winfo_exists():
                    return
                if not items:
                    status.set("Không có broadcast nào (kênh chưa tạo sự kiện Live)")
                    return
                status.set(f"Tìm thấy {len(items)} broadcast — chọn 1 rồi bấm Chọn")
                for b in items:
                    sched = b["scheduled"][:16].replace("T", " ") if b["scheduled"] else "—"
                    lb.insert("end", f"[{b['status']}] {b['title']} — {sched}")
                    ids.append(b["id"])
            self.root.after(0, _fill)

        threading.Thread(target=_worker, daemon=True).start()

    # ── Status (thread-safe) ─────────────────────────────────────────────────

    def _post(self, text: str, color: str = "gray"):
        self._q.put((text, color))

    def _poll(self):
        try:
            while True:
                text, color = self._q.get_nowait()
                self._status.set(text)
                self._dot.config(fg=PALETTE.get(color, GRAY))
        except queue.Empty:
            pass
        # Đồng bộ nhãn nút đọc chat với trạng thái thread
        running = self._chat_running()
        self._btn_chat.config(text="⏹ Dừng đọc" if running else "▶ Đọc chat")
        self.root.after(120, self._poll)

    # ── Đọc chat ─────────────────────────────────────────────────────────────

    def _chat_running(self) -> bool:
        # Đã bấm dừng thì coi như dừng luôn (thread có thể còn chờ HTTP call cuối vài giây)
        return (self._chat_thread is not None and self._chat_thread.is_alive()
                and not (self._chat_stop and self._chat_stop.is_set()))

    def toggle_chat(self):
        if self._chat_running():
            self.stop_chat()
        else:
            self.start_chat()

    def start_chat(self) -> bool:
        """Bắt đầu đọc chat theo Video ID + nguồn đang chọn. Trả False nếu thiếu ID."""
        cfg = self._save()
        video_id = parse_video_id(cfg["video_id"])
        if not video_id:
            self._post("Chưa có Video ID hợp lệ — dán link live hoặc bấm Chọn broadcast", "red")
            return False
        if self._chat_running():
            self.stop_chat()

        stop = threading.Event()
        self._chat_stop = stop
        self._post("Đang kết nối chat... (lần đầu sẽ mở trình duyệt đăng nhập Google)", "orange")
        self._overlay.show()
        self._overlay.push_system(f"Bắt đầu đọc chat {video_id}")

        def _worker():
            reason = run_official(video_id, self._on_chat_message, stop, self._post)
            text, color = EXIT_MESSAGES.get(reason, (reason, "gray"))
            # auth_error/resolve_error đã có thông báo chi tiết từ run_official → không đè lên
            if reason not in ("auth_error",) or stop.is_set():
                self._post(text, color)
            self._overlay.push_system(text)

        self._chat_thread = threading.Thread(target=_worker, daemon=True)
        self._chat_thread.start()
        return True

    def stop_chat(self):
        if self._chat_stop is not None:
            self._chat_stop.set()

    def _on_chat_message(self, msg: dict):
        """Gọi từ thread đọc chat cho mỗi tin: hiện lên overlay + đọc to (nếu bật)."""
        self._overlay.push(msg)
        self._voice.speak_message(msg)

    # ── Overlay: kích thước + tự ẩn ──────────────────────────────────────────

    def _apply_overlay(self):
        w = self._int_var(self.v_ov_w, 360, 220, 4000)
        h = self._int_var(self.v_ov_h, 520, 160, 4000)
        self._overlay.set_size(w, h)     # set_size → on_change → ô Rộng/Cao hiện giá trị đã kẹp
        hide_s = self._int_var(self.v_auto_hide, 30, 0, 3600)
        self.v_auto_hide.set(str(hide_s))
        self._overlay.set_auto_hide(hide_s)
        self._save()
        self._post(f"Overlay {w}×{h}px · " + (f"tự ẩn sau {hide_s}s" if hide_s else "không tự ẩn"),
                   "green")

    # ── Voice ────────────────────────────────────────────────────────────────

    def _apply_voice(self):
        """Đẩy cấu hình voice từ form xuống ChatVoice (gọi mỗi khi form đổi)."""
        v = self._voice
        was_on = v.enabled
        v.enabled        = self.v_tts_on.get()
        v.voice          = self.v_tts_voice.get().strip() or VOICES[0]
        v.read_author    = self.v_tts_author.get()
        v.superchat_only = self.v_tts_super.get()
        try:   # Scale đang kéo dở có thể cho giá trị rỗng tạm thời
            v.rate, v.volume = int(self.v_tts_rate.get()), int(self.v_tts_vol.get())
        except (tk.TclError, ValueError):
            pass
        if was_on and not v.enabled:
            v.stop_all()                 # tắt voice → im ngay, bỏ các tin đang chờ
        self._overlay.set_voice_indicator(v.enabled)

    def _toggle_voice(self):
        """Nút 🔊/🔇 trên overlay → đổi checkbox (trace sẽ gọi _apply_voice)."""
        self.v_tts_on.set(not self.v_tts_on.get())
        self._save()

    def _test_voice(self):
        self._voice.speak_text("Xin chào, đây là giọng đọc tin nhắn chat.")

    # ── Launch / Go Live / Stop ──────────────────────────────────────────────

    def launch_apps(self):
        """Mở OBS + toàn bộ app livestream đã thêm (bỏ qua app đã chạy)."""
        cfg = self._save()
        apps = [{"name": "OBS", "path": cfg["obs_path"]}] if cfg.get("obs_path") else []
        apps += cfg.get("stream_apps", [])
        if not apps:
            self._post("Chưa cấu hình OBS exe hoặc app livestream nào", "orange")
            return
        self._post(f"Đang mở {len(apps)} app...", "orange")

        def _worker():
            results = [launch_external(a["path"], a["name"]) for a in apps]
            fails = [m for ok, m in results if not ok]
            if fails:
                self._post(f"Mở {len(apps) - len(fails)}/{len(apps)} — lỗi: {' | '.join(fails)[:150]}", "orange")
            else:
                self._post(" · ".join(m for _, m in results), "green")
        threading.Thread(target=_worker, daemon=True).start()

    def close_apps(self):
        """Đóng OBS + toàn bộ app livestream trong danh sách (hỏi xác nhận trước)."""
        cfg = self._save()
        apps = [{"name": "OBS", "path": cfg["obs_path"]}] if cfg.get("obs_path") else []
        apps += cfg.get("stream_apps", [])
        if not apps:
            self._post("Chưa cấu hình OBS exe hoặc app livestream nào", "orange")
            return
        names = ", ".join(a["name"] for a in apps)
        if not messagebox.askyesno(
                "Đóng tất cả app",
                f"Đóng các app: {names}?\n\nNếu OBS đang stream, stream sẽ dừng "
                "(OBS có thể hỏi xác nhận).", parent=self.root):
            return
        self._btn_close_apps.config(state="disabled")
        self._post(f"Đang đóng {len(apps)} app...", "orange")

        def _worker():
            results = [close_external(a["path"], a["name"]) for a in apps]
            fails = [m for ok, m in results if not ok]
            if fails:
                self._post(f"Chưa đóng hết — {' | '.join(fails)[:150]}", "orange")
            else:
                self._post(" · ".join(m for _, m in results), "green")
            self.root.after(0, lambda: self._btn_close_apps.config(state="normal"))
        threading.Thread(target=_worker, daemon=True).start()

    def _obs_args(self, cfg: dict):
        return cfg["obs_host"], int(cfg["obs_port"] or 4455), cfg["obs_password"]

    def go_live(self):
        """OBS start stream (chờ chọn broadcast nếu cần) → OBS stream được thì đọc chat."""
        cfg = self._save()
        self._btn_live.config(state="disabled")
        args = self._obs_args(cfg)

        def _worker():
            ok, msg = obs.start_stream(*args)
            if not ok:
                self._post(f"OBS: {msg} — đợi bạn chọn broadcast...", "orange")
                ok, msg = obs.wait_for_streaming(*args, on_status=self._post)
            if ok:
                self._post(f"✓ {msg}", "green")
                # start_chat đụng Tk var → chạy trên main thread
                self.root.after(0, self.start_chat)
            else:
                self._post(f"OBS chưa stream — {msg}", "red")
            self.root.after(0, lambda: self._btn_live.config(state="normal"))
        threading.Thread(target=_worker, daemon=True).start()

    def stop_stream(self):
        """OBS stop + dừng đọc chat."""
        cfg = self._save()
        self.stop_chat()
        args = self._obs_args(cfg)

        def _worker():
            ok, msg = obs.stop_stream(*args)
            self._post(f"✓ {msg} · đã dừng đọc chat" if ok else f"OBS lỗi: {msg[:120]}",
                       "green" if ok else "red")
        threading.Thread(target=_worker, daemon=True).start()

    def _toggle_overlay(self):
        if self._overlay.is_visible():
            self._overlay.hide()
        else:
            self._overlay.show()

    # ── Thoát ────────────────────────────────────────────────────────────────

    def _quit(self):
        """Đóng panel = thoát app (dừng đọc chat, lưu config). KHÔNG dừng OBS stream."""
        self.stop_chat()
        self._voice.stop_all()
        self._cfg["overlay_geometry"] = self._overlay.geometry()
        self._save()
        self.root.destroy()


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()
