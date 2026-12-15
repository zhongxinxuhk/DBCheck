# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

"""Regression coverage for desktop backup integrity, recovery and log streaming."""


import base64
import hashlib
import json
import sqlite3
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from modules.desktop.local_backup import LocalBackup, RecoveryRequired
from modules.desktop.log_output import LogOutput
from modules.desktop.offline_update import OfflineUpdateError, stop_backend_process_tree
from modules.desktop.windows_launcher import (
    BackendProcess,
    application_version,
    clipboard_activation_code,
    device_serial_number,
    normalize_activation_code,
    read_local_license,
    remove_local_license,
)


@pytest.fixture
def installation(tmp_path):
    root = tmp_path / "app"
    data = root / "data"
    data.mkdir(parents=True)
    (data / ".db_key").write_bytes(base64.urlsafe_b64encode(b"k" * 32))
    (data / "config.json").write_text('{"value": "original"}')
    (data / "desktop_process.json").write_text('{"pid": 1}')
    with sqlite3.connect(data / "accounts.db") as database:
        database.execute("CREATE TABLE accounts (password TEXT)")
        database.execute("INSERT INTO accounts VALUES (?)", ("test-original-password",))
    rules = root / "modules/pro/rules/custom"
    rules.mkdir(parents=True)
    (rules / "test.yaml").write_text("original rule")
    (rules.parent / "overrides.yaml").write_text("original override")
    return root


def rewrite_archive(path, change):
    with zipfile.ZipFile(path) as source:
        content = {name: source.read(name) for name in source.namelist()}
    change(content)
    with zipfile.ZipFile(path, "w") as destination:
        for name, value in content.items():
            destination.writestr(name, value)


def test_desktop_window_version_matches_application_module():
    from modules.config.version import __version__

    assert application_version(Path(".")) == __version__


def test_desktop_window_version_reads_packaged_manifest(monkeypatch, tmp_path):
    from modules.config import version as version_module

    monkeypatch.setattr(version_module, "__version__", "")
    (tmp_path / "version.json").write_text(
        '{"version": "v1.0.25"}', encoding="utf-8"
    )
    assert application_version(tmp_path) == "v1.0.25"


def test_desktop_window_version_reads_packaged_version_module(monkeypatch, tmp_path):
    from modules.config import version as version_module

    monkeypatch.setattr(version_module, "__version__", "")
    module = tmp_path / "modules/config"
    module.mkdir(parents=True)
    (module / "version.py").write_text(
        "__version__ = 'v1.0.26'\n", encoding="utf-8"
    )
    assert application_version(tmp_path) == "v1.0.26"


def test_desktop_serial_uses_the_web_license_identity(monkeypatch):
    """The window header and the web console must expose the same serial."""
    from modules.system_info import license as license_service

    serial = "DBP-AAAA-BBBB-CCCC-DDDD"
    monkeypatch.setattr(license_service, "get_device_serial", lambda: serial)
    assert device_serial_number() == serial


def test_desktop_and_web_serial_share_one_cached_value(monkeypatch, tmp_path):
    """The window, the web payload and activation codes use one serial file."""
    from modules.system_info import license as license_service

    monkeypatch.setattr(license_service, "_SERIAL_PATH", tmp_path / "device_serial.txt")
    monkeypatch.setattr(
        license_service, "_LICENSE_PATH", tmp_path / "system_license.json"
    )
    expected = license_service.get_device_serial()
    assert (tmp_path / "device_serial.txt").read_text().strip() == expected
    assert device_serial_number() == expected
    assert license_service.get_license_info()["device_serial"] == expected


def test_activation_code_is_extracted_from_clipboard_text():
    code = "DBP2.eyJ2IjoyfQ." + "A" * 64
    assert clipboard_activation_code("激活码：\n" + code + "\n请勿外传") == code
    assert clipboard_activation_code(code) == code
    assert clipboard_activation_code("dbp2." + code.split(".", 1)[1]) == code
    assert clipboard_activation_code("普通文本") == ""
    assert clipboard_activation_code("") == ""


def test_activation_code_normalization_removes_wrapping():
    assert normalize_activation_code(" DBP2.abc\n def \r\n") == "DBP2.abcdef"
    assert normalize_activation_code("dbp2.abc") == "DBP2.abc"


