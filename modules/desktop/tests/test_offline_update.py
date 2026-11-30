# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

"""Offline update package validation, replacement and rollback coverage."""


import hashlib
import json
import os
import zipfile
from pathlib import Path
from unittest.mock import Mock

import pytest

from modules.desktop.offline_update import (
    OfflineUpdate,
    OfflineUpdateError,
    helper_main,
    run_update_helper,
)


def pe_bytes(marker):
    data = bytearray(1024)
    data[:2] = b"MZ"
    data[60:64] = (128).to_bytes(4, "little")
    data[128:132] = b"PE\x00\x00"
    data[132:134] = (0x8664).to_bytes(2, "little")
    raw = marker.encode("utf-8")
    data[300 : 300 + len(raw)] = raw
    return bytes(data)


def digest(value):
    return hashlib.sha256(value).hexdigest()


def write_tree(root, files):
    for name, value in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(value, bytes):
            path.write_bytes(value)
        else:
            path.write_text(value, encoding="utf-8")


def make_zip(destination, root_name, files):
    with zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, value in files.items():
            archive.writestr(root_name + "/" + name, value)


def capability():
    return json.dumps(
        {"schema": 1, "helper": "--offline-update-helper"}, ensure_ascii=False
    )


def standalone_installation(tmp_path, version="v1.0.6"):
    root = tmp_path / "install"
    write_tree(
        root,
        {
            "dbcheck.exe": pe_bytes("old-dbcheck"),
            "DBPulse.exe": pe_bytes("old-launcher"),
            "_internal/app.txt": "old app",
            "_internal/modules/pro/rules/custom/user.yaml": "user rule",
            "_internal/modules/pro/rules/overrides.yaml": "user override",
            "version.json": json.dumps({"version": version}),
            "data/secret.txt": "keep this",
        },
    )
    return root


def standalone_package(tmp_path, version="v1.0.7"):
    root_name = "DBPulse-Windows-x86_64-" + version
    files = {
        "dbcheck.exe": pe_bytes("new-dbcheck"),
        "DBPulse.exe": pe_bytes("new-launcher"),
        "_internal/app.txt": "new app",
        "_internal/modules/pro/rules/default.yaml": "new rule",
        "version.json": json.dumps({"version": version}),
        "offline-update.json": capability(),
    }
    destination = tmp_path / ("standalone-" + version + ".zip")
    make_zip(destination, root_name, files)
    return destination


def portable_installation(tmp_path, version="v1.0.6"):
    root = tmp_path / "portable"
    dbcheck = pe_bytes("old-portable-dbcheck")
    launcher = pe_bytes("old-portable-launcher")
    marker = {
        "schema_version": 1,
        "layout": "shared-multi-platform",
        "version": version,
        "platforms": {
            "windows-x86_64": {
                "executable": "bin/windows-x86_64/dbcheck.exe",
                "sha256": digest(dbcheck),
                "launcher": "bin/windows-x86_64/DBPulse.exe",
                "launcher_sha256": digest(launcher),
            }
        },
        "required_platforms": ["windows-x86_64"],
        "complete": True,
    }
    write_tree(
        root,
        {
            "dbpulse-portable.json": json.dumps(marker),
            "version.json": json.dumps({"version": version}),
            "bin/windows-x86_64/dbcheck.exe": dbcheck,
            "bin/windows-x86_64/DBPulse.exe": launcher,
            "bin/windows-x86_64/_internal/app.txt": "old portable app",
            "drivers/custom/local.jar": b"custom JDBC",
            "drivers/bundled.jar": b"old JDBC",
            "modules/pro/rules/custom/user.yaml": "user rule",
            "modules/pro/rules/overrides.yaml": "user override",
            "data/secret.txt": "keep this",
        },
    )
    return root


