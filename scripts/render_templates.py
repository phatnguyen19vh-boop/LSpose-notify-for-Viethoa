#!/usr/bin/env python3
"""Render các file template manifest & module APatch bằng biến môi trường."""
import os
from pathlib import Path

REPL = {
    "__TARGET_PKG__": os.environ["TARGET_PKG"],
    "__OVERLAY_PKG__": os.environ["OVERLAY_PKG"],
    "__OVERLAY_LABEL__": os.environ["OVERLAY_LABEL"],
    "__VERSION_NAME__": os.environ["VERSION_NAME"],
    "__VERSION_CODE__": os.environ["VERSION_CODE"],
    "__MIN_SDK__": os.environ["MIN_SDK"],
    "__TARGET_SDK__": os.environ["TARGET_SDK"],
    "__IS_STATIC__": os.environ["IS_STATIC"],
    "__PRIORITY__": os.environ["OVERLAY_PRIORITY"],
    "__MODULE_ID__": os.environ["MODULE_ID"],
    "__MODULE_NAME__": os.environ["MODULE_NAME"],
    "__MODULE_AUTHOR__": os.environ["MODULE_AUTHOR"],
    "__MODULE_DESC__": os.environ["MODULE_DESC"],
    "__BUILD_MODE__": os.environ["BUILD_MODE"],
    "__TARGET_LOCALE__": os.environ["TARGET_LOCALE"],
}


def render(src: str, dst: str) -> None:
    text = Path(src).read_text(encoding="utf-8")
    for k, v in REPL.items():
        text = text.replace(k, v)
    out = Path(dst)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text.replace("\r\n", "\n"), encoding="utf-8", newline="\n")


def main() -> None:
    render("rro-template/AndroidManifest.xml.tmpl", "build/rro-src/AndroidManifest.xml")
    render("module-template/module.prop.tmpl", "build/module/module.prop")
    render("module-template/customize.sh", "build/module/customize.sh")
    render("module-template/service.sh.tmpl", "build/module/service.sh")
    render("module-template/action.sh.tmpl", "build/module/action.sh")


if __name__ == "__main__":
    main()
