# -*- coding: utf-8 -*-
# SPDX-License-Identifier: Apache-2.0
# Copyright 2025-2026 fiyo (Jack Ge) <sdfiyon@gmail.com>
# Author: fiyo (Jack Ge) - https://github.com/fiyo/DBCheck

"""
通用数据库巡检引擎
所有数据库类型的巡检模块都应继承此类！

架构：
1. BaseInspectionEngine - 包含所有通用逻辑（数据采集、风险分析、报告生成）
2. 子类只需实现：
   - connect(self): 连接数据库，返回 (ok: bool, version: str)
   - get_template_id(self): 返回 inspection_template 表的 template_id

通用引擎自动完成：
- 调用 connect() 连接数据库
- 调用 collect_data() 采集数据
- 调用 generate_report() 生成报告
"""

# SPDX-License-Identifier: Apache-2.0
# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# Author: sec.hn.cn  (X.U zx) - https://github.com/zhongxinxuhk/DBCheck

from modules.core.paths import PROJECT_ROOT
from modules.inspection.dal import InspectionTemplateUnavailableError, require_template_db
import os
import sys
import sqlite3
import traceback
import time
import re
from collections.abc import Mapping
from datetime import datetime
from modules.core import paths
from modules.core import local_secrets
# docx 相关导入改为延迟导入（在 generate_report 相关方法中导入）
# from docx import Document
# from docx.shared import Pt, RGBColor, Inches, Cm
# from docx.enum.text import WD_ALIGN_PARAGRAPH
# from docx.enum.table import WD_TABLE_ALIGNMENT
# from docx.oxml.ns import qn
# from docx.oxml import parse_xml

import modules.config as configparser
import importlib
import io
import json
import platform
import getpass

try:
    import psutil
except ImportError:
    psutil = None

try:
    import paramiko
except ImportError:
    paramiko = None

# ── 巡检「章节可选」共享过滤 helper（逻辑单点）────────────────────────────
from modules.inspection.chapter_filter import build_chapter_filter_sql

# ── 健康检查评分阈值 ─────────────────────────────
HEALTH_THRESHOLD = {'excellent': 90, 'good': 75, 'fair': 60, 'poor': 0}


def normalize_query_status(raw):
    """Return ``{query_key: state_dict}`` for report rendering.

    Query names can legitimately contain words such as ``password`` (for
    example ``H29_password_policy``).  The generic secret-key redactor masks
    the value of such a key, which would otherwise turn the whole status dict
    into the string ``'[REDACTED]'`` and make the report's ``dict(state)``
    call fail.  Status entries are metadata, so keep their structure and let
    the caller redact only their contents.
    """
    if not isinstance(raw, Mapping):
        return {}
    normalized = {}
    for key, state in raw.items():
        if isinstance(state, Mapping):
            normalized[str(key)] = dict(state)
        elif isinstance(state, str):
            normalized[str(key)] = {'status': state}
        elif (isinstance(state, (list, tuple)) and len(state) == 1
              and isinstance(state[0], Mapping)):
            normalized[str(key)] = dict(state[0])
        else:
            normalized[str(key)] = {}
    return normalized

# ── 磁盘采集时忽略的外接 ISO / Media 挂载点前缀 ─────────────────────────────────
IGNORE_MOUNTS = {'/mnt/iso', '/media', '/run/media', '/iso', '/cdrom'}


# ============================================================
# 远程系统信息收集器
# ============================================================
class RemoteSystemInfoCollector:
    """远程系统信息收集器 - 通过SSH连接获取远程主机信息"""
    
    def __init__(self, host, port=22, username='root', password=None, key_file=None, enable_ebpf=False):
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.key_file = key_file
        self.enable_ebpf = bool(enable_ebpf)
        self.ssh_client = None
        self._ebpf_src = None
    
    def connect(self):
        if paramiko is None:
            print("[WARN] paramiko 未安装，无法使用 SSH 功能")
            return False
        try:
            # 未知主机密钥只告警不拒绝：RejectPolicy 会让「首次接入的服务器」
            # （known_hosts 无条目）直接失败，巡检工具面对的多是此类环境。
            from modules.ssh import build_ssh_client
            self.ssh_client = build_ssh_client()
            self.ssh_client.connect(
                hostname=self.host, port=self.port,
                username=self.username, password=self.password,
                timeout=10, look_for_keys=False, allow_agent=False,
                disabled_algorithms={'pubkeys': ['ssh-rsa']}
            )
            return True
        except Exception as e:
            print(f"SSH 连接失败 ({self.host}:{self.port}): {e}")
            return False
    
    def disconnect(self):
        if self.ssh_client:
            try: self.ssh_client.close()
            except Exception: pass
    
    def _run(self, cmd):
        stdin, stdout, stderr = self.ssh_client.exec_command(cmd, timeout=20)
        return stdout.read().decode('utf-8', errors='ignore'), stderr.read().decode('utf-8', errors='ignore')

    def _ebpf_script_src(self):
        """读取专业版 eBPF 远端采集脚本源码（缓存），用于 SSH 内联执行。"""
        if self._ebpf_src is None:
            p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                             'pro', 'remote_host_collector.py')
            try:
                with open(p, 'r', encoding='utf-8') as f:
                    self._ebpf_src = f.read()
            except Exception:
                self._ebpf_src = ''
        return self._ebpf_src

    def _run_ebpf(self, window=0.5, max_time=8.0):
        """经 SSH 在目标机内联执行 eBPF 采集脚本（--ebpf-only），返回内核级指标 dict。

        仅当目标机具备 Python3 + bcc + root 时生效；任一环节失败/超时/无 Python/bcc
        均返回空字典并安全降级（绝不影响基础 Shell(/proc) 指标）。脚本整份经 stdin 喂给
        远端解释器，避免目标机落地文件；远端有硬超时看门狗，不会因 eBPF 卡死挂起 SSH。
        """
        if not self.ssh_client:
            return {}
        src = self._ebpf_script_src()
        if not src:
            return {}
        bootstrap = (
            "PYBIN=$(command -v python3 2>/dev/null || command -v python 2>/dev/null || true); "
            "if [ -n \"$PYBIN\" ]; then "
            "  \"$PYBIN\" - --window " + str(window) + " --max-time " + str(max_time) + " --ebpf-only; "
            "else "
            "  echo 'DBCheck_EBPF_NO_PYTHON'; exit 0; "
            "fi"
        )
        try:
            stdin, stdout, stderr = self.ssh_client.exec_command(bootstrap, timeout=20)
            try:
                stdin.write(src)
            except Exception:
                pass
            try:
                stdin.channel.shutdown_write()
            except Exception:
                pass
            raw = b''
            ch = stdout.channel
            try:
                ch.settimeout(12)
            except Exception:
                pass
            try:
                while True:
                    chunk = ch.recv(4096)
                    if not chunk:
                        break
                    raw += chunk
            except Exception:
                pass
            text = raw.decode('utf-8', errors='ignore').strip()
            if not text or text == 'DBCheck_EBPF_NO_PYTHON':
                return {}
            # 取首个以 '{' 开头的 JSON 行（远端可能混出其他诊断行）
            first_line = ''
            for _ln in text.splitlines():
                _ln = _ln.strip()
                if _ln.startswith('{'):
                    first_line = _ln
                    break
            if not first_line:
                return {}
            import json
            data = json.loads(first_line)
            if not isinstance(data, dict):
                return {}
            ebpf_keys = ('host_disk_latency_us_p50', 'host_disk_latency_us_p95',
                         'host_disk_latency_us_p99', 'host_disk_iops',
                         'host_disk_top_io_procs', 'host_cpu_top_procs')
            return {k: data[k] for k in ebpf_keys if k in data}
        except Exception as e:
            print(f"[inspect] eBPF 采集跳过 {self.host}: {e}")
            return {}

    def get_cpu_info(self):
        out, _ = self._run("cat /proc/cpuinfo | grep 'model name' | head -1 && top -bn1 | grep 'Cpu' | awk '{print $2}'")
        info = {'Model name': '', 'usage_percent': 0.0}
        lines = out.strip().split('\n')
        if lines:
            info['Model name'] = lines[0].replace('model name', '').strip()
        if len(lines) > 1:
            try: info['usage_percent'] = float(lines[1].replace('%us',''))
            except: pass
        return info
    
    def get_memory_info(self):
        out, _ = self._run("free -m | grep Mem")
        info = {'total_mb': 0, 'used_mb': 0, 'usage_percent': 0.0}
        try:
            parts = out.strip().split()
            if len(parts) >= 3:
                info['total_mb'] = float(parts[1])
                info['used_mb'] = float(parts[2])
                if info['total_mb'] > 0:
                    info['usage_percent'] = round(info['used_mb'] / info['total_mb'] * 100, 1)
        except Exception: pass
        return info
    
    def get_disk_info(self):
        out, _ = self._run("df -h | grep -vE 'tmpfs|udev|overlay|mnt/iso|/iso|/media/|/run/media/|/cdrom|Filesystem'")
        disks = {}
        for line in out.split('\n')[1:]:
            parts = line.split()
            if len(parts) >= 6:
                device, size, used, avail, use_pct, mountpoint = parts[0], parts[1], parts[2], parts[3], parts[4], parts[5]
                try:
                    total_gb = float(size.replace('G','').replace('M',''))
                    used_gb = float(used.replace('G','').replace('M',''))
                    free_gb = float(avail.replace('G','').replace('M',''))
                    usage = float(use_pct.replace('%',''))
                    if 'M' in avail:
                        free_gb /= 1024; used_gb /= 1024; total_gb /= 1024
                    disks[mountpoint] = {
                        'device': device, 'mountpoint': mountpoint,
                        'total_gb': round(total_gb, 2), 'used_gb': round(used_gb, 2),
                        'free_gb': round(free_gb, 2), 'usage_percent': usage,
                        'fstype': 'unknown'
                    }
                except (ValueError, IndexError): continue
        return disks
    
    def get_system_info(self):
        import re
        boot_out, _ = self._run("uptime -s")
        platform_out, _ = self._run("uname -sr")
        os_release_out, _ = self._run("cat /etc/os-release 2>/dev/null || uname -a")
        # 从 /etc/os-release 解析 PRETTY_NAME（如 "CentOS Linux 7.9.2009"）
        platform_text = '未知'
        if os_release_out:
            m = re.search(r'PRETTY_NAME="([^"]+)"', os_release_out)
            if m:
                platform_text = m.group(1)
            elif os_release_out.strip():
                # fallback：使用 uname -a 前3个字段
                parts = os_release_out.strip().split(maxsplit=3)
                platform_text = ' '.join(parts[:3]) if len(parts) >= 3 else os_release_out.strip()
        host_model_out, _ = self._run(
            "cat /sys/devices/virtual/dmi/id/product_name 2>/dev/null "
            "|| dmidecode -s system-product-name 2>/dev/null")
        info = {
            'platform': platform_out.strip() if platform_out.strip() else 'Linux',
            'platform_text': platform_text,
            # 核心属性表「OS 版本」直接取发行版 PRETTY_NAME
            'os_version': platform_text,
            'host_model': host_model_out.strip() if host_model_out.strip() else '未知',
            'boot_time': boot_out.strip() if boot_out.strip() else '未知',
            'cpu': self.get_cpu_info(),
            'memory': self.get_memory_info(),
            'disk': self.get_disk_info(),
            'host_collector_source': 'shell'
        }
        # eBPF 内核级指标（可选）：仅当启用且目标机具备 Python3 + bcc + root 时叠加。
        # 任一环节失败 / 无 Python / 无 bcc 均安全降级为 None，不影响上面的基础 Shell(/proc) 指标；
        # 报告据此渲染「内核级 eBPF 指标：不可用」，而非凭空缺失。
        info['ebpf_enabled'] = bool(self.enable_ebpf)
        info['ebpf'] = None
        if self.enable_ebpf:
            try:
                em = self._run_ebpf()
                if em:
                    info['ebpf'] = em
                    info['host_collector_source'] = 'ebpf'
            except Exception:
                pass
        return info


# ============================================================
# 本地系统信息收集器
# ============================================================
class LocalSystemInfoCollector:
    """本地系统信息收集器"""
    
    def __init__(self):
        """初始化本地系统信息收集器。"""
        
    def get_cpu_info(self):
        info = {'Model name': '', 'usage_percent': 0.0}
        try:
            import platform as _pf
            info['Model name'] = f"{_pf.processor()} ({_pf.machine()})"
            if psutil:
                info['usage_percent'] = round(psutil.cpu_percent(interval=1), 1)
        except Exception: pass
        return info
    
    def get_memory_info(self):
        info = {'total_mb': 0, 'used_mb': 0, 'usage_percent': 0.0}
        try:
            if psutil:
                mem = psutil.virtual_memory()
                info['total_mb'] = round(mem.total / 1024 / 1024, 2)
                info['used_mb'] = round(mem.used / 1024 / 1024, 2)
                info['usage_percent'] = round(mem.percent, 1)
        except Exception: pass
        return info
    
    def get_disk_info(self):
        disks = {}
        try:
            if psutil:
                for part in psutil.disk_partitions():
                    try:
                        usage = psutil.disk_usage(part.mountpoint)
                        if part.mountpoint in IGNORE_MOUNTS:
                            continue
                        disks[part.mountpoint] = {
                            'device': part.device,
                            'mountpoint': part.mountpoint,
                            'fstype': part.fstype,
                            'total_gb': round(usage.total / 1024**3, 2),
                            'used_gb': round(usage.used / 1024**3, 2),
                            'free_gb': round(usage.free / 1024**3, 2),
                            'usage_percent': round(usage.percent, 1),
                        }
                    except (PermissionError, OSError): continue
        except Exception: pass
        return disks
    
    def get_system_info(self):
        import platform as _pf
        boot_time = ''
        try: 
            if psutil:
                boot_time = datetime.fromtimestamp(psutil.boot_time()).strftime('%Y-%m-%d %H:%M:%S')
        except: pass
        host_model = ''
        try:
            for _p in ('/sys/devices/virtual/dmi/id/product_name',
                       '/sys/firmware/devicetree/base/model'):
                try:
                    with open(_p, encoding='utf-8', errors='ignore') as _fh:
                        host_model = _fh.read().strip().strip('\x00')
                except OSError:
                    continue
                if host_model:
                    break
        except Exception:
            host_model = ''
        return {
            'platform': f"{_pf.system()} {_pf.release()} {_pf.machine()}",
            'platform_text': f"{_pf.system()} {_pf.release()} ({_pf.machine()})",
            'os_version': _pf.platform(),
            'host_model': host_model or '未知',
            'boot_time': boot_time,
            'cpu': self.get_cpu_info(),
            'memory': self.get_memory_info(),
            'disk': self.get_disk_info()
        }


def get_host_disk_usage():
    """获取本地磁盘使用情况（Windows 兼容）"""
    disks = []
    try:
        if psutil:
            for part in psutil.disk_partitions():
                if part.mountpoint in IGNORE_MOUNTS: continue
                try:
                    usage = psutil.disk_usage(part.mountpoint)
                    disks.append({
                        'device': part.device, 'mountpoint': part.mountpoint,
                        'fstype': part.fstype,
                        'total_gb': round(usage.total / 1024**3, 2),
                        'used_gb': round(usage.used / 1024**3, 2),
                        'free_gb': round(usage.free / 1024**3, 2),
                        'usage_percent': round(usage.percent, 1),
                    })
                except (PermissionError, OSError): continue
    except Exception: pass
    return disks


# ============================================================
# 系统资源章节渲染（单一真源，供各库型 _append_chapters 调用）
# ============================================================
def render_system_resource_chapter(doc, context, lang, chapter_prefix=''):
    """在 doc 末尾追加「系统资源（CPU / 内存 / 硬盘）」章节与 4 张表。

    单一真源：被 BaseInspectionEngine._append_chapters 与 oracle_jdbc 自有
    _append_chapters 调用，禁止两处各写一份（避免漂移）。
    所有展示字符串均走 i18n._t(key, default=...)，任意语言缺键都不崩溃。

    Args:
        doc: python-docx Document 对象（已加载报告）。
        context: 巡检上下文 dict，需含 'system_info'。
        lang: 语言代码（'zh' 等）。
        chapter_prefix: 章节号前缀，如 "第N章" / "Chapter N:"（可空）。
    """
    try:
        from docx.shared import RGBColor, Pt
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.oxml.ns import qn
        from docx.oxml import parse_xml
        from docx.oxml.ns import nsdecls
    except Exception:
        return

    def _t(key, default=''):
        try:
            from i18n import t as _i18n_t
            return _i18n_t(key, lang=lang, default=default)
        except Exception:
            return default

    def _set_cell_bg(cell, hex_color):
        shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{hex_color}"/>')
        cell._tc.get_or_add_tcPr().append(shading)

    def _add_heading(text, level=1):
        h = doc.add_heading(text, level=level)
        for run in h.runs:
            run.font.name = '微软雅黑'
            run._element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')
            run.font.color.rgb = RGBColor(0, 51, 102)
            run.font.size = Pt(16) if level == 1 else Pt(14)
        return h

    def _fmt_kv_table(rows):
        """生成 2 列表（项目 / 值），带表头与底色。"""
        tbl = doc.add_table(rows=1 + len(rows), cols=2, style='Table Grid')
        tbl.autofit = True  # 根据窗口自动调整表格宽度
        headers = [_t('report.system_resource_col_item', default='项目'),
                   _t('report.system_resource_col_value', default='值')]
        for j, htext in enumerate(headers):
            cell = tbl.rows[0].cells[j]
            cell.text = htext
            _set_cell_bg(cell, '336699')
            for p in cell.paragraphs:
                for run in p.runs:
                    run.font.size = Pt(9); run.font.name = '微软雅黑'; run.bold = True
                    run.font.color.rgb = RGBColor(255, 255, 255)
        for i, (k, v) in enumerate(rows, 1):
            tbl.rows[i].cells[0].text = '' if k is None else str(k)
            tbl.rows[i].cells[1].text = '' if v is None else str(v)
            for j in (0, 1):
                for p in tbl.rows[i].cells[j].paragraphs:
                    for run in p.runs:
                        run.font.size = Pt(9); run.font.name = '微软雅黑'
        doc.add_paragraph()
        return tbl

    system_info = context.get('system_info') or {}
    # 未采集目标服务器系统信息（未启用 SSH / 连接失败）时不渲染本章节，
    # 避免展示「未知」占位或把本机资源误列入报告。
    if not system_info.get('_is_target_server'):
        return

    # ── 章节标题 ──
    title = _t('report.system_resource_title', default='系统资源（CPU / 内存 / 硬盘）')
    if chapter_prefix:
        title = f"{chapter_prefix} {title}"
    _add_heading(title)

    # ── 表1：主机概览 ──
    _add_heading(_t('report.system_resource_host', default='主机概览'), 2)
    _fmt_kv_table([
        (_t('report.system_resource_col_platform', default='平台'), system_info.get('platform', '未知')),
        (_t('report.system_resource_col_os', default='系统'), system_info.get('platform_text', '未知')),
        (_t('report.system_resource_col_boot', default='启动时间'), system_info.get('boot_time', '未知')),
    ])

    # ── 表2：CPU ──
    cpu = system_info.get('cpu') or {}
    cpu_model = cpu.get('Model name') or cpu.get('model') or '未知'
    cpu_usage = cpu.get('usage_percent', '未知')
    _add_heading(_t('report.system_resource_cpu', default='CPU'), 2)
    _fmt_kv_table([
        (_t('report.system_resource_col_model', default='型号'), cpu_model),
        (_t('report.system_resource_col_usage', default='使用率'), f"{cpu_usage}%"),
    ])

    # ── 表3：内存 ──
    memory = system_info.get('memory') or {}
    _add_heading(_t('report.system_resource_memory', default='内存'), 2)
    _fmt_kv_table([
        (_t('report.system_resource_col_total', default='总内存(MB)'), memory.get('total_mb', '未知')),
        (_t('report.system_resource_col_used', default='已用内存(MB)'), memory.get('used_mb', '未知')),
        (_t('report.system_resource_col_usage', default='使用率'), f"{memory.get('usage_percent', '未知')}%"),
    ])

    # ── 表4：磁盘 ──
    disk_list = system_info.get('disk_list') or []
    if isinstance(disk_list, dict):
        disk_list = list(disk_list.values())
    _add_heading(_t('report.system_resource_disk', default='磁盘'), 2)
    disk_headers = [
        _t('report.system_resource_col_mount', default='挂载点'),
        _t('report.system_resource_col_total_gb', default='总容量(GB)'),
        _t('report.system_resource_col_used_gb', default='已用(GB)'),
        _t('report.system_resource_col_free_gb', default='可用(GB)'),
        _t('report.system_resource_col_usage', default='使用率(%)'),
    ]

    def _render_disk_header(tbl):
        for j, htext in enumerate(disk_headers):
            cell = tbl.rows[0].cells[j]
            cell.text = htext
            _set_cell_bg(cell, '336699')
            for p in cell.paragraphs:
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                for run in p.runs:
                    run.font.size = Pt(9); run.font.name = '微软雅黑'; run.bold = True
                    run.font.color.rgb = RGBColor(255, 255, 255)

    def _render_ebpf_section():
        """eBPF 内核级指标子章节：仅当启用 eBPF 采集时渲染。

        - 目标机具备 Python3 + bcc + root 且采集成功 → 展示磁盘 p99 时延 / IOPS / 按进程 Top 归因；
        - 启用但目标机不满足（无 Python / bcc / root）→ 展示「不可用」说明，绝不报错或缺失。
        """
        if not system_info.get('ebpf_enabled'):
            return
        _add_heading(_t('report.system_resource_ebpf', default='内核级 eBPF 指标'), 2)
        ebpf = system_info.get('ebpf')
        if not ebpf or not isinstance(ebpf, dict):
            doc.add_paragraph(_t('report.system_resource_ebpf_unavail',
                                 default='目标机未安装 Python3 + bcc 或缺少 root 权限，内核级 eBPF 指标不可用（基础宿主指标不受影响）。'))
            doc.add_paragraph()
            return
        # 表5a：磁盘 IO 时延与 IOPS
        _add_heading(_t('report.system_resource_ebpf_disk', default='磁盘 IO'), 3)
        _fmt_kv_table([
            (_t('report.system_resource_ebpf_lat_p50', default='读/写时延 p50 (µs)'),
             ebpf.get('host_disk_latency_us_p50', '未知')),
            (_t('report.system_resource_ebpf_lat_p95', default='读/写时延 p95 (µs)'),
             ebpf.get('host_disk_latency_us_p95', '未知')),
            (_t('report.system_resource_ebpf_lat_p99', default='读/写时延 p99 (µs)'),
             ebpf.get('host_disk_latency_us_p99', '未知')),
            (_t('report.system_resource_ebpf_iops', default='IOPS'),
             ebpf.get('host_disk_iops', '未知')),
        ])
        # 表5b：按进程 Top IO 归因
        top_io = ebpf.get('host_disk_top_io_procs') or []
        if top_io:
            _add_heading(_t('report.system_resource_ebpf_topio', default='磁盘 IO 占用 Top 进程'), 3)
            headers = [_t('report.system_resource_col_pid', default='PID'),
                       _t('report.system_resource_col_proc', default='进程'),
                       _t('report.system_resource_col_ios', default='IO 次数'),
                       _t('report.system_resource_col_ms', default='耗时(ms)')]
            tbl = doc.add_table(rows=1 + len(top_io), cols=4, style='Table Grid')
            tbl.autofit = True  # 根据窗口自动调整表格宽度
            for j, htext in enumerate(headers):
                cell = tbl.rows[0].cells[j]; cell.text = htext
                _set_cell_bg(cell, '336699')
                for p in cell.paragraphs:
                    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    for run in p.runs:
                        run.font.size = Pt(9); run.font.name = '微软雅黑'; run.bold = True
                        run.font.color.rgb = RGBColor(255, 255, 255)
            for i, pr in enumerate(top_io, 1):
                row = tbl.rows[i].cells
                row[0].text = str(pr.get('pid', ''))
                row[1].text = str(pr.get('comm', ''))
                row[2].text = str(pr.get('ios', ''))
                row[3].text = str(pr.get('ms', ''))
                for j in range(4):
                    for p in row[j].paragraphs:
                        for run in p.runs:
                            run.font.size = Pt(9); run.font.name = '微软雅黑'
            doc.add_paragraph()
        # 表5c：按进程 Top CPU 归因
        top_cpu = ebpf.get('host_cpu_top_procs') or []
        if top_cpu:
            _add_heading(_t('report.system_resource_ebpf_topcpu', default='CPU 占用 Top 进程'), 3)
            headers = [_t('report.system_resource_col_pid', default='PID'),
                       _t('report.system_resource_col_proc', default='进程'),
                       _t('report.system_resource_col_samples', default='采样数'),
                       _t('report.system_resource_col_ms', default='耗时(ms)')]
            tbl = doc.add_table(rows=1 + len(top_cpu), cols=4, style='Table Grid')
            tbl.autofit = True  # 根据窗口自动调整表格宽度
            for j, htext in enumerate(headers):
                cell = tbl.rows[0].cells[j]; cell.text = htext
                _set_cell_bg(cell, '336699')
                for p in cell.paragraphs:
                    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    for run in p.runs:
                        run.font.size = Pt(9); run.font.name = '微软雅黑'; run.bold = True
                        run.font.color.rgb = RGBColor(255, 255, 255)
            for i, pr in enumerate(top_cpu, 1):
                row = tbl.rows[i].cells
                row[0].text = str(pr.get('pid', ''))
                row[1].text = str(pr.get('comm', ''))
                row[2].text = str(pr.get('samples', ''))
                row[3].text = str(pr.get('ms', ''))
                for j in range(4):
                    for p in row[j].paragraphs:
                        for run in p.runs:
                            run.font.size = Pt(9); run.font.name = '微软雅黑'
            doc.add_paragraph()

    if disk_list:
        tbl = doc.add_table(rows=1 + len(disk_list), cols=5, style='Table Grid')
        tbl.autofit = True  # 根据窗口自动调整表格宽度
        _render_disk_header(tbl)
        for i, d in enumerate(disk_list, 1):
            row = tbl.rows[i].cells
            row[0].text = str(d.get('mountpoint', d.get('device', '未知')))
            row[1].text = str(d.get('total_gb', '未知'))
            row[2].text = str(d.get('used_gb', '未知'))
            row[3].text = str(d.get('free_gb', '未知'))
            row[4].text = f"{d.get('usage_percent', '未知')}%"
            for j in range(5):
                for p in row[j].paragraphs:
                    for run in p.runs:
                        run.font.size = Pt(9); run.font.name = '微软雅黑'
        doc.add_paragraph()
    else:
        # 兜底占位行（对齐 inspection_engine.collect_data 的 disk 兜底逻辑）
        tbl = doc.add_table(rows=2, cols=5, style='Table Grid')
        tbl.autofit = True  # 根据窗口自动调整表格宽度
        _render_disk_header(tbl)
        placeholder = tbl.rows[1].cells
        placeholder[0].text = _t('report.system_resource_col_no_disk', default='无磁盘信息')
        for j in range(5):
            for p in placeholder[j].paragraphs:
                for run in p.runs:
                    run.font.size = Pt(9); run.font.name = '微软雅黑'
        doc.add_paragraph()

    # ── 表5：eBPF 内核级指标（可选子章节）──
    _render_ebpf_section()


