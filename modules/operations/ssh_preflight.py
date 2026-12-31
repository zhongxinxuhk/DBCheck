# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

"""台账草稿的只读 SSH 检查。只返回固定诊断和数值，不保存草稿或快照。"""

from contextlib import ExitStack, closing
import math
import socket

from modules.inspection.sql_safety import DatabaseSessionDeferred, inspection_lease
from modules.pro.metrics_collector import SSHHostSampler, _SSH_GLOBAL_SEM, _get_ssh_host_lock
from modules.ssh import build_ssh_client, host_connect_kwargs


def _port(value):
    if isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= 65535:
        return value
    raise ValueError("端口应为 1 到 65535 的整数")


def _text(data, key):
    value = data.get(key, "")
    if not isinstance(value, str) or "\x00" in value:
        raise ValueError("请核对 SSH 和数据库地址字段的格式")
    return value.strip()


def _tunnel(client, data):
    import paramiko

    host = _text(data, "host")
    if not host:
        return False, "请在上方填写数据库主机地址。"
    try:
        port = _port(data.get("port"))
    except ValueError:
        return False, "请在上方填写有效的数据库端口。"
    kind = _text(data, "db_type")
    try:
        target = dict(host=host, port=port, db_type=kind, ssh_tunnel=True,
                      ssh_host=_text(data, "ssh_host"))
        with inspection_lease(target, kind, wait=0):
            channel = client.get_transport().open_channel(
                "direct-tcpip", (host, port), ("127.0.0.1", 0), timeout=6)
            if channel is None:
                return False, "未能建立转发通道，请检查 SSH 转发策略。"
            with closing(channel):
                return True, "经 SSH 可达数据库端口。数据库账号请用上方“测试连接”验证。"
    except DatabaseSessionDeferred:
        return False, "数据库连接额度暂不可用，请稍后重试。"
    except paramiko.ChannelException as exc:
        if exc.code == 1:
            return False, "SSH 服务拒绝端口转发，请核对转发策略和账号权限。"
    except Exception:
        pass
    return False, "跳板机无法连接数据库端口，请检查目标地址、监听和防火墙。"


def _sample(client):
    from modules.monitor.screen_metrics import _screen_host_error

    try:
        sample = SSHHostSampler().sample_ssh_host(client)
    except TimeoutError:
        return False, "命令超时，请检查远端负载和登录脚本。"
    except Exception:
        return False, "命令通道失败，请检查账号能否执行非交互命令。"
    source = sample.get("host_collector_source")
    if source not in ("shell", "powershell"):
        return False, _screen_host_error(sample.get("host_error"))
    platform = "Windows · PowerShell" if source == "powershell" else "Linux · Shell"
    metrics = []
    missing = []
    for key, label in (("host_cpu", "CPU"), ("host_mem", "内存"), ("host_swap_pct", "交换空间")):
        value = sample.get(key)
        if type(value) in (int, float) and 0 <= value <= 100 and math.isfinite(value):
            metrics.append(f"{label} {value:g}%")
        else:
            missing.append(label)
    if source == "powershell":
        disk = sample.get("host_disk_max_pct")
        if type(disk) in (int, float) and 0 <= disk <= 100:
            metrics.append(f"固定盘最高使用率 {disk:g}%")
        else:
            missing.append("固定盘容量")
        for key, label in (("host_disk_read_mb_s", "读"), ("host_disk_write_mb_s", "写")):
            speed = sample.get(key)
            if type(speed) in (int, float) and 0 <= speed < 1e12:
                metrics.append(f"{label} {speed:g} MiB/s")
    if not metrics:
        return False, platform + " 未返回有效指标，请检查系统读取权限。"
    detail = platform + "  ·  " + "  ·  ".join(metrics)
    if source == "powershell":
        if sample.get("host_wmi_available") is False:
            detail += "。WMI 不可用，已使用 Windows 内置接口"
        if ("host_disk_read_bytes" not in sample and "host_disk_read_mb_s" not in sample
                and "host_disk_write_mb_s" not in sample):
            detail += "。磁盘读写速率不可用，请检查性能计数器读取权限"
        if "交换空间" in missing:
            missing.remove("交换空间")
            detail += "。分页文件使用率不可用"
        if missing:
            return False, detail + "。未读取到" + "、".join(missing) + "，请检查系统读取权限及 PowerShell、CIM/WMI 策略。"
    if missing:
        return False, detail + "。未读取到" + "、".join(missing) + "，请检查 /proc 读取权限。"
    return True, detail


def check_ssh(data):
    import paramiko

    host, user = _text(data, "ssh_host"), _text(data, "ssh_user")
    if not host or not user:
        raise ValueError("请填写 SSH 主机和登录账号")
    port = _port(data.get("ssh_port"))
    key = _text(data, "ssh_key_file")
    password = data.get("ssh_key_password" if key else "ssh_password", "")
    if not isinstance(password, str) or (not key and not password):
        raise ValueError("请填写 SSH 登录密码或选择私钥")
    collect = data.get("ssh_enabled") is True
    tunnel = data.get("ssh_tunnel") is True
    if not (collect or tunnel):
        raise ValueError("请勾选主机采集或数据库隧道")

    steps = []

    def add(stage, passed, message):
        steps.append(dict(stage=stage, passed=passed, message=message))

    with ExitStack() as stack:
        for slot in (_SSH_GLOBAL_SEM, _get_ssh_host_lock(host)):
            if not slot.acquire(timeout=2):
                add("采集额度", False, "当前 SSH 采集繁忙，请稍后重试。")
                return steps
            stack.callback(slot.release)
        try:
            kwargs = host_connect_kwargs(host, port, user, None if key else password,
                                         key, password if key else None)
            client = stack.enter_context(closing(build_ssh_client()))
            sock = stack.enter_context(closing(socket.create_connection((host, port), timeout=6)))
        except socket.gaierror:
            add("SSH 端口", False, "无法解析主机名，请检查内网 DNS 或填写 IP。")
            return steps
        except ConnectionRefusedError:
            add("SSH 端口", False, "连接被拒绝，请确认 sshd 已启动并监听此端口。")
            return steps
        except Exception:
            add("SSH 端口", False, "无法连接，请检查地址、端口、内网路由和防火墙。")
            return steps
        add("SSH 端口", True, "网络可达")
        try:
            client.connect(sock=sock, **kwargs)
        except paramiko.BadHostKeyException:
            add("SSH 握手", False, "主机密钥不匹配，请联系管理员核实指纹。")
        except paramiko.AuthenticationException:
            add("SSH 登录", False, "认证失败，请检查账号、凭据和允许的认证方式。")
        except (FileNotFoundError, PermissionError, paramiko.PasswordRequiredException):
            add("SSH 私钥", False, "请核对服务端私钥路径、文件权限和私钥口令。")
        except Exception:
            add("SSH 握手与登录", False, "请核实端口提供 SSH 服务、算法兼容性及私钥格式。")
        else:
            add("SSH 登录", True, "私钥认证成功" if key else "密码认证成功")
            if tunnel:
                add("数据库隧道", *_tunnel(client, data))
            if collect:
                add("主机采集", *_sample(client))
        return steps
