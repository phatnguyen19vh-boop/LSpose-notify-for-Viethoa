#!/usr/bin/env python3
"""
Đọc chuỗi từ file APK ngôn ngữ đã decode (notify_vi.apk hoặc tên bất kỳ),
tùy chọn đối chiếu với base APK, ghi đè bằng override/values-vi/*.xml,
xuất:
  - <out-assets-dir>/vi_strings.json   ({"plain": {...}, "html": {...}})
  - <out-assets-dir>/vi_arrays.json    ({"array_name": [...]})
  - <out-assets-dir>/vi_config.json    ({"target_package": ..., "locale_filter": ..., "debug_log": ...})
  - <export-dir>/strings_vi_full.xml
  - <export-dir>/strings_en_remaining.xml
  - <export-dir>/build_stats.json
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


def short_tag_name(tag: str) -> str:
    if tag.startswith("{"):
        ns, local = tag[1:].split("}", 1)
        if ns == XLIFF_NS:
            return f"xliff:{local}"
        return local
    return tag


def unescape_android_text(text: str, strip_outer_quotes: bool = False) -> str:
    s = text
    if strip_outer_quotes:
        st = s.strip()
        if len(st) >= 2 and st.startswith('"') and st.endswith('"'):
            s = st[1:-1]

    out: List[str] = []
    i = 0
    n = len(s)
    while i < n:
        ch = s[i]
        if ch == "\\" and i + 1 < n:
            nxt = s[i + 1]
            if nxt == "n":
                out.append("\n")
                i += 2
            elif nxt == "t":
                out.append("\t")
                i += 2
            elif nxt == "r":
                out.append("\r")
                i += 2
            elif nxt in ("'", '"', "\\", "@", "?"):
                out.append(nxt)
                i += 2
            elif nxt == "u" and i + 5 < n:
                hx = s[i + 2 : i + 6]
                if re.fullmatch(r"[0-9a-fA-F]{4}", hx):
                    out.append(chr(int(hx, 16)))
                    i += 6
                else:
                    out.append(nxt)
                    i += 2
            else:
                out.append(nxt)
                i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def has_real_html_child(el: ET.Element) -> bool:
    for child in el:
        tag = short_tag_name(child.tag)
        if tag.startswith("xliff:"):
            if has_real_html_child(child):
                return True
        else:
            return True
    return False


def element_to_runtime_value(el: ET.Element) -> Tuple[str, bool]:
    is_html = has_real_html_child(el)

    def render_plain(node: ET.Element, is_root: bool) -> str:
        parts: List[str] = []
        if node.text:
            parts.append(unescape_android_text(node.text, strip_outer_quotes=is_root and len(node) == 0))
        for ch in node:
            parts.append(render_plain(ch, False))
            if ch.tail:
                parts.append(unescape_android_text(ch.tail, False))
        return "".join(parts)

    def render_html(node: ET.Element) -> str:
        parts: List[str] = []
        if node.text:
            txt = unescape_android_text(node.text, False)
            parts.append(xml_escape_text(txt).replace("\n", "<br/>"))
        for ch in node:
            tag = short_tag_name(ch.tag)
            if tag.startswith("xliff:"):
                parts.append(render_html(ch))
            else:
                attrs = "".join(
                    f' {short_tag_name(k)}="{xml_escape_attr(v)}"'
                    for k, v in ch.attrib.items()
                )
                inner = render_html(ch)
                if inner or tag not in ("br", "hr"):
                    parts.append(f"<{tag}{attrs}>{inner}</{tag}>")
                else:
                    parts.append(f"<{tag}{attrs}/>")
            if ch.tail:
                tail = unescape_android_text(ch.tail, False)
                parts.append(xml_escape_text(tail).replace("\n", "<br/>"))
        return "".join(parts)

    if is_html:
        return render_html(el), True
    return render_plain(el, True), False


def serialize_inner_xml_raw(el: ET.Element) -> str:
    parts: List[str] = []
    if el.text:
        parts.append(xml_escape_text(el.text))
    for ch in el:
        tag = short_tag_name(ch.tag)
        attrs = "".join(
            f' {short_tag_name(k)}="{xml_escape_attr(v)}"'
            for k, v in ch.attrib.items()
        )
        inner = serialize_inner_xml_raw(ch)
        if inner:
            parts.append(f"<{tag}{attrs}>{inner}</{tag}>")
        else:
            parts.append(f"<{tag}{attrs}/>")
        if ch.tail:
            parts.append(xml_escape_text(ch.tail))
    return "".join(parts)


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
    skip_non_translatable: bool = False,
) -> Tuple[Dict[str, dict], Dict[str, List[str]], int, dict]:
    strings: Dict[str, dict] = {}
    arrays: Dict[str, List[str]] = {}
    plurals_count = 0
    counters = {
        "skipped_lib": 0,
        "skipped_ref": 0,
        "skipped_non_translatable": 0,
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
                    if is_resource_ref(plain):
                        counters["skipped_ref"] += 1
                        continue
                    runtime_val, is_html = element_to_runtime_value(el)
                    raw_xml = serialize_inner_xml_raw(el)
                    strings[name] = {
                        "runtime": runtime_val,
                        "is_html": is_html,
                        "xml": raw_xml,
                        "plain": plain,
                        "formatted": el.attrib.get("formatted"),
                    }

                elif tag == "string-array":
                    items: List[str] = []
                    bad = False
                    for item in el:
                        if short_tag_name(item.tag) != "item":
                            continue
                        p = get_plain_text(item)
                        if is_resource_ref(p):
                            bad = True
                            break
                        val, _ = element_to_runtime_value(item)
                        items.append(val)
                    if bad:
                        counters["skipped_ref"] += 1
                        continue
                    if items:
                        arrays[name] = items

                elif tag == "plurals":
                    plurals_count += 1

    return strings, arrays, plurals_count, counters


def write_xml_report(path: Path, entries: List[Tuple[Optional[str], str, dict]], header_comment: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        '<?xml version="1.0" encoding="utf-8"?>',
        f'<resources xmlns:xliff="{XLIFF_NS}">',
        "    <!--",
        f"        {header_comment}",
        "        Giữ nguyên %s, %d, %1$s, %2$d, %% và thẻ HTML (<b>, <i>, <xliff:g>...) khi sửa.",
        "    -->",
    ]
    for reason, name, entry in entries:
        attrs = f'name="{xml_escape_attr(name)}"'
        if entry.get("formatted") == "false":
            attrs += ' formatted="false"'
        if reason:
            lines.append(f"    <!-- {reason} -->")
        lines.append(f'    <string {attrs}>{entry["xml"]}</string>')
    lines.append("</resources>\n")
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--lang-res-dir", default="")
    parser.add_argument("--base-res-dir", default="")
    parser.add_argument("--override-dir", default="override/values-vi")
    parser.add_argument("--out-assets-dir", required=True)
    parser.add_argument("--export-dir", required=True)
    parser.add_argument("--target-package", required=True)
    parser.add_argument("--locale-filter", choices=("vi", "all"), default="vi")
    parser.add_argument("--mode", choices=("merge_split", "override_only"), default="merge_split")
    parser.add_argument("--debug-log", action="store_true")
    parser.add_argument("--include-libs", action="store_true")
    args = parser.parse_args()

    lang_res_dir = Path(args.lang_res_dir) if args.lang_res_dir else None
    base_res_dir = Path(args.base_res_dir) if args.base_res_dir else None
    override_dir = Path(args.override_dir)
    out_assets_dir = Path(args.out_assets_dir)
    export_dir = Path(args.export_dir)
    out_assets_dir.mkdir(parents=True, exist_ok=True)
    export_dir.mkdir(parents=True, exist_ok=True)

    lang_dirs = collect_values_dirs(lang_res_dir, ("values-vi", "values-vi-rVN", "values-vi-*"))
    if not lang_dirs:
        lang_dirs = collect_values_dirs(lang_res_dir, ("values",))
    lang_strings, lang_arrays, lang_plurals_cnt, lang_cnt = parse_resources_from_dirs(
        lang_dirs, include_libs=args.include_libs
    )

    ov_dirs = [override_dir] if override_dir.is_dir() else []
    ov_strings, ov_arrays, _, ov_cnt = parse_resources_from_dirs(
        ov_dirs, include_libs=True
    )

    base_dirs = collect_values_dirs(base_res_dir, ("values",))
    base_strings, _, _, _ = parse_resources_from_dirs(
        base_dirs, include_libs=args.include_libs, skip_non_translatable=True
    )

    if args.mode == "merge_split":
        final_strings = dict(lang_strings)
        final_strings.update(ov_strings)

        final_arrays = dict(lang_arrays)
        final_arrays.update(ov_arrays)
    else:
        final_strings = dict(ov_strings)
        final_arrays = dict(ov_arrays)

    if not final_strings and not final_arrays:
        print(
            "[ERROR] Không có chuỗi nào để đóng gói vào module Vector! "
            "Hãy upload file APK ngôn ngữ (VD: notify_vi.apk) vào input/ hoặc thêm <string> vào override/values-vi/strings.xml.",
            file=sys.stderr,
        )
        return 2

    plain_map: Dict[str, str] = {}
    html_map: Dict[str, str] = {}
    for name in sorted(final_strings.keys()):
        entry = final_strings[name]
        if entry["is_html"]:
            html_map[name] = entry["runtime"]
        else:
            plain_map[name] = entry["runtime"]

    (out_assets_dir / "vi_strings.json").write_text(
        json.dumps({"plain": plain_map, "html": html_map}, ensure_ascii=False),
        encoding="utf-8",
    )
    (out_assets_dir / "vi_arrays.json").write_text(
        json.dumps(final_arrays, ensure_ascii=False),
        encoding="utf-8",
    )
    (out_assets_dir / "vi_config.json").write_text(
        json.dumps(
            {
                "target_package": args.target_package,
                "locale_filter": args.locale_filter,
                "debug_log": args.debug_log,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    merged_audit = dict(lang_strings)
    merged_audit.update(ov_strings)

    write_xml_report(
        export_dir / "strings_vi_full.xml",
        [(None, k, merged_audit[k]) for k in sorted(merged_audit.keys())],
        "Toàn bộ chuỗi tiếng Việt đã gộp từ input APK + override/values-vi/strings.xml",
    )

    remaining_en: List[Tuple[Optional[str], str, dict]] = []
    if base_strings:
        for name in sorted(base_strings.keys()):
            en_entry = base_strings[name]
            en_plain = en_entry["plain"].strip()
            if not en_plain or not re.search(r"[A-Za-z]{2,}", en_plain):
                continue
            cur = merged_audit.get(name)
            if cur is None:
                remaining_en.append(("MISSING_IN_VI", name, en_entry))
            elif cur["plain"].strip() == en_plain and detect_likely_english(name, en_plain):
                remaining_en.append(("SAME_AS_EN", name, cur))
    else:
        for name in sorted(merged_audit.keys()):
            entry = merged_audit[name]
            if detect_likely_english(name, entry["plain"]):
                remaining_en.append(("LIKELY_EN", name, entry))

    mode_label = (
        "Đối chiếu trực tiếp với base APK (MISSING_IN_VI + SAME_AS_EN)"
        if base_strings
        else "Tự nhận diện chuỗi không dấu tiếng Việt trong APK ngôn ngữ (LIKELY_EN)"
    )
    write_xml_report(
        export_dir / "strings_en_remaining.xml",
        remaining_en,
        f"Danh sách chuỗi chưa dịch ({mode_label}). Copy thẻ <string> đã dịch vào override/values-vi/strings.xml rồi Commit.",
    )

    stats = {
        "mode": args.mode,
        "locale_filter": args.locale_filter,
        "target_package": args.target_package,
        "lang_dirs_found": [str(p) for p in lang_dirs],
        "has_base_apk_diff": bool(base_strings),
        "input_strings_count": len(lang_strings),
        "input_arrays_count": len(lang_arrays),
        "input_plurals_ignored": lang_plurals_cnt,
        "override_strings_count": len(ov_strings),
        "override_arrays_count": len(ov_arrays),
        "packed_plain_strings": len(plain_map),
        "packed_html_strings": len(html_map),
        "packed_arrays": len(final_arrays),
        "remaining_en_count": len(remaining_en),
        "skipped_lib_strings": lang_cnt["skipped_lib"],
        "skipped_ref_entries": lang_cnt["skipped_ref"] + ov_cnt["skipped_ref"],
    }
    (export_dir / "build_stats.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