def portable_package(tmp_path, version="v1.0.7"):
    root_name = "DBPulse-Windows-x86_64"
    dbcheck = pe_bytes("new-portable-dbcheck")
    launcher = pe_bytes("new-portable-launcher")
    marker = {
        "schema_version": 1,
        "layout": "shared-multi-platform",
        "version": version,
        "platforms": {
            "windows-x86_64": {
                "executable": "bin/windows-x86_64/dbcheck.exe",
                "sha256": digest(dbcheck),
                "launcher": "bin/windows-x86_64/DBPulse.exe",
                "launcher_sha256": digest(launcher),
            }
        },
        "required_platforms": ["windows-x86_64"],
        "complete": True,
        "data_directory": "data",
    }
    files = {
        "dbpulse-portable.json": json.dumps(marker),
        "version.json": json.dumps({"version": version}),
        "offline-update.json": capability(),
        "bin/windows-x86_64/dbcheck.exe": dbcheck,
        "bin/windows-x86_64/DBPulse.exe": launcher,
        "bin/windows-x86_64/_internal/app.txt": "new portable app",
        "drivers/bundled.jar": b"new JDBC",
        "runtime/windows-x86_64/jre/bin/java.exe": b"new java",
        "modules/pro/rules/default.yaml": "new rule",
        "web_templates/index.html": "new template",
    }
    destination = tmp_path / ("portable-" + version + ".zip")
    make_zip(destination, root_name, files)
    return destination


def test_prepare_standalone_package(tmp_path):
    updater = OfflineUpdate(standalone_installation(tmp_path))
    prepared = updater.prepare(standalone_package(tmp_path))
    try:
        summary = prepared.summary()
        assert summary["mode"] == "standalone"
        assert summary["version"] == "v1.0.7"
        assert summary["current_version"] == "v1.0.6"
        assert summary["has_launcher"] is True
        assert prepared.helper_executable.name == "dbcheck.exe"
    finally:
        prepared.cleanup()


def test_prepare_portable_package(tmp_path):
    updater = OfflineUpdate(portable_installation(tmp_path))
    prepared = updater.prepare(portable_package(tmp_path))
    try:
        assert prepared.summary()["mode_label"] == "Windows 便携版"
        assert prepared.launcher_source == (
            prepared.root / "bin/windows-x86_64/DBPulse.exe"
        )
    finally:
        prepared.cleanup()


def test_runtime_state_file_is_rejected(tmp_path):
    updater = OfflineUpdate(standalone_installation(tmp_path))
    archive = standalone_package(tmp_path)
    with zipfile.ZipFile(archive) as package:
        content = {name: package.read(name) for name in package.namelist()}
    prefix = next(iter(content)).split("/", 1)[0] + "/"
    content[prefix + "desktop_process.json"] = b"{}"
    with zipfile.ZipFile(archive, "w") as package:
        for name, value in content.items():
            package.writestr(name, value)
    with pytest.raises(OfflineUpdateError, match="运行时状态"):
        updater.prepare(archive)


def test_portable_package_without_java_runtime_is_rejected(tmp_path):
    updater = OfflineUpdate(portable_installation(tmp_path))
    archive = portable_package(tmp_path)
    prefix = "DBPulse-Windows-x86_64/"
    with zipfile.ZipFile(archive) as package:
        content = {
            name: package.read(name)
            for name in package.namelist()
            if not name.startswith(prefix + "runtime/")
        }
    with zipfile.ZipFile(archive, "w") as package:
        for name, value in content.items():
            package.writestr(name, value)
    with pytest.raises(OfflineUpdateError, match="Java"):
        updater.prepare(archive)


def test_apply_requires_callbacks_for_running_service(tmp_path):
    updater = OfflineUpdate(standalone_installation(tmp_path))
    prepared = updater.prepare(standalone_package(tmp_path))
    try:
        with pytest.raises(OfflineUpdateError, match="停止和启动"):
            updater.apply(prepared, was_running=True)
    finally:
        prepared.cleanup()


def test_older_package_is_rejected(tmp_path):
    updater = OfflineUpdate(standalone_installation(tmp_path))
    with pytest.raises(OfflineUpdateError, match="低于当前版本"):
        updater.prepare(standalone_package(tmp_path, version="v1.0.5"))


