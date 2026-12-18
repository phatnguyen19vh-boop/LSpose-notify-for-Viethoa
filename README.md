# Notify for Xiaomi — Việt hóa (Vector / LSPosed APK Module)

Dự án GitHub Actions tự nhận **bất kỳ tên file `.apk` nào** trong `input/` (ví dụ `notify_vi.apk`, `split_config.vi.apk`, `lang.apk`...), tự trích xuất & gộp bản dịch bổ sung từ `override/values-vi/strings.xml`, đóng gói thành **APK module Xposed API 82 chạy trên Vector**, ký v2/v3 và **đẩy thẳng lên GitHub Releases** — không cần Gradle, không cần Android SDK trên máy tính.

## Cấu trúc thư mục

```text
notify-xiaomi-vi-vector/
├── .github/workflows/build-vector-release.yml   # Tự decode -> build APK Vector -> ký -> Release
├── config/project.env                           # Cấu hình package, tên module, bộ lọc ngôn ngữ, tên file APK tùy chọn
├── input/                                       # Kéo thả notify_vi.apk (hoặc tên khác bất kỳ) + tùy chọn base APK
├── override/values-vi/strings.xml               # Chỗ dán các dòng sửa / dịch bổ sung (luôn ưu tiên cao nhất)
├── module-src/                                  # AndroidManifest, xposed_init, res/, MainHook.java
├── stubs/                                       # Compile-only Xposed API 82 stubs (không đóng gói vào DEX)
└── scripts/
    ├── classify_apks.py                         # Tự phân loại APK ngôn ngữ vs base APK theo nội dung thực tế
    ├── process_resources.py                     # Xuất vi_strings.json / vi_arrays.json + báo cáo dòng tiếng Anh
    ├── render_templates.py                      # Render manifest, xposed_init, arrays.xml (xposed_scope)
    └── make_release_notes.py                    # Tạo Release Notes kèm thống kê + SHA-256
```

## Cách đẩy lên GitHub & ra file APK Release

1. Tạo repo mới trên GitHub (nên để **Public** để không tốn quota Actions).
2. Giải nén zip này và upload toàn bộ thư mục/file lên repo.
   - Nếu kéo thả qua trình duyệt Chrome bỏ qua thư mục ẩn `.github/`, tạo thủ công file `.github/workflows/build-vector-release.yml` bằng nút **Add file → Create new file**.
3. Upload **file `.apk` thật** (ví dụ **`notify_vi.apk`** — không cần đổi tên!) vào thư mục **`input/`** → **Commit changes**.
   - *(Tùy chọn)* Upload thêm `notify_base.apk` / `base.apk` (hoặc tên bất kỳ) vào `input/` để đối chiếu cả các dòng thiếu hẳn (`MISSING_IN_VI`).
4. Vào tab **Actions** chờ build (~30–60 giây) → vào tab **Releases** tải (chỉ đăng gọn 2 file chính + 2 file `Source code` mặc định của GitHub):
   - `NotifyXiaomiVi-Vector-v....apk` — cài trực tiếp lên điện thoại như APK thường (đã tắt v4 signing để không sinh file thừa `.idsig`).
   - `strings_en_remaining.xml` — danh sách dòng còn tiếng Anh; dịch xong dán thẻ `<string ...>...</string>` vào `override/values-vi/strings.xml` rồi **Commit** để tự build bản mới.
   - *(Nếu cần xem `strings_vi_full.xml` hoặc `build_stats.json`, có thể tải trong mục **Artifacts** của từng lượt chạy ở tab **Actions**.)*

## Cài & kiểm tra trên Vector

1. Cài file `NotifyXiaomiVi-Vector-v....apk`.
2. Mở **Vector Manager** → **Modules** → bật **Notify for Xiaomi - Viet hoa (Vector)** → kiểm tra scope đã tích **`com.mc.xiaomi1`**.
3. Force-stop **Notify for Xiaomi** rồi mở lại.
4. Mở **Logs** trong Vector Manager, tìm từ khóa `[NotifyViVector]` để xem số chuỗi `plain`, `html`, `arrays` đã nạp thành công.

### Lưu ý kỹ thuật
- Module dùng `IXposedHookInitPackageResources` (Xposed API 82). Hãy kiểm tra trên bản Vector đang cài có hỗ trợ/bật hook tài nguyên (Resource Hook) hay không.
- Các bản **chưa** cài keystore cố định sẽ sinh keystore tạm mỗi lần build; nếu cài đè APK mới báo lệch chữ ký thì gỡ bản module cũ trước hoặc khai báo 4 GitHub Secrets: `MOD_KEYSTORE_B64`, `MOD_KEYSTORE_PASS`, `MOD_KEY_ALIAS`, `MOD_KEY_PASS` để cố định chữ ký.
- `plurals` không thể thay bằng chuỗi đơn qua `XResources.setReplacement` nên được bỏ qua an toàn (đã thống kê rõ trong Release Notes).
