#!/usr/bin/env python3
"""
Xử lý, lọc lỗi format cho aapt2, merge file override tiếng Việt và
xuất báo cáo các dòng còn tiếng Anh từ split_config.vi.apk (và tùy chọn base.apk).
Chỉ dùng thư viện chuẩn Python 3.
"""
import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Optional, Tuple

XLIFF_NS = "urn:oasis:names:tc:xliff:document:1.2"
ET.register_namespace("xliff", XLIFF_NS)

LIB_PREFIXES = (
    "abc_",
    "bottomsheet_",
    "call_notification_",
    "character_counter_",
    "clear_text_end_icon_",
    "common_google_play_services_",
    "common_open_on_phone",
    "common_signin_button_",
    "crop_image_",
    "error_a11y_label",
    "error_icon_content_description",
    "exposed_dropdown_menu_",
    "fallback_menu_item_",
    "m3_",
    "material_",
    "mtrl_",
    "nav_app_bar_",
    "navigation_drawer_",
    "notifications_permission_",
    "offline_",
    "password_toggle_content_description",
    "searchview_",
    "side_sheet_",
    "status_bar_notification_info_overflow",
    "twofortyfouram_locale_",
    "watermark_label_prefix",
)

VI_DIACRITIC_RE = re.compile(
    r"[àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩị"
    r"òóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ"
    r"ÀÁẢÃẠĂẰẮẲẴẶÂẦẤẨẪẬÈÉẺẼẸÊỀẾỂỄỆÌÍỈĨỊ"
    r"ÒÓỎÕỌÔỒỐỔỖỘƠỜỚỞỠỢÙÚỦŨỤƯỪỨỬỮỰỲÝỶỸỴĐ]"
)

# Chỉ khớp token printf hợp lệ của Java/Android (tránh khớp nhầm "15% rồi" hay "99% của")
PRINTF_TOKEN_RE = re.compile(
    r"%%"
    r"|%(\d+)\$[-#+0,(]*\d*(?:\.\d+)?(?:[tT][A-Za-z]|[bBhHsScCdoxXeEfgGaA])"
    r"|%[-#+0,(]*\d*(?:\.\d+)?(?:[tT][A-Za-z]|[bBhHsScCdoxXeEfgGaA])"
)
TAG_STRIP_RE = re.compile(r"<[^>]+>")
URL_STRIP_RE = re.compile(r"https?://\S+")

IGNORE_EXACT_VALUES = {
    "ok", "hiit", "bmi", "bmr", "spo2", "gps", "aqi", "sms", "voip", "mac",
    "url", "http", "https", "csv", "gpx", "tcx", "pdf", "usb", "nfc", "qr",
    "dnd", "rtl", "kcal", "cal", "bpm", "spm", "km/h", "mph", "msec", "sec",
    "alt+", "ctrl+", "meta+", "shift+", "sym+", "function+", "space", "enter",
    "delete", "tab", "ifttt", "tasker", "strava", "runkeeper", "runalyze",
    "alexa", "discord", "facebook", "gmail", "instagram", "twitter", "whatsapp",
    "youtube", "telegram", "viber", "skype", "line", "snapchat", "weibo",
    "taobao", "alipay", "jingdong", "dingding", "kakaotalk", "qzone", "qianniu",
    "xianyu", "momo", "tiktok", "tik tok", "hangouts", "mi fit", "mi chat",
    "mi home", "zepp", "mi scale", "google fit", "android", "bluetooth",
    "admob", "alibaba", "wifi", "wi-fi", "debug", "ram", "rom", "apk",
}


def is_lib_key(name: str) -> bool:
    return name.startswith(LIB_PREFIXES)


def is_resource_ref(val: str) -> bool:
    s = val.strip()
    return bool(re.match(r"^[@?][a-zA-Z0-9_.*]+(?:/[a-zA-Z0-9_.:-]+)?$", s))