def test_package_without_update_capability_is_rejected(tmp_path):
    updater = OfflineUpdate(standalone_installation(tmp_path))
    archive = standalone_package(tmp_path)
    with zipfile.ZipFile(archive) as package:
        content = {
            name: package.read(name)
            for name in package.namelist()
            if not name.endswith("/offline-update.json")
        }
    with zipfile.ZipFile(archive, "w") as package:
        for name, value in content.items():
            package.writestr(name, value)
    with pytest.raises(OfflineUpdateError, match="offline-update.json"):
        updater.prepare(archive)


def test_package_must_match_installation_type(tmp_path):
    updater = OfflineUpdate(standalone_installation(tmp_path))
    with pytest.raises(OfflineUpdateError, match="安装类型与离线包不匹配"):
        updater.prepare(portable_package(tmp_path))


def test_runtime_data_is_rejected(tmp_path):
    updater = OfflineUpdate(standalone_installation(tmp_path))
    archive = standalone_package(tmp_path)
    with zipfile.ZipFile(archive) as package:
        content = {name: package.read(name) for name in package.namelist()}
    prefix = next(iter(content)).split("/", 1)[0] + "/"
    content[prefix + "data/instances.db"] = b"should-not-be-in-package"
    with zipfile.ZipFile(archive, "w") as package:
        for name, value in content.items():
            package.writestr(name, value)
    with pytest.raises(OfflineUpdateError, match="运行时数据"):
        updater.prepare(archive)


@pytest.mark.parametrize(
    "name",
    [
        "../escape.exe",
        "/absolute.exe",
        "folder\\escape.exe",
        "folder/CON",
        "folder/name:stream",
    ],
)
def test_unsafe_zip_paths_are_rejected(tmp_path, name):
    updater = OfflineUpdate(standalone_installation(tmp_path))
    archive = standalone_package(tmp_path)
    with zipfile.ZipFile(archive, "a") as package:
        package.writestr(name, b"bad")
    with pytest.raises(OfflineUpdateError):
        updater.prepare(archive)


def test_duplicate_member_is_rejected(tmp_path):
    updater = OfflineUpdate(standalone_installation(tmp_path))
    archive = standalone_package(tmp_path)
    with zipfile.ZipFile(archive) as package:
        name = next(
            item
            for item in package.namelist()
            if item.endswith("/dbcheck.exe")
        )
        value = package.read(name)
    with zipfile.ZipFile(archive, "a") as package:
        package.writestr(name, value)
    with pytest.raises(OfflineUpdateError, match="重复"):
        updater.prepare(archive)


def test_standalone_update_preserves_data_and_user_rules(tmp_path):
    installation = standalone_installation(tmp_path)
    updater = OfflineUpdate(installation)
    prepared = updater.prepare(standalone_package(tmp_path))
    result = updater.apply(prepared, was_running=False)

    assert result["version"] == "v1.0.7"
    assert result["launcher_update"] == ""
    assert (installation / "dbcheck.exe").read_bytes() == pe_bytes("new-dbcheck")
    assert (installation / "_internal/app.txt").read_text() == "new app"
    assert (installation / "data/secret.txt").read_text() == "keep this"
    assert (
        installation / "_internal/modules/pro/rules/custom/user.yaml"
    ).read_text() == "user rule"
    assert (
        installation / "_internal/modules/pro/rules/overrides.yaml"
    ).read_text() == "user override"
    assert json.loads((installation / "version.json").read_text())["version"] == "v1.0.7"
    transaction = json.loads(
        (Path(result["backup"]) / "transaction.json").read_text(encoding="utf-8")
    )
    assert transaction["state"] == "complete"
    assert (
        Path(result["backup"]) / "previous/_internal/app.txt"
    ).read_text() == "old app"
    assert not prepared.stage.exists()


