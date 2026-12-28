#!/usr/bin/env python3
# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

"""Assemble one multi-platform DBPulse release with shared state and bundled Java."""

import argparse
import hashlib
import json
import os
import shutil
import stat
import tarfile
import tempfile
import time
import urllib.parse
import urllib.request
import urllib.error
import uuid
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLATFORMS = (
    "windows-x86_64",
    "linux-x86_64",
    "linux-arm64",
    "macos-arm64",
    "macos-x86_64",
)
RESOURCES = (
    "assets",
    "web_templates",
    "templates",
    "i18n",
    "plugins",
    "modules/config",
    "modules/pro/rules",
    "modules/rag",
    "modules/user_management",
    "db",
)


def digest(path):
    value = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def verify_jdbc_drivers(drivers):
    """Verify the pinned drivers before staging and again before archiving."""
    manifest = json.loads(
        (ROOT / "build/portable/jdbc-manifest.json").read_text(encoding="utf-8")
    )
    for relative, entry in manifest.items():
        jar = drivers / relative
        if not jar.is_file() or digest(jar) != entry["sha256"]:
            raise ValueError("Missing or modified JDBC driver: " + relative)
        with zipfile.ZipFile(jar) as package:
            driver = entry.get("driver_class")
            if driver and driver.replace(".", "/") + ".class" not in package.namelist():
                raise ValueError("Unexpected JDBC driver class: " + relative)
    return manifest


def download_verified(url, archive, checksum, attempts=3):
    """Retry transport failures without publishing a partial cache artifact."""
    if archive.is_file() and digest(archive) == checksum:
        return archive
    archive.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(1, attempts + 1):
        temporary = archive.with_name(
            archive.name + "." + uuid.uuid4().hex + ".download"
        )
        try:
            with urllib.request.urlopen(url, timeout=120) as source, temporary.open(
                "wb"
            ) as target:
                shutil.copyfileobj(source, target)
            if digest(temporary) != checksum:
                raise ValueError(
                    "Downloaded build input SHA-256 mismatch: " + archive.name
                )
            temporary.replace(archive)
            return archive
        except (OSError, ValueError):
            if attempt == attempts:
                raise
            print(
                f"Build input transfer interrupted, retry {attempt+1}/{attempts}: {archive.name}",
                flush=True,
            )
            time.sleep(5 * attempt)
        finally:
            temporary.unlink(missing_ok=True)
    raise RuntimeError("No build input transfer attempt completed")


def download_runtime(platform, cache):
    system, arch = platform.split("-", 1)
    remote_system = {"windows": "windows", "linux": "linux", "macos": "mac"}[system]
    remote_arch = {"x86_64": "x64", "arm64": "aarch64"}[arch]
    query = urllib.parse.urlencode(
        {
            "architecture": remote_arch,
            "image_type": "jre",
            "os": remote_system,
            "vendor": "eclipse",
        }
    )
    request = urllib.request.Request(
        "https://api.adoptium.net/v3/assets/latest/11/hotspot?" + query,
        headers={"User-Agent": "DBPulse-portable-build"},
    )
    with urllib.request.urlopen(request, timeout=45) as response:
        assets = json.load(response)
    if len(assets) != 1:
        raise ValueError("Java runtime selection is ambiguous for " + platform)
    package = assets[0]["binary"]["package"]
    archive = cache / package["name"]
    cache.mkdir(parents=True, exist_ok=True)
    download_verified(package["link"], archive, package["checksum"])
    return archive, {
        "source": package["link"],
        "sha256": package["checksum"],
        "version": assets[0]["version"]["semver"],
    }


def extract_runtime(archive, destination, platform):
    if destination.exists():
        raise ValueError("Runtime output exists, choose a fresh staging directory")
    with tempfile.TemporaryDirectory(dir=destination.parent) as scratch:
        unpacked = Path(scratch)
        if archive.suffix == ".zip":
            with zipfile.ZipFile(archive) as package:
                for member in package.infolist():
                    if (
                        not (unpacked / member.filename)
                        .resolve()
                        .is_relative_to(unpacked)
                    ):
                        raise ValueError("Unsafe runtime archive path")
                package.extractall(unpacked)
        else:
            with tarfile.open(archive) as package:
                package.extractall(unpacked, filter="data")
        binary = "java.exe" if platform.startswith("windows-") else "java"
        homes = [
            path.parent.parent
            for path in unpacked.rglob(binary)
            if path.parent.name == "bin"
        ]
        if len(homes) != 1:
            raise ValueError("Runtime archive does not contain one Java home")
        # Materialize links so extracting/copying the package through Windows preserves Unix resources.
        shutil.copytree(homes[0], destination, symlinks=False)
        (destination / "bin" / binary).chmod(
            (destination / "bin" / binary).stat().st_mode | stat.S_IXUSR
        )


