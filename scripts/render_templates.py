#!/usr/bin/env python3
"""Render manifest, xposed_init và res/values cho module APK chạy trên Vector."""
import os
from pathlib import Path


def xml_escape_attr(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace('"', "&quot;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def main() -> None:
    repl = {
        "__TARGET_PKG__": os.environ["TARGET_PKG"],
        "__MODULE_PKG__": os.environ["MODULE_PKG"],
        "__MODULE_NAME__": xml_escape_attr(os.environ["MODULE_NAME"]),
        "__MODULE_DESC__": xml_escape_attr(os.environ["MODULE_DESC"]),
        "__VERSION_NAME__": os.environ["VERSION_NAME"],
        "__VERSION_CODE__": os.environ["VERSION_CODE"],
        "__MIN_SDK__": os.environ["MIN_SDK"],
        "__TARGET_SDK__": os.environ["TARGET_SDK"],
    }

    mappings = [
        ("module-src/AndroidManifest.xml.tmpl", "build/mod-src/AndroidManifest.xml"),
        ("module-src/assets/xposed_init.tmpl", "build/mod-src/assets/xposed_init"),
        ("module-src/res/values/strings.xml.tmpl", "build/mod-src/res/values/strings.xml"),
        ("module-src/res/values/arrays.xml.tmpl", "build/mod-src/res/values/arrays.xml"),
    ]
    for src, dst in mappings:
        text = Path(src).read_text(encoding="utf-8")
        for k, v in repl.items():
            text = text.replace(k, v)
        out = Path(dst)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text.replace("\r\n", "\n"), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