def test_update_migrates_legacy_credentials_outside_data(tmp_path):
    installation = standalone_installation(tmp_path)
    legacy_key = installation / "_internal/.db_key"
    legacy_key.write_bytes(b"legacy key")
    updater = OfflineUpdate(installation)
    prepared = updater.prepare(standalone_package(tmp_path))
    try:
        assert legacy_key.read_bytes() == b"legacy key"
        assert not (installation / "data/.db_key").exists()
        updater.apply(prepared)
        assert (installation / "data/.db_key").read_bytes() == b"legacy key"
        assert not legacy_key.exists()
        record = json.loads(
            (prepared.backup / "legacy-data/migration.json").read_text(
                encoding="utf-8"
            )
        )
        assert record["copied"] == 1
    finally:
        prepared.cleanup()


def test_update_keeps_active_key_when_legacy_key_differs(tmp_path):
    installation = standalone_installation(tmp_path)
    active_key = installation / "data/.db_key"
    active_key.write_bytes(b"active key")
    legacy_key = installation / "_internal/.db_key"
    legacy_key.write_bytes(b"legacy key")
    updater = OfflineUpdate(installation)
    prepared = updater.prepare(standalone_package(tmp_path))
    try:
        updater.apply(prepared)
    finally:
        prepared.cleanup()

    assert active_key.read_bytes() == b"active key"
    assert (
        prepared.backup / "legacy-data/_internal/.db_key"
    ).read_bytes() == b"legacy key"
    record = json.loads(
        (prepared.backup / "legacy-data/migration.json").read_text(
            encoding="utf-8"
        )
    )
    assert record["archived"] == 1


def test_portable_update_migrates_legacy_component_data(tmp_path):
    installation = portable_installation(tmp_path)
    legacy = installation / "bin/windows-x86_64/_internal/data"
    write_tree(
        legacy,
        {
            ".db_key": b"legacy key",
            "um_rbac.db": b"legacy users",
            "reports/inspection.html": "legacy report",
            "desktop_process.json": "{\"pid\": 1}",
        },
    )
    updater = OfflineUpdate(installation / "bin/windows-x86_64")
    prepared = updater.prepare(portable_package(tmp_path))
    try:
        assert not (installation / "data/.db_key").exists()
        updater.apply(prepared)
        data = installation / "data"
        assert (data / ".db_key").read_bytes() == b"legacy key"
        assert (data / "um_rbac.db").read_bytes() == b"legacy users"
        assert (data / "reports/inspection.html").read_text() == "legacy report"
        assert (data / "secret.txt").read_text() == "keep this"
        assert not (data / "desktop_process.json").exists()
        assert not legacy.exists()
        record = json.loads(
            (prepared.backup / "legacy-data/migration.json").read_text(
                encoding="utf-8"
            )
        )
        assert record["copied"] == 3
    finally:
        prepared.cleanup()


def test_portable_update_restores_legacy_data_when_active_data_is_absent(tmp_path):
    installation = portable_installation(tmp_path)
    (installation / "data").rename(tmp_path / "inactive-data")
    legacy = installation / "bin/windows-x86_64/_internal/data"
    write_tree(
        legacy,
        {
            ".db_key": b"legacy key",
            "um_rbac.db": b"legacy users",
        },
    )
    updater = OfflineUpdate(installation / "bin/windows-x86_64")
    prepared = updater.prepare(portable_package(tmp_path))
    try:
        updater.apply(prepared)
    finally:
        prepared.cleanup()

    assert (installation / "data/.db_key").read_bytes() == b"legacy key"
    assert (installation / "data/um_rbac.db").read_bytes() == b"legacy users"


def test_portable_update_archives_conflicting_legacy_file(tmp_path):
    installation = portable_installation(tmp_path)
    active = installation / "data/um_rbac.db"
    active.write_bytes(b"active users")
    legacy = installation / "bin/windows-x86_64/_internal/data/um_rbac.db"
    legacy.parent.mkdir(parents=True)
    legacy.write_bytes(b"legacy users")
    updater = OfflineUpdate(installation / "bin/windows-x86_64")
    prepared = updater.prepare(portable_package(tmp_path))
    try:
        updater.apply(prepared)
    finally:
        prepared.cleanup()

    assert active.read_bytes() == b"active users"
    archived = (
        prepared.backup
        / "legacy-data/bin__windows-x86_64___internal__data/um_rbac.db"
    )
    assert archived.read_bytes() == b"legacy users"
    record = json.loads(
        (prepared.backup / "legacy-data/migration.json").read_text(
            encoding="utf-8"
        )
    )
    assert record["archived"] == 1


