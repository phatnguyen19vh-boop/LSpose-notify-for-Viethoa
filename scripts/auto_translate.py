#!/usr/bin/env python3
"""
Tự động dịch strings_en_remaining.xml sang tiếng Việt và gộp vào override/values-vi/strings.xml.
Bản v3:
  - Ưu tiên dịch chuỗi giao diện chính (menu/tab/kết nối/trang chủ/cài đặt ngắn) trước;
    đẩy đoạn văn dài, bodylab_* và báo cáo PDF xuống cuối để nhanh phủ hết màn hình chính.
  - Hỗ trợ --skip-prefixes và tăng batch_size mặc định lên 80 (giảm gần một nửa số request).
  - Lưu file override/values-vi/strings.xml ngay sau mỗi batch thành công (tránh mất dữ liệu nếu timeout).
  - Tự gọi ListModels (v1beta/models) khi --model là "auto" hoặc gặp HTTP 404.
  - Hỗ trợ 1 hoặc nhiều GEMINI_API_KEY (tự xoay vòng khi 429/503/403).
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

# Ưu tiên tuyệt đối các key đang xuất hiện trực tiếp trên Trang chủ và Tab Tính năng / Kết nối
PRIORITY_EXACT_KEYS = {
    "connections",
    "bodylab_title",
    "external_apps_sync",
    "externalsync_googlefit_hint",
    "health_connect",
    "health_connect_hint",
    "google_sheets",
    "main_sync_gsheets_hint",
    "tasker_locale_plugin_title",
    "tasker_locale_plugin_hint",
    "home_assistant",
    "home_assistant_hint",
    "pulsoid_hint",
    "main_export_data_hint_short",
    "title_interactive_watch_features",
    "watch_battery_notification_destination_watch",
    "home_problem_disconnected_title",
    "home_apps_today_notifications",
    "home_apps_notifications_filtered_today_short",
    "home_apps_try_reply",
    "mifitness_system_hold_warning",
    "mifitness_system_other_device",
    "mifitness_keep_watch_paired",
    "mifitness_uninstall",
    "dismiss",
    "add_device",
    "about",
    "connected",
    "disconnected",
    "connection",
    "connection_failed",
}

PRIORITY_PREFIXES = (
    "app_settings_",
    "main_",
    "home_",
    "settings_",
    "mifitness_",
    "notification_",
    "notifications_",
    "watch_",
    "band_",
    "ble_",
    "externalsync_",
    "external_apps_",
    "health_connect",
    "tasker_",
    "pulsoid_",
    "title_",
    "maps_",
    "local_maps_",
    "call_",
    "calls_",
    "button_",
    "alarm",
    "authkey_",
    "auth_key_",
    "permission_",
    "privacy_",
    "purchase_",
    "device_",
    "firmware_",
    "sleep_",
    "workout",
    "heart_",
    "weather_",
    "trends_",
    "goals_",
    "notifyxms_",
)

LOW_PRIORITY_PREFIXES = (
    "bodylab_",
    "achievement_",
    "glucose_report_",
    "clinical_report_",
    "heart_report_pdf_",
    "activity_report_pdf_",
    "workouts_pdf_",
)

PLACEHOLDER_RE = re.compile(r"(?:%%|%(?:\d+\$)?[-+#0,(]*\d*(?:\.\d+)?[sdifoxXeEgGcbaAhH])")
URL_ONLY_RE = re.compile(r"^https?://\S+$", re.I)

EXCLUDED_MODEL_TOKENS = (
    "embedding",
    "imagen",
    "veo",
    "aqa",
    "tts",
    "audio",
    "image",
    "whisper",
    "music",
    "lyria",
    "robotics",
    "computer-use",
    "deep-research",
    "nano-banana",
    "native-audio",
    "dialog",
    "live",
    "gemma",
    "learnlm",
    "transcribe",
    "customtools",
    "bisect",
    "exp",
)

API_BASE = "https://generativelanguage.googleapis.com/v1beta"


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
    if "<a href=" in v:
        return True
    return False


def item_priority_key(item):
    k, v, _ = item
    ln = len(v)
    if k in PRIORITY_EXACT_KEYS:
        return (0, ln, k)
    if k.startswith(LOW_PRIORITY_PREFIXES):
        return (4, 0 if ln <= 80 else 1, ln, k)
    if k.startswith(PRIORITY_PREFIXES):
        return (1 if ln <= 90 else 2, ln, k)
    if ln <= 80:
        return (2, ln, k)
    return (3, ln, k)


def extract_placeholders(text: str):
    return sorted(PLACEHOLDER_RE.findall(text))


def android_escape(val: str) -> str:
    s = val.strip()
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        s = s[1:-1]
    s = xml_escape(s)
    s = re.sub(r"(?<!\\)'", r"\'", s)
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
        if len(list(elem)) > 0:
            continue
        v = (elem.text or "").strip()
        if should_skip(k, v):
            continue
        formatted_attr = elem.attrib.get("formatted")
        items.append((k, v, formatted_attr))
    return items


def append_items_to_override(override_path: Path, items) -> int:
    if not items:
        return 0
    if override_path.exists():
        raw_override = override_path.read_text(encoding="utf-8")
    else:
        override_path.parent.mkdir(parents=True, exist_ok=True)
        raw_override = '<?xml version="1.0" encoding="utf-8"?>\n<resources>\n</resources>\n'

    new_lines = []
    for k, v, fmt in items:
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

    ET.fromstring(updated_xml)
    override_path.write_text(updated_xml, encoding="utf-8")
    return len(items)


def parse_api_keys(raw: str):
    seen = set()
    keys = []
    for token in re.split(r"[,;\s]+", raw or ""):
        t = token.strip()
        if t and t not in seen:
            seen.add(t)
            keys.append(t)
    return keys


def normalize_model_name(name: str) -> str:
    m = (name or "").strip()
    if m.startswith("models/"):
        m = m[len("models/"):]
    return m


def read_http_error_detail(exc: urllib.error.HTTPError) -> str:
    try:
        body = exc.read().decode("utf-8", errors="replace").strip()
    except Exception:
        return f"HTTP {exc.code}: {exc.reason}"
    msg = body
    try:
        parsed = json.loads(body)
        if isinstance(parsed, dict) and isinstance(parsed.get("error"), dict):
            err = parsed["error"]
            status = err.get("status", "")
            em = err.get("message", "")
            msg = f"{status}: {em}" if status else (em or body)
    except Exception:
        pass
    msg = re.sub(r"AIza[0-9A-Za-z_\-]{20,}", "[REDACTED]", msg)
    if len(msg) > 300:
        msg = msg[:300] + "..."
    return f"HTTP {exc.code} ({exc.reason}) - {msg}"


def model_rank_key(model_name: str):
    low = model_name.lower()
    is_lite = "lite" in low or "8b" in low
    is_flash = "flash" in low
    is_pro = "pro" in low
    is_preview = "preview" in low or "rc" in low
    is_dated = bool(re.search(r"-\d{3}$|-\d{2}-\d{2}$|-\d{4}$", low))

    if is_flash and not is_lite and not is_preview:
        tier = 0
    elif is_flash and not is_lite and is_preview:
        tier = 1
    elif is_flash and is_lite and not is_preview:
        tier = 2
    elif is_flash and is_lite:
        tier = 3
    elif is_pro and not is_preview:
        tier = 4
    elif is_pro:
        tier = 5
    else:
        tier = 6

    ver_m = re.match(r"^gemini-(\d+)(?:\.(\d+))?(?:-|$)", low)
    if ver_m:
        major = int(ver_m.group(1))
        minor = int(ver_m.group(2) or 0)
    else:
        major, minor = (0, 0)

    return (tier, -major, -minor, 1 if is_dated else 0, 1 if is_preview else 0, model_name)


def discover_gemini_models(api_key: str):
    url = f"{API_BASE}/models?pageSize=100&key={urllib.parse.quote(api_key)}"
    req = urllib.request.Request(url, method="GET")
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    candidates = []
    for entry in data.get("models", []):
        methods = entry.get("supportedGenerationMethods") or []
        if "generateContent" not in methods:
            continue
        name = normalize_model_name(entry.get("name", ""))
        low = name.lower()
        if not low.startswith("gemini-"):
            continue
        if any(tok in low for tok in EXCLUDED_MODEL_TOKENS):
            continue
        candidates.append(name)

    candidates.sort(key=model_rank_key)
    return candidates


def parse_json_object(text: str) -> dict:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.S).strip()
    try:
        obj = json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start == -1 or end == -1 or end <= start:
            raise
        obj = json.loads(cleaned[start : end + 1])
    if not isinstance(obj, dict):
        raise ValueError("Gemini did not return a JSON object")
    return obj


def call_gemini_generate(batch, api_key: str, model: str, use_json_mime: bool = True) -> dict:
    payload_map = {k: v for k, v, _ in batch}
    prompt = (
        "Bạn là chuyên gia Việt hóa ứng dụng Android smartwatch (Notify for Xiaomi). "
        "Hãy dịch các giá trị tiếng Anh trong JSON sau sang tiếng Việt tự nhiên, ngắn gọn, chuẩn giao diện Android.\n"
        "QUY TẮC BẮT BUỘC:\n"
        "1. Chỉ trả về duy nhất 1 JSON object hợp lệ với đúng các key gốc, không thêm markdown ```json.\n"
        "2. Giữ nguyên 100% các placeholder như %s, %d, %1$s, %1$d, %2$s, %%.\n"
        "3. Giữ nguyên tên riêng như Notify, Xiaomi, Mi Fitness, Zepp, Alexa, Tasker, Google Maps, Google Fit, Health Connect, Google Sheets, Pulsoid, Home Assistant, Strava, GPS, HRV, ECG, SpO2, PAI, PRO.\n\n"
        + json.dumps(payload_map, ensure_ascii=False)
    )
    url = (
        f"{API_BASE}/models/"
        f"{urllib.parse.quote(model, safe='')}:generateContent?key={urllib.parse.quote(api_key)}"
    )
    gen_cfg = {"temperature": 0.2}
    if use_json_mime:
        gen_cfg["responseMimeType"] = "application/json"

    body = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": gen_cfg,
    }).encode("utf-8")
    req = urllib.request.Request(
        url, data=body, headers={"Content-Type": "application/json"}, method="POST"
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    candidates = data.get("candidates") or []
    if not candidates:
        raise ValueError(f"Empty candidates from {model}: {str(data)[:200]}")
    parts = candidates[0].get("content", {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
    if not text:
        raise ValueError(f"Empty text response from {model}")
    return parse_json_object(text)


class GeminiClient:
    def __init__(self, api_keys, requested_model: str):
        self.api_keys = api_keys
        self.key_idx = 0
        self.models = []
        self.discovered = False
        self.bad_models = set()

        norm = normalize_model_name(requested_model)
        if norm and norm.lower() != "auto":
            self.models = [norm]
        else:
            self._discover(initial=True)

    def _discover(self, initial: bool = False):
        if self.discovered:
            return
        self.discovered = True
        last_err = None
        for idx in range(len(self.api_keys)):
            key = self.api_keys[(self.key_idx + idx) % len(self.api_keys)]
            try:
                found = discover_gemini_models(key)
                if found:
                    preview = ", ".join(found[:6])
                    print(f"[INFO] Discovered {len(found)} Gemini models (top: {preview})")
                    for m in found:
                        if m not in self.models and m not in self.bad_models:
                            self.models.append(m)
                    return
                last_err = "ListModels returned no compatible gemini generateContent models"
            except urllib.error.HTTPError as exc:
                last_err = read_http_error_detail(exc)
            except Exception as exc:
                last_err = str(exc)
        if initial and not self.models:
            raise RuntimeError(f"Không lấy được danh sách model từ v1beta/models: {last_err}")
        if last_err:
            print(f"[WARN] ListModels failed: {last_err}", file=sys.stderr)

    def translate_batch(self, batch):
        if not self.models:
            self._discover()
        if not self.models:
            raise RuntimeError("No available Gemini model found.")

        attempts = 0
        max_attempts = max(6, len(self.api_keys) * 2)
        last_err = None

        while attempts < max_attempts and self.models:
            model = self.models[0]
            key = self.api_keys[self.key_idx]
            key_label = f"key #{self.key_idx + 1}/{len(self.api_keys)}"
            attempts += 1

            try:
                return call_gemini_generate(batch, key, model, use_json_mime=True)
            except urllib.error.HTTPError as exc:
                detail = read_http_error_detail(exc)
                last_err = f"[{model} | {key_label}] {detail}"

                if exc.code == 404:
                    print(f"[WARN] Model not found/unavailable: {last_err}", file=sys.stderr)
                    self.bad_models.add(model)
                    self.models.pop(0)
                    if not self.models and not self.discovered:
                        self._discover()
                    continue

                if exc.code == 400 and "responseMimeType" in detail:
                    try:
                        return call_gemini_generate(batch, key, model, use_json_mime=False)
                    except urllib.error.HTTPError as exc2:
                        last_err = f"[{model} | {key_label}] {read_http_error_detail(exc2)}"
                        print(f"[WARN] Fallback without JSON mime failed: {last_err}", file=sys.stderr)
                        break

                if exc.code in (429, 503):
                    print(f"[WARN] Rate/overload {last_err}", file=sys.stderr)
                    if len(self.api_keys) > 1:
                        self.key_idx = (self.key_idx + 1) % len(self.api_keys)
                        time.sleep(1.5)
                    else:
                        time.sleep(min(25, 5 * attempts))
                    if attempts == max_attempts and len(self.models) > 1:
                        self.models.append(self.models.pop(0))
                    continue

                if exc.code in (401, 403) and len(self.api_keys) > 1:
                    print(f"[WARN] Auth/quota error {last_err} -> rotating key", file=sys.stderr)
                    self.key_idx = (self.key_idx + 1) % len(self.api_keys)
                    continue

                raise RuntimeError(last_err)
            except (json.JSONDecodeError, ValueError) as exc:
                last_err = f"[{model} | {key_label}] JSON error: {exc}"
                if len(batch) > 15:
                    mid = len(batch) // 2
                    print(f"[WARN] {last_err} -> splitting batch ({len(batch)} -> {mid}+{len(batch) - mid})", file=sys.stderr)
                    left = self.translate_batch(batch[:mid])
                    right = self.translate_batch(batch[mid:])
                    merged = dict(left)
                    merged.update(right)
                    return merged
                raise RuntimeError(last_err)
            except Exception as exc:
                last_err = f"[{model} | {key_label}] {exc}"
                if len(self.api_keys) > 1:
                    self.key_idx = (self.key_idx + 1) % len(self.api_keys)
                time.sleep(2.0)

        raise RuntimeError(last_err or "Gemini batch failed after retries")


def translate_one_google_free(text: str) -> str:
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
    parser.add_argument("--model", default="auto", help='Model Gemini hoặc "auto" để tự dò từ v1beta/models')
    parser.add_argument("--prefixes", default="", help="Comma-separated key prefixes (empty = all)")
    parser.add_argument("--skip-prefixes", default="", help="Comma-separated key prefixes to skip (vd: bodylab_,achievement_)")
    parser.add_argument("--priority-ui", action="store_true", default=True, help="Ưu tiên chuỗi giao diện ngắn/chính trước")
    parser.add_argument("--no-priority-ui", dest="priority_ui", action="store_false")
    parser.add_argument("--max-strings", type=int, default=1000)
    parser.add_argument("--batch-size", type=int, default=80)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    remaining_path = Path(args.remaining)
    override_path = Path(args.override)

    existing_map, _ = parse_existing_override(override_path)
    candidates = parse_remaining(remaining_path)

    prefixes = [p.strip() for p in args.prefixes.split(",") if p.strip()]
    skip_prefixes = [p.strip() for p in args.skip_prefixes.split(",") if p.strip()]
    pool = []
    for k, v, fmt in candidates:
        if k in existing_map:
            continue
        if prefixes and not any(k.startswith(p) for p in prefixes):
            continue
        if skip_prefixes and any(k.startswith(p) for p in skip_prefixes):
            continue
        pool.append((k, v, fmt))

    if args.priority_ui:
        pool.sort(key=item_priority_key)

    total_pool = len(pool)
    todo = pool[: args.max_strings] if args.max_strings > 0 else pool

    print(f"[INFO] Existing override keys: {len(existing_map)}")
    print(f"[INFO] Total eligible keys matching filter: {total_pool}")
    print(f"[INFO] Selected for this run: {len(todo)} (batch_size={args.batch_size}, priority_ui={args.priority_ui})")
    if todo:
        sample = ", ".join(k for k, _, _ in todo[:8])
        print(f"[INFO] First keys queued: {sample}")

    if not todo or args.dry_run:
        print("[INFO] Nothing to write (empty or dry-run).")
        return 0

    api_keys = parse_api_keys(os.environ.get("GEMINI_API_KEY", ""))
    provider = args.provider
    if provider == "auto":
        provider = "gemini" if api_keys else "google_free"
    if provider == "gemini" and not api_keys:
        print("[ERROR] provider=gemini nhưng chưa nạp Secret GEMINI_API_KEY.", file=sys.stderr)
        return 1

    print(f"[INFO] Using translation provider: {provider}")
    client = None
    if provider == "gemini":
        print(f"[INFO] Loaded {len(api_keys)} Gemini API key(s). Requested model: {args.model}")
        try:
            client = GeminiClient(api_keys, args.model)
        except Exception as exc:
            print(f"[ERROR] {exc}", file=sys.stderr)
            return 1

    total_added = 0
    failed_batches = 0

    for i in range(0, len(todo), args.batch_size):
        batch = todo[i : i + args.batch_size]
        batch_no = i // args.batch_size + 1
        total_batches = (len(todo) + args.batch_size - 1) // args.batch_size
        active_model = client.models[0] if (client and client.models) else "-"
        print(f"[INFO] Translating batch {batch_no}/{total_batches} ({len(batch)} strings, model={active_model})...")
        try:
            if provider == "gemini":
                res = client.translate_batch(batch)
                time.sleep(1.0)
            else:
                res = translate_batch_google_free(batch)
        except Exception as exc:
            failed_batches += 1
            print(f"[WARN] Batch {batch_no} failed: {exc}", file=sys.stderr)
            continue

        batch_valid = []
        for k, orig_v, fmt in batch:
            if k in existing_map:
                continue
            new_v = res.get(k)
            if not isinstance(new_v, str) or not new_v.strip():
                continue
            if extract_placeholders(orig_v) != extract_placeholders(new_v):
                print(f"[WARN] Placeholder mismatch for {k}, skipped.", file=sys.stderr)
                continue
            batch_valid.append((k, new_v.strip(), fmt))
            existing_map[k] = True

        if batch_valid:
            added_now = append_items_to_override(override_path, batch_valid)
            total_added += added_now
            print(f"[INFO] Saved batch {batch_no}: +{added_now} strings (total added so far: {total_added})")

    if total_added == 0:
        print("[INFO] No valid translations produced.")
        if provider == "gemini" and failed_batches > 0:
            return 1
        return 0

    remaining_after = max(0, total_pool - total_added)
    print(f"[OK] Added {total_added} translated strings to {override_path} (failed batches: {failed_batches}, approx remaining: {remaining_after})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