def test_desktop_activation_is_visible_to_the_local_license_card(
    installation, monkeypatch
):
    from modules.system_info import license as license_service

    serial = "DBP-AAAA-BBBB-CCCC-DDDD"
    monkeypatch.setattr(
        license_service, "_LICENSE_PATH", installation / "data/system_license.json"
    )
    monkeypatch.setattr(license_service, "get_device_serial", lambda: serial)
    code = license_service.issue_activation_code(
        licensed_to_type="organization",
        licensed_to="示例单位",
        device_serial=serial,
        valid_days=30,
    )

    result = license_service.activate_license(code, actor="desktop")
    assert result["ok"], result
    record = read_local_license(installation)
    assert record["license_id"] == result["license_id"]
    assert record["device_serial"] == serial


def test_local_license_can_be_read_and_removed(installation):
    record = {
        "license_id": "LIC-20261116-ABCDEF12",
        "licensed_to": "示例单位",
        "deployment_org": "信息中心",
        "edition": "企业版",
        "expires_at": "2027-12-31",
    }
    path = installation / "data/system_license.json"
    path.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    (installation / "data/system_license.json.tmp").write_text("{}", encoding="utf-8")

    assert read_local_license(installation)["license_id"] == "LIC-20261116-ABCDEF12"
    assert remove_local_license(installation) is True
    assert not path.exists()
    assert not (installation / "data/system_license.json.tmp").exists()
    assert read_local_license(installation) == {}
    assert remove_local_license(installation) is False


def test_backup_round_trip_and_previous_data(installation, tmp_path):
    backup = LocalBackup(installation)
    archive = tmp_path / "backup.zip"
    backup.export(archive)
    (backup.data / "config.json").write_text("changed")
    (backup.data / ".db_key").write_bytes(b"changed")
    (backup.scopes["custom_rules"] / "test.yaml").write_text("changed")
    before = Mock()
    result = backup.restore(archive, before_apply=before)
    before.assert_called_once()
    assert json.loads((backup.data / "config.json").read_text())["value"] == "original"
    assert (backup.data / ".db_key").read_bytes() == base64.urlsafe_b64encode(b"k" * 32)
    assert (backup.scopes["custom_rules"] / "test.yaml").read_text() == "original rule"
    with sqlite3.connect(backup.data / "accounts.db") as database:
        assert database.execute("SELECT password FROM accounts").fetchone() == (
            "test-original-password",
        )
    previous = Path(result["previous_data"])
    assert (previous / "data/config.json").read_text() == "changed"
    assert (previous / "recovery.json").is_file()
    with zipfile.ZipFile(archive) as contents:
        assert "data/desktop_process.json" not in contents.namelist()


def test_legacy_archive_cooldown_is_validated_but_not_reactivated(installation, tmp_path):
    backup = LocalBackup(installation)
    archive = tmp_path / "old.zip"
    name = "data/gbase8a_connection_backoff/old-endpoint"
    marker = backup.data / "gbase8a_connection_backoff/old-endpoint"
    marker.parent.mkdir()
    marker.write_bytes(b"")
    backup.export(archive)
    with zipfile.ZipFile(archive) as content:
        assert name not in content.namelist()

    def include_legacy_marker(files):
        manifest = json.loads(files["manifest.json"])
        manifest["files"].append({"path": name, "size": 0, "sha256": hashlib.sha256(b"").hexdigest()})
        files["manifest.json"] = json.dumps(manifest).encode()
        files[name] = b""

    rewrite_archive(archive, include_legacy_marker)
    backup.restore(archive)
    assert not marker.exists()
    assert (backup.data / "config.json").is_file()
    assert backup.verify(archive)["verified"] is True


def test_sqlite_wal_snapshot(installation, tmp_path):
    archive = tmp_path / "backup.zip"
    database = sqlite3.connect(installation / "data/accounts.db")
    try:
        database.execute("PRAGMA journal_mode=WAL")
        database.execute("INSERT INTO accounts VALUES ('committed')")
        database.commit()
        database.execute("INSERT INTO accounts VALUES ('uncommitted')")
        LocalBackup(installation).export(archive)
    finally:
        database.close()
    with zipfile.ZipFile(archive) as contents:
        assert not any(name.endswith(("-wal", "-shm")) for name in contents.namelist())
        contents.extract("data/accounts.db", tmp_path / "snapshot")
    with sqlite3.connect(tmp_path / "snapshot/data/accounts.db") as snapshot:
        assert snapshot.execute("SELECT COUNT(*) FROM accounts").fetchone()[0] == 2