def test_portable_update_preserves_shared_user_rules_and_marker(tmp_path):
    installation = portable_installation(tmp_path)
    updater = OfflineUpdate(installation)
    prepared = updater.prepare(portable_package(tmp_path))
    result = updater.apply(prepared, was_running=False)

    assert (installation / "bin/windows-x86_64/dbcheck.exe").read_bytes() == pe_bytes(
        "new-portable-dbcheck"
    )
    assert (
        installation / "runtime/windows-x86_64/jre/bin/java.exe"
    ).read_bytes() == b"new java"
    assert (installation / "web_templates/index.html").read_text() == "new template"
    assert (installation / "drivers/custom/local.jar").read_bytes() == b"custom JDBC"
    assert (installation / "drivers/bundled.jar").read_bytes() == b"new JDBC"
    assert (installation / "data/secret.txt").read_text() == "keep this"
    assert (
        installation / "modules/pro/rules/custom/user.yaml"
    ).read_text() == "user rule"
    marker = json.loads((installation / "dbpulse-portable.json").read_text())
    assert marker["version"] == "v1.0.7"
    assert marker["platforms"]["windows-x86_64"]["sha256"] == digest(
        pe_bytes("new-portable-dbcheck")
    )
    assert Path(result["backup"]).is_dir()


def test_locked_program_directory_is_never_deleted_by_backup_fallback(tmp_path, monkeypatch):
    installation = standalone_installation(tmp_path)
    internal = installation / "_internal"
    updater = OfflineUpdate(installation)
    prepared = updater.prepare(standalone_package(tmp_path))
    rename = Path.rename
    attempts = []

    def locked_rename(source, destination):
        if source == internal:
            attempts.append(destination)
            error = PermissionError("Windows directory is locked")
            error.winerror = 5
            raise error
        return rename(source, destination)

    monkeypatch.setattr(Path, "rename", locked_rename)
    monkeypatch.setattr("modules.desktop.offline_update.time.sleep", lambda _: None)
    with pytest.raises(OfflineUpdateError, match="已回滚.*无法移动程序文件"):
        updater.apply(prepared)
    assert len(attempts) == 60
    assert not (prepared.backup / "previous/_internal").exists()
    assert (internal / "app.txt").read_text() == "old app"
    assert (installation / "dbcheck.exe").read_bytes() == pe_bytes("old-dbcheck")
    assert (installation / "data/secret.txt").read_text() == "keep this"
    assert json.loads((installation / "version.json").read_text())["version"] == "v1.0.6"


def test_failed_health_check_rolls_back_everything(tmp_path):
    installation = standalone_installation(tmp_path)
    updater = OfflineUpdate(installation)
    prepared = updater.prepare(standalone_package(tmp_path))
    data = installation / "data"
    (data / ".db_key").write_bytes(b"old encryption key")
    (data / "dbcheck.db-wal").write_bytes(b"old WAL")

    def start_backend():
        if start.call_count == 1:
            (data / ".db_key").write_bytes(b"updated encryption key")
            (data / "dbcheck.db-wal").unlink()
            (data / "migration.json").write_text("{}")

    start = Mock(side_effect=start_backend)
    with pytest.raises(OfflineUpdateError, match="已回滚"):
        updater.apply(
            prepared,
            was_running=True,
            stop=Mock(),
            start=start,
            healthy=lambda: False,
            health_timeout=0.05,
            health_interval=0.01,
        )

    assert (data / ".db_key").read_bytes() == b"old encryption key"
    assert (data / "dbcheck.db-wal").read_bytes() == b"old WAL"
    assert not (data / "migration.json").exists()
    assert (prepared.backup / "failed-data/migration.json").is_file()
    assert (installation / "dbcheck.exe").read_bytes() == pe_bytes("old-dbcheck")
    assert (installation / "DBPulse.exe").read_bytes() == pe_bytes("old-launcher")
    assert (installation / "_internal/app.txt").read_text() == "old app"
    assert (installation / "data/secret.txt").read_text() == "keep this"
    assert (
        installation / "_internal/modules/pro/rules/custom/user.yaml"
    ).read_text() == "user rule"
    assert json.loads((installation / "version.json").read_text())["version"] == "v1.0.6"