def validate_binary(path, platform):
    with path.open("rb") as stream:
        header = stream.read(64)
        pe_header = b""
        if platform.startswith("windows-") and len(header) == 64:
            stream.seek(int.from_bytes(header[60:64], "little"))
            pe_header = stream.read(6)
    if platform.startswith("windows-"):
        valid = header.startswith(b"MZ") and pe_header == b"PE\x00\x00\x64\x86"
    elif platform.startswith("linux-"):
        machine = int.from_bytes(header[18:20], "little") if len(header) >= 20 else 0
        valid = header.startswith(b"\x7fELF") and machine == (
            {"linux-x86_64": 62, "linux-arm64": 183}[platform]
        )
    else:
        cpu = int.from_bytes(header[4:8], "little") if len(header) >= 8 else 0
        valid = header.startswith(b"\xcf\xfa\xed\xfe") and cpu == (
            {"macos-x86_64": 0x1000007, "macos-arm64": 0x100000C}[platform]
        )
    if not valid:
        raise ValueError("Executable format/architecture mismatch for " + platform)


PILLOW_DIR = ROOT / "build/portable/pillow"


def verified_pillow_wheel(platform):
    """Pin the patched upstream build, including its digest (nightly versions repeat)."""
    manifest = json.loads((PILLOW_DIR / "manifest.json").read_text(encoding="utf-8"))
    entry = manifest["platforms"][platform]
    wheel = PILLOW_DIR / entry["file"]
    if wheel.parent != PILLOW_DIR or not wheel.is_file() or digest(wheel) != entry["sha256"]:
        raise ValueError(f"Missing or modified Pillow wheel for {platform}")
    return wheel


def verify_pillow_components(directory):
    """Reject the optional native ImageMath extension (GHSA-rr9w-vmjp-9cg9)."""
    for file in directory.rglob("*"):
        if file.name.lower().split(".")[0] in {"_imagingmath", "imagemath"} and file.is_file():
            raise ValueError(f"Unexpected Pillow ImageMath component: {file.name}")


def verify_bundled_runtime(destination, platform):
    verify_pillow_components(destination / "bin" / platform)
    java = destination / "runtime" / platform / "jre"
    internal = destination / "bin" / platform / "_internal"
    if platform.startswith("windows-"):
        validate_binary(java / "bin/java.exe", platform)
        required = (
            "python312.dll",
            "dmPython*.pyd",
            "dmdpi*.dll",
            "dmssl/ssleay32.dll",
            "dmssl/libeay32.dll",
            "libcrypto-3-x64.dll",
            "pyodbc*.pyd",
        )
        validate_binary(java / "bin/server/jvm.dll", platform)
    elif platform.startswith("linux-"):
        validate_binary(java / "bin/java", platform)
        required = (
            "libpython3.12.so*",
            "dmPython*.so",
            "dmpython.libs/libdmdpi*.so",
            "dmpython.libs/libcrypto*.so*",
            "dmssl/libssl.so",
            "dmssl/libcrypto.so",
        )
        validate_binary(java / "lib/server/libjvm.so", platform)
    else:
        validate_binary(java / "bin/java", platform)
        validate_binary(java / "lib/server/libjvm.dylib", platform)
        required = ()
    for pattern in required:
        if not any(path.is_file() for path in internal.glob(pattern)):
            raise ValueError(f"Missing bundled native runtime for {platform}: {pattern}")