@pytest.mark.parametrize(
    "name",
    [
        "data/../escaped",
        "data/CON",
        "data/name:stream",
        "data/name.",
        "data/C:\\escape",
        "/data/outside",
    ],
)
def test_invalid_paths_leave_service_and_data_untouched(installation, tmp_path, name):
    archive = tmp_path / "backup.zip"
    backup = LocalBackup(installation)
    backup.export(archive)

    def change(content):
        manifest = json.loads(content["manifest.json"])
        old = manifest["files"][0]["path"]
        manifest["files"][0]["path"] = name
        content[name] = content.pop(old)
        content["manifest.json"] = json.dumps(manifest)

    rewrite_archive(archive, change)
    stop = Mock()
    with pytest.raises(ValueError):
        backup.restore(archive, before_apply=stop)
    stop.assert_not_called()
    assert (backup.data / "config.json").is_file()


def test_checksum_rejected_before_stopping(installation, tmp_path):
    archive = tmp_path / "backup.zip"
    backup = LocalBackup(installation)
    backup.export(archive)
    rewrite_archive(
        archive,
        lambda content: content.update(
            {"data/config.json": b"x" * len(content["data/config.json"])}
        ),
    )
    stop = Mock()
    with pytest.raises(ValueError, match="校验失败"):
        backup.restore(archive, before_apply=stop)
    stop.assert_not_called()


def test_failed_swap_rolls_back_all_scopes(installation, tmp_path):
    backup = LocalBackup(installation)
    archive = tmp_path / "backup.zip"
    backup.export(archive)
    (backup.data / "config.json").write_text("current")
    rename = Path.rename

    def fail_rules(path, target):
        if ".dbpulse-rule-restore-" in str(path) and path.name == "custom":
            raise OSError("injected failure")
        return rename(path, target)

    with patch.object(Path, "rename", fail_rules), pytest.raises(
        OSError, match="injected"
    ):
        backup.restore(archive)
    assert (backup.data / "config.json").read_text() == "current"
    assert (backup.scopes["custom_rules"] / "test.yaml").is_file()


def test_restore_can_replace_current_corrupt_database(installation, tmp_path):
    backup = LocalBackup(installation)
    archive = tmp_path / "backup.zip"
    backup.export(archive)
    (backup.data / "accounts.db").write_bytes(b"broken")
    result = backup.restore(archive)
    assert (
        Path(result["previous_data"]) / "data/accounts.db"
    ).read_bytes() == b"broken"
    with sqlite3.connect(backup.data / "accounts.db") as database:
        assert database.execute("PRAGMA quick_check").fetchone() == ("ok",)


def test_export_preserves_existing_destination_on_failure(installation, tmp_path):
    destination = tmp_path / "backup.zip"
    destination.write_bytes(b"previous backup")
    with patch(
        "modules.desktop.local_backup._hash", side_effect=OSError("failure")
    ), pytest.raises(OSError):
        LocalBackup(installation).export(destination)
    assert destination.read_bytes() == b"previous backup"


@pytest.mark.parametrize("running", [False, True])
def test_import_restores_previous_running_state(installation, running):
    backend = BackendProcess(installation)
    backend.owned_running = Mock(return_value=running)
    backend.healthy = Mock(return_value=False)
    backend.stop = Mock()
    backend.start = Mock()

    def restore(source, progress, before_apply):
        before_apply()
        return {"files": 1}

    with patch.object(LocalBackup, "restore", side_effect=restore):
        assert backend.import_backup("backup.zip", Mock()) == {"files": 1}
    assert backend.stop.call_count == int(running)
    assert backend.start.call_count == int(running)


def test_external_service_is_not_stopped(installation):
    backend = BackendProcess(installation)
    backend.owned_running = Mock(return_value=False)
    backend.healthy = Mock(return_value=True)
    backend.stop = Mock()

    def restore(source, progress, before_apply):
        before_apply()

    with patch.object(LocalBackup, "restore", side_effect=restore), pytest.raises(
        RuntimeError, match="其他启动方式"
    ):
        backend.import_backup("backup.zip", Mock())
    backend.stop.assert_not_called()


