# Notify for Xiaomi — Việt hóa RRO & APatch Module

Dự án GitHub Actions tự động nhận file **`split_config.vi.apk`** (của app `com.mc.xiaomi1`), lọc lỗi format cho `aapt2`, gộp bản dịch bổ sung từ `override/values-vi/strings.xml`, đóng gói thành **RRO APK** + **APatch Module ZIP**, và **đẩy thẳng lên mục Releases**.

## Cấu trúc thư mục

```text
notify-xiaomi-vi-rro/
├── .github/workflows/build-rro-release.yml   # Workflow tự động build & đẩy Release
├── config/project.env                        # Cấu hình package, tên module, mode, locale
├── input/                                    # Kéo thả split_config.vi.apk (và tùy chọn base.apk) vào đây
├── override/values-vi/strings.xml            # Dán các dòng sửa / dịch bổ sung vào đây
├── rro-template/AndroidManifest.xml.tmpl     # Mẫu manifest RRO
├── module-template/                          # Mẫu module APatch (module.prop, customize.sh, service.sh, action.sh)
└── scripts/
    ├── process_resources.py                  # Lọc chuỗi, tự thêm formatted="false" & xuất báo cáo tiếng Anh
    ├── render_templates.py                   # Render manifest & metadata module
    └── make_release_notes.py                 # Tạo Release Notes + SHA-256
```

## Cách dùng trên GitHub Web (không cần quyền Admin)

1. Tạo repo mới trên GitHub (ví dụ `notify-xiaomi-vi-rro`, nên để **Public** để không tốn quota phút Actions).
2. Giải nén zip này và upload toàn bộ thư mục/file lên repo.
   - Lưu ý: nếu trình duyệt bỏ qua thư mục ẩn `.github/`, hãy tạo thủ công file `.github/workflows/build-rro-release.yml` bằng nút **Add file → Create new file** rồi dán nội dung file vào.
3. Upload **file `.apk` thật** (lấy bằng lệnh `cp '/data/app/.../split_config.vi.apk' /sdcard/Download/split_config.vi.apk`) vào thư mục `input/` → **Commit changes**.
   - *(Tùy chọn)* Upload thêm `base.apk` vào `input/` để đối chiếu chính xác cả những dòng bị thiếu hẳn (`MISSING_IN_VI`).
4. Vào tab **Actions** chờ chạy xong → mở tab **Releases** tải:
   - `NotifyXiaomiViRRO-APatch-v....zip` — flash thẳng trong **APatch → Modules**.
   - `NotifyXiaomiViRRO.apk` — RRO APK đã zipalign & ký v2/v3 lẻ.
   - `strings_en_remaining.xml` — danh sách dòng còn tiếng Anh đã lọc sẵn.
   - `strings_vi_full.xml` — toàn bộ chuỗi tiếng Việt đã gộp.
5. Dịch thêm dòng nào thì dán thẻ `<string name="...">...</string>` vào `override/values-vi/strings.xml` rồi **Commit changes** — Actions tự build bản Release mới.

## Kiểm tra sau khi flash APatch + Reboot

```bash
su -c "cmd overlay list com.mc.xiaomi1"
```

- Thấy `[x] com.mc.xiaomi1.viethoa.rro` → đã kích hoạt thành công (`am force-stop com.mc.xiaomi1` rồi mở lại app).
- Thấy `[ ]` hoặc không thấy → bấm nút **Action** trong APatch Manager hoặc đọc log `/data/local/tmp/notify_xiaomi_vi_rro.log`.
- Nếu `idmap2` chặn trên bản ROM hiện tại, kiểm tra lý do bằng:
  ```bash
  su -c "logcat -d | grep -iE 'idmap|OverlayManager|com.mc.xiaomi1.viethoa.rro'"
  ```

## Keystore cố định (tùy chọn)

Mặc định workflow tự sinh keystore tạm. Nếu muốn cố định chữ ký qua mọi Release, thêm 4 secrets trong **Settings → Secrets and variables → Actions**: `RRO_KEYSTORE_B64`, `RRO_KEYSTORE_PASS`, `RRO_KEY_ALIAS`, `RRO_KEY_PASS`.