def stage_resources(destination, required_platforms=None):
    required_platforms = list(required_platforms or PLATFORMS)
    if (
        not required_platforms
        or len(set(required_platforms)) != len(required_platforms)
        or set(required_platforms) - set(PLATFORMS)
    ):
        raise ValueError("Required release platforms are invalid")
    destination.mkdir(parents=True, exist_ok=True)
    marker = destination / "dbpulse-portable.json"
    if marker.exists():
        metadata = json.loads(marker.read_text())
        if metadata.get("layout") != "shared-multi-platform":
            raise ValueError("Existing destination is not a DBPulse portable bundle")
        capability = destination / "offline-update.json"
        if not capability.is_file():
            capability.write_text(
                json.dumps(
                    {"schema": 1, "helper": "--offline-update-helper"},
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )
        return metadata
    if any(destination.iterdir()):
        raise ValueError("Resource staging destination must be empty")
    for name in RESOURCES:
        source = ROOT / name
        if source.is_dir():
            shutil.copytree(
                source,
                destination / name,
                symlinks=False,
                ignore=shutil.ignore_patterns(
                    "__pycache__", ".DS_Store", "*.pyc", "*.db", "*.db-wal", "*.db-shm"
                ),
            )
    source_drivers = ROOT / "drivers"
    for relative in verify_jdbc_drivers(source_drivers):
        target = destination / "drivers" / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source_drivers / relative, target)
    shutil.copy2(ROOT / "modules/config/version.json", destination / "version.json")
    (destination / "offline-update.json").write_text(
        json.dumps(
            {"schema": 1, "helper": "--offline-update-helper"},
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    for name in (
        "LICENSE", "NOTICE", "LICENSE-PolyForm-Noncommercial-1.0.0", "LICENSE-COMMERCIAL.md",
    ):
        shutil.copy2(ROOT / name, destination / name)
    for platform in required_platforms:
        with zipfile.ZipFile(verified_pillow_wheel(platform)) as wheel:
            [license_file] = [name for name in wheel.namelist() if name.endswith(".dist-info/licenses/LICENSE")]
            (destination / f"LICENSE-Pillow-{platform}.txt").write_bytes(wheel.read(license_file))
    if any(platform.startswith("linux-") for platform in required_platforms):
        shutil.copy2(ROOT / "build/portable/start.sh", destination / "start.sh")
        (destination / "start.sh").chmod(0o755)
    if "windows-x86_64" in required_platforms:
        shutil.copy2(ROOT / "build/portable/start.bat", destination / "start.bat")
    (destination / "data").mkdir()
    version = json.loads(
        (ROOT / "modules/config/version.json").read_text(encoding="utf-8-sig")
    )["version"]
    metadata = {
        "schema_version": 1,
        "layout": "shared-multi-platform",
        "version": version,
        "platforms": {},
        "required_platforms": required_platforms,
        "complete": False,
        "data_directory": "data",
        "drivers_directory": "drivers",
        "created": time.time(),
    }
    marker.write_text(json.dumps(metadata, ensure_ascii=False, indent=2))
    if required_platforms == ["windows-x86_64"]:
        readme = """DBPulse Windows x86_64 便携客户端

首次安装：解压到独立目录，双击 start.bat，打开 http://127.0.0.1:5003。
初始账号为 admin，默认密码为 admin123。
已有便携版：从原启动器使用在线更新或选择本 ZIP 离线更新，保留原目录。
更新停服后会备份程序和 data/。失败时恢复更新前状态，备份在 backups/offline_update/。
若旧版在线更新无法识别不带版本号的 ZIP，首次请在停服后备份整个原目录，再使用离线更新。
从旧独立安装版迁移时，停止旧服务，在尚未启动的新目录执行
start.bat --portable-import "原安装目录"。保留旧安装直到账号和数据核验完成。
"""
    else:
        readme = """DBPulse 便携目录

Linux 执行 bash start.sh。含 Windows 组件时可双击 start.bat。
应用、Python 依赖与 Java 运行时随包提供。Web 默认地址为 http://127.0.0.1:5003。
各组件共用 data/ 与 data/.db_key。迁移前停止服务，复制整个便携目录。
Linux 程序要求 glibc 2.28 或更高版本。首次安装默认账号为 admin，默认密码为 admin123。
"""
    (destination / "使用说明.txt").write_text(readme, encoding="utf-8-sig")
    return metadata


def add_component(destination, platform, component, runtime, receipt=None):
    metadata = stage_resources(destination)
    if platform not in PLATFORMS:
        raise ValueError("Unsupported platform")
    name = "dbcheck.exe" if platform.startswith("windows-") else "dbcheck"
    validate_binary(component / name, platform)
    for state in (component / "data", component / "_internal/data"):
        if state.is_dir() and any(state.iterdir()):
            raise ValueError("Native component contains installation data")
    target = destination / "bin" / platform
    if target.exists():
        raise ValueError("Component already staged for " + platform)
    shutil.copytree(component, target, symlinks=False)
    java_target = destination / "runtime" / platform / "jre"
    java_target.parent.mkdir(parents=True, exist_ok=True)
    if runtime.is_dir():
        shutil.copytree(runtime, java_target, symlinks=False)
    else:
        extract_runtime(runtime, java_target, platform)
    java_binary = (
        java_target
        / "bin"
        / ("java.exe" if platform.startswith("windows-") else "java")
    )
    if not java_binary.is_file():
        raise ValueError("Missing bundled Java executable")
    java_binary.chmod(java_binary.stat().st_mode | stat.S_IXUSR)
    (target / name).chmod((target / name).stat().st_mode | stat.S_IXUSR)
    java_receipt = dict(receipt or {})
    java_receipt.pop("archive", None)
    component_receipt = component.parent / "component.json"
    if component_receipt.is_file():
        shutil.copy2(component_receipt, target / "component.json")
    metadata["platforms"][platform] = {
        "executable": str((target / name).relative_to(destination)).replace("\\", "/"),
        "sha256": digest(target / name),
        "java_runtime": java_receipt,
        "minimum_glibc": "2.28" if platform.startswith("linux-") else None,
    }
    launcher = target / "DBPulse.exe"
    if platform.startswith("windows-") and launcher.is_file():
        validate_binary(launcher, platform)
        metadata["platforms"][platform]["launcher"] = str(
            launcher.relative_to(destination)
        ).replace("\\", "/")
        metadata["platforms"][platform]["launcher_sha256"] = digest(launcher)
    metadata["complete"] = all(
        key in metadata["platforms"] for key in metadata["required_platforms"]
    )
    (destination / "dbpulse-portable.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2)
    )


def archive_bundle(destination, archive):
    metadata = json.loads((destination / "dbpulse-portable.json").read_text())
    if not metadata.get("complete"):
        raise ValueError("Portable release is missing platform components")
    if any((destination / "data").iterdir()):
        raise ValueError(
            "Release contains runtime user data, use a clean resource staging directory"
        )
    required = metadata.get("required_platforms", list(PLATFORMS))
    if (
        not required
        or len(set(required)) != len(required)
        or set(required) - set(PLATFORMS)
        or set(metadata["platforms"]) != set(required)
    ):
        raise ValueError("Release platform manifest does not match its components")
    verify_jdbc_drivers(destination / "drivers")
    for platform in required:
        verify_bundled_runtime(destination, platform)
        name = metadata["platforms"][platform]["executable"]
        validate_binary(destination / name, platform)
        if digest(destination / name) != metadata["platforms"][platform]["sha256"]:
            raise ValueError("Staged binary was modified for " + platform)
        launcher = metadata["platforms"][platform].get("launcher")
        if (
            launcher
            and digest(destination / launcher)
            != metadata["platforms"][platform]["launcher_sha256"]
        ):
            raise ValueError("Staged desktop launcher was modified for " + platform)
    archive.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as output:
        for path in sorted(destination.rglob("*")):
            if path.is_symlink():
                raise ValueError("Portable release still contains a symbolic link")
            if path.is_file():
                output.write(
                    path, Path(destination.name) / path.relative_to(destination)
                )
    checksum = digest(archive)
    archive.with_suffix(archive.suffix + ".sha256").write_text(
        checksum + "  " + archive.name + "\n"
    )
    print(
        json.dumps(
            {
                "archive": str(archive),
                "sha256": checksum,
                "bytes": archive.stat().st_size,
            }
        )
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    runtime = subparsers.add_parser("runtime")
    runtime.add_argument("--platform", choices=PLATFORMS, required=True)
    runtime.add_argument("--cache", type=Path, required=True)
    stage = subparsers.add_parser("stage")
    stage.add_argument("--output", type=Path, required=True)
    stage.add_argument("--required-platforms", nargs="+", choices=PLATFORMS)
    stage.add_argument("--platform", choices=PLATFORMS)
    stage.add_argument("--component", type=Path)
    stage.add_argument("--runtime", type=Path)
    stage.add_argument("--receipt", type=Path)
    archive = subparsers.add_parser("archive")
    archive.add_argument("--directory", type=Path, required=True)
    archive.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "runtime":
        path, receipt = download_runtime(args.platform, args.cache)
        receipt["archive"] = str(path)
        (args.cache / (args.platform + "-java.json")).write_text(
            json.dumps(receipt, indent=2)
        )
        print(json.dumps(receipt))
    elif args.command == "stage":
        stage_resources(args.output, args.required_platforms)
        if args.platform:
            if not args.component or not args.runtime:
                parser.error("--platform requires --component and --runtime")
            receipt = json.loads(args.receipt.read_text()) if args.receipt else None
            add_component(
                args.output, args.platform, args.component, args.runtime, receipt
            )
    else:
        archive_bundle(args.directory, args.output)


if __name__ == "__main__":
    main()