def test_extraction_progress_counts_bytes_within_a_single_file(tmp_path):
    from modules.desktop.offline_update import _extract_archive

    archive = tmp_path / "update.zip"
    block_size = 1024 * 1024
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_STORED) as package:
        package.writestr("_internal/large.bin", b"x" * (3 * block_size))
    progress = Mock()
    assert _extract_archive(archive, tmp_path, transfer_progress=progress) == (1, 3 * block_size)
    assert [call.args[1] for call in progress.call_args_list] == [0, 33, 66, 100]


def test_handoff_writes_transaction_and_starts_staged_helper(tmp_path, monkeypatch):
    installation = standalone_installation(tmp_path)
    updater = OfflineUpdate(installation)
    prepared = updater.prepare(standalone_package(tmp_path))
    monkeypatch.setattr(updater, "_launcher_locked", lambda: True)
    popen = Mock()
    popen.return_value.poll.return_value = None
    monkeypatch.setattr("modules.desktop.offline_update.subprocess.Popen", popen)
    monkeypatch.setattr("modules.desktop.offline_update.time.sleep", lambda _: None)
    transaction = updater.handoff(
        prepared, launcher_pid=4321, was_running=True, progress=Mock()
    )
    data = json.loads(transaction.read_text(encoding="utf-8"))
    assert data["launcher_pid"] == 4321
    assert data["package_root"] == str(prepared.root)
    assert data["mode"] == "standalone"
    command = popen.call_args.args[0]
    assert command[0] == str(prepared.helper_executable)
    assert command[1] == "--offline-update-helper"
    assert command[2] == str(transaction)
    prepared.cleanup()


