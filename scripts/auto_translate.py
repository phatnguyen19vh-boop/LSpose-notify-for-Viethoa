#!/usr/bin/env python3
"""
Tự động dịch strings_en_remaining.xml sang tiếng Việt và gộp vào override/values-vi/strings.xml.
Hỗ trợ 2 chế độ:
  1) gemini      : Dùng GEMINI_API_KEY (ưu tiên, dịch chuẩn ngữ cảnh đồng hồ/Android).
  2) google_free : Dùng endpoint Google Translate công khai (dự phòng khi chưa nạp GEMINI_API_KEY).
Chỉ dùng thư viện chuẩn Python 3 (không cần pip install).
"""

import argparse
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

SKIP_EXACT_KEYS = {
    "PAI",
    "androidx_startup",
    "app_name",
    "app_name_full",
    "app_name_lite_short",
    "app_name_short",
    "app_version",
    "appbar_scrolling_view_behavior",
    "bottom_sheet_behavior",
    "bpm_local",
    "default_web_client_id",
    "fab_transformation_scrim_behavior",
    "fab_transformation_sheet_behavior",
    "google_ads_application_id",
    "google_api_key",
    "google_app_id",
    "google_crash_reporting_api_key",
    "google_storage_bucket",
    "hide_bottom_view_on_scroll_behavior",
    "local_activity_score_name",
    "main_tab_notify_app",
}

SKIP_PREFIXES = (
    "com.google.",
    "library_",
    "localize_url",
    "freemyband_",
)

PLACEHOLDER_RE = re.compile(r"%(?:\d+\$)?[-+# 0,(]*\d*(?:\.\d+)?[a-zA-Z%]")
URL_ONLY_RE = re.compile(r"^https?://\S+$", re.I)


def should_skip(key: str, val: str) -> bool:
    if not key or not val or not val.strip():
        return True
    if key in SKIP_EXACT_KEYS:
        return True
    if key.startswith(SKIP_PREFIXES):
        return True
    v = val.strip()
    if URL_ONLY_RE.match(v):
        return True
    if v in ("null", "true", "false"):
        return True
    if len(v) <= 2 and not v.isalpha():
        return True
    # Bỏ qua chuỗi có thẻ HTML/xliff phức tạp nếu muốn an toàn tuyệt đối
    if "<a href=" in v:
        return True
    return False


def extract_placeholders(text: str):
    return sorted(PLACEHOLDER_RE.findall(text))


def android_escape(val: str) -> str:
    s = val.strip()
    # Bỏ dấu ngoặc kép bọc ngoài kiểu Android raw string nếu có
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        s = s[1:-1]
    s = xml_escape(s)
    # Escape dấu nháy đơn chưa được escape
    s = re.sub(r"(?<!\\)'", r"\\'", s)
    s = s.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\\n")
    return s


def parse_existing_override(path: Path):
    if not path.exists():
        return {}, []
    raw = path.read_text(encoding="utf-8")
    root = ET.fromstring(raw)
    existing = {}
    order = []
    for elem in root.findall("string"):
        k = elem.attrib.get("name")
        if k:
            existing[k] = elem
            order.append(k)
    return existing, order


def parse_remaining(path: Path):
    raw = path.read_text(encoding="utf-8")
    root = ET.fromstring(raw)
    items = []
    for elem in root.findall("string"):
        k = elem.attrib.get("name", "")
        # Bỏ qua thẻ chứa phần tử con phức tạp như <xliff:g> để tránh vỡ cấu trúc
        if len(list(elem)) > 0:
            continue
        v = (elem.text or "").strip()
        if should_skip(k, v):
            continue
        formatted_attr = elem.attrib.get("formatted")
        items.append((k, v, formatted_attr))
    return items


def translate_batch_gemini(batch, api_key: str, model: str) -> dict:
    payload_map = {k: v for k, v, _ in batch}
    prompt = (
        "Bạn là chuyên gia Việt hóa ứng dụng Android smartwatch (Notify for Xiaomi). "
        "Hãy dịch các giá trị tiếng Anh trong JSON sau sang tiếng Việt tự nhiên, ngắn gọn, chuẩn giao diện Android.\n"
        "QUY TẮC BẮT BUỘC:\n"
        "1. Chỉ trả về duy nhất 1 JSON object hợp lệ với đúng các key gốc, không thêm markdown ```json.\n"
        "2. Giữ nguyên 100% các placeholder như %s, %d, %1$s, %1$d, %2$s, %%.\n"
        "3. Giữ nguyên tên riêng như Notify, Xiaomi, Mi Fitness, Zepp, Alexa, Tasker, Google Maps, Strava, GPS, HRV, ECG, SpO2, PAI, PRO.\n\n"
        + json.dumps(payload_map, ensure_ascii=False)
    )
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{urllib.parse.quote(model)}:generateContent?key={urllib.parse.quote(api_key)}"
    )
    body = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.2,
            "responseMimeType": "application/json",
        },
    }).encode("utf-8")
    req = urllib.request.Request(
        url, data=body, headers={"Content-Type": "application/json"}, method="POST"
    )
    with urllib.request.urlopen(req, timeout=90) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.S).strip()
    result = json.loads(text)
    if not isinstance(result, dict):
        raise ValueError("Gemini did not return a JSON object")
    return result