def test_stop_confirms_worker_exit_after_the_backend_is_gone():
    child, backend = Mock(pid=200), Mock(pid=100)
    backend.children.return_value = [child]
    with (
        patch("modules.desktop.offline_update.subprocess.run") as taskkill,
        patch("psutil.wait_procs", return_value=([backend], [child])) as wait,
        pytest.raises(OfflineUpdateError, match="数据库采集子进程仍在运行"),
    ):
        stop_backend_process_tree(backend)
    taskkill.assert_called_once()
    assert taskkill.call_args.args[0] == ["taskkill", "/PID", "100", "/T", "/F"]
    wait.assert_called_once_with([child, backend], timeout=10)


def test_failed_process_shutdown_blocks_restore_and_restart(installation):
    backend = BackendProcess(installation)
    backend.owned_running = Mock(return_value=True)
    backend.stop = Mock(side_effect=RuntimeError("数据库采集子进程仍在运行"))
    backend.start = Mock()

    archive = installation.parent / "restore.zip"
    LocalBackup(installation).export(archive)
    current = installation / "data/config.json"
    current.write_text('{"value": "live"}')
    with pytest.raises(RuntimeError, match="数据库采集子进程仍在运行"):
        backend.import_backup(archive, Mock())
    backend.start.assert_not_called()
    assert json.loads(current.read_text())["value"] == "live"


def test_incomplete_rollback_does_not_restart(installation):
    backend = BackendProcess(installation)
    backend.owned_running = Mock(return_value=True)
    backend.stop = Mock()
    # Model the fixture backend, never probe a developer's running desktop server.
    backend.healthy = Mock(side_effect=lambda: not backend.stop.called)
    backend.start = Mock()

    def restore(source, progress, before_apply):
        before_apply()
        raise RecoveryRequired("failure")

    with patch.object(LocalBackup, "restore", side_effect=restore), pytest.raises(
        RecoveryRequired
    ):
        backend.import_backup("backup.zip", Mock())
    backend.stop.assert_called_once_with()
    backend.healthy.assert_called_once_with()
    backend.start.assert_not_called()


def test_logs_append_utf8_rotation_and_missing(tmp_path):
    path = tmp_path / "server.log"
    reader = LogOutput(path)
    assert reader.read() == ""
    text = "中文启动日志\n".encode()
    path.write_bytes(text[:2])
    assert reader.read() == ""
    with path.open("ab") as output:
        output.write(text[2:])
    assert reader.read() == "中文启动日志\n"
    assert reader.read() == ""
    path.rename(tmp_path / "old.log")
    path.write_bytes(b"\x1b[32mready\x1b[0m\r\n")
    assert reader.read() == "[日志已切换]\nready\n"
    path.write_bytes(b"x")
    assert reader.read() == "[日志已切换]\nx"


def test_logs_start_with_bounded_recent_output(tmp_path):
    path = tmp_path / "server.log"
    path.write_bytes(b"old line\n" * 100 + b"last line\n")
    reader = LogOutput(path, chunk_size=40)
    output = reader.read()
    assert len(output) <= 40
    assert output.endswith("last line\n")


def test_encrypted_datasource_password_survives_restore(installation, tmp_path):
    from cryptography.fernet import Fernet

    backup = LocalBackup(installation)
    key = (backup.data / ".db_key").read_bytes()
    secret = b"fixture-database-password"
    with sqlite3.connect(backup.data / "instances.db") as database:
        database.execute("CREATE TABLE instances (password TEXT)")
        database.execute(
            "INSERT INTO instances VALUES (?)", (Fernet(key).encrypt(secret).decode(),)
        )
    archive = tmp_path / "backup.zip"
    backup.export(archive)
    (backup.data / ".db_key").write_bytes(Fernet.generate_key())
    backup.restore(archive)
    with sqlite3.connect(backup.data / "instances.db") as database:
        token = database.execute("SELECT password FROM instances").fetchone()[0]
    assert (
        Fernet((backup.data / ".db_key").read_bytes()).decrypt(token.encode()) == secret
    )