@pytest.mark.parametrize("journal_locked", [False, True])
def test_helper_applies_staged_package_after_launcher_exit(tmp_path, monkeypatch, journal_locked):
    installation = standalone_installation(tmp_path)
    legacy = installation / "_internal/data/um_rbac.db"
    legacy.parent.mkdir(parents=True)
    legacy.write_bytes(b"legacy users")
    updater = OfflineUpdate(installation)
    prepared = updater.prepare(standalone_package(tmp_path))
    monkeypatch.setattr(updater, "_launcher_locked", lambda: True)
    popen = Mock()
    popen.return_value.poll.return_value = None
    monkeypatch.setattr("modules.desktop.offline_update.subprocess.Popen", popen)
    monkeypatch.setattr("modules.desktop.offline_update.time.sleep", lambda _: None)
    transaction = updater.handoff(
        prepared, launcher_pid=4321, was_running=True, progress=Mock()
    )

    data_path = installation / "data/secret.txt"
    def launch(_):
        if started.call_count == 1:
            data_path.write_text("new backend migration")
        return Mock()

    started = Mock(side_effect=launch)
    monkeypatch.setattr(
        "modules.desktop.offline_update._wait_process_exit", lambda *args: True
    )
    monkeypatch.setattr(
        "modules.desktop.offline_update._wait_health", lambda *args: True
    )
    monkeypatch.setattr(
        "modules.desktop.offline_update._start_launcher", started
    )
    replace = os.replace
    failed_replacements = []
    journal = transaction.parent / "transaction.json"

    def replace_with_windows_lock(source, destination):
        if destination == journal:
            state = json.loads(source.read_text(encoding="utf-8"))["state"]
            if state in {"complete", "rolling_back", "rolled_back"} and (
                journal_locked or len(failed_replacements) < 2
            ):
                failed_replacements.append(state)
                error = PermissionError("transaction file is locked")
                error.winerror = 5
                raise error
        return replace(source, destination)

    monkeypatch.setattr("modules.desktop.offline_update.os.replace", replace_with_windows_lock)
    progress = Mock()
    if journal_locked:
        with pytest.raises(OfflineUpdateError, match="已回滚"):
            run_update_helper(transaction, progress)
        assert failed_replacements.count("complete") == 7
        assert failed_replacements.count("rolled_back") == 7
        assert (installation / "dbcheck.exe").read_bytes() == pe_bytes("old-dbcheck")
        assert data_path.read_text() == "keep this"
        assert (prepared.backup / "failed-data/secret.txt").read_text() == "new backend migration"
        assert started.call_count == 2
        assert "could not record rolled_back" in (prepared.backup / "helper.log").read_text(encoding="utf-8")
        assert not list(prepared.backup.glob(".*.tmp"))
        prepared.cleanup()
        return

    result = run_update_helper(transaction, progress)
    assert failed_replacements == ["complete", "complete"]
    assert json.loads(journal.read_text(encoding="utf-8"))["state"] == "complete"

    stages = [call.args[0] for call in progress.call_args_list]
    assert any("备份" in message for message in stages)
    assert any("安装" in message for message in stages)
    assert any("健康检查" in message for message in stages)
    assert "更新完成" in stages[-1]
    assert all(
        message in (transaction.parent / "helper.log").read_text(encoding="utf-8")
        for message in stages
    )
    assert result["version"] == "v1.0.7"
    assert (installation / "dbcheck.exe").read_bytes() == pe_bytes("new-dbcheck")
    assert data_path.read_text() == "new backend migration"
    assert (installation / "data/um_rbac.db").read_bytes() == b"legacy users"
    assert (prepared.backup / "previous-data/secret.txt").read_text() == "keep this"
    assert (
        installation / "_internal/modules/pro/rules/custom/user.yaml"
    ).read_text() == "user rule"
    started.assert_called_once_with(installation / "DBPulse.exe")
    prepared.cleanup()


def test_helper_requires_transaction_argument():
    assert helper_main(["dbcheck.exe"]) == 2
    assert helper_main(["dbcheck.exe", "--offline-update-helper"]) == 2


@pytest.mark.parametrize("layout", ["standalone", "windows-only", "shared", "shared-stable"])
def test_github_update_downloads_compatible_release_and_stages_existing_installer(
    tmp_path, monkeypatch, layout
):
    import io
    from modules.desktop.online_update import GitHubUpdate

    portable = layout != "standalone"
    root = portable_installation(tmp_path) if portable else standalone_installation(tmp_path)
    legacy = (
        root / "bin/windows-x86_64/_internal/data/.db_key"
        if portable
        else root / "_internal/data/um_rbac.db"
    )
    legacy.parent.mkdir(parents=True, exist_ok=True)
    legacy.write_bytes(b"legacy runtime state")
    archive = portable_package(tmp_path) if portable else standalone_package(tmp_path)
    if layout.startswith("shared"):
        marker_path = root / "dbpulse-portable.json"
        marker = json.loads(marker_path.read_text())
        marker["required_platforms"] += ["linux-x86_64", "linux-arm64"]
        marker_path.write_text(json.dumps(marker))
    content = archive.read_bytes()
    name = {
        "shared-stable": "DBPulse-Windows-x86_64.zip",
        "shared": "DBPulse-v1.0.7-Windows-Linux-Portable.zip",
    }.get(layout, "DBPulse-v1.0.7-windows-x86_64.zip")
    assets = [
        {"id": 1, "name": "DBPulse-v1.0.7-linux-x86_64.zip", "state": "uploaded"},
        {"id": 2, "name": name, "state": "uploaded",
         "size": len(content), "digest": "sha256:" + digest(content)},
    ]
    details = "### 新增功能\n\n- feat: 新功能\n\n### BUG 修复\n\n- fix: 修复问题"
    body = f"# DBPulse v1.0.7\n\n## 迭代详情\n\n{details}\n\n## 安装包与平台\n\n仅 Windows。"
    payload = json.dumps({
        "tag_name": "v1.0.7",
        "assets": assets,
        "body": body.replace("\n", "\r\n"),
    }).encode()
    client = GitHubUpdate(OfflineUpdate(root), token="")
    requests = []

    def request(path, accept):
        requests.append((path, accept))
        return io.BytesIO({"/latest": payload, "/assets/2": content}[path])

    monkeypatch.setattr(client, "_request", request)
    release = client.latest()
    assert release.iteration_details == details
    progress = Mock()
    prepared = client.prepare(release, transfer_progress=progress)
    try:
        download = [call.args[1] for call in progress.call_args_list if "下载" in call.args[0]]
        extraction = [call.args[1] for call in progress.call_args_list if "解压" in call.args[0]]
        assert download[0] == extraction[0] == 0
        assert download[-1] == extraction[-1] == 100
        assert prepared.mode == ("portable" if portable else "standalone")
        assert prepared.version == "v1.0.7" and prepared.root.exists()
        assert not prepared.source.exists()
        assert (root / "data/secret.txt").read_text() == "keep this"
        assert requests == [("/latest", "application/vnd.github+json"),
                            ("/assets/2", "application/octet-stream")]
    finally:
        prepared.cleanup()


