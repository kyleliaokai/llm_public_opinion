"""Prepare a reviewable patch; installing into the external directory needs approval."""
import argparse
import ast
import hashlib
import json
import pprint
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STAGE = ROOT / ".volume-warning-stage"
MARKER = "# Published daily volume predictions (platform reads MySQL only)."
EMBED_START = "# BEGIN EMBEDDED VOLUME PREDICTION\n"
EMBED_END = "# END EMBEDDED VOLUME PREDICTION\n"


def embedded_runtime():
    sources = {
        "volume_warning": (ROOT / "backend/app/analytics/volume_warning.py").read_text(encoding="utf-8"),
        "volume_publication": (ROOT / "backend/app/analytics/volume_publication.py").read_text(encoding="utf-8"),
        "forecast_table": (ROOT / "backend/app/analytics/forecast_table.py").read_text(encoding="utf-8"),
        "normalize": (ROOT / "backend/app/dicts/normalize.py").read_text(encoding="utf-8"),
        "publisher": (ROOT / "scripts/volume_warning_publisher.py").read_text(encoding="utf-8").replace(
            "from volume_warning_bundle.", "from _ingestion_volume_embedded."),
    }
    data = {name: json.loads(path.read_text(encoding="utf-8")) for name, path in {
        "volume_keywords_zh.json": ROOT / "backend/app/dicts/volume_keywords_zh.json",
        "countries.json": ROOT / "backend/seeds/countries.json",
        "provinces.json": ROOT / "backend/seeds/provinces.json",
    }.items()}
    return EMBED_START + '''# Source modules and dictionaries are bundled here; no sibling files are read or extracted.
_VOLUME_EMBEDDED_RUNTIME = None

def _volume_warning_runtime():
    global _VOLUME_EMBEDDED_RUNTIME
    if _VOLUME_EMBEDDED_RUNTIME is not None:
        return _VOLUME_EMBEDDED_RUNTIME
    import sys
    import types
    sources = ''' + pprint.pformat(sources, width=110, sort_dicts=False) + '''
    data = ''' + pprint.pformat(data, width=110, sort_dicts=False) + '''
    package = "_ingestion_volume_embedded"
    container = types.ModuleType(package)
    container.__path__ = []
    sys.modules[package] = container
    installed = [package]
    try:
        for name, source in sources.items():
            qualified = package + "." + name
            module = types.ModuleType(qualified)
            module.__package__ = package
            module.__file__ = __file__
            module._EMBEDDED_DATA = data
            sys.modules[qualified] = module
            installed.append(qualified)
            exec(compile(source, "<embedded-volume/" + name + ">", "exec"), module.__dict__)
            setattr(container, name, module)
        _VOLUME_EMBEDDED_RUNTIME = container.publisher
        return _VOLUME_EMBEDDED_RUNTIME
    except BaseException:
        for name in reversed(installed):
            sys.modules.pop(name, None)
        raise

''' + EMBED_END


def digest(data):
    return hashlib.sha256(data).hexdigest()


def patch_script(data):
    text = data.decode("utf-8-sig")
    newline = "\r\n" if "\r\n" in text else "\n"
    text = text.replace("\r\n", "\n")
    if EMBED_START in text:
        start = text.index(EMBED_START)
        end = text.index(EMBED_END, start) + len(EMBED_END)
        text = text[:start] + text[end:]
    if MARKER not in text:
        target = '    if arguments and arguments[0] == "mysql-results":\n'
        if text.count(target) != 1:
            raise ValueError("Cannot uniquely locate main command dispatcher")
        text = text.replace(target, '''    # Published daily volume predictions (platform reads MySQL only).
    if arguments and arguments[0] == "volume-warning":
        from volume_warning_publisher import command as volume_warning_command
        return volume_warning_command(arguments[1:], MYSQL_CONFIG, TARGET_TABLE, PUBLICATION_TABLE)
''' + target)
        target = '            if result == 0 and args.command in {"run", "daily", "all", "publish"} and not args.keep_cache:\n'
        if text.count(target) != 1:
            raise ValueError("Cannot uniquely locate successful daily publication hook")
        text = text.replace(target, '''            if result == 0 and args.command in {"run", "daily", "all", "publish"}:
                from volume_warning_publisher import publish_after_daily
                publish_after_daily(args, MYSQL_CONFIG, TARGET_TABLE, PUBLICATION_TABLE)
''' + target)
    text = text.replace("from volume_warning_publisher import command as volume_warning_command",
                        "volume_warning_command = _volume_warning_runtime().command")
    text = text.replace("from volume_warning_publisher import publish_after_daily",
                        "publish_after_daily = _volume_warning_runtime().publish_after_daily")
    anchor = "def main(argv=None):"
    if text.count(anchor) != 1:
        raise ValueError("Cannot uniquely locate insertion point for embedded runtime")
    text = text.replace(anchor, embedded_runtime() + anchor)
    ast.parse(text)
    return text.replace("\n", newline).encode("utf-8-sig" if data.startswith(b"\xef\xbb\xbf") else "utf-8")


def prepare(target):
    target = target.resolve(strict=True)
    original = target.read_bytes()
    patched = patch_script(original)
    STAGE.mkdir(exist_ok=True)
    (STAGE / target.name).write_bytes(patched)
    files = [target.name]
    manifest = {"target": str(target), "original_sha256": digest(original),
                "files": {name: digest((STAGE / name).read_bytes()) for name in files}}
    (STAGE / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Prepared single-file ingestion script with embedded predictions; no external files modified.")


def install():
    manifest = json.loads((STAGE / "manifest.json").read_text(encoding="utf-8"))
    target = Path(manifest["target"]).resolve(strict=True)
    current = target.read_bytes()
    if digest(current) != manifest["original_sha256"]:
        raise ValueError("Original script changed after preparation; prepare again before installing")
    root = target.parent
    for name, checksum in manifest["files"].items():
        destination = (root / name).resolve()
        if not destination.is_relative_to(root):
            raise ValueError("Invalid destination")
        if digest((STAGE / name).read_bytes()) != checksum:
            raise ValueError("Prepared file changed: " + name)
    backup = target.with_name(target.stem + ".before-volume-warning-" + digest(current)[:12] + target.suffix)
    if backup.exists() and backup.read_bytes() != current:
        raise ValueError("Backup conflicts")
    if not backup.exists():
        backup.write_bytes(current)
    # Dependencies first; switch the main script only after the bundle is complete.
    names = [name for name in manifest["files"] if name != target.name] + [target.name]
    for name in names:
        destination = root / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists() and destination != target:
            prior = destination.read_bytes()
            if digest(prior) != manifest["files"][name]:
                saved = destination.with_name(destination.name + ".before-" + digest(prior)[:12])
                if not saved.exists():
                    saved.write_bytes(prior)
        temporary = destination.with_name(destination.name + ".volume-install-tmp")
        temporary.write_bytes((STAGE / name).read_bytes())
        temporary.replace(destination)
    print("Installed. Original script backup: " + str(backup))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--prepare", type=Path)
    group.add_argument("--install", action="store_true")
    args = parser.parse_args()
    prepare(args.prepare) if args.prepare else install()