def test_bad_key_is_rejected_before_service_stop(installation, tmp_path):
    backup = LocalBackup(installation)
    (backup.data / ".db_key").write_bytes(b"invalid")
    archive = tmp_path / "backup.zip"
    backup.export(archive)
    stop = Mock()
    with pytest.raises(ValueError, match="加密密钥"):
        backup.restore(archive, before_apply=stop)
    stop.assert_not_called()


def test_rollback_failure_preserves_previous_data_for_recovery(installation, tmp_path):
    backup = LocalBackup(installation)
    archive = tmp_path / "backup.zip"
    backup.export(archive)
    (backup.data / "config.json").write_text("current")
    rename = Path.rename

    def fail_swap_and_rollback(path, target):
        if (".dbpulse-rule-restore-" in str(path) and path.name == "custom") or (
            path.name == "data" and path.parent.name.startswith("before-import-")
        ):
            raise OSError("injected failure")
        return rename(path, target)

    with patch.object(Path, "rename", fail_swap_and_rollback), pytest.raises(
        RecoveryRequired
    ):
        backup.restore(archive)
    copies = list((installation / "backups").glob("before-import-*/data/config.json"))
    assert len(copies) == 1
    assert copies[0].read_text() == "current"


def test_backup_verification_checks_encrypted_key_match(installation, tmp_path):
    from cryptography.fernet import Fernet
    from modules.desktop.maintenance import Maintenance

    key = (installation / "data/.db_key").read_bytes()
    with sqlite3.connect(installation / "data/instances.db") as database:
        database.execute("CREATE TABLE instances (password TEXT)")
        database.execute(
            "INSERT INTO instances VALUES (?)",
            (base64.b64encode(Fernet(key).encrypt(b"fixture-password")).decode(),),
        )
    archive = tmp_path / "backup.zip"
    LocalBackup(installation).export(archive)
    maintenance = Maintenance(installation)
    assert maintenance.verification(archive)["verified"]
    assert maintenance.state["last_verified"]
    (installation / "data/.db_key").write_bytes(Fernet.generate_key())
    LocalBackup(installation).export(archive)
    with pytest.raises(ValueError, match="密钥不匹配"):
        LocalBackup(installation).verify(archive)


def test_automatic_backup_retention_and_persisted_schedule(installation):
    from datetime import datetime, timezone
    from modules.desktop.maintenance import Maintenance

    maintenance = Maintenance(installation)
    maintenance.save(
        {
            "automatic_backup": True,
            "retention": 1,
            "backup_frequency": "daily",
            "backup_time": "02:00",
        }
    )
    assert maintenance.due(datetime(2026, 11, 12, 3, tzinfo=timezone.utc))
    first = Path(maintenance.automatic_backup())
    second = Path(maintenance.automatic_backup())
    assert second.is_file()
    assert not first.exists()
    restored = Maintenance(installation)
    assert restored.settings["retention"] == 1
    assert restored.state["last_success"]
    assert restored.state["history"][0]["verified"]
    assert not restored.due(datetime.fromisoformat(restored.state["last_success"]))


def test_automatic_backup_failure_preserves_previous_copy(installation):
    from modules.desktop.maintenance import Maintenance

    maintenance = Maintenance(installation)
    previous = Path(maintenance.automatic_backup())
    with patch.object(
        LocalBackup, "verify", side_effect=ValueError("fixture validation failure")
    ), pytest.raises(ValueError):
        maintenance.automatic_backup()
    assert previous.is_file()
    assert maintenance.state["last_error"] == "fixture validation failure"


def test_weekly_backup_only_due_after_scheduled_monday(installation):
    from datetime import datetime, timezone
    from modules.desktop.maintenance import Maintenance

    maintenance = Maintenance(installation)
    maintenance.save(
        {"automatic_backup": True, "backup_frequency": "weekly", "backup_time": "02:00"}
    )
    maintenance.state["last_success"] = "2026-11-09T03:00:00+00:00"
    assert not maintenance.due(datetime(2026, 11, 15, 23, tzinfo=timezone.utc))
    assert not maintenance.due(datetime(2026, 11, 16, 1, tzinfo=timezone.utc))
    assert maintenance.due(datetime(2026, 11, 16, 3, tzinfo=timezone.utc))