def test_github_update_validates_checksum_file_and_rejects_corrupted_download(tmp_path, monkeypatch):
    import io
    from modules.desktop.online_update import GitHubUpdate

    root = standalone_installation(tmp_path)
    payload = b"invalid update ZIP"
    name = "DBPulse-v1.0.7-windows-x86_64.zip"
    release = {"tag_name": "v1.0.7", "assets": [
        {"id": 3, "name": name, "size": len(payload), "state": "uploaded"},
        {"id": 5, "name": "SHA256SUMS.txt", "state": "uploaded"},
    ]}
    client = GitHubUpdate(OfflineUpdate(root), token="")
    remote = {"/latest": json.dumps(release).encode(), "/assets/3": payload,
              "/assets/5": ("0" * 64 + "  " + name + "\n").encode()}
    monkeypatch.setattr(client, "_request", lambda path, _: io.BytesIO(remote[path]))

    with pytest.raises(OfflineUpdateError, match="SHA-256 校验不匹配"):
        client.prepare(client.latest())
    assert not list(client.installer.backups.glob(".download-*"))
    assert not list(client.installer.backups.glob(".staging-*"))


def test_github_update_does_not_downgrade_newer_local_installation(tmp_path, monkeypatch):
    import io
    from modules.desktop.online_update import GitHubUpdate

    root = standalone_installation(tmp_path, "v1.0.17")
    client = GitHubUpdate(OfflineUpdate(root), token="")
    monkeypatch.setattr(client, "_request", lambda *_: io.BytesIO(b'{"tag_name":"v1.0.16"}'))
    assert client.latest() is None


def test_github_update_token_is_not_forwarded_to_release_asset_storage(tmp_path, monkeypatch):
    from modules.desktop.online_update import GitHubUpdate, _GitHubRedirect

    client = GitHubUpdate(OfflineUpdate(standalone_installation(tmp_path)), token="example_read_token")
    mock = Mock()
    monkeypatch.setattr(client, "_opener", mock)
    client._request("/assets/123", "application/octet-stream")
    original = mock.open.call_args.args[0]
    assert original.get_header("Authorization") == "Bearer example_read_token"
    redirected = _GitHubRedirect().redirect_request(
        original, None, 302, "", {}, "https://release-assets.githubusercontent.com/asset"
    )
    assert not redirected.has_header("Authorization")
    with pytest.raises(OfflineUpdateError, match="重定向地址"):
        _GitHubRedirect().redirect_request(original, None, 302, "", {}, "https://invalid.example/asset")
