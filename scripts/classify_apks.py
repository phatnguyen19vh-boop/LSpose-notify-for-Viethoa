#!/usr/bin/env python3
"""
Tự động phân loại APK ngôn ngữ (kể cả tên tùy ý như notify_vi.apk, lang.apk, ...)
và APK gốc (base.apk / notify_base.apk) dựa vào nội dung thực tế sau khi decode bằng apktool
và kiểm tra danh sách entry bên trong file APK.
"""
import argparse
import json
import re
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Optional


def inspect_decoded_apk(apk_path: Path, dec_dir: Path) -> Dict:
    has_dex = False
    if apk_path.is_file():
        try:
            with zipfile.ZipFile(apk_path, "r") as zf:
                names = zf.namelist()
                has_dex = any(re.fullmatch(r"classes\d*\.dex", n) for n in names)
        except zipfile.BadZipFile:
            pass

    pkg = ""
    split_name = ""
    manifest = dec_dir / "AndroidManifest.xml"
    if manifest.is_file():
        try:
            root = ET.parse(manifest).getroot()
            pkg = root.attrib.get("package", "")
            split_name = root.attrib.get("split", "")
        except ET.ParseError:
            pass

    app_ver = ""
    yml = dec_dir / "apktool.yml"
    if yml.is_file():
        txt = yml.read_text(encoding="utf-8", errors="ignore")
        m = re.search(r"^\s*versionName:\s*'?([^'\r\n]+)'?\s*$", txt, re.MULTILINE)
        if m:
            app_ver = m.group(1).strip()

    res_dir = dec_dir / "res"
    has_vi_dir = False
    has_default_values = False
    if res_dir.is_dir():
        has_vi_dir = any(p.is_dir() for p in res_dir.glob("values-vi*"))
        has_default_values = (res_dir / "values" / "strings.xml").is_file()

    low_name = apk_path.name.lower()
    lang_score = 0
    base_score = 0

    if has_vi_dir:
        lang_score += 5
    if "vi" in split_name.lower():
        lang_score += 4
    if not has_dex:
        lang_score += 3
    if re.search(r"(^|[_\-.])(vi|vn|viet|lang|viethoa)([_\-.]|$)", low_name):
        lang_score += 2
    if split_name and not has_dex:
        lang_score += 1

    if has_dex:
        base_score += 5
    if not split_name and has_default_values:
        base_score += 4
    if re.search(r"(^|[_\-.])(base|goc|orig|original|main|full)([_\-.]|$)", low_name):
        base_score += 2

    return {
        "apk_path": str(apk_path),
        "filename": apk_path.name,
        "dec_dir": str(dec_dir),
        "res_dir": str(res_dir) if res_dir.is_dir() else "",
        "package": pkg,
        "split": split_name,
        "version_name": app_ver,
        "has_dex": has_dex,
        "has_vi_dir": has_vi_dir,
        "has_default_values": has_default_values,
        "lang_score": lang_score,
        "base_score": base_score,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest-json", required=True, help="JSON list of {apk_path, dec_dir}")
    parser.add_argument("--lang-override", default="")
    parser.add_argument("--base-override", default="")
    parser.add_argument("--default-pkg", default="com.mc.xiaomi1")
    parser.add_argument("--out-json", required=True)
    args = parser.parse_args()

    items_in = json.loads(Path(args.manifest_json).read_text(encoding="utf-8"))
    infos: List[Dict] = [
        inspect_decoded_apk(Path(it["apk_path"]), Path(it["dec_dir"]))
        for it in items_in
    ]

    lang_info: Optional[Dict] = None
    base_info: Optional[Dict] = None

    if args.lang_override:
        for inf in infos:
            if inf["filename"].lower() == args.lang_override.strip().lower():
                lang_info = inf
                break
    if args.base_override:
        for inf in infos:
            if inf["filename"].lower() == args.base_override.strip().lower():
                base_info = inf
                break

    if len(infos) == 1:
        only = infos[0]
        if lang_info is None and base_info is None:
            lang_info = only
    elif len(infos) >= 2:
        if lang_info is None:
            candidates = [x for x in infos if x is not base_info]
            if candidates:
                candidates.sort(key=lambda x: (x["lang_score"], -x["base_score"]), reverse=True)
                lang_info = candidates[0]
        if base_info is None:
            candidates = [x for x in infos if x is not lang_info]
            if candidates:
                candidates.sort(key=lambda x: (x["base_score"], -x["lang_score"]), reverse=True)
                base_info = candidates[0]

    target_pkg = args.default_pkg
    if base_info and base_info["package"]:
        target_pkg = base_info["package"]
    elif lang_info and lang_info["package"]:
        target_pkg = lang_info["package"]

    app_ver = "unknown"
    if base_info and base_info["version_name"]:
        app_ver = base_info["version_name"]
    elif lang_info and lang_info["version_name"]:
        app_ver = lang_info["version_name"]

    result = {
        "all_inspected": infos,
        "lang_apk": lang_info["apk_path"] if lang_info else "",
        "lang_res_dir": lang_info["res_dir"] if lang_info else "",
        "base_apk": base_info["apk_path"] if base_info else "",
        "base_res_dir": base_info["res_dir"] if base_info else "",
        "target_package": target_pkg,
        "app_version": app_ver,
    }
    Path(args.out_json).write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
