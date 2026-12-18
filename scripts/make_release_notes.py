#!/usr/bin/env python3
"""Sinh Release Notes cho file APK module chạy trên Vector."""
import hashlib
import json
import os
from pathlib import Path


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    dist = Path("dist")
    apk_name = os.environ["APK_NAME"]
    version_name = os.environ["VERSION_NAME"]
    module_pkg = os.environ["MODULE_PKG"]
    app_ver = os.environ.get("APP_VER", "unknown")
    lang_apk = os.environ.get("LANG_APK") or "(không có)"
    base_apk = os.environ.get("BASE_APK") or "(không có)"

    s = json.loads((dist / "build_stats.json").read_text(encoding="utf-8"))
    apk_sha = sha256_file(dist / apk_name)

    lines = [
        f"## Notify for Xiaomi - Việt hóa (Vector Module) {version_name}",
        "",
        f"- **Target package:** `{s['target_package']}` (app version: `{app_ver}`)",
        f"- **Module package:** `{module_pkg}` (Xposed API 82 / `IXposedHookInitPackageResources`)",
        f"- **Mode:** `{s['mode']}` | **Locale filter:** `{s['locale_filter']}`",
        f"- **Input language APK:** `{lang_apk}`",
        f"- **Input base APK (đối chiếu):** `{base_apk}`",
        "",
        "### Thống kê chuỗi đã đóng gói vào APK",
        "| Mục | Số lượng |",
        "| :--- | ---: |",
        f"| Chuỗi đọc từ APK ngôn ngữ | {s['input_strings_count']} (arrays: {s['input_arrays_count']}) |",
        f"| Chuỗi ghi đè từ `override/values-vi/` | {s['override_strings_count']} (arrays: {s['override_arrays_count']}) |",
        f"| Đóng gói `vi_strings.json` (plain / html) | {s['packed_plain_strings']} / {s['packed_html_strings']} |",
        f"| Đóng gói `vi_arrays.json` | {s['packed_arrays']} |",
        f"| Bỏ qua `plurals` (XResources không thay bằng chuỗi đơn) | {s['input_plurals_ignored']} |",
        f"| Bỏ qua tham chiếu `@/...` / `?attr/...` | {s['skipped_ref_entries']} |",
        f"| Bỏ qua chuỗi thư viện (`abc_*`, `mtrl_*`...) | {s['skipped_lib_strings']} |",
        f"| Dòng còn tiếng Anh (`strings_en_remaining.xml`) | **{s['remaining_en_count']}** |",
        "",
        "### File phát hành",
        f"- `{apk_name}` — SHA-256: `{apk_sha}`",
        "- `strings_en_remaining.xml` — tải về dịch, dán các thẻ `<string>` vào `override/values-vi/strings.xml` rồi commit.",
        "*(Ghi chú: `strings_vi_full.xml` và `build_stats.json` vẫn được lưu trong mục Artifacts của tab Actions nếu cần tra cứu.)*",
        "",
        "### Cài đặt trên Vector",
        f"1. Cài `{apk_name}` trực tiếp như APK thường (không cần APatch module).",
        f"2. Mở **Vector Manager** → **Modules** → bật **Notify for Xiaomi - Viet hoa (Vector)** → tích chọn scope `{s['target_package']}`.",
        f"3. Force-stop `{s['target_package']}` rồi mở lại app. Xem dòng `[NotifyViVector]` trong **Logs** của Vector để kiểm tra số chuỗi đã nạp.",
        "",
    ]
    (dist / "release_notes.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
