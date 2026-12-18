#!/usr/bin/env python3
"""Sinh file dist/release_notes.md kèm thống kê chuỗi và SHA-256."""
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
    zip_name = os.environ["ZIP_NAME"]
    version_name = os.environ["VERSION_NAME"]
    target_pkg = os.environ["TARGET_PKG"]
    overlay_pkg = os.environ["OVERLAY_PKG"]
    app_ver = os.environ.get("APP_VER", "unknown")
    vi_apk = os.environ.get("VI_APK") or "(không có)"

    s = json.loads((dist / "build_stats.json").read_text(encoding="utf-8"))
    apk_sha = sha256_file(dist / apk_name)
    zip_sha = sha256_file(dist / zip_name)

    lines = [
        f"## Notify for Xiaomi - Việt hóa RRO ({version_name})",
        "",
        f"- **Target package:** `{target_pkg}` (app version: `{app_ver}`)",
        f"- **Overlay package:** `{overlay_pkg}`",
        f"- **Build mode:** `{s['mode']}` | **Locale:** `{s['target_locale']}`",
        f"- **Source APK:** `{vi_apk}`",
        "",
        "### Thống kê chuỗi",
        "| Mục | Số lượng |",
        "| :--- | ---: |",
        f"| Chuỗi lấy từ split APK | {s['split_strings_count']} (arrays: {s['split_arrays_count']}, plurals: {s['split_plurals_count']}) |",
        f"| Chuỗi ghi đè từ `override/values-vi/` | {s['override_strings_count']} (arrays: {s['override_arrays_count']}, plurals: {s['override_plurals_count']}) |",
        f"| Tổng đóng gói vào RRO APK | {s['compiled_strings_count']} strings, {s['compiled_arrays_count']} arrays, {s['compiled_plurals_count']} plurals |",
        f"| Tự thêm `formatted=\"false\"` tránh lỗi aapt2 | {s['auto_formatted_false']} |",
        f"| Bỏ qua tham chiếu `@/...` (chưa có base) | {s['skipped_ref_entries']} |",
        f"| Bỏ qua chuỗi thư viện (`abc_*`, `mtrl_*`...) | {s['skipped_lib_strings']} |",
        f"| Dòng còn tiếng Anh (`strings_en_remaining.xml`) | **{s['remaining_en_count']}** |",
        "",
        "### File phát hành & SHA-256",
        f"- `{zip_name}` (module APatch): `{zip_sha}`",
        f"- `{apk_name}` (RRO APK lẻ): `{apk_sha}`",
        "- `strings_en_remaining.xml`: tải về dịch tiếp, dán vào `override/values-vi/strings.xml` rồi commit để tự build bản mới.",
        "- `strings_vi_full.xml`: toàn bộ chuỗi tiếng Việt đã gộp.",
        "",
        "### Kiểm tra sau khi flash APatch + Reboot",
        "```bash",
        f'su -c "cmd overlay list {target_pkg}"',
        "```",
        "",
    ]
    (dist / "release_notes.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
