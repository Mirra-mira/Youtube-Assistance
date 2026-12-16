# Youtube Assistance

Panel điều khiển + **overlay chat luôn nổi trên cùng** cho streamer YouTube chỉ có 1 màn hình:
đọc chat ngay trên game/app đang dùng mà không phải alt-tab sang trình duyệt.

Không dùng AI/LLM nào (không cần Gemini, OpenAI…). Thứ duy nhất cần đăng nhập là
**YouTube Data API** — API của chính YouTube để lấy tin chat (miễn phí).
Voice đọc tin dùng **Edge TTS** (giọng của Microsoft, miễn phí, không cần tài khoản).

---

## Mục lục
1. [Tính năng](#tính-năng)
2. [Cài đặt lần đầu](#cài-đặt-lần-đầu)
3. [Tạo OAuth YouTube (bắt buộc, làm 1 lần)](#tạo-oauth-youtube-bắt-buộc-làm-1-lần)
4. [Kết nối OBS (tuỳ chọn)](#kết-nối-obs-tuỳ-chọn)
5. [Sử dụng hằng ngày](#sử-dụng-hằng-ngày)
6. [Overlay chat](#overlay-chat)
7. [Voice — đọc to tin chat](#voice--đọc-to-tin-chat)
8. [Xử lý sự cố](#xử-lý-sự-cố)
9. [Giới hạn & lưu ý](#giới-hạn--lưu-ý)
10. [Cấu trúc project](#cấu-trúc-project)

---

## Tính năng
- **Overlay chat**: luôn nổi trên cùng, không viền, kéo thả, đổi kích thước (kéo góc hoặc
  gõ Rộng × Cao), đổi cỡ chữ, chỉnh độ đục. **Tự ẩn sau 30 giây không có tin mới**, có tin
  là hiện lại. Tô màu chủ kênh / mod / thành viên; Super Chat và thành viên mới có khung
  nổi bật. Kéo lên đọc tin cũ thì không bị giật xuống.
- **Voice**: đọc to tin chat bằng giọng neural (có tiếng Việt), chọn giọng, tốc độ, âm lượng,
  chỉ đọc Super Chat; bật/tắt nhanh bằng nút 🔊/🔇 ngay trên overlay.
- **Đọc chat**: dán link live là đọc được — kể cả live của kênh khác (chat công khai).
- **Chọn broadcast**: liệt kê các buổi live đang/sắp diễn ra của kênh bạn để chọn nhanh.
- **OBS**: Go Live / Stop Stream ngay từ panel (qua OBS WebSocket).
- **App livestream**: thêm bất kỳ app nào (VNyan, Warudo, VSeeFace, …) — 1 nút mở tất cả,
  1 nút đóng tất cả.

---

## Cài đặt lần đầu

### 1. Cài Python
- Tải Python **3.11 trở lên** tại https://www.python.org/downloads/
- Khi cài, **tick "Add python.exe to PATH"** và giữ tuỳ chọn cài `py launcher`.

### 2. Cài thư viện
Double-click **`setup.bat`**. Script sẽ tạo thư mục `.venv` và cài các thư viện cần thiết.
Đợi tới khi hiện `Press any key to continue` là xong.

> Chỉ cần chạy lại `setup.bat` khi cập nhật phiên bản mới (file `requirements.txt` thay đổi).

### 3. Tạo OAuth YouTube
Xem mục kế tiếp — **bắt buộc** để đọc chat.

### 4. Mở app
Double-click **`start.bat`**. Panel điều khiển hiện ra, overlay chat hiện ở góc phải màn hình.

---

## Tạo OAuth YouTube (bắt buộc, làm 1 lần)

App cần quyền **chỉ đọc** (`youtube.readonly`) — không đăng bài, không sửa gì trên kênh của bạn.

1. Vào https://console.cloud.google.com/ → đăng nhập Google → **Select a project → New Project**
   → đặt tên bất kỳ (vd `youtube-assistance`) → **Create**.
2. Menu **APIs & Services → Library** → tìm **YouTube Data API v3** → **Enable**.
3. Menu **APIs & Services → OAuth consent screen** (hoặc **Google Auth Platform → Branding**):
   - User type: **External** → điền tên app + email của bạn → Save.
   - Mục **Audience / Test users** → **Add users** → thêm **email Google của kênh YouTube** bạn
     dùng để stream. *(Thiếu bước này sẽ bị lỗi `access_denied` khi đăng nhập.)*
4. Menu **APIs & Services → Credentials → Create Credentials → OAuth client ID**:
   - Application type: **Desktop app** → Create.
   - Bấm **Download JSON**.
5. Đổi tên file vừa tải thành **`client_secret.json`** và đặt vào thư mục **`secrets/`**
   của project (cạnh `start.bat`):
   ```
   Youtube Assistance/
     secrets/
       client_secret.json   ← đặt ở đây
   ```
6. Mở app → mở mục **YouTube** → bấm **📋 Chọn broadcast** (hoặc **▶ Đọc chat**). Trình duyệt mở trang đăng nhập Google:
   - Chọn tài khoản kênh của bạn.
   - Gặp màn "Google hasn't verified this app" → **Continue** (đây là app của chính bạn).
   - Cho phép quyền → thấy "The authentication flow has completed" là xong.
   - Token được lưu ở `secrets/youtube_oauth_token.json`, lần sau không phải đăng nhập lại.

> ⚠️ Không chia sẻ thư mục `secrets/` cho ai. Đã nằm trong `.gitignore` nên không bị commit.

---

## Kết nối OBS (tuỳ chọn)

Chỉ cần nếu muốn bấm **Go Live / Stop Stream** từ panel. Không dùng OBS thì bỏ qua — đọc chat
vẫn hoạt động bình thường.

1. Mở OBS → **Tools → WebSocket Server Settings**.
2. Tick **Enable WebSocket server**, tick **Enable Authentication**, bấm **Show Connect Info**
   để xem Port và Password.
3. Trong panel, bấm mở mục **OBS**:
   - **OBS exe**: bấm `…` chọn `obs64.exe` (thường ở `C:\Program Files\obs-studio\bin\64bit\`).
   - **Host**: `localhost` · **Port**: `4455` (mặc định) · **Password**: dán password ở bước 2.

---

## Sử dụng hằng ngày

### Panel
Cấu hình chia thành 5 mục: **YouTube**, **OBS**, **App livestream**, **Overlay chat**, **Voice**.
Bấm vào tên mục để mở, bấm lần nữa để gập. Mở được nhiều mục cùng lúc; cửa sổ tự cao/thấp theo
nội dung (quá chiều cao màn hình thì cuộn được). App nhớ các mục đang mở cho lần sau.
Dòng trạng thái và 4 nút **Mở app / Đóng app / Go Live / Stop Stream** luôn hiện ở cuối panel.

### Thêm app livestream (làm 1 lần)
Mục **App livestream** → **+ Thêm** → chọn file `.exe` (VNyan, Warudo, VSeeFace, …) → đặt tên
hiển thị. Chọn 1 dòng rồi bấm **− Xoá** để bỏ.

### Luồng stream đề xuất
1. **🚀 Mở app** — mở OBS + toàn bộ app livestream trong danh sách (app đã mở rồi thì bỏ qua).
2. Tạo buổi live trên YouTube Studio (hoặc trong OBS → **Manage Broadcast**).
3. Mở mục **YouTube**, điền **Video ID / Link**:
   - Dán link live: `youtube.com/watch?v=…`, `youtube.com/live/…`, `youtu.be/…` hoặc chỉ ID, **hoặc**
   - Bấm **📋 Chọn broadcast** → double-click buổi live muốn dùng.
4. **▶ Go Live** — OBS bắt đầu stream. Nếu OBS chưa chọn broadcast, app đợi bạn chọn trong OBS
   (tối đa 120 giây) rồi tự Start. Stream chạy xong → **tự bắt đầu đọc chat**.
5. Kết thúc: **⏹ Stop Stream** — dừng stream OBS + dừng đọc chat.
6. **⛔ Đóng app** — đóng OBS + toàn bộ app livestream trong danh sách (có hỏi xác nhận).
   App được đóng nhẹ nhàng như bấm nút X để kịp lưu cấu hình; app nào đang hỏi xác nhận
   (vd OBS hỏi "đang stream, thoát không?") sẽ được báo lại để bạn tự xử lý — app không bị
   ép tắt.

### Chỉ đọc chat (không điều khiển OBS)
Mở mục **YouTube** → điền Video ID / Link → bấm **▶ Đọc chat**. Bấm lại (**⏹ Dừng đọc**) để dừng.

### Dòng trạng thái
Chấm tròn cạnh dòng chữ ở cuối panel: 🟢 ổn · 🟠 đang chờ/cảnh báo · 🔴 lỗi (đọc chữ để biết lý do).

---

## Overlay chat

| Thao tác | Cách làm |
|---|---|
| Di chuyển | Giữ chuột ở thanh tiêu đề "YouTube Chat" rồi kéo |
| Đổi kích thước | Kéo góc **◢** dưới-phải, hoặc gõ **Rộng × Cao** (px) trong panel rồi bấm **Áp dụng** / Enter |
| Tự ẩn | Không có tin mới sau **Tự ẩn sau … giây** (mặc định 30) → overlay tạm ẩn, có tin mới là hiện lại. Gõ `0` để không bao giờ tự ẩn. Chuột đang đặt trên overlay thì không ẩn |
| Cỡ chữ | Nút **A−** / **A+** trên thanh tiêu đề |
| Độ trong suốt | Thanh **Độ đục** trong panel |
| Ẩn hẳn / hiện lại | Nút **×** trên overlay hoặc **👁 Hiện/Ẩn** trong panel. Đã ẩn hẳn bằng × thì tin mới **không** tự bật overlay lên — bấm **👁 Hiện/Ẩn** để hiện lại |
| Bật/tắt voice | Nút **🔊 / 🔇** trên thanh tiêu đề overlay |
| Xoá tin cũ | **🗑 Xoá chat** trong panel |
| Đọc tin cũ | Cuộn lên — tin mới không kéo bạn xuống; cuộn về cuối để theo dõi tiếp |

Màu sắc: **vàng** = chủ kênh · **xanh lơ** = mod · **xanh lá** = thành viên · khung **cam** =
Super Chat / Super Sticker (kèm số tiền) · ⭐ = thành viên mới.

Vị trí, kích thước, cỡ chữ, độ đục được lưu lại cho lần mở sau.

> Mẹo: game nên chạy ở chế độ **Borderless / Windowed fullscreen**. Ở chế độ Fullscreen
> độc quyền, Windows không cho cửa sổ nào nổi lên trên game.

---

## Voice — đọc to tin chat

Mục **Voice** trong panel:

| Tuỳ chọn | Ý nghĩa |
|---|---|
| **Bật đọc tin** | Bật/tắt đọc to (giống nút 🔊/🔇 trên overlay). Tắt là im ngay, bỏ các tin đang chờ |
| **Giọng** | Chọn trong danh sách, hoặc gõ tên giọng khác của Edge TTS |
| **🔈 Nghe thử** | Đọc một câu mẫu với giọng + tốc độ + âm lượng đang chọn |
| **Đọc tên người gửi** | "Tên: nội dung" thay vì chỉ đọc nội dung |
| **Chỉ đọc Super Chat / thành viên mới** | Tin thường chỉ hiện chữ, không đọc |
| **Tốc độ %** / **Âm lượng** | -50…+50% / 0…100 |

Giọng có sẵn trong danh sách: `vi-VN-HoaiMyNeural` (nữ), `vi-VN-NamMinhNeural` (nam),
`en-US-EmmaMultilingualNeural`, `en-US-AndrewMultilingualNeural` (đa ngôn ngữ, đọc được cả
tiếng Việt), `ja-JP-NanamiNeural`. Xem toàn bộ giọng: mở terminal ở thư mục project, chạy
`.venv\Scripts\edge-tts.exe --list-voices`.

App tự bỏ qua, không đọc:
- tin của **chủ kênh** (chính bạn gõ),
- các tin cũ có sẵn lúc mới bấm Đọc chat,
- tin chỉ toàn emoji; emoji và link trong tin (link đọc thành "link"),
- tin chờ quá **20 giây** — chat nhanh hơn tốc độ đọc thì app ưu tiên tin mới nhất
  (hàng đợi tối đa 4 tin).

> Voice cần Internet. Âm thanh phát ra thiết bị âm thanh mặc định của Windows. Nếu không muốn
> viewer nghe thấy giọng đọc, đừng để OBS thu "Desktop Audio" của thiết bị đó (dùng tai nghe
> hoặc tách thiết bị âm thanh).

---

## Xử lý sự cố

| Thông báo / hiện tượng | Nguyên nhân & cách xử lý |
|---|---|
| `Thiếu ...\secrets\client_secret.json` | Chưa làm bước [Tạo OAuth](#tạo-oauth-youtube-bắt-buộc-làm-1-lần) hoặc đặt sai tên/thư mục. |
| Đăng nhập Google báo `access_denied` | Email chưa có trong **Test users** (bước 3 phần OAuth). |
| `Lỗi OAuth YouTube` sau một thời gian dùng | Token hết hạn/bị thu hồi. Xoá `secrets/youtube_oauth_token.json` rồi đăng nhập lại. App ở chế độ *Testing* thì Google bắt đăng nhập lại khoảng **7 ngày/lần**. |
| `Video chưa live hoặc chat bị tắt` | Buổi live chưa bắt đầu, đã kết thúc, sai link, hoặc chat bị tắt trong YouTube Studio. |
| `Hết quota YouTube API` | Đã dùng hết 10.000 đơn vị/ngày. Quota reset lúc **0h giờ Pacific ≈ 14:00–15:00 giờ VN**. |
| `Chưa có Video ID hợp lệ` | Ô Video ID trống hoặc link không phải link YouTube. |
| `sai/thiếu OBS Password` | Kiểm tra lại password trong OBS → WebSocket Server Settings. |
| `không kết nối được OBS` | OBS chưa mở, hoặc chưa bật WebSocket server, hoặc sai Port. |
| `OBS timeout — chưa stream được sau 120s` | Chưa chọn broadcast/Stream Key trong OBS. Chọn xong bấm Go Live lại. |
| Overlay biến mất sau lưng game | Chuyển game sang Borderless / Windowed fullscreen. |
| Overlay tự biến mất khi chat im | Đây là tính năng tự ẩn — có tin mới sẽ hiện lại. Muốn luôn hiện: gõ `0` ở **Tự ẩn sau** → Áp dụng. |
| `Voice lỗi (Edge TTS có thể đang chập chờn…)` | Dịch vụ Edge TTS của Microsoft thỉnh thoảng từ chối hoặc phản hồi chậm (lỗi `ConnectionClosedBeforeAudio`). Tin đó bị bỏ qua, các tin sau vẫn đọc bình thường khi dịch vụ ổn lại. Lỗi kéo dài: kiểm tra mạng, thử giọng khác. |
| `Thiếu thư viện edge-tts` | Chạy lại `setup.bat`. |
| Bật voice nhưng không nghe gì | Kiểm tra **Âm lượng** trong panel, âm lượng Windows, và thiết bị âm thanh mặc định. Bấm **🔈 Nghe thử**. |
| `Chưa đóng hết — … chưa đóng` | App đó đang hỏi xác nhận (vd OBS đang stream) — chuyển sang app đó để trả lời. |
| Bấm `start.bat` không thấy gì | Chưa chạy `setup.bat`. Để xem lỗi: mở terminal ở thư mục project, chạy `.venv\Scripts\python.exe -m yt_assist`. |

---

## Giới hạn & lưu ý
- **Quota**: YouTube cho 10.000 đơn vị/ngày; mỗi lần lấy chat tốn 5 đơn vị, khoảng 5–10 giây/lần
  → đủ khoảng **2–3 giờ stream/ngày**. Bấm **⏹ Dừng đọc** khi không cần để tiết kiệm.
- Chat có độ trễ vài giây (theo nhịp YouTube cho phép đọc).
- Tên người xem hiển thị theo tên kênh (display name).
- Đóng cửa sổ panel = thoát app: dừng đọc chat + voice nhưng **không** dừng stream OBS và
  không đóng các app ngoài (dùng **⛔ Đóng app** nếu muốn).
- Edge TTS là dịch vụ miễn phí không chính thức của Microsoft: thỉnh thoảng chập chờn, và có
  thể thay đổi/ngừng mà không báo trước.
- `config.json` lưu cấu hình (có OBS password) — không chia sẻ file này.
- Không dùng thư viện đọc chat "không cần đăng nhập" (chat-downloader, pytchat) vì hiện đang
  hỏng do YouTube đổi API nội bộ.

> **Dành cho owner Yuhara:** đã có OAuth bên Yuhara thì copy
> `Yuhara/non_public/youtube_oauth_credentials.json` → `secrets/client_secret.json`
> (và `youtube_oauth_token.json` sang `secrets/` nếu muốn khỏi đăng nhập lại).

---

## Cấu trúc project
```
Youtube Assistance/
  setup.bat          Tạo .venv + cài thư viện
  start.bat          Mở app (không hiện console)
  requirements.txt
  config.json        Cấu hình (tự tạo khi chạy, không commit)
  secrets/           OAuth YouTube (không commit)
  yt_assist/
    gui.py           Panel điều khiển (Tkinter)
    overlay.py       Cửa sổ chat nổi (kích thước, tự ẩn, nút voice)
    tts.py           Voice: đọc to tin chat bằng Edge TTS, phát qua MCI của Windows
    chat_sources.py  Đọc chat qua YouTube Data API v3
    youtube_auth.py  OAuth, liệt kê broadcast, parse video ID từ link
    obs.py           OBS WebSocket: start/stop/status
    externals.py     Mở / đóng app ngoài
    config.py        Đường dẫn + load/save config.json
```