def test_crash_recovery_stops_at_limit_and_respects_user_stop():
    from modules.desktop.maintenance import CrashRecovery, DEFAULTS

    settings = {
        **DEFAULTS,
        "restart_enabled": True,
        "restart_limit": 2,
        "restart_delay": 5,
    }
    recovery = CrashRecovery()
    recovery.intentional(True)
    assert "异常停止" in recovery.observe(False, False, settings, now=10)
    assert recovery.observe(False, False, settings, now=14) == ""
    assert recovery.observe(False, False, settings, now=15) == "restart"
    assert recovery.observe(False, False, settings, now=20) == "restart"
    assert "次数限制" in recovery.observe(False, False, settings, now=25)
    assert recovery.observe(False, False, settings, now=30) == ""
    recovery.intentional(False)
    assert recovery.observe(False, False, settings, now=40) == ""


def test_crash_recovery_can_reset_after_stable_running():
    from modules.desktop.maintenance import CrashRecovery, DEFAULTS

    recovery = CrashRecovery()
    recovery.intentional(True)
    recovery.attempts = 2
    recovery.observe(True, True, DEFAULTS, now=10)
    recovery.observe(True, True, DEFAULTS, now=311)
    assert recovery.attempts == 0


def test_crash_recovery_waits_again_after_successful_restart():
    from modules.desktop.maintenance import CrashRecovery, DEFAULTS

    recovery = CrashRecovery()
    recovery.intentional(True)
    settings = {**DEFAULTS, "restart_enabled": True, "restart_delay": 5}
    recovery.observe(False, False, settings, now=10)
    assert recovery.observe(False, False, settings, now=15) == "restart"
    recovery.observe(True, True, settings, now=20)
    assert "准备自动重启" in recovery.observe(False, False, settings, now=30)
    assert recovery.observe(False, False, settings, now=34) == ""
    assert recovery.observe(False, False, settings, now=35) == "restart"


def test_business_groups_backup_validates_its_encryption_key(installation, tmp_path):
    from cryptography.fernet import Fernet

    key = (installation / "data/.db_key").read_bytes()
    with sqlite3.connect(installation / "data/operations.db") as database:
        database.execute("CREATE TABLE operations_groups (payload BLOB)")
        database.execute(
            "INSERT INTO operations_groups VALUES (?)",
            (Fernet(key).encrypt(b'{"name":"fixture business group"}'),),
        )
    backup = LocalBackup(installation)
    archive = tmp_path / "groups.zip"
    backup.export(archive)
    assert backup.verify(archive)["verified"]
    (installation / "data/.db_key").write_bytes(Fernet.generate_key())
    backup.export(archive)
    with pytest.raises(ValueError, match="密钥不匹配"):
        backup.verify(archive)


def test_legacy_backup_manifest_without_version_and_scopes_restores(
    installation, tmp_path
):
    """v1.0.x 早期清单缺 version/scopes 时，按文件清单兼容恢复。"""
    backup = LocalBackup(installation)
    archive = tmp_path / "legacy-backup.zip"
    backup.export(archive)

    def change(content):
        manifest = json.loads(content["manifest.json"])
        manifest.pop("version", None)
        manifest.pop("scopes", None)
        content["manifest.json"] = json.dumps(manifest).encode()

    rewrite_archive(archive, change)
    (backup.data / "config.json").write_text("changed")
    backup.restore(archive)
    assert json.loads((backup.data / "config.json").read_text())["value"] == "original"


def test_legacy_data_only_backup_preserves_current_rule_files(installation, tmp_path):
    """旧版只备份 data 时，不应把当前自定义规则当作“缺失”删掉。"""
    backup = LocalBackup(installation)
    archive = tmp_path / "legacy-data-only.zip"
    backup.export(archive)

    def change(content):
        manifest = json.loads(content["manifest.json"])
        manifest.pop("version", None)
        manifest["scopes"] = ["data"]
        manifest["files"] = [
            item for item in manifest["files"] if item["path"].startswith("data/")
        ]
        for name in list(content):
            if name.startswith(("custom_rules/", "rule_overrides/")):
                del content[name]
        content["manifest.json"] = json.dumps(manifest).encode()

    rewrite_archive(archive, change)
    (backup.scopes["custom_rules"] / "test.yaml").write_text("current rule")
    backup.restore(archive)
    assert (backup.scopes["custom_rules"] / "test.yaml").read_text() == "current rule"