def translate_one_google_free(text: str) -> str:
    # Bảo vệ placeholder trước khi gửi Google Translate
    ph_map = {}

    def _repl(m):
        token = f"__PH{len(ph_map)}__"
        ph_map[token] = m.group(0)
        return token

    protected = PLACEHOLDER_RE.sub(_repl, text)
    qs = urllib.parse.urlencode({
        "client": "gtx",
        "sl": "en",
        "tl": "vi",
        "dt": "t",
        "q": protected,
    })
    url = f"https://translate.googleapis.com/translate_a/single?{qs}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    translated = "".join(seg[0] for seg in data[0] if seg and seg[0])
    for token, orig in ph_map.items():
        translated = translated.replace(token, orig)
    return html.unescape(translated)


def translate_batch_google_free(batch) -> dict:
    out = {}
    for k, v, _ in batch:
        try:
            out[k] = translate_one_google_free(v)
            time.sleep(0.12)
        except Exception as exc:
            print(f"[WARN] google_free failed for {k}: {exc}", file=sys.stderr)
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--remaining", required=True, help="Path to strings_en_remaining.xml")
    parser.add_argument("--override", required=True, help="Path to override/values-vi/strings.xml")
    parser.add_argument("--provider", default="auto", choices=["auto", "gemini", "google_free"])
    parser.add_argument("--model", default="gemini-2.5-flash")
    parser.add_argument("--prefixes", default="", help="Comma-separated key prefixes (empty = all)")
    parser.add_argument("--max-strings", type=int, default=300)
    parser.add_argument("--batch-size", type=int, default=40)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    remaining_path = Path(args.remaining)
    override_path = Path(args.override)

    existing_map, _ = parse_existing_override(override_path)
    candidates = parse_remaining(remaining_path)

    prefixes = [p.strip() for p in args.prefixes.split(",") if p.strip()]
    todo = []
    for k, v, fmt in candidates:
        if k in existing_map:
            continue
        if prefixes and not any(k.startswith(p) for p in prefixes):
            continue
        todo.append((k, v, fmt))

    if args.max_strings > 0:
        todo = todo[: args.max_strings]

    print(f"[INFO] Existing override keys: {len(existing_map)}")
    print(f"[INFO] Eligible remaining keys to translate: {len(todo)}")

    if not todo or args.dry_run:
        print("[INFO] Nothing to write (empty or dry-run).")
        return 0

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    provider = args.provider
    if provider == "auto":
        provider = "gemini" if api_key else "google_free"
    if provider == "gemini" and not api_key:
        print("[ERROR] provider=gemini nhưng chưa nạp Secret GEMINI_API_KEY.", file=sys.stderr)
        return 1

    print(f"[INFO] Using translation provider: {provider}")
    translated_items = []
    for i in range(0, len(todo), args.batch_size):
        batch = todo[i : i + args.batch_size]
        print(f"[INFO] Translating batch {i // args.batch_size + 1} ({len(batch)} strings)...")
        try:
            if provider == "gemini":
                res = translate_batch_gemini(batch, api_key, args.model)
                time.sleep(1.0)
            else:
                res = translate_batch_google_free(batch)
        except Exception as exc:
            print(f"[WARN] Batch failed: {exc}", file=sys.stderr)
            continue

        for k, orig_v, fmt in batch:
            new_v = res.get(k)
            if not isinstance(new_v, str) or not new_v.strip():
                continue
            # Kiểm tra giữ nguyên placeholder
            if extract_placeholders(orig_v) != extract_placeholders(new_v):
                print(f"[WARN] Placeholder mismatch for {k}, skipped.", file=sys.stderr)
                continue
            translated_items.append((k, new_v.strip(), fmt))

    if not translated_items:
        print("[INFO] No valid translations produced.")
        return 0

    # Đọc lại file override gốc và chèn trước </resources>
    if override_path.exists():
        raw_override = override_path.read_text(encoding="utf-8")
    else:
        override_path.parent.mkdir(parents=True, exist_ok=True)
        raw_override = '<?xml version="1.0" encoding="utf-8"?>\n<resources>\n</resources>\n'

    new_lines = []
    for k, v, fmt in translated_items:
        fmt_attr = ' formatted="false"' if fmt == "false" else ""
        new_lines.append(f'    <string name="{k}"{fmt_attr}>{android_escape(v)}</string>')

    insert_block = "\n".join(new_lines) + "\n"
    idx = raw_override.rfind("</resources>")
    if idx == -1:
        updated_xml = raw_override.rstrip() + "\n" + insert_block + "</resources>\n"
    else:
        prefix = raw_override[:idx]
        if prefix and not prefix.endswith("\n"):
            prefix += "\n"
        updated_xml = prefix + insert_block + raw_override[idx:]

    # Kiểm tra cú pháp XML tuyệt đối trước khi ghi file
    ET.fromstring(updated_xml)
    override_path.write_text(updated_xml, encoding="utf-8")
    print(f"[OK] Added {len(translated_items)} translated strings to {override_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