def xml_escape_text(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def xml_escape_attr(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace('"', "&quot;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def sanitize_android_apostrophes(text: str) -> str:
    stripped = text.strip()
    if len(stripped) >= 2 and stripped.startswith('"') and stripped.endswith('"'):
        return text

    out: List[str] = []
    for i, ch in enumerate(text):
        if ch == "'":
            bs_count = 0
            j = i - 1
            while j >= 0 and text[j] == "\\":
                bs_count += 1
                j -= 1
            out.append("\\'" if bs_count % 2 == 0 else "'")
        else:
            out.append(ch)
    return "".join(out)


def short_tag_name(tag: str) -> str:
    if tag.startswith("{"):
        ns, local = tag[1:].split("}", 1)
        if ns == XLIFF_NS:
            return f"xliff:{local}"
        return local
    return tag


def serialize_inner_xml(el: ET.Element, escape_apos: bool = True) -> str:
    parts: List[str] = []
    if el.text:
        txt = sanitize_android_apostrophes(el.text) if escape_apos else el.text
        parts.append(xml_escape_text(txt))

    for child in el:
        tag = short_tag_name(child.tag)
        attrs = "".join(
            f' {short_tag_name(k)}="{xml_escape_attr(v)}"'
            for k, v in child.attrib.items()
        )
        inner = serialize_inner_xml(child, escape_apos=escape_apos)
        if inner:
            parts.append(f"<{tag}{attrs}>{inner}</{tag}>")
        else:
            parts.append(f"<{tag}{attrs}/>")
        if child.tail:
            tail = sanitize_android_apostrophes(child.tail) if escape_apos else child.tail
            parts.append(xml_escape_text(tail))
    return "".join(parts)


def needs_formatted_false(plain_text: str) -> bool:
    """
    Trả về True nếu chuỗi có nguy cơ làm aapt2 lỗi:
      - >= 2 placeholder không đánh số (%s, %d...)
      - trộn lẫn placeholder có số (%1$s) và không số (%s)
      - dấu '%' đứng lẻ (như "15% rồi" hoặc "99%")
    """
    if "%" not in plain_text:
        return False

    numbered = 0
    unnumbered = 0
    covered = [False] * len(plain_text)

    for m in PRINTF_TOKEN_RE.finditer(plain_text):
        token = m.group(0)
        for idx in range(m.start(), m.end()):
            covered[idx] = True
        if token == "%%":
            continue
        if m.group(1):
            numbered += 1
        else:
            unnumbered += 1

    for idx, ch in enumerate(plain_text):
        if ch == "%" and not covered[idx]:
            return True

    if unnumbered >= 2:
        return True
    if numbered >= 1 and unnumbered >= 1:
        return True
    return False


def get_plain_text(el: ET.Element) -> str:
    return "".join(el.itertext())


def detect_likely_english(name: str, plain_text: str) -> bool:
    if is_lib_key(name):
        return False

    cleaned = URL_STRIP_RE.sub(" ", plain_text)
    cleaned = TAG_STRIP_RE.sub(" ", cleaned)
    cleaned = PRINTF_TOKEN_RE.sub(" ", cleaned)
    cleaned = cleaned.strip()

    if not cleaned:
        return False
    if VI_DIACRITIC_RE.search(cleaned):
        return False
    if cleaned.lower() in IGNORE_EXACT_VALUES:
        return False
    if re.fullmatch(r"[\d\s.,:/+\-()\[\]%~<>_=*#!?@$^&|\\\"'•]+", cleaned):
        return False
    if cleaned.startswith("com.mc.") or cleaned.startswith("/"):
        return False

    words = re.findall(r"[A-Za-z]{2,}", cleaned)
    if not words:
        return False
    if len(words) == 1 and (len(words[0]) <= 3 or words[0].isupper()):
        return False
    return True


def collect_values_dirs(res_dir: Optional[Path], patterns: Tuple[str, ...]) -> List[Path]:
    if not res_dir or not res_dir.is_dir():
        return []
    found: List[Path] = []
    seen = set()
    for pat in patterns:
        for p in sorted(res_dir.glob(pat)):
            if p.is_dir() and p not in seen:
                seen.add(p)
                found.append(p)
    return found


def load_xml_safe(path: Path) -> Optional[ET.Element]:
    if not path.is_file():
        return None
    try:
        return ET.parse(path).getroot()
    except ET.ParseError as e:
        print(f"[WARN] Bỏ qua file XML lỗi {path}: {e}", file=sys.stderr)
        return None


def parse_resources_from_dirs(
    dirs: List[Path],
    include_libs: bool,
    allow_refs: bool,
    skip_non_translatable: bool = False,
) -> Tuple[Dict[str, dict], Dict[str, List[str]], Dict[str, List[Tuple[str, str]]], dict]:
    strings: Dict[str, dict] = {}
    arrays: Dict[str, List[str]] = {}
    plurals: Dict[str, List[Tuple[str, str]]] = {}
    counters = {
        "skipped_lib": 0,
        "skipped_ref": 0,
        "skipped_non_translatable": 0,
        "auto_unformatted": 0,
    }

    for d in dirs:
        for xml_file in sorted(d.glob("*.xml")):
            if xml_file.name not in ("strings.xml", "arrays.xml", "plurals.xml") and not xml_file.name.startswith("strings_"):
                continue
            root = load_xml_safe(xml_file)
            if root is None:
                continue

            for el in root:
                tag = short_tag_name(el.tag)
                name = el.attrib.get("name", "").strip()
                if not name:
                    continue
                if skip_non_translatable and el.attrib.get("translatable") == "false":
                    counters["skipped_non_translatable"] += 1
                    continue
                if not include_libs and is_lib_key(name):
                    counters["skipped_lib"] += 1
                    continue

                if tag == "string":
                    plain = get_plain_text(el)
                    if not allow_refs and is_resource_ref(plain):
                        counters["skipped_ref"] += 1
                        continue
                    inner = serialize_inner_xml(el, escape_apos=True)
                    fmt_attr = el.attrib.get("formatted")
                    if fmt_attr != "false" and needs_formatted_false(plain):
                        fmt_attr = "false"
                        counters["auto_unformatted"] += 1
                    strings[name] = {
                        "xml": inner,
                        "plain": plain,
                        "formatted": fmt_attr,
                    }

                elif tag == "string-array":
                    items: List[str] = []
                    bad = False
                    for item in el:
                        if short_tag_name(item.tag) != "item":
                            continue
                        plain = get_plain_text(item)
                        if not allow_refs and is_resource_ref(plain):
                            bad = True
                            break
                        items.append(serialize_inner_xml(item, escape_apos=True))
                    if bad:
                        counters["skipped_ref"] += 1
                        continue
                    if items:
                        arrays[name] = items

                elif tag == "plurals":
                    q_items: List[Tuple[str, str]] = []
                    bad = False
                    for item in el:
                        if short_tag_name(item.tag) != "item":
                            continue
                        qty = item.attrib.get("quantity", "").strip()
                        plain = get_plain_text(item)
                        if not qty:
                            continue
                        if not allow_refs and is_resource_ref(plain):
                            bad = True
                            break
                        q_items.append((qty, serialize_inner_xml(item, escape_apos=True)))
                    if bad:
                        counters["skipped_ref"] += 1
                        continue
                    if q_items:
                        plurals[name] = q_items

    return strings, arrays, plurals, counters


def write_strings_xml(path: Path, strings: Dict[str, dict], comment: Optional[str] = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        '<?xml version="1.0" encoding="utf-8"?>',
        f'<resources xmlns:xliff="{XLIFF_NS}">',
    ]
    if comment:
        lines.append(f"    <!-- {comment} -->")
    for name in sorted(strings.keys()):
        entry = strings[name]
        attrs = f'name="{xml_escape_attr(name)}"'
        if entry.get("formatted") == "false":
            attrs += ' formatted="false"'
        lines.append(f'    <string {attrs}>{entry["xml"]}</string>')
    lines.append("</resources>\n")
    path.write_text("\n".join(lines), encoding="utf-8")


def write_arrays_xml(path: Path, arrays: Dict[str, List[str]]) -> None:
    if not arrays:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        '<?xml version="1.0" encoding="utf-8"?>',
        f'<resources xmlns:xliff="{XLIFF_NS}">',
    ]
    for name in sorted(arrays.keys()):
        lines.append(f'    <string-array name="{xml_escape_attr(name)}">')
        for item_xml in arrays[name]:
            lines.append(f"        <item>{item_xml}</item>")
        lines.append("    </string-array>")
    lines.append("</resources>\n")
    path.write_text("\n".join(lines), encoding="utf-8")


def write_plurals_xml(path: Path, plurals: Dict[str, List[Tuple[str, str]]]) -> None:
    if not plurals:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        '<?xml version="1.0" encoding="utf-8"?>',
        f'<resources xmlns:xliff="{XLIFF_NS}">',
    ]
    for name in sorted(plurals.keys()):
        lines.append(f'    <plurals name="{xml_escape_attr(name)}">')
        for qty, item_xml in plurals[name]:
            lines.append(f'        <item quantity="{xml_escape_attr(qty)}">{item_xml}</item>')
        lines.append("    </plurals>")
    lines.append("</resources>\n")
    path.write_text("\n".join(lines), encoding="utf-8")


def write_remaining_en_xml(path: Path, entries: List[Tuple[str, str, dict]], has_base: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    mode_label = (
        "So sánh với base.apk (MISSING_IN_VI + SAME_AS_EN)"
        if has_base
        else "Tự nhận diện chuỗi không dấu tiếng Việt trong split_config.vi.apk (LIKELY_EN)"
    )
    lines = [
        '<?xml version="1.0" encoding="utf-8"?>',
        f'<resources xmlns:xliff="{XLIFF_NS}">',
        "    <!--",
        "        Danh sách chuỗi chưa dịch / còn tiếng Anh.",
        "        Dịch các dòng cần sửa rồi copy các thẻ <string ...>...</string> dán vào",
        "        override/values-vi/strings.xml và Commit để GitHub Actions tự build Release mới.",
        f"        Chế độ đối chiếu: {mode_label}",
        "        Lưu ý: giữ nguyên %s, %d, %1$s, %2$d, %% và thẻ HTML (<b>, <i>, <xliff:g>...)",
        "    -->",
    ]
    for reason, name, entry in entries:
        attrs = f'name="{xml_escape_attr(name)}"'
        if entry.get("formatted") == "false":
            attrs += ' formatted="false"'
        lines.append(f"    <!-- {reason} -->")
        lines.append(f'    <string {attrs}>{entry["xml"]}</string>')
    lines.append("</resources>\n")
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--vi-res-dir", default="")
    parser.add_argument("--base-res-dir", default="")
    parser.add_argument("--override-dir", default="override/values-vi")
    parser.add_argument("--out-res-dir", required=True)
    parser.add_argument("--out-locale", default="values-vi")
    parser.add_argument("--mode", choices=("merge_split", "override_only"), default="merge_split")
    parser.add_argument("--export-dir", required=True)
    parser.add_argument("--include-libs", action="store_true")
    parser.add_argument("--allow-refs", action="store_true")
    args = parser.parse_args()

    vi_res_dir = Path(args.vi_res_dir) if args.vi_res_dir else None
    base_res_dir = Path(args.base_res_dir) if args.base_res_dir else None
    override_dir = Path(args.override_dir)
    out_locale_dir = Path(args.out_res_dir) / args.out_locale
    export_dir = Path(args.export_dir)
    export_dir.mkdir(parents=True, exist_ok=True)

    vi_dirs = collect_values_dirs(vi_res_dir, ("values", "values-vi", "values-vi-rVN", "values-vi-*"))
    vi_strings, vi_arrays, vi_plurals, vi_cnt = parse_resources_from_dirs(
        vi_dirs, include_libs=args.include_libs, allow_refs=args.allow_refs
    )

    ov_dirs = [override_dir] if override_dir.is_dir() else []
    ov_strings, ov_arrays, ov_plurals, ov_cnt = parse_resources_from_dirs(
        ov_dirs, include_libs=True, allow_refs=args.allow_refs
    )

    base_dirs = collect_values_dirs(base_res_dir, ("values",))
    base_strings, _, _, _ = parse_resources_from_dirs(
        base_dirs,
        include_libs=args.include_libs,
        allow_refs=args.allow_refs,
        skip_non_translatable=True,
    )

    if args.mode == "merge_split":
        final_strings = dict(vi_strings)
        final_strings.update(ov_strings)

        final_arrays = dict(vi_arrays)
        final_arrays.update(ov_arrays)

        final_plurals = dict(vi_plurals)
        final_plurals.update(ov_plurals)
    else:
        final_strings = dict(ov_strings)
        final_arrays = dict(ov_arrays)
        final_plurals = dict(ov_plurals)

    total_entries = len(final_strings) + len(final_arrays) + len(final_plurals)
    if total_entries == 0:
        print(
            "[ERROR] Không có chuỗi tài nguyên nào để đóng gói! "
            "Hãy upload split_config.vi.apk vào input/ hoặc thêm thẻ <string> vào override/values-vi/strings.xml.",
            file=sys.stderr,
        )
        return 2

    if final_strings:
        write_strings_xml(out_locale_dir / "strings.xml", final_strings)
    write_arrays_xml(out_locale_dir / "arrays.xml", final_arrays)
    write_plurals_xml(out_locale_dir / "plurals.xml", final_plurals)

    merged_for_audit = dict(vi_strings)
    merged_for_audit.update(ov_strings)

    write_strings_xml(
        export_dir / "strings_vi_full.xml",
        merged_for_audit,
        comment="Toàn bộ chuỗi tiếng Việt đã gộp từ split_config.vi.apk + override/values-vi/strings.xml",
    )

    remaining_en: List[Tuple[str, str, dict]] = []
    if base_strings:
        for name in sorted(base_strings.keys()):
            en_entry = base_strings[name]
            en_plain = en_entry["plain"].strip()
            if not en_plain or not re.search(r"[A-Za-z]{2,}", en_plain):
                continue
            cur = merged_for_audit.get(name)
            if cur is None:
                remaining_en.append(("MISSING_IN_VI", name, en_entry))
            elif cur["plain"].strip() == en_plain and detect_likely_english(name, en_plain):
                remaining_en.append(("SAME_AS_EN", name, cur))
    else:
        for name in sorted(merged_for_audit.keys()):
            entry = merged_for_audit[name]
            if detect_likely_english(name, entry["plain"]):
                remaining_en.append(("LIKELY_EN", name, entry))

    write_remaining_en_xml(
        export_dir / "strings_en_remaining.xml",
        remaining_en,
        has_base=bool(base_strings),
    )

    stats = {
        "mode": args.mode,
        "target_locale": args.out_locale,
        "vi_dirs_found": [str(p) for p in vi_dirs],
        "has_base_apk_diff": bool(base_strings),
        "split_strings_count": len(vi_strings),
        "split_arrays_count": len(vi_arrays),
        "split_plurals_count": len(vi_plurals),
        "override_strings_count": len(ov_strings),
        "override_arrays_count": len(ov_arrays),
        "override_plurals_count": len(ov_plurals),
        "compiled_strings_count": len(final_strings),
        "compiled_arrays_count": len(final_arrays),
        "compiled_plurals_count": len(final_plurals),
        "remaining_en_count": len(remaining_en),
        "skipped_lib_strings": vi_cnt["skipped_lib"],
        "skipped_ref_entries": vi_cnt["skipped_ref"] + ov_cnt["skipped_ref"],
        "auto_formatted_false": vi_cnt["auto_unformatted"] + ov_cnt["auto_unformatted"],
    }
    (export_dir / "build_stats.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