def test_backup_from_newer_version_is_rejected_before_stopping(installation, tmp_path):
    backup = LocalBackup(installation)
    archive = tmp_path / "newer-backup.zip"
    backup.export(archive)

    def change(content):
        manifest = json.loads(content["manifest.json"])
        manifest["version"] = 2
        content["manifest.json"] = json.dumps(manifest).encode()

    rewrite_archive(archive, change)
    stop = Mock()
    with pytest.raises(ValueError, match="更高版本"):
        backup.restore(archive, before_apply=stop)
    stop.assert_not_called()


def test_restore_accepts_legacy_sqlite_schema_then_current_app_migrates(
    installation, tmp_path, monkeypatch
):
    """低版本备份里的旧 instances.db 结构应能导入，并由当前版本补齐列。"""
    legacy_root = tmp_path / "legacy-app"
    data = legacy_root / "data"
    data.mkdir(parents=True)
    (data / ".db_key").write_bytes(base64.urlsafe_b64encode(b"k" * 32))
    with sqlite3.connect(data / "instances.db") as database:
        database.execute(
            "CREATE TABLE instances (id TEXT PRIMARY KEY, name TEXT NOT NULL, "
            "db_type TEXT NOT NULL, host TEXT NOT NULL, port INTEGER NOT NULL, "
            '"user" TEXT NOT NULL, password TEXT DEFAULT \'\', '
            '"database" TEXT DEFAULT \'\', service_name TEXT DEFAULT \'\', '
            "tags TEXT DEFAULT '[]', \"group\" TEXT DEFAULT 'default', "
            "enabled INTEGER DEFAULT 1, created_at TEXT DEFAULT '', "
            "updated_at TEXT DEFAULT '')"
        )
        database.execute(
            "INSERT INTO instances VALUES('legacy','旧库','sqlserver_jdbc','127.0.0.1',"
            "1433,'root','','db','','[]','default',1,'2020-01-01','2020-01-01')"
        )
    archive = tmp_path / "legacy-schema.zip"
    LocalBackup(legacy_root).export(archive)

    LocalBackup(installation).restore(archive)
    from modules.core import paths

    restored_data = installation / "data"
    monkeypatch.setattr(paths, "DB_KEY_PATH", restored_data / ".db_key")
    from modules.pro.instance_manager import InstanceManager

    manager = InstanceManager(str(restored_data))
    assert manager.get_instance("legacy")["name"] == "旧库"
    assert manager.get_instance("legacy")["connection_mode"] == "jdbc"
    with sqlite3.connect(restored_data / "instances.db") as database:
        columns = {
            row[1] for row in database.execute("PRAGMA table_info(instances)")
        }
    assert {"jdbc_url", "ssh_tunnel", "driver_version"} <= columns


@pytest.mark.parametrize(
    ("problem", "message"),
    [
        ("invalid_json", "任务文件不是有效的 JSON"),
        ("key_missing", "任务凭据的配套加密密钥"),
        ("key_mismatch", "任务凭据与密钥不匹配"),
    ],
)
def test_backup_checks_scheduled_inspections_before_touching_target(
    installation, tmp_path, problem, message
):
    from cryptography.fernet import Fernet

    source = tmp_path / "source"
    data = source / "data"
    data.mkdir(parents=True)
    key = Fernet.generate_key()
    encrypted = base64.b64encode(Fernet(key).encrypt(b"fixture-password")).decode()
    jobs = [{
        "id": "direct-job",
        "enabled": False,
        "cron": {"hour": "9"},
        "db_info": {"db_type": "pg", "password": "enc:v1:" + encrypted},
    }]
    (data / "scheduler_jobs.json").write_text(
        "{" if problem == "invalid_json" else json.dumps(jobs), encoding="utf-8"
    )
    if problem != "key_missing":
        (data / ".db_key").write_bytes(Fernet.generate_key() if problem == "key_mismatch" else key)
    archive = tmp_path / "scheduled-inspections.zip"
    LocalBackup(source).export(archive)

    backup = LocalBackup(installation)
    before_apply = Mock()
    with pytest.raises(ValueError, match=message):
        backup.verify(archive)
    with pytest.raises(ValueError, match=message):
        backup.restore(archive, before_apply=before_apply)
    before_apply.assert_not_called()
    assert (backup.data / "config.json").read_text() == '{"value": "original"}'