# ============================================================
# 通用巡检引擎基类
# ============================================================
class BaseInspectionEngine:
    """
    通用数据库巡检引擎 - 所有数据库类型的巡检模块都应继承此类！
    
    子类只需实现：
    - connect(self): 连接数据库，返回 (ok: bool, version: str)
    - get_template_id(self): 返回 inspection_template 表的 template_id
    
    通用引擎自动完成：
    - 调用 connect() 连接数据库
    - 调用 collect_data() 采集数据
    - 调用 generate_report() 生成报告
    """
    
    def __init__(self, host, port, user, password, database=None, ssh_info=None,
                 template_id=None, chapter_ids=None):
        self.host = host
        self.port = int(port)
        self.user = user
        self.password = password
        self.database = database
        self.ssh_info = ssh_info or {}
        self._template_id = template_id  # 用户显式指定的模板 ID
        # 用户显式勾选的章节 ID 列表；None/不传 = 全量（不过滤）；列表 = 仅巡检选中章
        self.chapter_ids = chapter_ids
        self.conn = None
        self.cursor = None
        self.context = {}
        self._lang = 'zh'
        self.db_type = None  # 子类必须设置！
        self.output_file = None
        self.template_file = None
        self._safe_errors = []  # 记录安全跳过的章节及原因
        self._query_errors = {}  # {q_key: 友好错误描述}，渲染时使用
        # 报告链路中可降级的失败（模板、logo、规则索引、后处理）。只提示，
        # 不阻断已经生成的基础报告。
        self._report_warnings = []
        
        try:
            from i18n import get_lang, t as _t
            self._lang = get_lang()
            self._t = _t
        except Exception:
            self._lang = 'zh'
            self._t = lambda x, **kw: x  # 备用：直接返回键名

    def _bind_self_instance(self):
        """把本次巡检对应的实例主键写进 ``context['_instance_id']``。

        实例级基线（§4.6 脚注「首月为每个实例建立自身基线」）靠这个键才生效：
        ``rule_engine.load_thresholds(instance_id=...)`` 据此叠加
        ``instance_thresholds`` 的覆盖值，让「自己跟自己比」。

        解析顺序与巡检落库完全一致，保证「算基线用的实例」与「跑规则的实例」
        是同一个：
            1. 调用方已显式放入的 instance_id（Web 数据源入口已带）；
            2. 按 (db_type, host, port) 反查已注册实例；
            3. 都拿不到 → 不写该键，规则退回全局阈值（行为与改前一致，不误报）。
        """
        iid = self.context.get('_instance_id')
        if iid:
            return iid
        try:
            from modules.pro import get_instance_manager
            iid = get_instance_manager().resolve_instance_id_by_endpoint(
                self.db_type, self.host, self.port)
        except Exception:
            iid = None
        if iid:
            self.context['_instance_id'] = iid
        return iid
    
    @staticmethod
    def _classify_sql_error(item_name, err_str):
        """将 SQL 执行错误分类为友好描述"""
        err_lower = err_str.lower()
        # ORA-00942 / 表或视图不存在：区分「视图不存在」与「字典视图无权限」
        # （如 registry$history 仅 SYS/SYSDBA 可查，DBA 角色默认无授权，JDBC 中文报错不含 'does not exist'）
        if 'ora-00942' in err_lower or 'table or view does not exist' in err_lower or '表或视图不存在' in err_lower:
            return f'⚠️ 章节「{item_name}」：视图不存在或当前账号无权限（部分字典视图仅 SYSDBA 可查，如 registry$history），已跳过'
        if 'invalid object name' in err_lower or '42s02' in err_lower or 'does not exist' in err_lower:
            return f'⚠️ 章节「{item_name}」：所需表/视图不存在（功能未配置），已跳过'
        if any(value in err_lower for value in ('permission', 'denied', '42501', 'ora-01031', '权限不足', '没有权限', '对象的查询权限')):
            return f'⚠️ 章节「{item_name}」：权限不足，无法查询，已跳过'
        if 'connection' in err_lower or 'communic' in err_lower:
            return f'⚠️ 章节「{item_name}」：数据库连接已断开，已跳过'
        return f'⚠️ 章节「{item_name}」：查询失败（{err_str[:80]}），已跳过'

    @staticmethod
    def _clean_xml_str(v, max_len=200):
        """清理字符串中的 XML 不兼容控制字符（如 \x00 等）"""
        if v is None:
            return ''
        s = str(v)[:max_len]
        # 去掉 XML 不兼容的控制字符（ASCII 0-31，保留 \t \n \r）
        allowed = {'\t', '\n', '\r'}
        s = ''.join(c for c in s if ord(c) >= 32 or c in allowed)
        return s
    
    # ── 子类必须实现的方法 ────────────────────────
    def connect(self):
        """连接数据库 - 子类必须实现！"""
        raise NotImplementedError("子类必须实现 connect() 方法")
    
    def get_template_id(self):
        """Explicit selection wins; defaults use normalized family and server version."""
        if self._template_id is not None:
            return self._template_id
        from modules.inspection.dal import get_default_template, get_templates_by_db_type
        from modules.driver_registry import db_family
        major = getattr(self, '_db_version_major', None)
        if major is None and db_family(self.db_type) == 'oracle':
            import re
            version = str(self.context.get('version', ''))
            match = re.search(r'(\d+)\.\d+|(?:Oracle.*?)(\d+)g', version, re.I)
            if match:
                major = int(match.group(1) or match.group(2))
        db_path = require_template_db()
        template = get_default_template(self.db_type, db_path=db_path, db_version_major=major)
        if not template:
            rows = get_templates_by_db_type(self.db_type, db_path=db_path, include_family=True)
            template = rows[0] if rows else None
        return template['id'] if template else None

    def _customize_queries(self, sql_dict):
        """子类 SQL 定制钩子 - 加载模板后可覆盖特定查询"""
        pass

    def _adapt_dm_queries(self, sql_dict):
        """按达梦版本改写模板 SQL。

        达梦模板以 DM8 为基线；DM7/早期 DM8 的差异通过 ``dm_compat``
        做轻量改写，执行阶段再由结构类错误候选链兜底。
        """
        from modules.driver_registry import db_family
        if db_family(self.db_type) != 'dm':
            return
        from modules.inspection import dm_compat

        version_text = self._server_version_text()
        for key, sql in list(sql_dict.items()):
            adapted = dm_compat.adapt_dm_sql(sql, version_text, key)
            if adapted != sql:
                sql_dict[key] = adapted
                print(f"[INFO] {key}: 已按达梦版本改写 SQL")

    def _adapt_gbase_queries(self, sql_dict):
        """按 GBase 8a / 8s 方言和版本改写模板 SQL。"""
        db_type = str(self.db_type or '').lower()
        if db_type not in ('gbase', 'gbase8s', 'gbase8a'):
            return
        from modules.inspection import gbase_compat
        version_text = self._server_version_text()
        for key, sql in list(sql_dict.items()):
            if db_type == 'gbase8a':
                adapted = gbase_compat.adapt_gbase8a_sql(sql, version_text, key)
            else:
                adapted = gbase_compat.adapt_gbase8s_sql(sql, version_text, key)
            if adapted != sql:
                sql_dict[key] = adapted
                print(f"[INFO] {key}: 已按 GBase 版本/方言改写 SQL")

    def _adapt_sqlserver_queries(self, sql_dict):
        """按 SQL Server 版本改写旧版列名/缺失 DMV 的模板 SQL。"""
        from modules.driver_registry import db_family
        if db_family(self.db_type) != 'sqlserver':
            return
        from modules.inspection import sqlserver_compat
        version_text = self._server_version_text()
        for key, sql in list(sql_dict.items()):
            adapted = sqlserver_compat.adapt_sqlserver_sql(
                sql, version_text, key)
            if adapted != sql:
                sql_dict[key] = adapted
                print(f"[INFO] {key}: 已按 SQL Server 版本改写 SQL")

    def _adapt_postgresql_queries(self, sql_dict):
        """按 PostgreSQL 版本改写 xlog/WAL、复制列和统计列 SQL。"""
        if str(self.db_type or '').lower() not in ('postgresql', 'pg', 'postgres'):
            return
        from modules.inspection import postgresql_compat
        version_text = self._server_version_text()
        for key, sql in list(sql_dict.items()):
            adapted = postgresql_compat.adapt_postgresql_sql(
                sql, version_text, key)
            if adapted != sql:
                sql_dict[key] = adapted
                print(f"[INFO] {key}: 已按 PostgreSQL 版本改写 SQL")

    def _adapt_kingbase_queries(self, sql_dict):
        """按 KingbaseES 的 PostgreSQL 兼容内核改写模板 SQL。"""
        if str(self.db_type or '').lower() != 'kingbase':
            return
        from modules.inspection import kingbase_compat
        version_text = self._server_version_text()
        for key, sql in list(sql_dict.items()):
            adapted = kingbase_compat.adapt_kingbase_sql(
                sql, version_text, key)
            if adapted != sql:
                sql_dict[key] = adapted
                print(f"[INFO] {key}: 已按 KingbaseES 版本改写 SQL")

    def _server_version_text(self, cursor=None):
        """返回服务端版本字符串，供复制语法等版本分支使用。"""
        cached = getattr(self, '_server_version_cache', None)
        text = cached or ''
        version_rows = self.context.get('version') or []
        if not text and version_rows and isinstance(version_rows[0], dict):
            text = str(version_rows[0].get('VERSION') or version_rows[0].get('version') or '')
        from modules.driver_registry import db_family
        family = db_family(self.db_type)
        if family == 'dm':
            from modules.inspection import dm_compat

            # DM8 的 V$VERSION 常常只返回 V8，必须用 ID_CODE/BUILD_VERSION
            # 补出 8.1.x；DM7 则由 BANNER 直接给出 7.6.x。
            # 只探测一次，避免 V$VERSION 永远只有 V8 时每条 SQL 都重复探测。
            parsed = dm_compat.parse_dm_version(text)
            need_probe = (cursor is not None and
                          (not text or (parsed.major == 8 and not parsed.patch)) and
                          not getattr(self, '_dm_version_probed', False))
            if need_probe:
                self._dm_version_probed = True
                try:
                    detailed, parsed = dm_compat.fetch_server_version(cursor)
                    if detailed:
                        text = detailed
                except Exception:
                    pass
        if (not text and cursor is not None and
                str(self.db_type or '').lower() in ('gbase', 'gbase8s')):
            from modules.inspection import gbase_compat
            try:
                detailed, _parsed = gbase_compat.fetch_gbase8s_version(cursor)
                if detailed:
                    text = detailed
            except Exception:
                pass
        if (not text and cursor is not None and family == 'sqlserver'):
            from modules.inspection import sqlserver_compat
            try:
                detailed, _parsed = sqlserver_compat.fetch_sqlserver_version(cursor)
                if detailed:
                    text = detailed
            except Exception:
                pass
        if (str(self.db_type or '').lower() == 'kingbase' and
                cursor is not None and
                not getattr(self, '_kingbase_version_probed', False)):
            from modules.inspection import kingbase_compat
            self._kingbase_version_probed = True
            try:
                detailed, _parsed = kingbase_compat.fetch_kingbase_version(cursor)
                if detailed:
                    text = detailed
            except Exception:
                pass
        if (not text and cursor is not None and
                str(self.db_type or '').lower() in ('postgresql', 'pg', 'postgres')):
            from modules.inspection import postgresql_compat
            try:
                detailed, _parsed = postgresql_compat.fetch_postgresql_version(cursor)
                if detailed:
                    text = detailed
            except Exception:
                pass
        if not text and cursor is not None and family != 'sqlserver':
            try:
                cursor.execute('SELECT VERSION()')
                row = cursor.fetchone()
                if row:
                    text = str(row[0])
            except Exception:
                text = ''
        if text:
            self._server_version_cache = text
        return text

    def _adapt_replication_queries(self, sql_dict):
        """按 MySQL 系服务端版本改写复制状态 SQL。

        仅改写当前模板中确实是 ``SHOW MASTER/SLAVE/REPLICA/BINARY LOG STATUS``
        的语句；TiDB 等用 SELECT 占位说明的模板保持原样。
        """
        from modules.inspection import replication_sql as repl

        version_text = self._server_version_text()
        if not version_text:
            return
        for key, sql in list(sql_dict.items()):
            if not repl.is_replication_key(key):
                continue
            normalized = str(sql or '').strip().rstrip(';').strip().upper()
            if not normalized.startswith('SHOW '):
                continue
            if not any(token in normalized for token in (
                    'MASTER STATUS', 'SLAVE STATUS', 'REPLICA STATUS',
                    'BINARY LOG STATUS')):
                continue
            adapted = repl.replication_sql_for(self.db_type, version_text, key)
            if adapted:
                sql_dict[key] = adapted

    def connect_for_inspection(self):
        from modules.inspection.sql_safety import connect_inspector

        return connect_inspector(self)

    def _discard_failed_connection(self):
        from modules.inspection.sql_safety import close_inspection_sessions

        close_inspection_sessions(self)
        self.conn = self.cursor = None

    def _can_retry_with_native_driver(self, error):
        from modules.inspection.sql_safety import is_session_limit_error

        self._discard_failed_connection()
        return not is_session_limit_error(error)

    def collect_data(self, sql_templates=''):
        """采集数据 - 通用逻辑！"""
        print("\n" + self._t(f'{self.db_type}_start_ing', default='dm8_start_ing'))
        total_steps = 25
        current_step = 0
        
        # 1. 连接数据库
        ok, version = self.connect_for_inspection()
        if not ok:
            return False, version
        # 统一保存版本号到 context（供报告 + AI 诊断使用）
        # 注意：后续 init_keys 和 SQL 查询可能会覆盖此值，
        # 但 _append_chapters 读取时会兼容 'VERSION'/'version' 两种键名
        self.context['version'] = [{'VERSION': version}]

        # 尽早绑定实例主键：后续规则引擎（analyze_with_plugins）与配置基线
        # 检查都要用它去取实例级阈值/自身基线。这里不阻断流程——拿不到就
        # 静默跳过，规则退回全局阈值。
        _iid = self._bind_self_instance()
        if _iid:
            print(f"[INFO] 实例基线绑定: {_iid}")

        if self._template_id is None and not sql_templates:
            self._template_id = self.get_template_id()

        from modules.inspection.sql_safety import guarded_connection
        self.conn = guarded_connection(self.conn,self.db_type)

        # 2. 加载 SQL 模板（从 inspection.db 或内置）
        sql_dict = {}  # {query_key: sql_text}
        cfg = None     # 兼容 configparser（仅当 sql_templates 非空时使用）
        conn_db = None
        try:
            if not sql_templates or sql_templates == '':
                # 从 inspection.db 加载查询，直接用 dict 存储，避免 configparser 解析问题
                _db_path = require_template_db()

                import sqlite3
                conn_db = sqlite3.connect(_db_path)
                c = conn_db.cursor()
                # 章节可选过滤：None=全量；列表=仅选中章（参数化，禁止拼接）
                _chap_frag, _chap_params = build_chapter_filter_sql(self.chapter_ids)
                if self._template_id is not None:
                    c.execute('''
                        SELECT q.query_key, q.query_sql
                        FROM inspection_query q
                        JOIN inspection_chapter ch ON q.chapter_id = ch.id
                        WHERE ch.template_id = ? AND q.enabled = 1''' + _chap_frag + '''
                        ORDER BY ch.sort_order, q.sort_order
                    ''', (self._template_id, *_chap_params))
                else:
                    c.execute('''
                        SELECT q.query_key, q.query_sql
                        FROM inspection_query q
                        JOIN inspection_chapter ch ON q.chapter_id = ch.id
                        JOIN inspection_template t ON ch.template_id = t.id
                        WHERE t.db_type = ? AND q.enabled = 1''' + _chap_frag + '''
                        ORDER BY ch.sort_order, q.sort_order
                    ''', (self.db_type, *_chap_params))
                queries = c.fetchall()
                # 同族兜底：精确库种名下没有启用查询时（模板落在族内主名下），
                # 按 db_family 展开后重查，避免「同系列库巡检时章节全空」。
                if not queries and self._template_id is None:
                    try:
                        from modules.inspection.dal import family_db_types
                        _fam_types = family_db_types(self.db_type, db_path=_db_path)
                    except Exception:
                        _fam_types = []
                    for _ft in _fam_types:
                        if _ft == (self.db_type or '').lower():
                            continue
                        c.execute('''
                            SELECT q.query_key, q.query_sql
                            FROM inspection_query q
                            JOIN inspection_chapter ch ON q.chapter_id = ch.id
                            JOIN inspection_template t ON ch.template_id = t.id
                            WHERE t.db_type = ? AND q.enabled = 1''' + _chap_frag + '''
                            ORDER BY ch.sort_order, q.sort_order
                        ''', (_ft, *_chap_params))
                        queries = c.fetchall()
                        if queries:
                            break

                # 直接用 dict 存储，不再经过 configparser
                for name, sql in queries:
                    if sql:
                        sql_clean = sql.replace('\n', ' ').replace('\r', ' ').strip()
                        # 自动修复旧版 pg_blocking_chain SQL（缺少 blocking_activity JOIN）
                        if name == 'pg_blocking_chain' and 'blocking_activity_block' not in sql_clean:
                            sql_clean = (
                                "SELECT blocked_locks.pid AS blocked_pid, blocked_activity.usename AS blocked_user, "
                                "left(blocked_activity.query, 200) AS blocked_query, "
                                "blocking_locks.pid AS blocking_pid, blocking_activity_block.usename AS blocking_user, "
                                "left(blocking_activity_block.query, 200) AS blocking_query "
                                "FROM pg_catalog.pg_locks blocked_locks "
                                "JOIN pg_catalog.pg_stat_activity blocked_activity ON blocked_activity.pid = blocked_locks.pid "
                                "JOIN pg_catalog.pg_locks blocking_locks ON blocking_locks.locktype = blocked_locks.locktype "
                                "AND blocking_locks.pid != blocked_locks.pid AND blocking_locks.granted "
                                "JOIN pg_catalog.pg_stat_activity blocking_activity_block ON blocking_activity_block.pid = blocking_locks.pid "
                                "WHERE NOT blocked_locks.granted ORDER BY blocked_activity.query_start;"
                            )
                            # 同步修复数据库
                            try:
                                conn_db.execute(
                                    "UPDATE inspection_query SET query_sql=? WHERE query_key='pg_blocking_chain'",
                                    (sql_clean,)
                                )
                                conn_db.commit()
                            except Exception:
                                pass
                        sql_dict[name] = sql_clean
            else:
                # 兼容模式：外部传入 INI 字符串时用 configparser
                cfg = configparser.RawConfigParser()
                cfg.read_string(sql_templates)
        except InspectionTemplateUnavailableError:
            raise
        except Exception as error:
            raise InspectionTemplateUnavailableError(f'加载巡检 SQL 模板失败: {error}') from error
        finally:
            if conn_db is not None:
                conn_db.close()
        if not (cfg.sections() if cfg is not None else sql_dict):
            raise InspectionTemplateUnavailableError('巡检模板或所选章节没有可执行的查询')

        # 2.5 子类 SQL 定制钩子（如 TiDB 覆盖 MySQL 不兼容的查询）
        self._customize_queries(sql_dict)

        # 2.6 MySQL 系复制语法按服务端版本自适应：
        #     MySQL 8.4 已移除 SHOW MASTER/SLAVE STATUS，旧模板直接执行会报 1064。
        self._adapt_replication_queries(sql_dict)
        self._adapt_dm_queries(sql_dict)
        self._adapt_gbase_queries(sql_dict)
        self._adapt_sqlserver_queries(sql_dict)
        self._adapt_postgresql_queries(sql_dict)
        self._adapt_kingbase_queries(sql_dict)

        # 3. 初始化 context keys
        # 注意：version 不在列表中，因为已在上面第379行设置
        init_keys = [
            "instance", "database", "uptime",
            "sessions", "session_limit", "blocked", "trx",
            "tablespace", "temp_ts",
            "sga", "memory_info", "pga",
            "redo_logs", "redo_curr",
            "arch_config", "archive_lag",
            "params",
            "invalid_objs", "invalid_cnt",
            "users", "sys_privs", "default_pws",
            "long_sql", "top_sql_cpu",
            "rss_status", "rss_apply",
            "dcinfo", "inst_info",
            "undo_info", "transactions",
            "lock_blocking", "lock_deadlock", "lock_long_trx",
            "recyclebin",
            "datafiles",
            "profile_pwd",
            "top_waits", "wait_class",
            "stale_stats",
            "partition_info"
        ]
        for key in init_keys:
            self.context.update({key: []})

        # 4. 执行所有 SQL（容错执行器，单个失败不中断）
        _prog_prefix = self._t(f'{self.db_type}_progress_prefix', default='dm8_progress_prefix')
        try:
            cursor = self.conn.cursor()
            # IvorySQL/PG: 延迟检测 pg_stat_statements 扩展是否可用
            self._pg_stat_statements_available = None
            # 统一获取查询列表：优先 dict，兼容 configparser
            if sql_dict:
                variables_items = list(sql_dict.items())
            elif cfg and cfg.has_section("variables"):
                variables_items = list(cfg.items("variables"))
            else:
                variables_items = []
            for i, (name, stmt) in enumerate(variables_items):
                # IvorySQL/PG: 跳过需 pg_stat_statements 扩展的查询（未安装时静默跳过）
                if self.db_type in ('ivorysql', 'halodb', 'pg') and name in ('pg_top_elapsed', 'pg_top_calls'):
                    if not getattr(self, '_pg_stat_statements_available', None):
                        self.context[name] = []
                        continue
                    # 首次遇到时检测扩展
                    try:
                        cursor.execute("SELECT 1 FROM pg_extension WHERE extname='pg_stat_statements'")
                        self._pg_stat_statements_available = cursor.fetchone() is not None
                        if not self._pg_stat_statements_available:
                            self.context[name] = []
                            continue
                    except Exception:
                        self._pg_stat_statements_available = False
                        self.context[name] = []
                        continue
                current_step = int((i + 1) / len(variables_items) * (total_steps - 6)) + 1
                self.print_progress_bar(current_step, total_steps, prefix=_prog_prefix, suffix=f'{name} ({i+1}/{len(variables_items)})')
                # 清洗 SQL: 去除换行、CLI终止符(\G/\g)、末尾分号
                import re
                clean_sql = stmt.replace('\n', ' ').replace('\r', ' ')
                # 去除 MySQL CLI 专用的 \G/\g 终止符（处理单/双反斜杠情况）
                clean_sql = re.sub(r'\\+G\s*$', '', clean_sql, flags=re.IGNORECASE)
                clean_sql = clean_sql.strip().rstrip(';').strip()
                result = self._execute_query_safe(cursor, clean_sql, item_name=name)
                self.context[name] = result.get('data', [])
                time.sleep(0.03)
            # 核心属性（含版本/补丁号、字符集、库大小、归档路径/模式）：
            # 复用当前游标，单条失败只丢该字段，不影响巡检结果。
            try:
                from modules.inspection.basic_info import collect_db
                self.context['basic_info_db'] = collect_db(
                    cursor, self.db_type, getattr(self, 'database', None))
                print('[INFO] 核心属性采集: %d 项' % len(self.context['basic_info_db']))
            except Exception as _bi_err:
                print('[WARN] 核心属性采集失败（报告将标注未采集）: %s' % _bi_err)
                self.context['basic_info_db'] = {}
            try:
                from modules.inspection.owner_details import collect_owner_details
                self.context['_owner_details'] = collect_owner_details(cursor, self.db_type)
            except Exception as owner_error:
                print('[WARN] 台账专项属性采集失败: %s' % owner_error)
                self.context['_owner_details'] = {}
            for warning in getattr(self.conn,'warnings',[]):
                if warning not in self._safe_errors:self._safe_errors.append(warning)
            cursor.close()
        except Exception as e:
            print(self._t(f'{self.db_type}_query_loop_fail', default='dm8_query_loop_fail').format(e=e))

        # MySQL / MariaDB: 从 cache_hit_ratio / cache_hit_requests 计算缓冲池命中率
        # SHOW GLOBAL STATUS LIKE 返回 Variable_name / Value 两列（所有 MySQL / MariaDB 版本兼容）
        if self.db_type in ('mysql', 'mariadb'):
            def _get_show_status_value(data):
                """从 SHOW GLOBAL STATUS 结果提取 Value"""
                if not data or not isinstance(data, list):
                    return 0
                row = data[0]
                if not isinstance(row, dict):
                    return 0
                # 兼容不同驱动的大小写差异: Value / value / VALUE
                val = row.get('Value') or row.get('value') or row.get('VALUE')
                if val is None:
                    return 0
                try:
                    return int(str(val).replace(',', ''))
                except (ValueError, TypeError):
                    return 0

            reads = _get_show_status_value(self.context.get('cache_hit_ratio', []))
            requests = _get_show_status_value(self.context.get('cache_hit_requests', []))
            if requests > 0:
                self.context['cache_hit_ratio_pct'] = round((1.0 - reads / requests) * 100, 2)
            else:
                self.context['cache_hit_ratio_pct'] = 0.0

        # 将截断的真实采样计入覆盖度规则。
        self.context['truncated_check_count'] = sum(
            bool(state.get('truncated'))
            for state in normalize_query_status(self.context.get('_query_status')).values()
        )
        # 容错执行结果存入 context
        self.context['_safe_errors'] = self._safe_errors if hasattr(self, '_safe_errors') else []

        # 5. 加载章节结构（用于报告动态生成章节）
        self._load_chapters_from_db()

        # 6. 收集系统信息
        current_step = total_steps - 4
        self.print_progress_bar(current_step, total_steps, prefix=_prog_prefix, suffix=self._t(f'{self.db_type}_progress_sysinfo', default='dm8_progress_sysinfo'))
        try:
            system_info = None
            if self.ssh_info and self.ssh_info.get('ssh_host'):
                # 仅当配置了「查询服务器」(SSH) 且连接成功时，才采集「目标数据库服务器」的系统资源。
                # 系统资源告警（磁盘/内存）必须反映目标库主机，绝不能把巡检工具所在本机误报进去。
                print(self._t(f'{self.db_type}_ssh_collecting', default='dm8_ssh_collecting').format(host=self.ssh_info['ssh_host']))
                collector = RemoteSystemInfoCollector(
                    host=self.ssh_info['ssh_host'], port=self.ssh_info.get('ssh_port', 22),
                    username=self.ssh_info.get('ssh_user', 'root'),
                    password=self.ssh_info.get('ssh_password'), key_file=self.ssh_info.get('ssh_key_file'),
                    enable_ebpf=self.ssh_info.get('ssh_ebpf', True)
                )
                if collector.connect():
                    system_info = collector.get_system_info()
                    system_info['_is_target_server'] = True
                else:
                    # SSH 连接失败：不再回退到本机采集，避免把巡检工具所在主机误报为目标库主机
                    print(self._t(f'{self.db_type}_ssh_conn_fail_skip', default='dm8_ssh_conn_fail_skip'))
            if system_info is None:
                # 未启用「查询服务器」或 SSH 连接失败：不采集任何系统资源，
                # 报告中不展示、也不告警本机磁盘与内存（与本次巡检目标无关）。
                system_info = {}
            else:
                disk_list = system_info.get('disk_list') or system_info.get('disk') or []
                if isinstance(disk_list, dict):
                    disk_list = list(disk_list.values())
                system_info['disk_list'] = disk_list
            self.context.update({"system_info": system_info})
        except Exception as e:
            print(self._t(f'{self.db_type}_sysinfo_fail', default='dm8_sysinfo_fail').format(e=e))
            # 异常时同样不写入任何本机磁盘数据，避免误报告警
            self.context.update({"system_info": {}})
        
        # 6.4 核心属性合并：库内探测 + 宿主机 + 资产台账镜像（data/basic_info.json）
        try:
            from modules.inspection.basic_info import build as _build_basic_info
            self.context['basic_info'] = _build_basic_info(self)
            print('[INFO] 核心属性表就绪: %d 字段' % len(self.context['basic_info']))
        except Exception as _bi_err:
            print('[WARN] 核心属性表生成失败: %s' % _bi_err)

        # 6.5 规则引擎取数补齐（metrics 层）
        # 规则 params 引用的 context 键与模板 query_key 是两套命名；此处把模板
        # 未提供的键补齐（只读、缺啥补啥），使规则引擎对任何模板都能取到数。
        # 单条失败静默跳过，不影响巡检主流程。
        try:
            from modules.pro.rule_engine import fill_missing_metrics
            _filled = fill_missing_metrics(self.db_type, self.context, self.conn)
            if _filled:
                print('  ℹ️ 规则取数补齐 %d 项' % _filled)
        except Exception as _metrics_err:
            print('  [WARN] 规则取数补齐失败（不影响巡检）: %s' % _metrics_err)

        # 7. 风险分析
        current_step = total_steps - 3
        self.print_progress_bar(current_step, total_steps, prefix=_prog_prefix, suffix=self._t(f'{self.db_type}_progress_health', default='dm8_progress_health'))
        self.context.update({"auto_analyze": []})
        self._basic_risk_check()
        
        # 始终执行健康评分
        health = self._analyze_health_status()
        self.context['health_analysis'] = health
        
        # 将告警合并到 auto_analyze
        existing_items = {a.get('col3', '') for a in self.context.get('auto_analyze', [])}
        for alert in health['alerts']:
            level = '高' if alert.startswith('[紧急]') else '中'
            title = alert.split(']', 1)[1].strip() if ']' in alert else alert[:50]
            if alert not in existing_items:
                self.context['auto_analyze'].append({
                    'col1': title,
                    'col2': f'{level}风险',
                    'col3': alert.replace('[紧急] ', '').replace('[关注] ', ''),
                    'col4': level,
                    'col5': 'DBA/系统管理员',
                    'fix_sql': ''
                })

        # MariaDB 专有参数补充检查（Aria / 线程池 / TokuDB / Spider / query_cache / Galera）
        # 复用 analyzer.smart_analyze_mariadb_extras，需传入实时连接 self.conn；
        # 仅做「探测是否启用」式低风险检查，未启用特性不产出，不影响主规则结果。
        if self.db_type == 'mariadb' and self.conn:
            try:
                from modules.inspection.analyzer import smart_analyze_mariadb_extras
                _mariadb_extras = smart_analyze_mariadb_extras(self.context, self.conn)
                if _mariadb_extras:
                    self.context['auto_analyze'].extend(_mariadb_extras)
                    print("  ℹ️ MariaDB 专有参数检查完成，补充 %d 项低风险建议" % len(_mariadb_extras))
            except Exception:
                pass

        # 更新整体健康状态
        if health['status'] in ('严重',):
            self.context.update({"health_status": "需紧急处理"})
        elif health['status'] == '警告':
            self.context.update({"health_status": "需关注"})
        elif health['status'] == '一般':
            self.context.update({"health_status": "良好"})
        else:
            problem_count = len(self.context.get("auto_analyze", []))
            if problem_count == 0:
                self.context.update({"health_status": "优秀"})
            elif problem_count <= 3:
                self.context.update({"health_status": "良好"})
        
        # 8. AI 诊断（统一接口）
        from modules.inspection.analyzer import run_ai_diagnosis
        current_step = total_steps - 2
        self.print_progress_bar(current_step, total_steps, prefix=_prog_prefix, suffix=self._t(f'{self.db_type}_progress_ai', default='dm8_progress_ai'))
        self.context['ai_advice'] = run_ai_diagnosis(
            self.db_type,
            self.context.get('co_name', [{}])[0].get('DB_NAME', 'Unknown'),
            self.context,
            lang=getattr(self, '_lang', 'zh'),
            timeout=600,
        )
        
        # 9. 慢查询深度分析（P2）— 按 db_type 选择分析器
        self.context['slow_query_result'] = None
        try:
            from modules.inspection.slow_query import get_slow_query_analyzer
            analyzer = get_slow_query_analyzer(self.db_type)
            if self.conn:
                ai_advisor = None
                try:
                    from modules.inspection.analyzer import AIAdvisor
                    import json as _json
                    cfg_path = paths.DBC_CONFIG_PATH
                    ai_cfg = {}
                    if os.path.exists(cfg_path):
                        ai_cfg = local_secrets.load_config(cfg_path).get('ai', {})
                    _online_enabled = ai_cfg.get('online_enabled', False)
                    if _online_enabled:
                        _adv_backend = ai_cfg.get('online_backend', 'openai')
                        _adv_api_url = ai_cfg.get('online_api_url') or None   # 传 None，让 AIAdvisor 用其内部 online_api_url
                        _adv_model = ai_cfg.get('online_model') or None       # 传 None，让 AIAdvisor 用其内部 online_model
                    else:
                        _adv_backend = ai_cfg.get('backend')
                        _adv_api_url = ai_cfg.get('api_url')
                        _adv_model = ai_cfg.get('model')
                    ai_advisor = AIAdvisor(
                        backend=_adv_backend,
                        api_key=ai_cfg.get('api_key'),
                        api_url=_adv_api_url,
                        model=_adv_model
                    )
                except Exception:
                    pass
                print("\n\U0001F50D " + self._t(f'{self.db_type}_slow_query_analyzing', default='正在进行慢查询深度分析...'))
                result = analyzer.analyze(self.conn, ai_advisor=ai_advisor, lang=self._lang)
                self.context['slow_query_result'] = result.to_dict()
                if result.is_empty():
                    print("  \u2139\uFE0F " + self._t(f'{self.db_type}_slow_query_unavailable', default='无慢查询数据，跳过深度分析'))
                else:
                    print("  \u2705 " + self._t(f'{self.db_type}_slow_query_ok', default='慢查询深度分析完成，采集到 {{count}} 条 Top SQL').format(
                        count=len(result.top_sql_by_latency)))
        except ValueError:
            pass  # 不支持的数据库类型，跳过
        except ImportError:
            pass
        except Exception as e:
            print("\u26A0\uFE0F 慢查询深度分析失败: %s" % e)
        
        # 10. 配置基线检查（P3）— 仅 DM8 支持
        self.context['config_baseline_result'] = None
        if self.db_type == 'dm':
            try:
                from modules.inspection.config_baseline import check_dm_config_baseline
                if self.conn:
                    print("\n\U0001F539 " + self._t('dm8_cli_config_baseline_checking'))
                    cb_result = check_dm_config_baseline(self.conn)
                    self.context['config_baseline_result'] = cb_result
                    summary = cb_result.get('summary', {})
                    crit = summary.get('critical_count', 0)
                    warn = summary.get('warning_count', 0)
                    info = summary.get('info_count', 0)
                    print("  \u2705 " + self._t('dm8_cli_config_baseline_ok') % (crit, warn, info))
            except ImportError:
                pass
            except Exception as e:
                print("  \u26A0  配置基线检查失败: %s" % e)
        
        # 11. 索引健康分析（P3）— 仅 DM8 支持
        self.context['index_health_result'] = None
        if self.db_type == 'dm':
            try:
                from modules.inspection.index_health import analyze_dm_indexes
                if self.conn:
                    print("\n\U0001F50D " + self._t('dm8_cli_index_health_checking'))
                    ih_result = analyze_dm_indexes(self.conn)
                    self.context['index_health_result'] = ih_result
                    sm = ih_result.get('summary', {})
                    miss = sm.get('missing_count', 0)
                    redun = sm.get('redundant_count', 0)
                    unused = sm.get('unused_count', 0)
                    print("  \u2705 " + self._t('dm8_cli_index_health_ok') % (miss, redun, unused))
            except ImportError:
                pass
            except Exception as e:
                print("  \u26A0  索引健康分析失败: %s" % e)
        
        self.print_progress_bar(total_steps, total_steps, prefix=_prog_prefix, suffix=self._t(f'{self.db_type}_progress_done', default='dm8_progress_done'))
        return True, version
    
    def generate_report(self, output_file, inspector_name="Jack"):
        """生成报告 - 通用逻辑！"""
        # 最近一次报告生成失败原因。Web 层在返回空值时读取该字段，把真实异常
        # 带进任务错误信息与巡检日志；否则只剩一句「生成报告文件失败」。
        self.last_report_error = ''
        self._report_warnings = []
        from modules.core.data_security import redact
        # Query names such as H29_password_policy match the secret-key filter,
        # so redact(self.context) would replace the whole status entry with a
        # string.  Keep a structural snapshot and reattach it after redaction;
        # only the contents of each status entry are sanitized here.
        raw_query_status = self.context.get('_query_status')
        self.context = redact(self.context, mask_identity=True, preserve_network=True)
        if raw_query_status is not None:
            self.context['_query_status'] = {
                key: redact(state, mask_identity=True, preserve_network=True,
                            key='_query_status')
                for key, state in normalize_query_status(raw_query_status).items()
            }
        # ── 内存监控（防止 Docker OOM）────────────────────
        if psutil:
            try:
                process = psutil.Process()
                mem_before = process.memory_info().rss / 1024**2  # MB
                print(f"[Report] 开始生成报告，当前内存: {mem_before:.1f} MB")
                
                # 如果内存已超过 1.5GB，发出警告
                if mem_before > 1536:
                    print(f"[Report] ⚠️  警告：内存使用较高 ({mem_before:.1f} MB)，报告生成可能失败")
            except Exception as e:
                print(f"[Report] 内存监控初始化失败: {e}")
        
        try:
            # 1. 加载 Word 模板（根据 db_type）。模板只用于封面/兼容旧路径，
            # 加载失败不应阻断后续的无模板渲染。
            try:
                self.template_file = self._load_word_template(inspector_name)
            except Exception as e:
                self.template_file = None
                self._warn_report("加载报告模板", e)
            
            # 2. 渲染上下文
            success = self._render_context(output_file, inspector_name)
            
            # 3. 追加章节（success 为 True 或 'fallback' 时都追加）
            if success:
                self._append_chapters(output_file)
            
            # ── 内存监控（报告生成后）────────────────────
            if psutil:
                try:
                    process = psutil.Process()
                    mem_after = process.memory_info().rss / 1024**2  # MB
                    print(f"[Report] 报告生成完成，当前内存: {mem_after:.1f} MB")
                    if mem_after > 1536:
                        print(f"[Report] ⚠️  警告：报告生成后内存使用较高 ({mem_after:.1f} MB)")
                except Exception as e:
                    print(f"[Report] 内存监控失败: {e}")

            # ── 返回前校验：文件必须真实生成（防止静默返回路径但磁盘无文件）──
            if not os.path.exists(output_file):
                raise RuntimeError(self._report_failure_message(
                    f"[generate_report] 报告文件未生成: {output_file} "
                    f"(success={success}, template={getattr(self, 'template_file', 'N/A')})"
                ))
            # 后处理只做增强；失败时保留已经落盘的基础报告。先写临时文件再
            # 原子替换，避免 python-docx 写到一半失败把原报告截断。
            processed_file = f"{output_file}.postprocess.tmp"
            try:
                from docx import Document
                from modules.service_management.report import sanitize_document
                from modules.inspection.analyzer import collect_issues
                from modules.inspection.report_layout import format_inspection_report

                doc = Document(output_file)
                format_inspection_report(
                    doc, self.db_type, self.context,
                    collect_issues(self.db_type, self.context), self._lang)
                sanitize_document(doc, preserve_network=True).save(processed_file)
                os.replace(processed_file, output_file)
            except Exception as e:
                try:
                    if os.path.exists(processed_file):
                        os.remove(processed_file)
                except OSError:
                    pass
                self._warn_report("报告后处理", e)
            return output_file
        except MemoryError as e:
            self.last_report_error = f'MemoryError: {e}（建议减少巡检范围或增加内存限制）'
            print(f"[ERROR] 内存不足，报告生成失败: {e}")
            print(f"[ERROR] 建议：减少巡检范围或增加 Docker 内存限制 (--memory=4g)")
            return None
        except Exception as e:
            # 不要把渲染层已经记录的真实异常覆盖成一句「报告文件未生成」。
            # Web 层只读取 last_report_error，覆盖后巡检日志就只剩外壳，无法定位。
            self.last_report_error = self._report_failure_message(
                f'{type(e).__name__}: {e}')
            print(f"[ERROR] 生成报告失败: {e}")
            import traceback; traceback.print_exc(file=sys.stdout)
            # 打印更多诊断信息
            print(f"[ERROR] output_file: {output_file}")
            print(f"[ERROR] inspector_name: {inspector_name}")
            print(f"[ERROR] template_file: {getattr(self, 'template_file', 'N/A')}")
            print(f"[ERROR] context keys: {list(self.context.keys()) if hasattr(self, 'context') else 'N/A'}")
            return None

    def _warn_report(self, stage, error):
        """记录报告链路中可降级的失败，供巡检日志和回归测试读取。"""
        detail = f"{type(error).__name__}: {error}"
        if len(detail) > 300:
            detail = detail[:300] + "…"
        message = f"{stage}失败，已跳过：{detail}"
        warnings = getattr(self, '_report_warnings', None)
        if warnings is None:
            warnings = []
            self._report_warnings = warnings
        warnings.append(message)
        print(f"[WARN] {message}")

    def _report_failure_message(self, message, limit=800):
        """把渲染层记录的真实异常附到外层失败信息，避免原因被覆盖。

        ``_fallback_render`` / ``_render_context`` 会先把真实异常写入
        ``last_report_error``（例如「动态渲染失败 ValueError: ...」）；随后
        ``generate_report`` 发现文件不存在时还会抛一层 RuntimeError，Web 层只
        读取 ``last_report_error``，若直接覆盖就只剩「报告文件未生成」。这里在
        外层消息后保留内部原因，巡检日志才能看到真正的失败点。
        """
        inner = str(getattr(self, 'last_report_error', '') or '').strip()
        if limit and len(inner) > limit:
            inner = inner[:limit] + '…'
        if inner and inner not in message:
            return f'{message}；内部原因：{inner}'
        return message

    # ── 辅助方法（所有数据库共用）───────────────────────
    def _load_chapters_from_db(self):
        """从 inspection.db 加载章节结构"""
        try:
            _db_path = require_template_db()
            if not os.path.exists(_db_path):
                return []
            
            _conn = sqlite3.connect(_db_path)
            _cur = _conn.cursor()
            
            # 获取模板 ID
            template_id = self.get_template_id()
            if not template_id:
                _conn.close()
                return []
            
            # 加载章节（章节可选过滤：None=全量；列表=仅选中章；alias='' 因无表别名）
            _chap_frag, _chap_params = build_chapter_filter_sql(self.chapter_ids, alias='')
            _cur.execute(
                "SELECT id, chapter_number, chapter_title_zh, chapter_title_en "
                "FROM inspection_chapter WHERE template_id=?" + _chap_frag + " ORDER BY chapter_number",
                (template_id, *_chap_params))
            
            _chapters = []
            for _ch_row in _cur.fetchall():
                _chapter_id = _ch_row[0]
                _chapter = {
                    'chapter_number': _ch_row[1],
                    'chapter_title_zh': _ch_row[2],
                    'chapter_title_en': _ch_row[3],
                    'queries': []
                }
                
                # 加载查询
                _cur.execute(
                    "SELECT query_key, query_description_zh, query_description_en "
                    "FROM inspection_query WHERE chapter_id=? ORDER BY sort_order, id",
                    (_chapter_id,))
                
                _chapter['queries'] = [
                    {'key': r[0], 'desc_zh': r[1], 'desc_en': r[2]}
                    for r in _cur.fetchall()
                ]
                
                _chapters.append(_chapter)
            
            _conn.close()
            self.context['_chapters'] = _chapters
            print("[OK] 已从 inspection.db 加载 %d 个章节" % len(_chapters))
            return _chapters
            
        except Exception as e:
            print("[WARN] 加载章节结构失败: %s" % e)
            self.context['_chapters'] = []
            return []
    
    def _query_unavailable_reason(self, cursor, sql):
        """Probe optional metadata; an absent/hidden feature stays an evidence gap."""
        from modules.driver_registry import db_family
        family = db_family(self.db_type)
        if family == 'sqlserver':
            from modules.inspection import sqlserver_compat
            reason = sqlserver_compat.optional_feature_reason(
                sql, self._server_version_text(cursor), cursor)
            if reason:
                return reason
        if str(self.db_type or '').lower() == 'kingbase':
            from modules.inspection import kingbase_compat
            reason = kingbase_compat.optional_feature_reason(
                sql, self._server_version_text(cursor), cursor)
            if reason:
                return reason
        if (str(self.db_type or '').lower() in ('postgresql', 'pg', 'postgres')):
            from modules.inspection import postgresql_compat
            reason = postgresql_compat.optional_feature_reason(
                sql, self._server_version_text(cursor), cursor)
            if reason:
                return reason
        if family == 'dm' and 'SYSJOB.SYSJOBS' in sql.upper():
            cursor.execute("SELECT COUNT(*) FROM DBA_OBJECTS WHERE OWNER='SYSJOB' AND OBJECT_NAME='SYSJOBS'")
            if int(cursor.fetchone()[0]) == 0:
                return '未采集：作业系统未初始化或当前账号不可见 SYSJOB.SYSJOBS；请核实作业配置及授权'
        return None

    def _execute_query_safe(self, cursor, sql, item_name=""):
        """安全执行 SQL — 报错时 rollback 当前事务，防止 PostgreSQL 级联失败
        
        返回: {"columns": [...], "data": [...], "_error": "友好错误描述"} 
        _error 键仅在有错误时存在，渲染时用于区分"查询失败"和"无数据"
        """
        used_sql = sql
        try:
            from modules.core.data_security import assert_readonly_sql
            from modules.core.dbapi_compat import fetch_rows
            reason = self._query_unavailable_reason(cursor, sql)
            if reason:
                self._query_errors[item_name] = reason
                self._safe_errors.append(reason)
                self.context.setdefault('_query_status', {})[item_name] = {'status': 'not_applicable', 'reason': reason}
                return {'columns': [], 'data': [], '_unavailable': reason}
            assert_readonly_sql(sql)
            try:
                cursor.execute(sql)
            except Exception as exec_error:
                used_sql = self._retry_replication_sql(cursor, sql, item_name, exec_error)
                if not used_sql:
                    used_sql = self._retry_dm_sql(cursor, sql, item_name, exec_error)
                if not used_sql:
                    used_sql = self._retry_gbase_sql(cursor, sql, item_name, exec_error)
                if not used_sql:
                    used_sql = self._retry_sqlserver_sql(cursor, sql, item_name, exec_error)
                if not used_sql:
                    used_sql = self._retry_kingbase_sql(cursor, sql, item_name, exec_error)
                if not used_sql:
                    used_sql = self._retry_postgresql_sql(cursor, sql, item_name, exec_error)
                if not used_sql:
                    reason = self._dm_optional_unavailable(sql, item_name, exec_error)
                if not used_sql and not reason:
                    reason = self._gbase_optional_unavailable(sql, item_name, exec_error)
                if not used_sql:
                    if reason:
                        self._query_errors[item_name] = reason
                        self._safe_errors.append(reason)
                        self.context.setdefault('_query_status', {})[item_name] = {
                            'status': 'not_applicable', 'reason': reason}
                        return {'columns': [], 'data': [], '_unavailable': reason}
                    raise
            if used_sql != sql:
                self.context.setdefault('_query_sql_used', {})[item_name] = used_sql
                self.context.setdefault('_replication_syntax', {})[item_name] = used_sql
                print(f"[INFO] {item_name}: SQL 已按版本回退为 {used_sql}")
            columns = [str(col[0]) for col in cursor.description]
            data = []
            # 取数走兼容层：JDBC 包装游标（JdbcCursorWrapper）历史上缺
            # fetchmany，直接调用会抛 AttributeError 并被误记为「章节查询失败」。
            rows = fetch_rows(cursor, 1001, strict=True)
            for row in rows[:1000]:
                data.append(dict(zip(columns, row)))
            truncated = len(rows) > 1000 or getattr(cursor, 'truncated', False) is True
            if truncated:
                self._safe_errors.append('查询结果超出安全返回范围，需要缩小范围后复核')
            self.context.setdefault('_query_status', {})[item_name] = {'status': 'collected', 'rows': len(data), 'truncated': truncated}
            return {"columns": columns, "data": data, "_truncated": truncated}
        except Exception as e:
            # 分类错误，生成友好描述
            err_str = str(e)
            friendly = self._classify_sql_error(item_name, err_str)
            self.context.setdefault('_query_status', {})[item_name] = {'status': 'error', 'reason': friendly}
            self._record_permission_failure(item_name, used_sql or sql, e)
            print(f"[WARN] {friendly}")
            # 记录到实例字典和列表，供渲染和"巡检跳过记录"章节使用
            if not hasattr(self, '_safe_errors'):
                self._safe_errors = []
            self._safe_errors.append(friendly)
            if item_name:
                self._query_errors[item_name] = friendly
            # PostgreSQL: 一条 SQL 报错后事务被 abort，必须 rollback 才能继续执行后续 SQL
            if self.conn:
                try:
                    self.conn.rollback()
                except Exception:
                    pass
            return {"columns": [], "data": [], "_error": friendly}

    def _retry_dm_sql(self, cursor, sql, item_name, first_error):
        """达梦结构类错误时按候选链回退；权限/连接错误不回退。"""
        from modules.driver_registry import db_family
        if db_family(self.db_type) != 'dm':
            return ''
        from modules.inspection import dm_compat
        if not dm_compat.is_compatibility_error(first_error):
            return ''

        version = self._server_version_text(cursor)
        for candidate in dm_compat.dm_query_candidates(
                sql, version, item_name, failed_sql=sql):
            if not candidate or candidate == sql:
                continue
            try:
                from modules.core.data_security import assert_readonly_sql
                assert_readonly_sql(candidate)
                if self.conn:
                    try:
                        self.conn.rollback()
                    except Exception:
                        pass
                cursor.execute(candidate)
                self.context.setdefault('_dm_compat_sql', {})[item_name] = candidate
                return candidate
            except Exception as retry_error:
                print(f"[WARN] {item_name}: 达梦候选语句失败（{candidate}）: {retry_error}")
        return ''

    def _dm_optional_unavailable(self, sql, item_name, error):
        """可选 DM 视图缺失时转为“不适用”，避免污染巡检失败率。"""
        from modules.driver_registry import db_family
        if db_family(self.db_type) != 'dm':
            return None
        from modules.inspection import dm_compat
        if not dm_compat.is_compatibility_error(error):
            return None
        return dm_compat.optional_view_reason(sql, item_name)

    def _retry_gbase_sql(self, cursor, sql, item_name, first_error):
        """GBase 8a/8s 结构类错误时按候选链回退。"""
        db_type = str(self.db_type or '').lower()
        if db_type not in ('gbase', 'gbase8s', 'gbase8a'):
            return ''
        from modules.inspection import gbase_compat
        if not gbase_compat.is_gbase_compatibility_error(first_error):
            return ''
        version = self._server_version_text(cursor)
        if db_type == 'gbase8a':
            candidates = gbase_compat.gbase8a_query_candidates(
                sql, version, item_name, failed_sql=sql)
        else:
            candidates = gbase_compat.gbase8s_query_candidates(
                sql, version, item_name, failed_sql=sql)
        for candidate in candidates:
            if not candidate or candidate == sql:
                continue
            try:
                from modules.core.data_security import assert_readonly_sql
                assert_readonly_sql(candidate)
                if self.conn:
                    try:
                        self.conn.rollback()
                    except Exception:
                        pass
                # 不擅自执行 USE VC：self.database 是业务库名，不是虚拟集群名。
                # 当前会话已在目标 VC 内，节点元数据直接按当前 VC 查询。
                cursor.execute(candidate)
                self.context.setdefault('_gbase_compat_sql', {})[item_name] = candidate
                return candidate
            except Exception as retry_error:
                print(f"[WARN] {item_name}: GBase 候选语句失败（{candidate}）: {retry_error}")
        return ''

    def _retry_sqlserver_sql(self, cursor, sql, item_name, first_error):
        """SQL Server 结构类错误时按版本候选链回退。"""
        from modules.driver_registry import db_family
        if db_family(self.db_type) != 'sqlserver':
            return ''
        from modules.inspection import sqlserver_compat
        if not sqlserver_compat.is_sqlserver_compatibility_error(first_error):
            return ''
        version = self._server_version_text(cursor)
        candidates = sqlserver_compat.sqlserver_query_candidates(
            sql, version, item_name, failed_sql=sql)
        for candidate in candidates:
            if not candidate or candidate == sql:
                continue
            try:
                from modules.core.data_security import assert_readonly_sql
                assert_readonly_sql(candidate)
                if self.conn:
                    try:
                        self.conn.rollback()
                    except Exception:
                        pass
                cursor.execute(candidate)
                self.context.setdefault('_sqlserver_compat_sql', {})[item_name] = candidate
                return candidate
            except Exception as retry_error:
                print(f"[WARN] {item_name}: SQL Server 候选语句失败（{candidate}）: {retry_error}")
        return ''

    def _retry_kingbase_sql(self, cursor, sql, item_name, first_error):
        """KingbaseES 结构类错误时按版本/对象前缀候选链回退。"""
        if str(self.db_type or '').lower() != 'kingbase':
            return ''
        from modules.inspection import kingbase_compat
        if not kingbase_compat.is_kingbase_compatibility_error(first_error):
            return ''
        version = self._server_version_text(cursor)
        for candidate in kingbase_compat.kingbase_query_candidates(
                sql, version, item_name, failed_sql=sql):
            if not candidate or candidate == sql:
                continue
            try:
                from modules.core.data_security import assert_readonly_sql
                assert_readonly_sql(candidate)
                if self.conn:
                    try:
                        self.conn.rollback()
                    except Exception:
                        pass
                cursor.execute(candidate)
                self.context.setdefault('_kingbase_compat_sql', {})[item_name] = candidate
                return candidate
            except Exception as retry_error:
                print(f"[WARN] {item_name}: KingbaseES 候选语句失败（{candidate}）: {retry_error}")
        return ''

    def _retry_postgresql_sql(self, cursor, sql, item_name, first_error):
        """PostgreSQL 结构类错误时按版本候选链回退。"""
        if str(self.db_type or '').lower() not in ('postgresql', 'pg', 'postgres'):
            return ''
        from modules.inspection import postgresql_compat
        if not postgresql_compat.is_postgresql_compatibility_error(first_error):
            return ''
        version = self._server_version_text(cursor)
        for candidate in postgresql_compat.postgresql_query_candidates(
                sql, version, item_name, failed_sql=sql):
            if not candidate or candidate == sql:
                continue
            try:
                from modules.core.data_security import assert_readonly_sql
                assert_readonly_sql(candidate)
                if self.conn:
                    try:
                        self.conn.rollback()
                    except Exception:
                        pass
                cursor.execute(candidate)
                self.context.setdefault('_postgresql_compat_sql', {})[item_name] = candidate
                return candidate
            except Exception as retry_error:
                print(f"[WARN] {item_name}: PostgreSQL 候选语句失败（{candidate}）: {retry_error}")
        return ''

    def _gbase_optional_unavailable(self, sql, item_name, error):
        """GBase 8a 可选监控视图缺失时转为“不适用”。"""
        if str(self.db_type or '').lower() != 'gbase8a':
            return None
        from modules.inspection import gbase_compat
        if not gbase_compat.is_gbase_compatibility_error(error):
            return None
        return gbase_compat.optional_view_reason(sql, item_name)

    def _retry_replication_sql(self, cursor, sql, item_name, first_error):
        """复制状态语句报语法错时按候选链重试。

        MySQL 8.4 删除了 SHOW MASTER/SLAVE STATUS；模板与历史库里仍是旧语句。
        这里只在错误属于语法/未知命令且查询键属于复制状态时回退，其它错误
        保持原有分类逻辑，避免掩盖权限或连接问题。

        Returns:
            成功时返回实际执行的 SQL；无可用候选时返回空字符串。
        """
        from modules.inspection import replication_sql as repl
        if not repl.is_replication_key(item_name) or not repl.is_syntax_error(first_error):
            return ''
        candidates = repl.replication_query_candidates(
            self.db_type, self._server_version_text(cursor), item_name, sql)
        for candidate in candidates:
            try:
                from modules.core.data_security import assert_readonly_sql
                assert_readonly_sql(candidate)
                if self.conn:
                    try:
                        self.conn.rollback()
                    except Exception:
                        pass
                cursor.execute(candidate)
                return candidate
            except Exception as retry_error:
                print(f"[WARN] {item_name}: 候选语句失败（{candidate}）: {retry_error}")
        return ''
    
    def _analyze_health_status(self):
        """健康评分"""
        alerts_critical = []
        alerts_warning = []
        
        # 1. 表空间使用率
        ts_list = self.context.get('tablespace', [])
        if ts_list and isinstance(ts_list, list):
            for ts in ts_list:
                if not isinstance(ts, dict): continue
                used_pct = self._safe_float_val(ts.get('USED_PCT') or ts.get('used_pct', 0))
                name = ts.get('TABLESPACE_NAME', ts.get('tablespace_name', '?'))
                total_bytes = self._safe_float_val(ts.get('TOTAL_BYTES') or ts.get('total_bytes', 0))
                free_bytes = self._safe_float_val(ts.get('FREE_BYTES') or ts.get('free_bytes', 0))
                total_mb = total_bytes / 1024 / 1024
                free_mb = free_bytes / 1024 / 1024
                
                if used_pct >= 95:
                    alerts_critical.append(
                        f"[紧急] 表空间 {name} 使用率 {used_pct:.1f}% "
                        f"(总计 {total_mb:.0f}MB，剩余 {free_mb:.0f}MB)，需立即扩容"
                    )
                elif used_pct >= 85:
                    alerts_warning.append(
                        f"[关注] 表空间 {name} 使用率 {used_pct:.1f}% "
                        f"(剩余 {free_mb:.0f}MB)，建议提前规划扩容"
                    )
        
        # 2. 会话数接近上限
        sess = self.context.get('sessions', [])
        limit = self.context.get('session_limit', [])
        if sess and limit and isinstance(sess, list) and isinstance(limit, list):
            try:
                total = self._safe_int_val(sess[0].get('TOTAL_SESSIONS', 0))
                max_proc = 0
                for lim in limit:
                    if isinstance(lim, dict) and lim.get('NAME', '') == 'processes':
                        max_proc = self._safe_int_val(lim.get('VALUE', 0))
                        break
                if max_proc > 0 and total > 0:
                    pct = total * 100 / max_proc
                    if pct >= 95:
                        alerts_critical.append(f"[紧急] 会话数 {total}/{max_proc} ({pct:.0f}%)，即将耗尽资源")
                    elif pct >= 85:
                        alerts_warning.append(f"[关注] 会话数 {total}/{max_proc} ({pct:.0f}%)，接近上限")
            except (IndexError, KeyError, TypeError):
                pass
        
        # 3. 锁等待与阻塞链
        blocked = self.context.get('blocked', [])
        blocking_detail = self.context.get('lock_blocking', [])
        deadlock = self.context.get('lock_deadlock', [])
        long_trx = self.context.get('lock_long_trx', [])
        
        # 3.1 锁等待计数
        if blocked and isinstance(blocked, list):
            lock_cnt = len(blocked)
            if lock_cnt >= 5:
                alerts_critical.append(f"[紧急] 发现 {lock_cnt} 个锁等待，可能导致业务阻塞")
            elif lock_cnt >= 2:
                alerts_warning.append(f"[关注] 发现 {lock_cnt} 个锁等待，建议排查")
        
        # 3.2 锁阻塞链详情
        if blocking_detail and isinstance(blocking_detail, list):
            blocking_cnt = len(blocking_detail)
            if blocking_cnt > 0:
                # 提取阻塞者与被阻塞者信息
                blocker_users = set()
                waiter_users = set()
                max_wait_ms = 0
                for bd in blocking_detail:
                    if not isinstance(bd, dict): continue
                    blocker_users.add(bd.get('blocker_user', ''))
                    waiter_users.add(bd.get('waiter_user', ''))
                    wait_ms = self._safe_int_val(bd.get('wait_ms', 0))
                    if wait_ms > max_wait_ms:
                        max_wait_ms = wait_ms
                alerts_warning.append(
                    f"[关注] 发现 {blocking_cnt} 个锁阻塞链，"
                    f"阻塞者: {', '.join(u for u in blocker_users if u)}，"
                    f"最长等待: {max_wait_ms}ms"
                )
        
        # 3.3 死锁检测
        if deadlock and isinstance(deadlock, list):
            dl_count = self._safe_int_val(deadlock[0].get('deadlock_count', 0)) if deadlock else 0
            if dl_count > 0:
                alerts_critical.append(f"[紧急] 检测到 {dl_count} 个死锁，需立即处理")
        
        # 3.4 长事务（>60秒）
        if long_trx and isinstance(long_trx, list):
            long_trx_cnt = len(long_trx)
            if long_trx_cnt > 0:
                max_dur = 0
                long_trx_users = set()
                for lt in long_trx:
                    if not isinstance(lt, dict): continue
                    dur = self._safe_int_val(lt.get('duration_sec', 0))
                    if dur > max_dur:
                        max_dur = dur
                    long_trx_users.add(lt.get('USER_NAME', ''))
                if max_dur > 300:  # > 5 分钟
                    alerts_critical.append(
                        f"[紧急] 发现 {long_trx_cnt} 个长事务，最长 {max_dur} 秒，"
                        f"用户: {', '.join(u for u in long_trx_users if u)}"
                    )
                else:
                    alerts_warning.append(
                        f"[关注] 发现 {long_trx_cnt} 个长事务（>60秒），最长 {max_dur} 秒"
                    )
        
        # 4. 无效对象
        invalid = self.context.get('invalid_cnt', [])
        if invalid and isinstance(invalid, list):
            total_invalid = sum(self._safe_int_val(iv.get('INVALID_COUNT', 0)) for iv in invalid if isinstance(iv, dict))
            if total_invalid >= 20:
                alerts_warning.append(f"[关注] 存在 {total_invalid} 个无效对象，建议编译或清理")
            elif total_invalid > 0:
                pass
        
        # 5. 系统内存
        sys_info = self.context.get('system_info', {})
        mem = sys_info.get('memory', {}) if isinstance(sys_info, dict) else {}
        if isinstance(mem, dict):
            mem_pct = self._safe_float_val(mem.get('usage_percent', 0))
            if mem_pct >= 95:
                alerts_critical.append(f"[紧急] 系统内存使用率 {mem_pct:.1f}%，存在 OOM 风险")
            elif mem_pct >= 90:
                alerts_warning.append(f"[关注] 系统内存使用率 {mem_pct:.1f}%")
        
        # 6. 磁盘空间
        disks = sys_info.get('disk_list', []) if isinstance(sys_info, dict) else []
        if disks and isinstance(disks, list):
            for d in disks:
                if not isinstance(d, dict): continue
                mp = d.get('mountpoint', '/')
                if mp in IGNORE_MOUNTS: continue
                usage = self._safe_float_val(d.get('usage_percent', 0))
                if usage >= 98:
                    alerts_critical.append(f"[紧急] 磁盘 {mp} 使用率 {usage:.1f}%，即将写满")
                elif usage >= 90:
                    alerts_warning.append(f"[关注] 磁盘 {mp} 使用率 {usage:.1f}%")
        
        # ── 综合评分 ─────────────────────────────────
        critical_n = len(alerts_critical)
        warning_n = len(alerts_warning)
        score = 100.0 - critical_n * 15 - warning_n * 5
        score = max(0, min(100, score))
        
        if critical_n > 0:
            status = self._t(f'report.{self.db_type}_status_critical', default='严重')
        elif warning_n >= 4:
            status = self._t(f'report.{self.db_type}_status_warning', default='警告')
        elif warning_n > 0:
            status = self._t(f'report.{self.db_type}_status_general', default='一般')
        else:
            status = self._t(f'report.{self.db_type}_health_status_ok', default='健康')
        
        return {
            "status": status,
            "score": round(score, 1),
            "critical_count": critical_n,
            "warning_count": warning_n,
            "alerts": alerts_critical + alerts_warning
        }
    
    def _basic_risk_check(self):
        """基础风险检查"""
        ts_list = self.context.get('tablespace', [])
        for ts in ts_list:
            if not isinstance(ts, dict): continue
            used_pct = self._safe_float_val(ts.get('USED_PCT', 0))
            name = ts.get('TABLESPACE_NAME', '?')
            if used_pct > 90:
                self.context['auto_analyze'].append({
                    'col1': f'表空间 {name}', 'col2': '高风险',
                    'col3': f'表空间使用率 {used_pct:.1f}%，超过 90% 告警线',
                    'col4': '高', 'col5': 'DBA',
                    'fix_sql': f"-- 查询表空间使用情况:\nSELECT * FROM DBA_TABLESPACES WHERE NAME='{name}';"
                })
            elif used_pct > 80:
                self.context['auto_analyze'].append({
                    'col1': f'表空间 {name}', 'col2': '中风险',
                    'col3': f'表空间使用率 {used_pct:.1f}%，建议关注',
                    'col4': '中', 'col5': 'DBA', 'fix_sql': ''
                })
        
        sess = self.context.get('sessions', [])
        limit = self.context.get('session_limit', [])
        if sess and limit:
            total = self._safe_int_val(sess[0], 'TOTAL_SESSIONS')
            max_sess = 0
            for l in limit:
                if isinstance(l, dict) and l.get('NAME') == 'processes':
                    max_sess = self._safe_int_val(l, 'VALUE')
                    break
            if max_sess > 0 and (total / max_sess) * 100 > 85:
                self.context['auto_analyze'].append({
                    'col1': '会话数接近上限', 'col2': '高风险',
                    'col3': f'当前会话 {total} / 上限 {max_sess}',
                    'col4': '高', 'col5': 'DBA',
                    'fix_sql': '-- 查看会话:\nSELECT * FROM V$SESSION WHERE TYPE=\'USER\';'
                })
        
        mem = self.context.get('system_info', {}).get('memory', {})
        if isinstance(mem, dict) and mem.get('usage_percent', 0) > 90:
            self.context['auto_analyze'].append({
                'col1': '系统内存紧张', 'col2': '高风险',
                'col3': f'内存使用率 {mem["usage_percent"]:.1f}%',
                'col4': '高', 'col5': '系统管理员', 'fix_sql': ''
            })
        
        for disk in self.context.get('system_info', {}).get('disk_list', []):
            if not isinstance(disk, dict): continue
            mp = disk.get('mountpoint', '/')
            if mp in IGNORE_MOUNTS: continue
            usage = self._safe_float_val(disk.get('usage_percent', 0))
            if usage > 90:
                self.context['auto_analyze'].append({
                    'col1': f'磁盘空间不足 ({mp})', 'col2': '高风险',
                    'col3': f'磁盘 {mp} 使用率 {usage:.1f}%',
                    'col4': '高', 'col5': '系统管理员', 'fix_sql': ''
                })
    
    def _t(self, key):
        """i18n 翻译"""
        try:
            from i18n import t
            return t(key, self._lang)
        except Exception:
            return key
    
    def _safe_float_val(self, val, default=0.0):
        try:
            if val is None: return default
            return float(str(val).replace(',', '').replace('%', '').strip())
        except (ValueError, TypeError):
            return default
    
    def _safe_int_val(self, val, default=0):
        try:
            if val is None: return default
            return int(str(val).replace(',', '').strip())
        except (ValueError, TypeError):
            return default
    
    def print_progress_bar(self, iteration, total, prefix='', suffix='', decimals=1, length=50, fill='█'):
        """打印进度条"""
        percent = ("{0:." + str(decimals) + "f}").format(100 * (iteration / float(total)))
        filled_length = int(length * iteration // total)
        bar = fill * filled_length + '-' * (length - filled_length)
        print(f'\r{prefix} |{bar}| {percent}% {suffix}', end='\r')
        if iteration == total:
            print()
    
    def _load_word_template(self, inspector_name="Jack"):
        """加载 Word 模板（创建中文封面模板，支持 docxtpl 渲染）"""
        # 延迟导入 docx 相关模块
        from docx import Document
        from docx.shared import Pt, RGBColor, Inches, Cm
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.enum.table import WD_TABLE_ALIGNMENT
        from docx.oxml.ns import qn
        from docx.oxml import parse_xml
        
        template_path = os.path.join(str(PROJECT_ROOT), "templates")
        tpl_file = os.path.join(template_path, f"{self.db_type}_wordtemplates_v1.0.docx")
        
        if os.path.exists(tpl_file):
            return tpl_file
        
        # 创建模板（中文封面）
        doc = Document()
        
        db_type_display = {
            'dm8': 'DM8', 'mysql': 'MySQL', 'mariadb': 'MariaDB', 'postgresql': 'PostgreSQL',
            'oracle': 'Oracle', 'sqlserver': 'SQL Server',
            'tidb': 'TiDB', 'ivorysql': 'IvorySQL', 'halodb': 'HaloDB',
            'mongodb': 'MongoDB'
        }.get(self.db_type, self.db_type.upper())
        
        # Logo
        logo_path = str(paths.LOGO_PATH)
        if os.path.exists(logo_path):
            try:
                logo_para = doc.add_paragraph()
                logo_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
                logo_run = logo_para.add_run()
                logo_run.add_picture(logo_path, width=Cm(3.5))
            except Exception as e:
                self._warn_report("写入模板 Logo", e)
        else:
            self._warn_report("写入模板 Logo", FileNotFoundError(logo_path))
        
        # 主标题（中文）
        title_para = doc.add_paragraph()
        title_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        title_run = title_para.add_run(f'{db_type_display} 数据库健康巡检报告')
        title_run.font.size = Pt(28)
        title_run.font.bold = True
        title_run.font.color.rgb = RGBColor(15, 75, 135)
        title_run.font.name = '微软雅黑'
        title_run._element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')
        
        # 副标题（英文）
        sub_para = doc.add_paragraph()
        sub_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        sub_run = sub_para.add_run('Database Health Inspection Report')
        sub_run.font.size = Pt(14)
        sub_run.font.italic = True
        sub_run.font.color.rgb = RGBColor(100, 100, 100)
        sub_run.font.name = 'Times New Roman'
        
        doc.add_paragraph()
        
        # 封面信息表格
        info_table = doc.add_table(rows=5, cols=2, style='Table Grid')
        info_table.autofit = True  # 根据窗口自动调整表格宽度
        info_labels = ['服务器地址', '实例启动时间', '巡检结果', '巡检人员', '报告生成时间']
        for i, label in enumerate(info_labels):
            row = info_table.rows[i]
            row.cells[0].text = label
            row.cells[1].text = ''  # 空值，由渲染时填充
            for cell in row.cells:
                cell.paragraphs[0].runs[0].font.name = '微软雅黑'
                cell.paragraphs[0].runs[0]._element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')
                cell.paragraphs[0].runs[0].font.size = Pt(10.5)
                if cell == row.cells[0]:
                    from docx.oxml.ns import nsdecls
                    shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="336699"/>')
                    cell._tc.get_or_add_tcPr().append(shading)
                    cell.paragraphs[0].runs[0].font.color.rgb = RGBColor(255, 255, 255)
                    cell.paragraphs[0].runs[0].font.bold = True
        
        doc.add_page_break()
        
        os.makedirs(template_path, exist_ok=True)
        doc.save(tpl_file)
        return tpl_file
    
    def _render_context(self, output_file, inspector_name="Jack"):
        """从数据库加载模板配置，渲染 _chapters 到 context"""
        try:
            from modules.inspection.dal import (
                get_default_template,
                get_chapters_by_template,
                get_queries_by_chapter,
            )

            # 1. 获取当前 db_type 的默认模板
            from modules.inspection.dal import get_template
            selected_id = self.get_template_id()
            template = get_template(selected_id) if selected_id is not None else None
            if not template:
                print(f"[WARN] 未找到 {self.db_type} 的模板配置，跳过章节渲染")
                self.context['_chapters'] = []
                return self._fallback_render(output_file, inspector_name)

            template_id = template['id']
            tpl_name = template.get('template_name_zh', '') or template.get('template_name', '')
            print(f"[INFO] 使用模板: {tpl_name} (id={template_id})")

            # 2. 加载章节和查询（章节可选过滤：仅保留选中章；固定四章在 _append_chapters 另行追加）
            chapters = get_chapters_by_template(template_id, chapter_ids=self.chapter_ids)
            _chapters = []

            total_queries = 0
            for ch in chapters:
                chapter_id = ch['id']
                queries = get_queries_by_chapter(chapter_id)
                chapter_queries = []
                for q in queries:
                    q_key = q['query_key']
                    sql = q.get('query_sql', '')
                    desc_zh = q.get('query_description_zh', '') or ''
                    desc_en = q.get('query_description_en', '') or ''
                    name_zh = q.get('query_name_zh', '') or ''
                    name_en = q.get('query_name_en', '') or ''

                    # 数据已在 collect_data 阶段执行并存入 self.context，此处直接使用
                    if q_key not in self.context:
                        self.context[q_key] = []

                    chapter_queries.append({
                        'key': q_key,
                        'query_key': q_key,
                        'query_sql': sql,
                        'query_name_zh': name_zh,
                        'query_name_en': name_en,
                        'enabled': bool(q.get('enabled', True)),
                        'query_description_zh': desc_zh,
                        'query_description_en': desc_en,
                    })
                    total_queries += 1

                _chapters.append({
                    'chapter_number': ch.get('chapter_number', ch.get('sort_order', 0)),
                    'chapter_title_zh': ch.get('chapter_title_zh', ''),
                    'chapter_title_en': ch.get('chapter_title_en', ''),
                    'queries': chapter_queries,
                })

            # 仅保留含查询的章节，并重排章节序号为连续的 1..N
            # （无论用户选中哪些章，报告中章节序号必须连续）
            _chapters = [c for c in _chapters if c.get('queries')]
            for _idx, _ch in enumerate(_chapters, start=1):
                _ch['chapter_number'] = _idx
            self.context['_chapters'] = _chapters
            print(f"[INFO] 已加载 {len(_chapters)} 个章节，共 {total_queries} 个查询")

            # 3. 填充必要的 context 字段（兼容旧逻辑）
            required_keys = ['auto_analyze', 'version', 'co_name', 'system_info']
            for key in required_keys:
                if key not in self.context or not self.context[key]:
                    if key == 'auto_analyze':
                        self.context[key] = []
                    elif key == 'version':
                        self.context[key] = [{'VERSION': 'Unknown'}]
                    elif key == 'system_info':
                        self.context[key] = {}
                    elif key == 'co_name':
                        self.context[key] = [{'DB_NAME': f'{self.user}@{self.host}:{self.port}'}]
                    else:
                        self.context[key] = [{'placeholder': self._t("report.data_missing")}]

            if not self.context.get('system_info', {}).get('disk_list'):
                self.context.setdefault('system_info', {})['disk_list'] = []
                self.context['system_info']['disk_collection_status'] = 'not_collected'

            self.context.update({"report_time": datetime.now().strftime('%Y-%m-%d %H:%M:%S')})
            self.context.update({"inspector_name": inspector_name})

            problem_count = len(self.context.get("auto_analyze", []))
            self.context.update({"problem_count": problem_count})

            if problem_count == 0: health_status = self._t("report.health_excellent")
            elif problem_count <= 3: health_status = self._t("report.health_good")
            elif problem_count <= 6: health_status = self._t("report.health_fair")
            else: health_status = self._t("report.health_attention")
            if self._safe_errors or self._query_errors:
                health_status = '数据采集不完整，待复核'
                self.context['collection_status'] = 'incomplete'
            self.context.update({"health_status": health_status})

            # 4. 执行基线配置检查
            self._check_baselines()
            
            for warning in getattr(self.conn,'warnings',[]):
                if warning not in self._safe_errors:self._safe_errors.append(warning)
            if self._safe_errors:
                self.context['collection_status']='incomplete'
                self.context['health_status']='采集不完整，需复核SQL限制与未完成项'
            # 5. 调用 fallback 渲染
            return self._fallback_render(output_file, inspector_name)
        
        except Exception as e:
            self.last_report_error = f'渲染上下文失败 {type(e).__name__}: {e}'
            print(f"[ERROR] 渲染上下文失败: {e}")
            import traceback; traceback.print_exc(file=sys.stdout)
            return False
    
    def _check_baselines(self):
        """执行基线配置检查，结果存入 self.context['baseline_results']"""
        try:
            from modules.inspection.dal import get_baselines_by_db_type
            
            baselines = get_baselines_by_db_type(self.db_type, enabled_only=True, include_family=True)
            if not baselines:
                print(f"[INFO] 未找到 {self.db_type} 的基线配置")
                self.context['baseline_results'] = []
                self.context['baseline_issues'] = []
                return
            
            results = []
            baseline_issues = []
            baseline_sqls = {}
            for bl in baselines:
                param_name = bl['param_name']
                query_sql = bl['query_sql']
                baseline_sqls[param_name] = query_sql
                operator = bl['operator']
                expected_value = bl['expected_value']
                expected_value_min = bl['expected_value_min']
                expected_value_max = bl['expected_value_max']
                risk_level = bl['risk_level']
                description_zh = bl.get('description_zh', '')
                description_en = bl.get('description_en', '')
                
                # Galera 专属基线（wsrep_on / wsrep_cluster_address）仅对真正的 Galera 集群节点有意义。
                # 独立（非集群）MariaDB 上这两个变量本就为空 / 为 OFF，若照常判定会误报为风险。
                # 仅当 wsrep_on=ON 时才检查，否则标记为 SKIP 跳过（SKIP 不会进入风险章节，无噪声）。
                if self.db_type == 'mariadb' and param_name in ('wsrep_on', 'wsrep_cluster_address'):
                    try:
                        _wc = self.conn.cursor()
                        _wc.execute("SHOW VARIABLES LIKE 'wsrep_on'")
                        _wr = _wc.fetchone()
                        _wc.close()
                        _wsrep_on_val = _wr[1] if _wr and len(_wr) >= 2 else ''
                    except Exception:
                        _wsrep_on_val = ''
                    if str(_wsrep_on_val).strip().upper() != 'ON':
                        results.append({
                            'param_name': param_name,
                            'current_value': 'N/A (非集群节点)',
                            'expected_value': expected_value,
                            'operator': operator,
                            'status': 'SKIP',
                            'risk_level': risk_level,
                            'description_zh': description_zh,
                            'description_en': description_en,
                            'message': '非 Galera 集群节点，跳过检查',
                        })
                        continue

                # 执行查询获取当前值
                try:
                    _cur = self.conn.cursor() if self.conn else None
                    if not _cur:
                        raise Exception("数据库连接已关闭")
                    from modules.core.data_security import assert_readonly_sql
                    query_sql = query_sql.strip().rstrip(';').strip()
                    assert_readonly_sql(query_sql)
                    _cur.execute(query_sql)
                    rows = _cur.fetchall()
                    _cur.close()
                    
                    if not rows:
                        # 空结果集 ≠ 无法判定，绝大多数情况是「参数名或视图名写错」。
                        # 标记 data_suspect，并在本轮结束后汇总告警：否则一条错名的
                        # 基线会永远显示 UNKNOWN，既不误报也查不出，等于白占一条。
                        results.append({
                            'param_name': param_name,
                            'current_value': 'N/A',
                            'expected_value': expected_value,
                            'operator': operator,
                            'status': 'UNKNOWN',
                            'risk_level': risk_level,
                            'description_zh': description_zh,
                            'description_en': description_en,
                            'message': '查询无返回结果',
                            'data_suspect': True,
                        })
                        continue
                    
                    # 智能获取当前值：支持单列和多列查询
                    # - 单列查询（如 SELECT LOG_MODE FROM V$DATABASE）：取第1列
                    # - 多列查询（如 SELECT NAME, VALUE FROM V$PARAMETER）：取最后一列（VALUE）
                    if rows[0]:
                        if len(rows[0]) >= 2:
                            # 多列：取最后一列（通常是 VALUE 列）
                            current_value = str(rows[0][-1])
                        else:
                            # 单列：直接取值
                            current_value = str(rows[0][0])
                    else:
                        current_value = 'N/A'
                    
                    print(f"[DEBUG] 基线检查: {param_name}, 当前值={current_value}")
                    
                    # 执行基线对比
                    status = self._compare_baseline(
                        current_value, operator,
                        expected_value, expected_value_min, expected_value_max
                    )
                    
                    results.append({
                        'param_name': param_name,
                        'current_value': current_value,
                        'expected_value': expected_value,
                        'expected_value_min': expected_value_min,
                        'expected_value_max': expected_value_max,
                        'operator': operator,
                        'status': status,
                        'risk_level': risk_level,
                        'description_zh': description_zh,
                        'description_en': description_en,
                    })
                    
                except Exception as e:
                    self._record_permission_failure('基线：' + param_name, query_sql, e)
                    error_str = str(e)
                    # PG/IvorySQL: 回滚防止事务级联 abort
                    if self.db_type in ('pg', 'ivorysql', 'halodb') and self.conn:
                        try:
                            self.conn.rollback()
                        except Exception:
                            pass
                    # MySQL: 不存在 query_cache_size 等系统变量时跳过
                    if 'Unknown system variable' in error_str:
                        results.append({
                            'param_name': param_name,
                            'current_value': 'N/A (变量不存在)',
                            'expected_value': expected_value,
                            'operator': operator,
                            'status': 'SKIP',
                            'risk_level': risk_level,
                            'description_zh': description_zh,
                            'description_en': description_en,
                            'message': '当前版本不存在此系统变量'
                        })
                    # PG/IvorySQL: 不存在的配置参数跳过（如非 ORAMODE 下的 ivorysql.oracle_compatibility）
                    elif 'unrecognized configuration parameter' in error_str:
                        results.append({
                            'param_name': param_name,
                            'current_value': 'N/A (参数不存在)',
                            'expected_value': expected_value,
                            'operator': operator,
                            'status': 'SKIP',
                            'risk_level': risk_level,
                            'description_zh': description_zh,
                            'description_en': description_en,
                            'message': '当前版本不存在此配置参数'
                        })
                    else:
                        print(f"[WARN] 基线检查失败: {param_name}, 错误: {e}")
                        results.append({
                            'param_name': param_name,
                            'current_value': 'ERROR',
                            'expected_value': expected_value,
                            'operator': operator,
                            'status': 'ERROR',
                            'risk_level': risk_level,
                            'description_zh': description_zh,
                            'description_en': description_en,
                            'message': error_str
                        })
            
            self.context['baseline_results'] = results
            print(f"[INFO] 基线检查完成，共 {len(results)} 项")

            # ── 基线命中统计 ────────────────────────────────────────────
            # 业务要求「接入时看巡检日志的基线命中条数」。没有这行统计时，
            # 参数名写错的条目只会安静地停在 UNKNOWN，运维无法判断某产品到底
            # 有多少条基线真正取到了数。这里把命中率显式打出来。
            _stats = {'total': len(results), 'pass': 0, 'fail': 0,
                      'unknown': 0, 'skip': 0, 'error': 0}
            _suspect = []
            for _r in results:
                _st = str(_r.get('status') or '').upper()
                if _st == 'PASS':
                    _stats['pass'] += 1
                elif _st == 'FAIL':
                    _stats['fail'] += 1
                elif _st == 'SKIP':
                    _stats['skip'] += 1
                elif _st == 'ERROR':
                    _stats['error'] += 1
                else:
                    _stats['unknown'] += 1
                if _r.get('data_suspect'):
                    _suspect.append(_r.get('param_name', ''))
            _effective = _stats['pass'] + _stats['fail']
            _stats['effective'] = _effective
            _stats['hit_pct'] = (round(_effective / _stats['total'] * 100, 1)
                                 if _stats['total'] else 0.0)
            _stats['suspect_params'] = _suspect
            self.context['baseline_stats'] = _stats
            print("[INFO] 基线命中统计(%s): 共 %d 项 / 有效 %d / 通过 %d / 不符 %d / "
                  "空集 %d / 跳过 %d / 错误 %d → 命中率 %.1f%%" % (
                      self.db_type, _stats['total'], _effective, _stats['pass'],
                      _stats['fail'], _stats['unknown'], _stats['skip'],
                      _stats['error'], _stats['hit_pct']))
            if _suspect:
                print("[WARN] %d 条基线查询返回空集，参数名或视图名可能写错"
                      "（接入新实例时请手工执行 query_sql 确认非空）: %s" % (
                          len(_suspect), ', '.join(_suspect[:20])))
            
            # 将失败的基线检查结果添加到 auto_analyze（风险与建议章节）
            # 这样即使插件的智能分析为空，风险与建议章节也会显示基线问题
            if not self.context.get('auto_analyze'):
                self.context['auto_analyze'] = []
            
            # 获取已有的 auto_analyze 问题项，避免重复添加
            existing_items = set()
            for item in self.context.get('auto_analyze', []):
                existing_items.add(item.get('col1', ''))
            
            for result in results:
                status = result.get('status', '')
                param_name = result.get('param_name', '')
                
                # 只添加 FAIL 和 ERROR 状态的基线问题
                if status in ('FAIL', 'ERROR') and param_name not in existing_items:
                    current_value = result.get('current_value', '')
                    expected_value = result.get('expected_value', '')
                    risk_level = result.get('risk_level', 'MEDIUM')
                    desc_zh = result.get('description_zh', f'{param_name} 配置不符合要求')
                    
                    issue_item = {
                        'col1': f'基线: {param_name}',
                        'col2': risk_level,
                        'col3': f'当前值={current_value}, 期望值={self._baseline_expected_display(result)}',
                        'col4': desc_zh,
                        'col5': 'HIGH' if risk_level == 'HIGH' else ('MEDIUM' if risk_level == 'MEDIUM' else 'LOW'),
                        'fix_sql': "-- 复核实际值，参数调整按数据库版本及变更流程执行。\n"
                                   + baseline_sqls[param_name],
                    }
                    self.context['auto_analyze'].append(issue_item)
                    baseline_issues.append(issue_item)
                    existing_items.add(param_name)
            
            # 基线问题单独留一份。部分插件在 _check_baselines() 之后会用
            # smart_analyze_* 整体覆盖 auto_analyze，只保留 auto_analyze 会导致
            # 基线 FAIL/ERROR 在最终报告和巡检历史中全部消失。
            self.context['baseline_issues'] = baseline_issues

            if self.context.get('auto_analyze'):
                print(f"[INFO] 已将基线失败项添加到风险与建议，共 {len(self.context['auto_analyze'])} 项")
            
        except Exception as e:
            print(f"[ERROR] 基线检查失败: {e}")
            import traceback; traceback.print_exc(file=sys.stdout)
            self.context['baseline_results'] = []
            self.context['baseline_issues'] = []

    def _set_paragraph_shading(self, paragraph, fill_hex):
        """为段落设置背景底纹。python-docx 无原生 API，需直接操作 OOXML（w:shd 元素）。"""
        from docx.oxml.ns import qn
        from docx.oxml import OxmlElement
        pPr = paragraph._p.get_or_add_pPr()
        shd = pPr.find(qn('w:shd'))
        if shd is None:
            shd = OxmlElement('w:shd')
            pPr.append(shd)
        shd.set(qn('w:val'), 'clear')
        shd.set(qn('w:color'), 'auto')
        shd.set(qn('w:fill'), fill_hex)

    def _render_markdown_to_doc(self, doc, md_text, chapter_num=None):
        """将 Markdown 文本渲染为 Word 段落（支持标题、粗体、斜体、列表、代码块）

        Args:
            doc: Document 对象
            md_text: Markdown 文本
            chapter_num: 章节号（如 21），用于给 ## 子标题加序号 21.1, 21.2...
        """
        import re
        from docx.oxml.ns import qn
        from docx.shared import RGBColor, Pt, Cm
        
        lines = md_text.split('\n')
        # 去除首尾空行，避免渲染出多余空白段落
        while lines and not lines[0].strip():
            lines.pop(0)
        while lines and not lines[-1].strip():
            lines.pop()

        i = 0
        sub_heading_idx = 0  # 子标题计数器
        prev_blank = False   # 用于合并连续空行

        while i < len(lines):
            line = lines[i]
            stripped = line.strip()

            # 空行 — 连续空行只保留一个
            if not stripped:
                if not prev_blank:
                    doc.add_paragraph()
                prev_blank = True
                i += 1
                continue
            prev_blank = False

            # 标题 # ## ###
            heading_match = re.match(r'^(#{1,6})\s+(.*)', stripped)
            if heading_match:
                level = min(len(heading_match.group(1)), 6)
                title_text = heading_match.group(2).strip()

                # ## 标题（h2）加上子章节序号：如 21.1 重点关注
                if level == 2 and chapter_num is not None:
                    sub_heading_idx += 1
                    title_text = f'{chapter_num}.{sub_heading_idx} {title_text}'

                p = doc.add_paragraph(style=f'Heading {min(6, level + 2)}')
                r = p.add_run(title_text)
                r.font.name = '微软雅黑'
                r._element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')
                r.font.bold = True
                r.font.size = Pt(max(9, 18 - level * 2))
                r.font.color.rgb = RGBColor(0, 51, 102)
                i += 1
                continue

            # 代码块 ``` ... ```
            if stripped.startswith('```'):
                code_lines = []
                i += 1
                while i < len(lines) and not lines[i].strip().startswith('```'):
                    code_lines.append(lines[i])
                    i += 1
                if i < len(lines):
                    i += 1  # skip closing ```
                if code_lines:
                    p = doc.add_paragraph()
                    p.paragraph_format.left_indent = Cm(1)
                    self._set_paragraph_shading(p, 'F5F5F5')
                    r = p.add_run('\n'.join(code_lines).strip())
                    r.font.name = 'Consolas'
                    r.font.size = Pt(9)
                    r.font.color.rgb = RGBColor(0, 0, 0)
                continue

            # 无序列表项 - xxx / * xxx
            ul_match = re.match(r'^[\-\*]\s+(.*)', stripped)
            if ul_match:
                content = ul_match.group(1)
                p = doc.add_paragraph(style='List Bullet')
                self._add_inline_md_runs(p, content)
                i += 1
                continue

            # 有序列表项 1. xxx
            ol_match = re.match(r'^\d+\.\s+(.*)', stripped)
            if ol_match:
                content = ol_match.group(1)
                p = doc.add_paragraph(style='List Number')
                self._add_inline_md_runs(p, content)
                i += 1
                continue

            # 分割行 ---
            if re.match(r'^(-{3,}|\*{3,}|_{3,})$', stripped):
                doc.add_paragraph()
                i += 1
                continue

            # 普通段落
            p = doc.add_paragraph()
            self._add_inline_md_runs(p, stripped)
            i += 1

    def _add_inline_md_runs(self, paragraph, text):
        """在段落中解析内联 Markdown（粗体、斜体、行内代码）并添加 run"""
        import re
        from docx.oxml.ns import qn
        from docx.shared import Pt, RGBColor
        
        def make_run(par, txt, bold=False, italic=False, code=False):
            r = par.add_run(txt)
            r.font.name = 'Consolas' if code else '微软雅黑'
            r._element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')
            r.font.size = Pt(10.5)
            r.font.bold = bold
            r.font.italic = italic
            if code:
                r.font.color.rgb = RGBColor(180, 0, 0)

        # 正则：匹配 **粗体** __粗体__ `行内代码` *斜体* _斜体_
        # 注意：\4 在 lookahead 中引用后续组会报错，拆成两个模式
        bold_pattern = re.compile(r'(\*\*|__)(.*?)\1')
        code_pattern = re.compile(r'`([^`]+)`')
        italic_pattern = re.compile(r'(?<!\*)(\*)(?!\*)(.+?)(?<!\*)\1(?!\*)|(?<![_a-zA-Z0-9])(_)(?!_)(.+?)(?<![_a-zA-Z0-9])\2(?!_)')
        pos = 0
        # 合并所有匹配位置
        matches = []
        for m in bold_pattern.finditer(text):
            matches.append((m.start(), m.end(), 'bold', m.group(2)))
        for m in italic_pattern.finditer(text):
            if m.group(1):  # *italic*
                matches.append((m.start(), m.end(), 'italic', m.group(2)))
            elif m.group(3):  # _italic_
                matches.append((m.start(), m.end(), 'italic', m.group(3)))
        for m in code_pattern.finditer(text):
            matches.append((m.start(), m.end(), 'code', m.group(1)))
        matches.sort(key=lambda x: x[0])
        for m_start, m_end, m_type, m_content in matches:
            if m_start > pos:
                make_run(paragraph, text[pos:m_start])
            if m_type == 'bold':
                make_run(paragraph, m_content, bold=True)
            elif m_type == 'italic':
                make_run(paragraph, m_content, italic=True)
            elif m_type == 'code':
                make_run(paragraph, m_content, code=True)
            pos = m_end

        if pos < len(text):
            make_run(paragraph, text[pos:])

    def _compare_baseline(self, current_value, operator, expected_value, expected_value_min, expected_value_max):
        """对比当前值与期望值，返回状态（PASS/FAIL）"""
        try:
            operator = str(operator).strip().upper()
            # 尝试转换为数值
            try:
                current_num = float('inf') if str(current_value).upper() == 'UNLIMITED' else float(current_value)
                expected_num = float(expected_value) if expected_value else None
            except (ValueError, TypeError):
                current_num = None
                expected_num = None
            
            if operator == '=':
                if (current_num == expected_num if current_num is not None and expected_num is not None else str(current_value).strip() == str(expected_value).strip()):
                    return 'PASS'
                else:
                    return 'FAIL'
            
            elif operator == '!=':
                if (current_num != expected_num if current_num is not None and expected_num is not None else str(current_value).strip() != str(expected_value).strip()):
                    return 'PASS'
                else:
                    return 'FAIL'
            
            elif operator in ['>', '>=', '<', '<=']:
                if current_num is None or expected_num is None:
                    return 'ERROR'
                if operator == '>' and current_num > expected_num:
                    return 'PASS'
                elif operator == '>=' and current_num >= expected_num:
                    return 'PASS'
                elif operator == '<' and current_num < expected_num:
                    return 'PASS'
                elif operator == '<=' and current_num <= expected_num:
                    return 'PASS'
                else:
                    return 'FAIL'
            
            elif operator == 'BETWEEN':
                if current_num is None:
                    return 'ERROR'
                if expected_value_min and expected_value_max:
                    min_num = float(expected_value_min)
                    max_num = float(expected_value_max)
                    if min_num <= current_num <= max_num:
                        return 'PASS'
                    else:
                        return 'FAIL'
                else:
                    return 'ERROR'
            
            elif operator == 'LIKE':
                if expected_value and str(expected_value).upper() in str(current_value).upper():
                    return 'PASS'
                else:
                    return 'FAIL'
            
            else:
                return 'ERROR'
                
        except Exception as e:
            print(f"[WARN] 基线对比失败: {e}")
            return 'ERROR'

    def _baseline_expected_display(self, br: dict) -> str:
        """将基线期望值格式化为人类可读文本，避免「期望值=」（空白）被误认为取值失败。

        - ``!= ''`` 规则语义是「不应为空」，期望值本就是空串，渲染为「非空 / non-empty」。
        - ``= ''`` 规则语义是「应为空」，渲染为「（空）/ (empty)」。
        - BETWEEN 规则使用 min/max 区间。
        - 其它规则原样显示期望值。
        """
        op = br.get('operator')
        if op == 'BETWEEN':
            mn, mx = br.get('expected_value_min'), br.get('expected_value_max')
            if mn or mx:
                return f"{mn} - {mx}"
        ev = br.get('expected_value')
        if not ev:  # 空串或 None
            if op == '!=':
                return '非空' if self._lang == 'zh' else 'non-empty'
            return '（空）' if self._lang == 'zh' else '(empty)'
        return str(ev)

    def _record_permission_failure(self, item_name, sql, error):
        from modules.inspection.permission_advice import permission_advice

        advice = permission_advice(self.db_type, sql, error, version=self.context.get('version', ''))
        if advice:
            findings = self.context.setdefault('_permission_findings', {})
            findings[item_name] = advice
            self.context['permission_denied_count'] = sum(
                int(item['confirmed']) for item in findings.values()
            )

    def _append_permission_advice(self, doc, heading):
        from modules.inspection.permission_advice import append_permission_advice

        named = self.context.get('_permission_findings') or {}
        fallback = getattr(self.conn, 'permission_findings', {})
        known = {tuple(advice['statements']) for advice in named.values() if advice['statements']}
        additional = {label: advice for label, advice in fallback.items()
                      if tuple(advice['statements']) not in known}
        append_permission_advice(doc, {**additional, **named}, heading)

    def _append_chapters(self, output_file):
        """追加章节（通用逻辑）"""
        try:
            print(f"[DEBUG] _append_chapters: 开始执行")
            # 导入 docx 相关模块
            from docx import Document
            from docx.shared import RGBColor, Pt
            from docx.enum.text import WD_ALIGN_PARAGRAPH
            from docx.oxml.ns import qn
            from docx.oxml import parse_xml
            from docx.oxml.ns import nsdecls
            
            doc = Document(output_file)
            print(f"[DEBUG] _append_chapters: Document 加载成功")
            
            # 将导入的模块作为嵌套函数的默认参数，避免闭包问题
            def _set_cell_bg(cell, hex_color, _parse_xml=parse_xml, _nsdecls=nsdecls):
                shading = _parse_xml(f'<w:shd {_nsdecls("w")} w:fill="{hex_color}"/>')
                cell._tc.get_or_add_tcPr().append(shading)
            
            def _add_heading(text, level=1, _qn=qn, _RGBColor=RGBColor, _Pt=Pt):
                h = doc.add_heading(text, level=level)
                for run in h.runs:
                    run.font.name = '微软雅黑'
                    run._element.rPr.rFonts.set(_qn('w:eastAsia'), '微软雅黑')
                    run.font.color.rgb = _RGBColor(0, 51, 102)
                    run.font.size = _Pt(16) if level == 1 else _Pt(14)
                return h
            
            def _ch_prefix(n, sub=None):
                if self._lang == 'zh':
                    return f"第{n}章" if sub is None else f"{n}.{sub}"
                else:
                    return f"Chapter {n}:" if sub is None else f"{n}.{sub}"

            # ── 动态计算章节起始号 ──────────────────────────
            chapters = self.context.get('_chapters', [])
            max_ch = max((ch.get('chapter_number', 0) for ch in chapters), default=0)
            ch_bl   = max_ch + 1   # 基线配置检查结果
            ch_sys  = max_ch + 2   # 系统资源（CPU / 内存 / 硬盘）
            ch_risk = max_ch + 3   # 风险与建议
            ch_ai   = max_ch + 4   # AI 诊断分析
            print(f"[INFO] _append_chapters: DB max_ch={max_ch}, bl={ch_bl}, risk={ch_risk}, ai={ch_ai}")

            # ── 基线配置检查结果 ───────────────────────────
            baseline_results = self.context.get('baseline_results', [])
            print(f"[INFO] baseline_results count: {len(baseline_results)}")
            if baseline_results:
                _add_heading(f"{_ch_prefix(ch_bl)} {'基线配置检查结果' if self._lang == 'zh' else 'Baseline Configuration Check Results'}")
                bl_headers = ['参数名称', '当前值', '期望值', '运算符', '状态', '风险等级', '描述'] if self._lang == 'zh' else ['Parameter', 'Current Value', 'Expected Value', 'Operator', 'Status', 'Risk Level', 'Description']
                bl_rows = []
                for br in baseline_results:
                    status = br.get('status', 'ERROR')
                    # 空集条目在报告里显式标注，避免与「确实无法判定」混为一谈
                    if br.get('data_suspect'):
                        status = (status + '（空集·参数名可疑）' if self._lang == 'zh'
                                  else status + ' (empty - suspect name)')
                    desc = br.get('description_zh' if self._lang == 'zh' else 'description_en', '')
                    if not desc:
                        desc = br.get('description_en' if self._lang == 'zh' else 'description_zh', '')
                    bl_rows.append([
                        br.get('param_name', ''),
                        self._clean_xml_str(br.get('current_value', ''), max_len=100),
                        self._clean_xml_str(self._baseline_expected_display(br), max_len=200),
                        br.get('operator', ''),
                        status,
                        br.get('risk_level', ''),
                        desc,
                    ])
                def _bl_styler(i, j, val):
                    if j == 4:  # 状态列着色
                        if val == 'PASS':
                            return {'bg': '00B050'}
                        elif val == 'FAIL':
                            return {'bg': 'FF0000'}
                        else:
                            return {'bg': 'FFA500'}
                    return None
                _docx_build_grid_table(doc, bl_headers, bl_rows, header_bg='336699',
                                       header_white=True, font_size_pt=9,
                                       cell_styler=_bl_styler)
                doc.add_paragraph()

            # ── 系统资源（CPU / 内存 / 硬盘）───────────────
            # Issue 3：所有库型统一补系统资源章节（单一真源 render_system_resource_chapter）
            try:
                print(f"[INFO] _append_chapters: 开始添加系统资源章节")
                render_system_resource_chapter(
                    doc, self.context, self._lang,
                    chapter_prefix=_ch_prefix(ch_sys),
                )
            except Exception as sys_e:
                print(f"[ERROR] _append_chapters: 添加系统资源章节失败: {sys_e}")
                import traceback
                traceback.print_exc(file=sys.stdout)

            # ── 风险与建议 ─────────────────────────────────
            # 统一问题汇总口径：与定时巡检通知、巡检历史「问题列表」、Web UI「智能分析」
            # 共用 modules.inspection.analyzer.collect_issues 生成的同一份问题清单，
            # 避免 docx 报告与通知/历史/智能分析数量不一致。
            # 此前报告只读 context['auto_analyze']，而通知/历史会在此基础上追加
            # smart_analyze_<db_type> 的增强规则结果，导致两份数量长期漂移。
            # Oracle 已在入口（main_oracle_full）单独修复，此处覆盖其余所有内置库型。
            try:
                from modules.inspection.analyzer import collect_issues as _collect_issues
                _unified_issues = _collect_issues(self.db_type, self.context)
            except Exception as _ce:
                print(f"[WARN] collect_issues 统一口径失败，回退 auto_analyze: {_ce}")
                _unified_issues = None
            if _unified_issues is None:
                _unified_issues = self.context.get('auto_analyze', [])
            # 回写上下文：报告、通知、巡检历史、Web UI 智能分析共享同一份清单，
            # 后续 generate_report 之后的 _record_inspection / save_snapshot 均复用该结果。
            self.context['auto_analyze'] = _unified_issues
            self.context['risk_count'] = len(_unified_issues)
            print(f"[INFO] unified issues count: {len(_unified_issues)}")
            _add_heading(f"{_ch_prefix(ch_risk)} {self._t(f'report.{self.db_type}_ch16', default='风险与建议')}")
            issues = _unified_issues
            if issues:
                _add_heading(self._t(f'report.{self.db_type}_ch16_1', default='智能分析问题明细'), 2)
                hdrs = [
                    self._t(f'report.{self.db_type}_col_seq', default='序号'),
                    self._t(f'report.{self.db_type}_col_item', default='检查项'),
                    self._t(f'report.{self.db_type}_col_risk_level', default='风险等级'),
                    self._t(f'report.{self.db_type}_col_desc', default='描述'),
                    self._t(f'report.{self.db_type}_col_severity', default='严重度'),
                    self._t(f'report.{self.db_type}_col_owner', default='负责人'),
                ]
                aa_rows = [[str(idx), x.get('col1', ''), x.get('col2', ''),
                            x.get('col3', ''), x.get('col4', ''), x.get('col5', '')]
                           for idx, x in enumerate(issues, 1)]
                _docx_build_grid_table(doc, hdrs, aa_rows, header_bg='336699',
                                       header_white=True, header_align='center',
                                       font_size_pt=9)
                doc.add_paragraph()
            else:
                p = doc.add_paragraph('本次没有记入的问题。请结合报告开头的判定范围与采集状态阅读。'
                                      if self._lang.startswith('zh') else
                                      'No findings were recorded. Consult the assessed scope and collection status at the start of the report.')
                for r in p.runs:
                    r.font.size = Pt(10.5); r.font.name = '微软雅黑'

            self._append_permission_advice(doc, _add_heading)

            # ── AI 诊断分析 ────────────────────────────────
            print(f"[DEBUG] _append_chapters: 开始添加 AI 诊断章节")
            ai_advice = self.context.get('ai_advice', '')
            print(f"[INFO] ai_advice length: {len(ai_advice)}")
            try:
                _add_heading(f"{_ch_prefix(ch_ai)} {self._t(f'report.{self.db_type}_ch17', default='AI 诊断分析')}")
                # ── AI 分析状态行：启用/未启用必须在报告里一眼可见 ──────────
                # run_ai_diagnosis 的首行恒为「【AI 分析状态】…」，这里剥离后单独着色；
                # 历史调用方（部分插件直接塞 ai_advice）没有这一行时，按当前配置补一行。
                from modules.inspection.analyzer import AI_STATUS_PREFIX, ai_status_text
                _lang = getattr(self, '_lang', 'zh')
                _status_txt = ''
                _body = (ai_advice or '').strip()
                if _body.startswith(AI_STATUS_PREFIX):
                    _first, _, _rest = _body.partition('\n')
                    _status_txt = _first.strip()
                    _body = _rest.strip()
                if not _status_txt:
                    _status_txt = ai_status_text(None, _lang)
                _ai_enabled = not ('未启用' in _status_txt or 'Disabled' in _status_txt)

                _sp = doc.add_paragraph()
                _sr = _sp.add_run(_status_txt)
                _sr.font.size = Pt(9.5)
                _sr.font.name = '微软雅黑'
                _sr.font.bold = True
                _sr.font.color.rgb = (RGBColor(0x1E, 0x8E, 0x3E) if _ai_enabled
                                      else RGBColor(0xB0, 0x6A, 0x00))

                if _body:
                    print(f"[DEBUG] _append_chapters: AI 诊断正文长度={len(_body)}")
                    disclaimer = self._t('report.ai_disclaimer')
                    dp = doc.add_paragraph()
                    dr = dp.add_run(disclaimer)
                    dr.font.size = Pt(9.5)
                    dr.font.name = '微软雅黑'
                    dr.font.italic = True
                    dr.font.color.rgb = RGBColor(128, 128, 128)
                    doc.add_paragraph()
                    self._render_markdown_to_doc(doc, _body, chapter_num=ch_ai)
                    print(f"[DEBUG] _append_chapters: AI 诊断章节添加成功")
                else:
                    # 未启用 / 无正文：给出明确原因与开启路径，不再用含糊的"暂未返回结果"
                    print(f"[DEBUG] _append_chapters: AI 诊断正文为空，标注未启用")
                    ap = doc.add_paragraph()
                    ar = ap.add_run(self._t('report.ai_notice_disabled'))
                    ar.font.size = Pt(10.5)
                    ar.font.name = '微软雅黑'
                    ar.font.color.rgb = RGBColor(128, 128, 128)
            except Exception as ai_e:
                print(f"[ERROR] _append_chapters: 添加 AI 诊断章节失败: {ai_e}")
                import traceback
                traceback.print_exc(file=sys.stdout)
            
            print(f"[DEBUG] _append_chapters: 保存文档")
            doc.save(output_file)
            print(f"[DEBUG] _append_chapters: 完成")
            return True
        except Exception as e:
            print(f"[ERROR] 追加章节失败: {e}")
            import traceback
            traceback.print_exc(file=sys.stdout)
            return False
    
    def _fallback_render(self, output_file, inspector_name="Jack"):
        """动态渲染：纯 python-docx 构建报告（无模板依赖，支持中英文）"""
        try:
            # 延迟导入 docx 相关模块
            from docx import Document
            from modules.intelligence.schema_knowledge import report_field_labels
            from modules.inspection.report_terms import QPS_NOTES, VENDOR_REFERENCES, core_family, metric_label
            from docx.shared import Pt, RGBColor, Inches, Cm
            from docx.enum.text import WD_ALIGN_PARAGRAPH
            from docx.enum.table import WD_TABLE_ALIGNMENT
            from docx.oxml.ns import qn
            from docx.oxml import parse_xml
            
            from modules.inspection.report_layout import metric_reading

            # 规则索引只影响指标解读；构建失败时退化为空索引，报告仍然生成。
            try:
                from modules.inspection.report_insights import build_rule_index
                rule_index, _ = build_rule_index(self.db_type, self.context)
            except Exception as e:
                rule_index = {}
                self._warn_report("构建报告规则索引", e)
            query_status = normalize_query_status(self.context.get('_query_status'))
            doc = Document()
            
            # 这些查询始终以横向表格渲染（不转置为「字段:值」卡片），避免宽表行转列后页数爆炸。
            # 适用于列数多、但每条记录应一行展示的章节（索引列表 / 缓冲池 / 锁等待 /
            # InnoDB 表空间列表 / 数据库级别权限等）。
            force_horizontal_table_keys = {
                'index_status', 'buffer_pool', 'lock_wait',
                'innodb_tablespaces', 'innodb_datafiles', 'db_privileges',
                'hgdb_stat_database',
            }
            
            def _set_cell_bg(cell, hex_color):
                from docx.oxml.ns import nsdecls
                from docx.oxml import parse_xml
                shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{hex_color}"/>')
                cell._tc.get_or_add_tcPr().append(shading)
            
            def _fmt_heading(text, level=1):
                h = doc.add_heading(text, level=level)
                for run in h.runs:
                    run.font.name = '微软雅黑'
                    run._element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')
                    run.font.color.rgb = RGBColor(0, 51, 102)
                    run.font.size = Pt(16) if level == 1 else Pt(14)
                    run.font.bold = True
                return h
            
            def _fmt_para(text, bold=False, size=10.5, color=None):
                p = doc.add_paragraph()
                run = p.add_run(text)
                run.font.name = '微软雅黑'
                run._element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')
                run.font.size = Pt(size)
                run.font.bold = bold
                if color:
                    run.font.color.rgb = color
                return p

            def _set_table_col_widths(table, widths):
                """固定表格各列宽度（单位 cm），防止单格长文本撑宽整列。"""
                from docx.oxml import OxmlElement
                table.autofit = False
                tblGrid = table._tbl.find(qn('w:tblGrid'))
                if tblGrid is not None:
                    for gridCol, width in zip(tblGrid.findall(qn('w:gridCol')), widths):
                        gridCol.set(qn('w:w'), str(int(Cm(width).twips)))
                for row in table.rows:
                    for cell, width in zip(row.cells, widths):
                        tcPr = cell._tc.get_or_add_tcPr()
                        tcW = tcPr.find(qn('w:tcW'))
                        if tcW is None:
                            tcW = OxmlElement('w:tcW')
                            tcPr.append(tcW)
                        tcW.set(qn('w:w'), str(int(Cm(width).twips)))
                        tcW.set(qn('w:type'), 'dxa')

            def _calc_pg_settings_widths(headers):
                """为 pg_settings 类表格计算列宽。

                精简三列版（name/setting/unit）：name 5cm，setting 8cm，unit 2.5cm。
                若仍保留其它列，则 setting 固定 4cm，name 2.5cm，其余均分剩余宽度。
                """
                headers_lower = [str(h).lower() for h in headers]
                setting_idx = next((i for i, h in enumerate(headers_lower) if h == 'setting'), -1)
                name_idx = next((i for i, h in enumerate(headers_lower) if h == 'name'), -1)
                unit_idx = next((i for i, h in enumerate(headers_lower) if h == 'unit'), -1)
                total_width = 15.5

                # 精简为最常用的 name/setting/unit 三列时，给 setting 更多空间
                if len(headers) == 3 and setting_idx >= 0 and name_idx >= 0 and unit_idx >= 0:
                    return [5.0, 8.0, 2.5]

                fixed = 0.0
                if setting_idx >= 0:
                    fixed += 4.0
                if name_idx >= 0:
                    fixed += 2.5
                rest_count = len(headers) - (1 if setting_idx >= 0 else 0) - (1 if name_idx >= 0 else 0)
                rest_width = (total_width - fixed) / rest_count if rest_count > 0 else 1.5
                widths = []
                for i in range(len(headers)):
                    if i == setting_idx:
                        widths.append(4.0)
                    elif i == name_idx:
                        widths.append(2.5)
                    else:
                        widths.append(rest_width)
                return widths

            def _calc_compact_widths(headers, sample_rows):
                """按表头和样本数据长度估算紧凑列宽，总宽不超过 15.5cm。

                规则：
                - 每列宽度 = max(0.8, min(4.0, max_char_len * 0.35 + 0.4))
                - 样本数据只取前 5 行，超长值按 20 字符截断估算
                - 若总宽超出 15.5cm，整体等比压缩
                """
                widths = []
                for h in headers:
                    hl = len(str(h))
                    dl = [len(str(row.get(h, ''))) for row in sample_rows]
                    max_dl = max(dl) if dl else 0
                    char_len = max(hl, min(max_dl, 20))
                    # 文本列至少 1.2cm，数值列最小 0.8cm
                    w = max(1.2 if char_len > 4 else 0.8, min(4.0, char_len * 0.35 + 0.4))
                    widths.append(w)
                total = sum(widths)
                if total > 15.5:
                    scale = 15.5 / total
                    widths = [max(0.7, w * scale) for w in widths]
                return widths

            # ── 封面 ────────────────────────────────────────
            logo_path = str(paths.LOGO_PATH)
            if os.path.exists(logo_path):
                try:
                    logo_para = doc.add_paragraph()
                    logo_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    logo_run = logo_para.add_run()
                    logo_run.add_picture(logo_path, width=Cm(3.5))
                except Exception as e:
                    self._warn_report("写入报告 Logo", e)
            else:
                self._warn_report("写入报告 Logo", FileNotFoundError(logo_path))
            
            # 封面标题（根据语言）
            is_zh = self._lang == 'zh'

            # MongoDB 字段 key → 中文章节子标题映射（fallback 渲染常用）
            MONGO_SECTION_TITLES = {
                'mongodb_version': '数据库版本',
                'mongodb_server_status': '服务器状态',
                'mongodb_connections': '连接信息',
                'mongodb_memory': '内存使用情况',
                'mongodb_db_stats': '数据库统计',
                'mongodb_collections': '集合信息',
                'mongodb_users': '用户列表',
                'mongodb_roles': '角色列表',
                'mongodb_opcounters': '操作计数器',
                'mongodb_global_lock': '全局锁',
                'mongodb_wired_tiger': 'WiredTiger 存储引擎',
                'mongodb_repl_status': '副本集状态',
                'mongodb_shards': '分片信息',
                'mongodb_sharded_dbs': '分片数据库',
                'mongodb_sharded_collections': '分片集合',
                'mongodb_chunk_distribution': 'Chunk 分布',
                'mongodb_balancer_status': '均衡器状态',
            }

            def _mongo_section_title(k):
                """将 mongodb_xxx 字段 key 转为可读中文子标题。"""
                if k in MONGO_SECTION_TITLES:
                    return MONGO_SECTION_TITLES[k]
                s = k[9:] if k.startswith('mongodb_') else k
                return s.replace('_', ' ').title()

            db_type_display = {
                'dm8': 'DM8', 'mysql': 'MySQL', 'mariadb': 'MariaDB', 'postgresql': 'PostgreSQL',
                'oracle': 'Oracle', 'sqlserver': 'SQL Server',
                'tidb': 'TiDB', 'ivorysql': 'IvorySQL', 'halodb': 'HaloDB'
            }.get(self.db_type, self.db_type.upper())
            
            title_text = f'{db_type_display} 数据库健康巡检报告' if is_zh else f'{db_type_display} Database Health Inspection Report'
            subtitle_text = 'Database Health Inspection Report' if is_zh else ''
            
            title_para = doc.add_paragraph(style='Title')
            title_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
            title_run = title_para.add_run(title_text)
            title_run.font.size = Pt(28)
            title_run.font.bold = True
            title_run.font.color.rgb = RGBColor(15, 75, 135)
            title_run.font.name = '微软雅黑'
            title_run._element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')
            
            if subtitle_text:
                sub_para = doc.add_paragraph()
                sub_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
                sub_run = sub_para.add_run(subtitle_text)
                sub_run.font.size = Pt(14)
                sub_run.font.italic = True
                sub_run.font.color.rgb = RGBColor(100, 100, 100)
                sub_run.font.name = 'Times New Roman'
            
            doc.add_paragraph()  # 空行
            
            # 封面信息表格
            report_time = self.context.get('report_time', datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
            health = self.context.get('health_status', 'Unknown')

            # 获取实例启动时间：优先数据库实例级（v$instance 等），其次宿主机 boot_time
            boot_time = 'Unknown'
            for _ik in ('instance_status', 'pg_instance', 'dm_instance', 'mysql_instance'):
                _rows = self.context.get(_ik) or []
                if isinstance(_rows, list) and _rows and isinstance(_rows[0], dict):
                    for _col in ('STARTUP_TIME', 'startup_time', 'Startup_Time',
                                 'STARTUP', 'STARTUP_T', 'startup_at'):
                        _v = _rows[0].get(_col)
                        if _v:
                            boot_time = (_v.strftime('%Y-%m-%d %H:%M:%S')
                                         if hasattr(_v, 'strftime') else str(_v))
                            break
                    if boot_time != 'Unknown':
                        break
            if boot_time == 'Unknown':
                _sys = self.context.get('system_info') or {}
                if isinstance(_sys, dict):
                    _v = _sys.get('boot_time')
                    if _v and _v != '未知':
                        boot_time = str(_v)

            cover_labels = {
                'zh': ['服务器地址', '实例启动时间', '巡检结果', '巡检人员', '报告生成时间'],
                'en': ['Server Address', 'Instance Start Time', 'Status', 'Inspector', 'Report Time']
            }
            cover_data = [
                f"{self.host}:{self.port}",
                boot_time,
                health,
                inspector_name,
                report_time
            ]
            
            labels = cover_labels['zh'] if is_zh else cover_labels['en']
            cover_rows = [[label, self._clean_xml_str(value, max_len=200)]
                          for label, value in zip(labels, cover_data)]
            def _cover_styler(i, j, val):
                if j == 0:
                    return {'bg': '336699', 'color': 'FFFFFF', 'bold': True, 'size_pt': 10.5}
                return {'size_pt': 10.5}
            cover_tbl = _docx_build_grid_table(doc, ['', ''], cover_rows, header=False,
                                              font_size_pt=10.5, cell_styler=_cover_styler)
            cover_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER

            doc.add_page_break()

            # ── 数据库基础信息（16 项核心属性，台账核对依据）──────
            # 含版本/补丁号、字符集、库大小、归档路径/模式、存储模式、备份策略、
            # 容灾状态、集群属性；静态登记项来自 data/basic_info.json。
            _bi = self.context.get('basic_info') or {}
            if isinstance(_bi, dict) and _bi:
                from modules.inspection.basic_info import to_rows as _bi_rows
                _fmt_heading('数据库基础信息（核心属性）' if is_zh
                             else 'Database Basic Information (Core Attributes)', level=1)
                _note = doc.add_paragraph(
                    '数据来源：数据库实时探测 + 宿主机采集 + 资产台账镜像'
                    '（data/basic_info.json）。采集不到时明确标注「未采集 / 未登记」，'
                    '不臆造取值。' if is_zh else
                    'Sources: live database probes + host collection + asset registry '
                    'mirror (data/basic_info.json). Missing values are marked explicitly.')
                for _r in _note.runs:
                    _r.font.size = Pt(9)
                    _r.font.name = '微软雅黑'
                    _r.font.color.rgb = RGBColor(90, 90, 90)

                def _bi_styler(i, j, val):
                    if j == 0:
                        return {'bg': 'DCE6F1', 'bold': True, 'size_pt': 9.5}
                    return {'size_pt': 9.5}

                _docx_build_grid_table(
                    doc, ['属性', '取值'] if is_zh else ['Attribute', 'Value'],
                    _bi_rows(_bi, 'zh' if is_zh else 'en'),
                    header=True, header_bg='336699', font_size_pt=9.5,
                    cell_styler=_bi_styler, col_widths=[4.2, 11.8])

            # ── 章节内容 ────────────────────────────────────
            family = core_family(self.db_type)
            if is_zh and family in VENDOR_REFERENCES:
                title, *links = VENDOR_REFERENCES[family]
                _fmt_heading('指标口径与厂商参考', level=1)
                doc.add_paragraph(QPS_NOTES[family])
                doc.add_paragraph('表头保留原始列名并附中文释义。配置参数、统计项和等待事件可按原名在厂商手册中检索。采集时间、大小和速率以字段标注的单位为准。')
                doc.add_paragraph(title)
                for link in links:
                    doc.add_paragraph(link)
            baseline_terms = {
                str(row.get('param_name') or '').strip().lower(): row['description_zh']
                for row in self.context.get('baseline_results', [])
                if row.get('description_zh')
            }
            effective_sql = self.context.get('_query_sql_used', {})
            chapters = self.context.get('_chapters', [])
            if chapters:
                for ch in chapters:
                    ch_num = ch.get('chapter_number', 0)
                    ch_title = ch.get('chapter_title_zh' if is_zh else 'chapter_title_en', '') or ch.get('chapter_title_zh', '') or ch.get('chapter_title_en', '')
                    queries = ch.get('queries', [])
                    
                    if not queries:
                        continue
                    
                    # 章节标题
                    prefix = f'第{ch_num}章' if is_zh else f'Chapter {ch_num}'
                    _fmt_heading(f'{prefix} {ch_title}', level=1)
                    
                    query_idx = 0
                    for q in queries:
                        q_key = q.get('key', '')
                        q_desc = q.get('query_description_zh' if is_zh else 'query_description_en', '') or q.get('query_description_en' if is_zh else 'query_description_zh', '')
                        q_desc = q_desc or q.get('query_name_zh' if is_zh else 'query_name_en', '')
                        source_sql = effective_sql.get(q_key) or q.get('query_sql') or ''
                        q_data = self.context.get(q_key, [])
                        _q_trunc = False
                        _q_total = len(q_data) if isinstance(q_data, list) else 0
                        if isinstance(q_data, list) and len(q_data) > 200:
                            q_data = q_data[:200]
                            _q_trunc = True
                        query_idx += 1
                        sub_num = f'{ch_num}.{query_idx}'

                        # 子章节标题：二级标题 + 序号
                        if q_desc:
                            _fmt_heading(f'{sub_num} {q_desc}', level=2)
                        else:
                            _fmt_heading(f'{sub_num} {q_key}', level=2)

                        state = dict(query_status.get(q_key, {}))
                        if self._query_errors.get(q_key) and not state.get('status'):
                            state.update(status='error', reason=self._query_errors[q_key])
                        if q.get('enabled') is False and not state:
                            state['status'] = 'disabled'
                        metric_reading(doc, q_key, q_desc, self.context.get(q_key), state,
                                       rule_index.get(q_key, ()), self._lang,
                                       issues=self.context.get('auto_analyze') or ())

                        if q_data and isinstance(q_data, list) and len(q_data) > 0:
                            if isinstance(q_data[0], dict):
                                headers = list(q_data[0].keys())
                                display_headers = report_field_labels(
                                    self.db_type, source_sql, headers, describe_unmapped=True
                                ) if is_zh else headers
                                if is_zh and family in VENDOR_REFERENCES:
                                    q_data = [
                                        {field: metric_label(self.db_type, source_sql, field, value, baseline_terms)
                                         for field, value in row.items()}
                                        for row in q_data
                                    ]
                                # 告警/错误日志有记录时，先把“检出问题”说清楚，
                                # 避免读者把表格当成普通信息列表。
                                if q_key in {'W04_outstanding_alerts', 'W04_errorlog_recent'}:
                                    _p = doc.add_paragraph(
                                        f'检出 {len(q_data)} 条告警/错误记录' if is_zh
                                        else f'{len(q_data)} alert/error records detected')
                                    for _r in _p.runs:
                                        _r.font.size = Pt(10); _r.font.name = '微软雅黑'
                                        _r._element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')
                                        _r.font.color.rgb = RGBColor(192, 0, 0)
                                # 宽表（>8列）默认采用卡片式垂直布局；指定章节强制横向表格
                                if len(headers) > 12 and q_key not in force_horizontal_table_keys:
                                    def _card_styler(i, j, val):
                                        if j == 0:
                                            return {'bg': 'D9E2F3', 'bold': True}
                                        return None
                                    for ri, row_data in enumerate(q_data):
                                        card_title = f"{'条目' if is_zh else 'Item'} {ri+1}"
                                        cp = doc.add_paragraph()
                                        cr = cp.add_run(card_title)
                                        cr.font.size = Pt(10)
                                        cr.font.name = '微软雅黑'
                                        cr.font.bold = True
                                        cr.font.color.rgb = RGBColor(0, 51, 102)
                                        card_pairs = [[self._clean_xml_str(label, max_len=200),
                                                       self._clean_xml_str(row_data.get(h, ''), max_len=500)]
                                                      for h, label in zip(headers, display_headers)]
                                        _docx_build_grid_table(doc, ['', ''], card_pairs,
                                                               header=False, font_size_pt=9,
                                                               cell_styler=_card_styler)
                                        doc.add_paragraph()
                                else:
                                    is_wide = len(headers) > 6
                                    font_size = 8 if is_wide else 9
                                    # W15 的 SQL_TEXT 是典型的长文本列：如果和其它 8 列
                                    # 均分 16cm，每行会被 SQL 文本撑成十几行。这里给
                                    # SQL_TEXT 固定更宽的列，完整文本靠单元格自动换行展示。
                                    is_w15 = q_key.startswith('W15_')
                                    _sql_text_headers = {'sql_text', 'query_text', 'top_sql_text', 'sql文本'}

                                    def _report_cell(header, value):
                                        _raw = '' if value is None else str(value)
                                        _is_sql_text = is_w15 and str(header).lower() in _sql_text_headers
                                        _limit = max(1, len(_raw)) if _is_sql_text else 500
                                        return self._clean_xml_str(value, max_len=_limit)

                                    q_rows = [[_report_cell(h, row_data.get(h, ''))
                                               for h in headers] for row_data in q_data]
                                    col_widths = None
                                    if is_w15:
                                        _text_index = next(
                                            (i for i, h in enumerate(headers)
                                             if str(h).lower() in _sql_text_headers), None)
                                        if _text_index is not None:
                                            _other_width = 10.6 / max(1, len(headers) - 1)
                                            col_widths = [_other_width] * len(headers)
                                            col_widths[_text_index] = 5.4
                                    _docx_build_grid_table(doc, display_headers, q_rows,
                                                           header_bg='336699', header_white=True,
                                                           font_size_pt=font_size, col_widths=col_widths,
                                                           cell_max_len=None if is_w15 else 200)
                                    doc.add_paragraph()
                        else:
                            # 数据为空：区分“查询失败”和“当前确实没有记录”。
                            # 前者是采集问题，后者是正常结论，不能都写成“数据缺失”。
                            _err = self._query_errors.get(q_key, '')
                            state = query_status.get(q_key, {})
                            if state.get('status') == 'not_applicable':
                                reason = state.get('reason') or _err or '当前版本或部署条件未满足'
                                _p = doc.add_paragraph(('不适用：' if is_zh else 'Not applicable: ') + reason)
                                _color = RGBColor(90, 90, 90)
                            elif _err or state.get('status') in {'error', 'timeout', 'unavailable'}:
                                _msg = (_err or state.get('reason') or '未取得结果').replace('⚠️ 章节「', '').replace('」：', '：')
                                _p = doc.add_paragraph(('采集失败：' + _msg) if is_zh else ('Collection failed: ' + _msg))
                                _color = RGBColor(192, 0, 0)
                            else:
                                # 备份作业/备份集查询为空不代表“未检出风险”，
                                # 而是“没有备份记录”，必须按问题呈现。
                                _backup_empty_keys = {
                                    'W05_backup_job_7d', 'W05_backup_history_7d',
                                    'W05_backupset',
                                }
                                if q_key in _backup_empty_keys and state.get('status') == 'collected':
                                    _p = doc.add_paragraph(
                                        '检出问题：未发现备份记录' if is_zh
                                        else 'Problem detected: no backup records found')
                                    _color = RGBColor(192, 0, 0)
                                elif state.get('status') == 'collected':
                                    _p = doc.add_paragraph('查询完成，返回 0 条记录' if is_zh else 'Query completed with zero rows')
                                    _color = RGBColor(90, 90, 90)
                                else:
                                    _p = doc.add_paragraph('本次无可判定结果' if is_zh else 'No assessable result')
                                    _color = RGBColor(90, 90, 90)
                            for _r in _p.runs:
                                _r.font.size = Pt(10); _r.font.name = '微软雅黑'
                                _r._element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')
                                _r.font.color.rgb = _color
                            doc.add_paragraph()
                        if _q_trunc:
                            _note = doc.add_paragraph(
                                f"结果集较大，仅显示前 200 行，共 {_q_total} 行"
                                if is_zh else
                                f"Large result set: showing first 200 of {_q_total} rows")
                            for _r in _note.runs:
                                _r.font.size = Pt(9); _r.font.name = '微软雅黑'
                                _r._element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')
                                _r.font.color.rgb = RGBColor(150, 150, 150)
            else:
                # 如果没有章节结构，直接渲染所有列表数据
                _fmt_heading(self._t(f'report.{self.db_type}_ch_data', default='巡检数据' if is_zh else 'Inspection Data'), level=1)
                for key in sorted(self.context.keys()):
                    if key.startswith('_') or key in ('auto_analyze', 'baseline_results', 'system_info', 'health_analysis', 'report_time', 'inspector_name', 'problem_count', 'health_status', 'co_name', 'version', 'basic_info', 'basic_info_db'):
                        continue
                    val = self.context.get(key)
                    if val and isinstance(val, list) and len(val) > 0 and isinstance(val[0], dict):
                        _heading_key = _mongo_section_title(key) if key.startswith('mongodb_') else key
                        _fmt_heading(_heading_key, level=2)
                        metric_reading(doc, key, _heading_key, val, query_status.get(key, {}),
                                       rule_index.get(key, ()), self._lang,
                                       issues=self.context.get('auto_analyze') or ())
                        headers = list(val[0].keys())
                        display_headers = report_field_labels(
                            self.db_type, '', headers, describe_unmapped=True) if is_zh else headers
                        is_wide = len(headers) > 6
                        font_size = 8 if is_wide else 9
                        m_rows = [[self._clean_xml_str(row_data.get(h, ''), max_len=500)
                                   for h in headers] for row_data in val]
                        # 统一使用自动调整宽度，不再计算固定列宽，确保表格根据窗口自动调整
                        col_widths = None  # _calc_compact_widths 禁用，使用自动调整
                        _docx_build_grid_table(doc, display_headers, m_rows,
                                               header_bg='336699', header_white=True,
                                               font_size_pt=font_size, col_widths=col_widths)
                        doc.add_paragraph()
            
            doc.save(output_file)
            return 'fallback'
        except Exception as e:
            self.last_report_error = f'动态渲染失败 {type(e).__name__}: {e}'
            print(f"[ERROR] 动态渲染失败: {e}")
            import traceback; traceback.print_exc(file=sys.stdout)
            return False


# ── Word 表格整行 XML 构造辅助（P0 性能优化：约 30x 提速）────────────────
_EA_FONT = '微软雅黑'

def _docx_clean(v, max_len=200):
    """清理 XML 不兼容控制字符（与 BaseInspectionEngine._clean_xml_str 保持一致）。"""
    if v is None:
        return ''
    s = str(v) if max_len is None else str(v)[:max_len]
    allowed = {'\t', '\n', '\r'}
    return ''.join(c for c in s if ord(c) >= 32 or c in allowed)

def _docx_escape(s):
    return s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')

def _docx_tc_xml(text, *, bg=None, bold=False, color=None, size_pt=9,
                 align=None, east_asia=_EA_FONT, max_len=200):
    """生成单个 <w:tc> 单元格 XML 字符串。"""
    from docx.oxml.ns import nsdecls
    safe = _docx_escape(_docx_clean(text, max_len=max_len))
    tcpr = ''
    if bg:
        tcpr += f'<w:shd {nsdecls("w")} w:val="clear" w:color="auto" w:fill="{bg}"/>'
    sz = int(round(size_pt * 2))
    rpr = (f'<w:rFonts w:ascii="{east_asia}" w:hAnsi="{east_asia}" w:eastAsia="{east_asia}"/>'
           f'<w:sz w:val="{sz}"/><w:szCs w:val="{sz}"/>')
    if bold:
        rpr += '<w:b/><w:bCs/>'
    if color:
        rpr += f'<w:color w:val="{color}"/>'
    ppr = f'<w:pPr><w:jc w:val="{align}"/></w:pPr>' if align else ''
    return (f'<w:tc><w:tcPr>{tcpr}</w:tcPr>'
            f'<w:p>{ppr}<w:r><w:rPr>{rpr}</w:rPr>'
            f'<w:t xml:space="preserve">{safe}</w:t></w:r></w:p></w:tc>')

def _docx_set_table_widths(table, widths, Cm):
    """固定表格各列宽度（cm）。仅设置 gridCol 与首行单元格 tcW，约束整列即可，
    避免对大表逐单元格写宽度（原 _set_table_col_widths 的性能瓶颈之一）。"""
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement
    table.autofit = False
    tblGrid = table._tbl.find(qn('w:tblGrid'))
    if tblGrid is not None:
        for gridCol, width in zip(tblGrid.findall(qn('w:gridCol')), widths):
            gridCol.set(qn('w:w'), str(int(Cm(width).twips)))
    if table.rows:
        for cell, width in zip(table.rows[0].cells, widths):
            tcPr = cell._tc.get_or_add_tcPr()
            tcW = tcPr.find(qn('w:tcW'))
            if tcW is None:
                tcW = OxmlElement('w:tcW')
                tcPr.append(tcW)
            tcW.set(qn('w:w'), str(int(Cm(width).twips)))
            tcW.set(qn('w:type'), 'dxa')

def _docx_build_grid_table(doc, headers, rows, *, header=True,
                           header_bg='336699', header_white=True,
                           header_bold=True, header_align=None,
                           font_size_pt=9, body_align=None,
                           cell_styler=None, col_widths=None,
                           east_asia=_EA_FONT, style='Table Grid',
                           cell_max_len=200):
    """用整行 XML 一次性构造 Word 表格（替代逐单元格 cell.text= 写入，约 30x 提速）。

    headers: list[str]；rows: list[list]（与 headers 列数对齐）。
    header=False 时跳过表头行（用于封面 / 卡片式 2 列表）。
    cell_styler(i, j, value) -> dict|None：返回单元格样式覆盖
        {bg, bold, color, size_pt, align}，空/None 表示默认。
    """
    from docx.oxml import parse_xml
    from docx.oxml.ns import nsdecls
    from docx.shared import Cm

    ncols = len(headers)
    tbl = doc.add_table(rows=0, cols=ncols, style=style)

    # 强制设置表格宽度为 100% 页面宽度（统一所有表格宽度，不再因列数不同导致宽窄不一）
    tbl.autofit = False  # 禁用自动调整，使用固定宽度
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement
    from docx.shared import Cm
    tblProps = OxmlElement('w:tblPr')
    tblW = OxmlElement('w:tblW')
    tblW.set(qn('w:type'), 'pct')  # 百分比类型
    tblW.set(qn('w:w'), '10000')  # 100% 页面宽度
    tblProps.append(tblW)
    # 禁用自动布局，强制使用固定宽度
    tblLayout = OxmlElement('w:tblLayout')
    tblLayout.set(qn('w:type'), 'fixed')
    tblProps.append(tblLayout)
    tblAlign = OxmlElement('w:jc')
    tblAlign.set(qn('w:val'), 'center')
    tblProps.append(tblAlign)
    tbl._tbl.insert(0, tblProps)
    # 设置所有列宽为均分
    total_cols = ncols
    if total_cols > 0:
        avg_width_cm = 16.0 / total_cols  # A4 页面约 16cm 有效宽度
        tblGrid = tbl._tbl.find(qn('w:tblGrid'))
        if tblGrid is not None:
            for col in tblGrid.findall(qn('w:gridCol')):
                col.set(qn('w:w'), str(int(Cm(avg_width_cm).twips)))

    if header:
        tcs = []
        for h in headers:
            tcs.append(_docx_tc_xml(
                h, bg=header_bg, bold=header_bold,
                color='FFFFFF' if header_white else None,
                size_pt=font_size_pt, align=header_align, east_asia=east_asia,
                max_len=cell_max_len))
        tbl._tbl.append(parse_xml(
            f'<w:tr {nsdecls("w")}><w:trPr><w:tblHeader/><w:cantSplit/></w:trPr>{"".join(tcs)}</w:tr>'))

    for i, row in enumerate(rows):
        tcs = []
        for j, val in enumerate(row):
            sty = dict(bg=None, bold=False, color=None,
                       size_pt=font_size_pt, align=body_align)
            if cell_styler:
                ov = cell_styler(i, j, val)
                if ov:
                    sty.update(ov)
            tcs.append(_docx_tc_xml(val, east_asia=east_asia, max_len=cell_max_len, **sty))
        tbl._tbl.append(parse_xml(
            f'<w:tr {nsdecls("w")}><w:trPr><w:cantSplit/></w:trPr>{"".join(tcs)}</w:tr>'))

    if col_widths:
        _docx_set_table_widths(tbl, col_widths, Cm)
    # 重新确保表格宽度为100%，防止col_widths覆盖表格整体宽度设置
    tbl.autofit = False
    tblProps = tbl._tbl.find(qn('w:tblPr'))
    if tblProps is not None:
        tblW = tblProps.find(qn('w:tblW'))
        if tblW is not None:
            tblW.set(qn('w:type'), 'pct')
            tblW.set(qn('w:w'), '10000')
    return tbl


# ── MySQL/MariaDB 单库巡检：SQL 注入式过滤（代码层，不改 inspection.db）────────
# 这些函数由 MySQLInspector / MariaDBInspector 的 _customize_queries 钩子在
# collect_data() 加载完 sql_dict、执行前调用，原地修改 sql_dict（该函数忽略返回值，靠副作用）。
def _mysql_escape(value):
    """转义单库名，避免注入并破坏 SQL 字符串引号。优先使用 pymysql.escape_string。"""
    try:
        import pymysql
        return pymysql.escape_string(str(value))
    except Exception:
        return str(value).replace("\\", "\\\\").replace("'", "''")


def _inject_tables_schema(sql, db):
    """把 information_schema.TABLES 来源的查询过滤到指定 schema。"""
    if re.search(r'table_schema\s+NOT\s+IN\s*\(', sql, re.IGNORECASE):
        return re.sub(r'table_schema\s+NOT\s+IN\s*\([^)]*\)', "table_schema = '%s'" % db, sql, flags=re.IGNORECASE)
    if re.search(r'table_schema\s*=\s*\'', sql, re.IGNORECASE):
        return re.sub(r"table_schema\s*=\s*'[^']*'", "table_schema = '%s'" % db, sql, flags=re.IGNORECASE)
    m = re.search(r'FROM\s+`?information_schema`?\s*\.`?TABLES`?', sql, re.IGNORECASE)
    if m:
        kw = re.search(r'\b(GROUP BY|ORDER BY|LIMIT)\b', sql, re.IGNORECASE)
        if kw:
            return sql[:kw.start()] + " WHERE table_schema = '%s' " % db + sql[kw.start():]
        return sql.rstrip().rstrip(';').rstrip() + " WHERE table_schema = '%s';" % db
    return sql


def _inject_db_privileges(sql, db):
    """把 mysql.db 来源的查询过滤到指定 schema。"""
    if re.search(r'FROM\s+`?mysql`?\s*\.`?db`?', sql, re.IGNORECASE):
        if re.search(r'\bWHERE\b', sql, re.IGNORECASE):
            return re.sub(r'\bWHERE\b', "WHERE db = '%s' AND" % db, sql, flags=re.IGNORECASE, count=1)
        kw = re.search(r'\b(ORDER BY|LIMIT)\b', sql, re.IGNORECASE)
        if kw:
            return sql[:kw.start()] + " WHERE db = '%s' " % db + sql[kw.start():]
        return sql.rstrip().rstrip(';').rstrip() + " WHERE db = '%s';" % db
    return sql


def _inject_object_schema(sql, db):
    """把 performance_schema 来源的查询（object_schema）过滤到指定 schema。"""
    if re.search(r'object_schema\s+NOT\s+IN\s*\(', sql, re.IGNORECASE):
        return re.sub(r'object_schema\s+NOT\s+IN\s*\([^)]*\)', "object_schema = '%s'" % db, sql, flags=re.IGNORECASE)
    return sql


def _inject_index_stats_schema(sql, db):
    """MariaDB 的 index_stats/unused_indexes 被覆写为 information_schema.INDEX_STATISTICS，
    使用 table_schema（而非 object_schema）。注入单库过滤。"""
    if not re.search(r'FROM\s+`?information_schema`?\s*\.`?INDEX_STATISTICS`?', sql, re.IGNORECASE):
        return sql
    if re.search(r'\bWHERE\b', sql, re.IGNORECASE):
        return re.sub(r'\bWHERE\b', "WHERE table_schema = '%s' AND" % db, sql, flags=re.IGNORECASE, count=1)
    kw = re.search(r'\b(ORDER BY|LIMIT)\b', sql, re.IGNORECASE)
    if kw:
        return sql[:kw.start()] + " WHERE table_schema = '%s' " % db + sql[kw.start():]
    return sql.rstrip().rstrip(';').rstrip() + " WHERE table_schema = '%s';" % db


def _inject_tidb_indexes_schema(sql, db):
    """TiDB 的 index_stats/unused_indexes 使用 information_schema.tidb_indexes（含 TABLE_SCHEMA 列），
    注入单库过滤。"""
    if not re.search(r'FROM\s+`?information_schema`?\s*\.`?tidb_indexes`?', sql, re.IGNORECASE):
        return sql
    if re.search(r'\bWHERE\b', sql, re.IGNORECASE):
        return re.sub(r'\bWHERE\b', "WHERE TABLE_SCHEMA = '%s' AND" % db, sql, flags=re.IGNORECASE, count=1)
    kw = re.search(r'\b(ORDER BY|LIMIT)\b', sql, re.IGNORECASE)
    if kw:
        return sql[:kw.start()] + " WHERE TABLE_SCHEMA = '%s' " % db + sql[kw.start():]
    return sql.rstrip().rstrip(';').rstrip() + " WHERE TABLE_SCHEMA = '%s';" % db


def scope_mysql_schema(sql_dict, database):
    """MySQL/MariaDB 单库巡检：把相关查询过滤到指定 schema。database 为空/None 时不过滤。

    :param sql_dict: {query_key: sql_text}，原地修改
    :param database: 指定数据库名；为空或 None 表示整实例巡检（不过滤）
    """
    if not database:
        return sql_dict
    db = _mysql_escape(database)
    # information_schema.TABLES 来源（库大小 / 表大小 / 陈旧表 / 表碎片）
    for k in ('db_size', 'table_size', 'stale_tables', 'table_fragmentation'):
        if k in sql_dict and sql_dict[k]:
            sql_dict[k] = _inject_tables_schema(sql_dict[k], db)
    # mysql.db 来源（库级权限）
    if 'db_privileges' in sql_dict and sql_dict['db_privileges']:
        sql_dict['db_privileges'] = _inject_db_privileges(sql_dict['db_privileges'], db)
    # 索引统计 / 未使用索引：MySQL 用 performance_schema(object_schema)，
    # MariaDB 被覆写为 information_schema.INDEX_STATISTICS(table_schema)，两者都覆盖。
    for k in ('index_stats', 'unused_indexes'):
        if k in sql_dict and sql_dict[k]:
            new_sql = _inject_object_schema(sql_dict[k], db)
            if new_sql == sql_dict[k]:
                new_sql = _inject_index_stats_schema(sql_dict[k], db)
            if new_sql == sql_dict[k]:
                new_sql = _inject_tidb_indexes_schema(sql_dict[k], db)
            sql_dict[k] = new_sql
    return sql_dict
