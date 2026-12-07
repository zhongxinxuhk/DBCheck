# coding: utf-8
# SPDX-License-Identifier: Apache-2.0
# Copyright 2025-2026 fiyo (Jack Ge) <sdfiyon@gmail.com>
# Author: fiyo (Jack Ge) - https://github.com/fiyo/DBCheck

"""
DBCheck 定时调度模块
===================
基于 apscheduler 的后台定时任务调度，支持：
- Cron 表达式配置（秒/分/时/日/月/周）
- 持久化任务配置到 JSON 文件
- 巡检完成后触发邮件/钉钉/企业微信通知
"""

# SPDX-License-Identifier: Apache-2.0
# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# Author: sec.hn.cn  (X.U zx) - https://github.com/zhongxinxuhk/DBCheck

from modules.core.paths import PROJECT_ROOT
import os, sys, json, datetime, threading, logging, time, signal, uuid
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.jobstores.memory import MemoryJobStore

SCRIPT_DIR = str(PROJECT_ROOT)
from modules.core import paths
from modules.core import local_secrets
from pathlib import Path
from functools import wraps
paths.ensure_migrated()

CONFIG_FILE = str(paths.SCHEDULER_JOBS)
LOG_FILE = str(paths.SCHEDULER_LOG)

# 配置文件热加载：监听间隔（秒）与 mtime 读取
_CONFIG_WATCH_INTERVAL = 30
_INSPECTION_TIMEZONE = datetime.timezone(datetime.timedelta(hours=8))


def _config_mtime():
    """调度配置文件的修改时间（不存在返回 None）"""
    try:
        return os.path.getmtime(CONFIG_FILE)
    except OSError:
        return None

# ── 日志配置 ────────────────────────────────────────────────
logger = logging.getLogger('scheduler')
logger.setLevel(logging.INFO)
log_path = Path(LOG_FILE)
log_path.parent.mkdir(parents=True, exist_ok=True)
from modules.core.log_manager import RotatingLogHandler
_handler = RotatingLogHandler(LOG_FILE, family='scheduler', encoding='utf-8')
logger.addHandler(_handler)


def _normalize_cron_expression(expr):
    """将常见 cron 变体规范化为 APScheduler 的 CronTrigger.from_crontab 接受的
    5 字段标准表达式（分 时 日 月 周）。仅做语法层面的容错转换，不改变字段语义：
      - '?' 视作 '*'（Quartz 中 ? 等价于 * 在 day-of-month / day-of-week 位）
      - 6 字段：去掉首段（秒），保留后 5 段（分 时 日 月 周）—— 兼容 Quartz/Spring
      - 7 字段：去掉首段（秒）与末段（年），保留中段 5 —— 兼容含年的写法
      - 其余字段数原样返回，交由 from_crontab 校验并报错
    返回规范化后的表达式字符串。
    """
    if not expr:
        return expr
    e = expr.strip().replace('?', '*')
    parts = e.split()
    if len(parts) == 6:
        parts = parts[1:]          # 去掉秒字段
    elif len(parts) == 7:
        parts = parts[1:-1]        # 去掉秒字段与年字段
    return ' '.join(parts)


# ── 并发巡检排除机制 ────────────────────────────────────────
# 多个定时任务可能在同一次触发中并发执行（例如同一分钟命中多个 cron）。
# 巡检过程涉及数据库连接、报告渲染（docx/docxtpl/openpyxl）、importlib 动态
# 加载入口模块等共享资源，并发时可能产生竞态甚至死锁，表现为“只打印开始、
# 既不完成也不失败、也不生成报告”的黑洞。
#
# 这里用信号量限制同时执行的巡检数（默认 2，可在 data/runtime_tuning.json 或
# DBPULSE_INSPECTION_MAX_CONCURRENT 中调整），并配备看门狗超时，确保任何情况下
# 都不会出现静默挂起、无任何结果日志的情况。
#
# 超大实例规模下的关键约束（2026-11 评估）：
#  - 巡检并发不能无限调高：docx 渲染与目标库连接数会先撑不住，2~4 是安全区间；
#  - JVM 类巡检（JDBC 驱动）单独限流，避免 JVM 抢 CPU 拖慢原生驱动巡检；
#  - 原来的看门狗会在超时瞬间释放名额，线程却还在跑，实际并发会突破上限。
#    现在改为：超时先请求中止，名额保留到线程真正退出；超过宽限期仍未退出
#    才强制回收（并记 ERROR，提示此时可能超出配置并发）。
from modules.core.runtime_tuning import get as _tuning_get

_INSPECTION_MAX_CONCURRENT = int(_tuning_get('inspection', 'max_concurrent'))
_INSPECTION_JVM_CONCURRENT = int(_tuning_get('inspection', 'jvm_concurrent'))
_INSPECTION_ACQUIRE_TIMEOUT = int(_tuning_get('inspection', 'acquire_timeout'))
_INSPECTION_WATCHDOG_TIMEOUT = int(_tuning_get('inspection', 'watchdog_timeout'))
_INSPECTION_WATCHDOG_GRACE = int(_tuning_get('inspection', 'watchdog_grace'))
_inspection_semaphore = threading.Semaphore(_INSPECTION_MAX_CONCURRENT)
_inspection_jvm_semaphore = threading.Semaphore(_INSPECTION_JVM_CONCURRENT)

def _inspection_gate(db_info):
    """JDBC 巡检与原生巡检使用独立的执行名额。"""
    from modules.jdbc_inspection_cli import JVM_INSPECTION_DB_TYPES

    if db_info.get('db_type') in JVM_INSPECTION_DB_TYPES:
        return _inspection_jvm_semaphore
    return _inspection_semaphore


_scheduler = None  # 全局调度器实例（延迟初始化）


# ══════════════════════════════════════════════════════════════
#  运行中巡检的登记与中止（#64）
# ══════════════════════════════════════════════════════════════
#  问题：此前只能「禁用任务」（阻止下次触发），已经开跑的那次巡检无法中止——
#  线程无法强杀，JVM 子进程只会等到 25 分钟硬超时才被 kill_tree，表现为
#  「停不下来」且期间持续占用数据库连接与执行名额。
#
#  现在每次执行都会登记一个 _RunHandle：
#  - cancel_event：协作式取消信号，巡检在阶段边界检查它；
#  - proc：JVM 类型巡检的子进程句柄，取消时可直接 _kill_tree 秒级终止；
#  - stage：当前阶段（queued/running/finishing），供 UI 展示。
#  取消语义：能立刻终止的（子进程）立刻终止；无法强杀的（原生驱动线程正在
#  执行数据库调用）发出信号后在该调用返回的最早边界退出，并记录日志说明。

class InspectionCancelled(Exception):
    """巡检被用户主动中止（非失败）"""


class _RunHandle:
    """一次正在执行的定时巡检的句柄"""

    def __init__(self, job_id):
        self.job_id = job_id
        self.cancel_event = threading.Event()
        self.started_at = time.time()
        self.proc = None          # JVM 子进程句柄（创建后回填）
        self.thread = None        # 执行线程
        self.stage = 'queued'     # queued → running → finishing

    def cancel(self):
        """请求中止：置位信号；若持有子进程则立即终止进程树"""
        self.cancel_event.set()
        proc = self.proc
        if proc is not None:
            try:
                if proc.poll() is None:
                    _kill_tree(proc)
                    return True   # 子进程已终止
            except Exception:
                pass
        return False


# 运行中的巡检登记表（job_id → _RunHandle）
_running_jobs = {}
_running_lock = threading.Lock()


def _register_run(job_id):
    """登记一次正在执行的巡检，返回句柄"""
    with _running_lock:
        if job_id in _running_jobs:
            return None
        handle = _RunHandle(job_id)
        _running_jobs[job_id] = handle
        return handle


def _unregister_run(job_id):
    """注销一次巡检执行"""
    with _running_lock:
        _running_jobs.pop(job_id, None)


def get_run_handle(job_id):
    """取指定任务当前执行句柄（无则 None）"""
    with _running_lock:
        return _running_jobs.get(job_id)


def running_snapshot():
    """运行中巡检概览：{job_id: {'started_at':.., 'stage':..}}"""
    with _running_lock:
        return {
            jid: {'started_at': h.started_at, 'stage': h.stage}
            for jid, h in _running_jobs.items()
        }



_job_config_lock = threading.RLock()


def _lock_job_config(method):
    @wraps(method)
    def locked(*args, **kwargs):
        with _job_config_lock:
            return method(*args, **kwargs)

    return locked


def _load_jobs():
    """从 JSON 文件加载任务配置（透明解密敏感字段）。"""
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                raw = json.load(f)
            return local_secrets.decrypt_config(raw)
        except Exception as e:
            logger.warning('加载任务配置失败: %s', e)
    return []


def _save_jobs(jobs):
    """保存任务配置到 JSON 文件（敏感字段落盘加密、原子替换）。"""
    try:
        payload = local_secrets.encrypt_sensitive_tree(jobs)
        tmp = CONFIG_FILE + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        if os.name != 'nt':
            os.chmod(tmp, 0o600)
        os.replace(tmp, CONFIG_FILE)
    except Exception as e:
        logger.error('保存任务配置失败: %s', e)
        raise


def migrate_job_secrets():
    """启动时把历史 scheduler_jobs.json 中的明文凭据迁移为密文。"""
    if not os.path.exists(CONFIG_FILE):
        return False
    try:
        with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
            raw = json.load(f)
        encrypted = local_secrets.encrypt_sensitive_tree(raw)
        if encrypted == raw:
            return False
        tmp = CONFIG_FILE + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(encrypted, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        if os.name != 'nt':
            os.chmod(tmp, 0o600)
        os.replace(tmp, CONFIG_FILE)
        logger.info('scheduler_jobs.json 敏感字段已迁移为本地加密存储')
        return True
    except Exception as e:
        logger.warning('scheduler_jobs.json 敏感字段迁移失败（保持原状）: %s', e)
        return False


def _run_plugin_inspection(db_info, inspector_name, ssh_info):
    """为插件类型（如 hgdb_jdbc）执行定时巡检。

    通过 plugin.json 中的 main_class 实例化 inspector，走
    connect -> collect_data -> generate_report 标准流程。
    """
    db_type = db_info.get('db_type')
    if not db_type:
        raise ValueError('db_type 为空')

    from modules.pluginkit.loader import discover_plugins
    plugins = discover_plugins()
    plugin_meta = None
    for p in plugins:
        if p.get('enabled') and p.get('db_type') == db_type:
            plugin_meta = p
            break

    if not plugin_meta:
        raise ValueError('不支持的数据库类型: %s' % db_type)

    plugin_path = plugin_meta.get('path')
    main_file = plugin_meta.get('main_file', 'main_plugin.py')
    main_class = plugin_meta.get('main_class')
    if not plugin_path or not main_class:
        raise ValueError('插件元数据不完整: %s' % db_type)

    import importlib.util
    spec = importlib.util.spec_from_file_location(
        'scheduled_plugin_%s' % db_type,
        os.path.join(plugin_path, main_file)
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    inspector_cls = getattr(module, main_class, None)
    if not inspector_cls:
        raise ValueError('插件主类未找到: %s.%s' % (db_type, main_class))

    host = db_info.get('host', '')
    port = db_info.get('port', 3306)
    user = db_info.get('user', '')
    password = db_info.get('password', '')
    database = db_info.get('database') or db_info.get('default_database') or ''

    inspector = inspector_cls(
        host, port, user, password,
        database=database,
        ssh_info=ssh_info
    )
    from modules.inspection.sql_safety import close_inspection_sessions, inspection_lease

    with inspection_lease(db_info, db_type):
        try:
            ok, msg = inspector.connect()
            if not ok:
                raise RuntimeError('插件数据库连接失败: %s' % msg)

            inspector.collect_data()

            # Generate output filename consistent with built-in runners
            from datetime import datetime
            from modules.core.filename_safety import sanitize_filename_component
            ts = datetime.now().strftime('%Y%m%d_%H%M%S')
            # 保留中文/常见字符，仅收敛 Windows 非法字符与超长；旧实现用 isalnum()
            # 会把中文标签整段替换成下划线，报告名无法辨认。
            safe_label = sanitize_filename_component(
                db_info.get('label') or db_type, max_length=60, fallback=db_type)
            output_dir = str(paths.REPORTS_DIR)
            os.makedirs(output_dir, exist_ok=True)
            ofile = os.path.join(output_dir, '%s_%s_%s.docx' % (db_type, safe_label, ts))

            report_file = inspector.generate_report(ofile, inspector_name)
            if not report_file:
                detail = str(getattr(inspector, 'last_report_error', '') or '').strip()
                raise RuntimeError('Word 报告渲染失败' + ('：' + detail if detail else ''))
            return report_file
        finally:
            close_inspection_sessions(inspector)


def _kill_tree(proc):
    """跨平台杀掉整个进程树（含 JVM 孙进程），避免子进程超时后 JVM 残留。"""
    try:
        pid = proc.pid
    except Exception:
        return
    try:
        if os.name == 'nt':
            os.system('taskkill /F /T /PID %d' % pid)
        else:
            os.killpg(os.getpgid(pid), signal.SIGKILL)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def _run_plugin_inspection_subprocess(db_info, inspector_name, handle=None, job_options=None):
    """复用手动巡检的隔离子进程入口。

    复用 ``modules/jdbc_inspection_cli.py``：该 CLI 在未被 gevent monkey-patch 的
    子进程里调用巡检执行服务，主进程（调度器线程）只负责 spawn、
    读取 stdout 结束行（__DBCHECK_INSP_DONE__）并取回入库结果或旧版报告。

    中止支持（#64）：子进程句柄登记到 handle.proc，用户取消时由取消方调用
    _kill_tree 直接终止进程树；本函数读 stdout 时会因管道关闭而结束，感知到
    cancel_event 后抛出 InspectionCancelled（区别于真实失败）。
    """
    import subprocess as _sp
    from modules.jdbc_inspection_cli import (
        JVM_INSPECTION_DB_TYPES, DONE_PREFIX,
    )

    db_type = db_info['db_type']
    from modules.db_types.connection_profile import inspection_profile

    mapped = inspection_profile(db_info, db_type)
    mapped['name'] = db_info.get('label') or db_info.get('name') or db_type
    mapped['inspector_name'] = inspector_name
    job_options = job_options or {}
    payload = {
        'task_id': 'sched-' + uuid.uuid4().hex,
        'db_type': db_type,
        'db_info': mapped,
        'inspector_name': inspector_name,
        'template_id': job_options.get('template_id'),
        'chapter_ids': None,
        'isolate_process': db_type not in JVM_INSPECTION_DB_TYPES,
        'task_metadata': {
            'datasource_id': db_info.get('datasource_id'),
            'owner_user_id': job_options.get('owner_user_id'),
            'owner_tenant_id': job_options.get('owner_tenant_id'),
            'result_only': job_options.get('result_only') is True,
        },
    }
    raw = json.dumps(payload, ensure_ascii=True)

    if getattr(sys, 'frozen', False):
        cmd = [sys.executable, '--jdbc-inspection-cli']
    else:
        cmd = [sys.executable,
               os.path.join(str(PROJECT_ROOT), 'modules', 'jdbc_inspection_cli.py')]

    env = os.environ.copy()
    env['DBCheck_NO_GEVENT_PATCH'] = '1'
    env['PYTHONIOENCODING'] = 'utf-8'

    _kw = {}
    if os.name == 'nt':
        _kw['creationflags'] = (getattr(_sp, 'CREATE_NO_WINDOW', 0x08000000)
                                | getattr(_sp, 'CREATE_NEW_PROCESS_GROUP', 0x00000200))
    else:
        _kw['start_new_session'] = True

    _timeout = 1500  # 25 分钟硬上限，远长于正常巡检与看门狗时限
    proc = None
    final = None
    try:
        proc = _sp.Popen(cmd, stdin=_sp.PIPE, stdout=_sp.PIPE, stderr=_sp.STDOUT,
                         env=env, cwd=str(PROJECT_ROOT), **_kw)
        # 登记子进程句柄：用户点「中止」时由取消方 _kill_tree 秒级终止进程树
        if handle is not None:
            handle.proc = proc
        # 登记到全局子进程表：主进程 Ctrl+C / os._exit 退出前统一整树清理，
        # 否则定时巡检的 JVM 子进程会残留成孤儿（占用内存/端口）——#64
        try:
            from modules.core.proc_registry import register_proc
            register_proc(proc)
        except Exception:
            pass
        try:
            proc.stdin.write(raw.encode('utf-8'))
            proc.stdin.close()
        except Exception:
            pass

        # 逐行读取 stdout，直到结束行（__DBCHECK_INSP_DONE__）或进程退出
        try:
            for _line in proc.stdout:
                _s = _line.decode('utf-8', errors='replace') if isinstance(_line, bytes) else _line
                _s = _s.strip()
                if _s.startswith(DONE_PREFIX):
                    try:
                        final = json.loads(_s[len(DONE_PREFIX):])
                    except Exception:
                        final = None
                    break
        except Exception:
            pass

        # 子进程被中止（管道关闭 / 进程被杀）→ 明确区分于失败
        if handle is not None and handle.cancel_event.is_set():
            raise InspectionCancelled('巡检已被用户中止')

        _deadline = time.monotonic() + _timeout
        _rc = None
        try:
            _rc = proc.wait(timeout=max(1, _deadline - time.monotonic()))
        except Exception:
            _rc = None
        if _rc is None:
            _kill_tree(proc)
            raise RuntimeError('插件巡检子进程超时（>%ds），已终止' % _timeout)
    finally:
        if handle is not None:
            handle.proc = None
        try:
            from modules.core.proc_registry import unregister_proc
            unregister_proc(proc)
        except Exception:
            pass
        if proc is not None and proc.poll() is None:
            _kill_tree(proc)

    if final is None:
        _rc = proc.returncode if proc is not None else '????'
        raise RuntimeError('插件巡检子进程未返回结束行（返回码 %s）' % _rc)

    if final.get('status') != 'done':
        raise RuntimeError(final.get('error_msg') or '插件巡检执行失败')

    if payload['task_metadata']['result_only'] and final.get('delivery_run_id') != payload['task_id']:
        raise RuntimeError('巡检结果保存失败')

    # 同时回传子进程的巡检结果（含统一问题清单 auto_analyze）。
    # 历史 bug：此处曾只返回 report_path，把巡检上下文丢弃，导致定时通知统计不到
    # 问题数（issue_count=None → 消息中「问题数」缺失或显示为 0），而 docx 报告与
    # 「巡检历史 → 问题列表」都显示真实问题数，三处口径不一致。
    # 子进程内的 app.run_inspection_task 已按 collect_issues 口径完成统一汇总
    # （task['auto_analyze']），主进程直接复用即可保证四处完全一致。
    return final.get('report_path'), final


def _on_watchdog_timeout(job_id, db_type, state, guard, handle, gate):
    """看门狗触发：单次巡检超过时限，先请求中止，名额保留到线程真正退出。

    历史问题：原实现超时即释放信号量，可卡住的线程仍在跑，实际并发突破上限，
    排障时会出现「同时跑了两个巡检」的诡异现象。

    现在的语义：
      1. 标记超时、记 ERROR；
      2. 向执行句柄发中止信号（JVM 子进程可立即杀进程树）；
      3. 名额不立即释放；若线程在宽限期内仍未退出，才强制释放并明确记录
         「此时可能超出配置并发」。
    """
    with guard:
        if state['released'] or state.get('timed_out'):
            return
        state['timed_out'] = True

    logger.error('[%s] 巡检超时（超过 %ds）：已请求中止，执行名额保留至线程退出（宽限 %ds）: %s',
                 job_id, _INSPECTION_WATCHDOG_TIMEOUT, _INSPECTION_WATCHDOG_GRACE, db_type)
    if handle is not None:
        try:
            if handle.cancel():
                logger.info('[%s] 超时中止：巡检子进程已终止', job_id)
        except Exception:
            pass

    def _force_release():
        with guard:
            if state['released']:
                return
            state['released'] = True
        try:
            gate.release()
        except Exception:
            pass
        logger.error('[%s] 巡检线程在宽限期 %ds 内未退出，已强制释放执行名额（此时可能超出配置并发）',
                     job_id, _INSPECTION_WATCHDOG_GRACE)

    t = threading.Timer(_INSPECTION_WATCHDOG_GRACE, _force_release)
    t.daemon = True
    state['grace_timer'] = t
    t.start()


def _inspection_job_options(config):
    options = {key: config[key] for key in
               ('template_id', 'owner_user_id', 'owner_tenant_id', 'result_only')
               if config.get(key) is not None}
    if ((config.get('db_info') or {}).get('datasource_id')
            and options.get('owner_user_id') is not None
            and options.get('owner_tenant_id') is not None):
        options.setdefault('result_only', True)
    return options


class MigrationConflict(ValueError):
    """The current task state must be resolved before migration."""


def _migration_owner(config, actor):
    from modules.access import get_owner, get_principal

    if config.get('owner_tenant_id') not in (None, actor.tenant_id):
        raise PermissionError('仅任务所属租户可迁移')
    identity = config if config.get('owner_user_id') is not None else get_owner(
        'instance', (config.get('db_info') or {}).get('datasource_id'))
    if identity is None or identity.get('owner_user_id') is None:
        if actor.is_admin and actor.tenant_id == 1 and config.get('owner_tenant_id') in (None, 1):
            return actor
        raise PermissionError('未登记归属的旧任务须由安装租户管理员迁移')
    tenant = identity.get('owner_tenant_id')
    owner_id = identity['owner_user_id']
    if tenant != actor.tenant_id or (owner_id != actor.id and not actor.is_admin):
        raise PermissionError('仅任务所属用户或同租户管理员可迁移')
    owner = actor if owner_id == actor.id else get_principal(owner_id)
    if owner is None or owner.is_anonymous or owner.tenant_id != tenant:
        raise MigrationConflict('任务归属用户已失效，请先修正归属')
    return owner


def _resolve_inspection_source(db_info, job_options=None):
    from modules.db_types.dbtype_registry import inspection_type

    datasource_id = db_info.get('datasource_id')
    if datasource_id:
        from modules.pro import get_instance_manager

        owner = (job_options or {}).get('owner_user_id')
        if owner is not None:
            from modules.access import get_owner, get_principal, visible_to

            actor = get_principal(owner)
            if (actor is None or actor.tenant_id != job_options.get('owner_tenant_id')
                    or not visible_to(actor, get_owner('instance', datasource_id))):
                raise ValueError('任务归属用户已失效或无权访问数据源')
        source = get_instance_manager().get_instance_decrypted(datasource_id)
        if source is None:
            raise ValueError('数据源不存在: ' + datasource_id)
        if not source.get('enabled', True):
            raise ValueError('数据源已停用: ' + datasource_id)
        db_info = dict(source, datasource_id=datasource_id,
                       label=source.get('name') or source.get('host'))
    return dict(db_info, db_type=inspection_type(db_info))


def _run_inspection(job_id, db_info, inspector_name, notify_on_done, handle=None, job_options=None):
    """
    并发巡检排除机制入口（在独立线程中运行）。

    执行名额由两池信号量控制（原生池 / JVM 池），容量来自 runtime_tuning，
    默认原生 2、JVM 1，避免多个定时任务同分钟触发时因共享资源竞态/死锁而
    出现“只打印开始、既不完成也不失败、也不生成报告”的黑洞。

    若等待执行名额超过 acquire_timeout（默认 1800s），则跳过本次巡检（不堆积）；
    若单次巡检执行超过 watchdog_timeout，先请求中止，名额保留到线程退出，
    宽限期后才强制回收，保证任何情况下都有明确的结果日志，而不是静默挂起。

    中止支持（#64）：排队等待名额期间改为分段获取，收到取消信号立即退出；
    执行阶段由 _run_inspection_core 在阶段边界检查信号并抛出 InspectionCancelled。
    """
    try:
        db_info = _resolve_inspection_source(db_info, job_options)
    except Exception as error:
        logger.error('[%s] 获取巡检数据源失败: %s', job_id, error)
        if notify_on_done:
            _send_notifications(job_id, db_info, None, error=str(error))
        return
    db_type = db_info['db_type']
    gate = _inspection_gate(db_info)

    # 排队等待：分段获取信号量，期间可被取消
    acquired = False
    _deadline = time.monotonic() + _INSPECTION_ACQUIRE_TIMEOUT
    while True:
        if handle is not None and handle.cancel_event.is_set():
            logger.info('[%s] 巡检已中止（排队等待执行名额期间取消）', job_id)
            return
        if gate.acquire(timeout=0.5):
            acquired = True
            break
        if time.monotonic() >= _deadline:
            break
    if not acquired:
        logger.warning(
            '[%s] 巡检被跳过：等待执行名额超时（%ds；当前配置 原生=%d 并发、JVM=%d 并发）',
            job_id, _INSPECTION_ACQUIRE_TIMEOUT,
            _INSPECTION_MAX_CONCURRENT, _INSPECTION_JVM_CONCURRENT,
        )
        return

    guard = threading.Lock()
    state = {'released': False, 'timed_out': False}

    def _release():
        with guard:
            if not state['released']:
                state['released'] = True
                gate.release()

    timer = threading.Timer(
        _INSPECTION_WATCHDOG_TIMEOUT,
        _on_watchdog_timeout,
        args=(job_id, db_type, state, guard, handle, gate),
    )
    timer.daemon = True
    timer.start()
    try:
        if handle is not None:
            handle.stage = 'running'
        _run_inspection_core(job_id, db_info, inspector_name, notify_on_done, handle, job_options)
    except InspectionCancelled as ce:
        logger.info('[%s] 巡检已中止: %s', job_id, ce)
    finally:
        timer.cancel()
        _grace_timer = state.get('grace_timer')
        if _grace_timer is not None:
            _grace_timer.cancel()
        _release()
        if state.get('timed_out'):
            logger.error('[%s] 超时巡检线程已退出: %s', job_id, db_type)
        if handle is not None:
            handle.stage = 'finishing'


def _check_cancelled(job_id, handle, stage):
    """阶段边界检查取消信号，命中则抛出 InspectionCancelled"""
    if handle is not None and handle.cancel_event.is_set():
        raise InspectionCancelled('在「%s」阶段被中止' % stage)


def _run_inspection_core(job_id, db_info, inspector_name, notify_on_done, handle=None, job_options=None):
    """
    执行巡检并发送通知（在独立线程中运行）

    参数:
        job_id:      任务ID（用于日志）
        db_info:     数据库连接信息字典
        inspector_name: 巡检人员
        notify_on_done: 是否在完成后发送通知
        handle:      _RunHandle（中止信号 + 子进程登记，#64）
    """
    from modules.inspection.run import (
        run_mysql, run_mariadb, run_oceanbase, run_pg,
        run_oracle_full, run_dm, run_sqlserver, run_tidb,
        run_ivorysql, run_yashandb, run_gbase, run_kingbase
    )
    db_type = db_info.get('db_type', 'mysql')
    logger.info('[%s] 定时巡检开始: %s %s:%s', job_id, db_type,
                db_info.get('host'), db_info.get('port'))
    logger.info(f'巡检后是否发送通知：{notify_on_done}')

    report_file = None
    error_msg = None
    # 巡检结果上下文（内置巡检器返回的第三项），用于统计问题数、生成分享报告
    inspection_ctx = None
    # 统一问题清单（已按 collect_issues 口径汇总）。子进程路径在巡检进程内已完成
    # 统一口径（与 docx 报告/巡检历史同源），主进程直接复用，避免用「精简上下文」
    # 二次推导造成新的数量漂移；None 表示未取得，通知将不展示问题数而非误报 0。
    notification_issues = None

    try:
        # 中止检查点：采集开始前（#64）
        _check_cancelled(job_id, handle, '准备采集')
        result_only = (job_options or {}).get('result_only') is True
        if result_only and not db_info.get('datasource_id'):
            raise ValueError('仅保存巡检结果须绑定已登记的数据源')

        # SSH 信息（如果有）
        ssh_info = None
        if db_info.get('ssh_host'):
            ssh_info = {
                'ssh_host':     db_info.get('ssh_host'),
                'ssh_port':     int(db_info.get('ssh_port', 22)),
                'ssh_user':     db_info.get('ssh_user', 'root'),
                'ssh_password': db_info.get('ssh_password', ''),
                'ssh_key_file': db_info.get('ssh_key_file', ''),
                'ssh_key_password': db_info.get('ssh_key_password', ''),
                # 数据库经 SSH 隧道连接开关：与「仅采集服务器信息」的 ssh_enabled 解耦，
                # 必须显式开启 ssh_tunnel 且配了 ssh_host 才走隧道（见
                # modules.ssh.tunnel_helper.should_use_db_tunnel）。
                'ssh_tunnel': db_info.get('ssh_tunnel'),
            }

        # Build runner map for built-in db_types (oracle_full -> oracle_full, oracle -> oracle_full)
        runner_map = {
            'mysql': run_mysql,
            'mariadb': run_mariadb,
            'oceanbase': run_oceanbase,
            'pg': run_pg,
            'oracle': run_oracle_full,
            'oracle_full': run_oracle_full,
            'dm': run_dm,
            'sqlserver': run_sqlserver,
            'tidb': run_tidb,
            'ivorysql': run_ivorysql,
            'yashandb': run_yashandb,
            'gbase': run_gbase,
            'kingbase': run_kingbase,
        }

        # 已登记类型复用手动巡检执行链。JDBC 驱动在子进程里启动 JVM，
        # 原生类型也沿用同一套连接参数、报告模板和台账关联。
        from modules.db_types.dbtype_registry import get_db_meta
        from modules.jdbc_inspection_cli import JVM_INSPECTION_DB_TYPES
        supports_isolation = db_type in JVM_INSPECTION_DB_TYPES or get_db_meta(db_type) is not None
        if result_only and not supports_isolation:
            raise ValueError('此巡检器暂不支持结果入库')
        if supports_isolation:
            _sub_ret = _run_plugin_inspection_subprocess(
                db_info, inspector_name, handle=handle, job_options=job_options)
            if isinstance(_sub_ret, (tuple, list)):
                report_file = _sub_ret[0] if _sub_ret else None
                if len(_sub_ret) > 1:
                    inspection_ctx = _sub_ret[1]
            else:
                report_file = _sub_ret
            # 子进程已回传统一问题清单 auto_analyze（与巡检历史/报告同源），
            # 直接作为通知的问题清单，确保「通知 == 巡检历史 == docx 报告」。
            if isinstance(inspection_ctx, dict):
                # result 中携带健康评分/风险等级/问题列表等展示字段，提到顶层，
                # 供 _create_report_share 复用（其按 context 顶层字段取值）。
                _res = inspection_ctx.get('result')
                if isinstance(_res, dict):
                    for _k, _v in _res.items():
                        inspection_ctx.setdefault(_k, _v)
                _aa = inspection_ctx.get('auto_analyze')
                if isinstance(_aa, list):
                    notification_issues = [it for it in _aa if isinstance(it, dict)]
        elif db_type in runner_map:
            # 兼容旧配置中仍能由内置运行器处理的未登记类型。
            # 中止检查点：原生驱动线程无法强杀，此处为调用前最后一道闸
            _check_cancelled(job_id, handle, '数据库采集')
            from modules.inspection.sql_safety import inspection_lease

            with inspection_lease(db_info, db_type):
                _runner_ret = runner_map[db_type](db_info, inspector_name, ssh_info)
            if isinstance(_runner_ret, (tuple, list)):
                report_file = _runner_ret[0] if _runner_ret else None
                if len(_runner_ret) > 2:
                    inspection_ctx = _runner_ret[2]
            else:
                report_file = _runner_ret
        else:
            # 兼容仍使用旧加载器的未登记插件。
            _check_cancelled(job_id, handle, '插件采集')
            report_file = _run_plugin_inspection(db_info, inspector_name, ssh_info)

        result_id = (inspection_ctx or {}).get('delivery_run_id') if result_only else None
        if result_only:
            if not result_id:
                raise RuntimeError('巡检结果保存失败')
            logger.info('[%s] 巡检结果已入库: %s', job_id, result_id)
        elif not report_file:
            raise RuntimeError('Word 报告渲染失败')
        else:
            logger.info('[%s] 巡检完成: %s', job_id, report_file)

        _check_cancelled(job_id, handle, '发送通知')
        if notify_on_done:
            _send_notifications(job_id, db_info, None if result_only else report_file,
                                context=inspection_ctx, issues=notification_issues,
                                result_only=result_only)

    except InspectionCancelled:
        # 用户主动中止：不是失败，不发失败告警
        raise
    except Exception as e:
        error_msg = str(e)
        logger.error('[%s] 巡检失败: %s', job_id, error_msg)
        # 即使失败也发送通知（告警）
        if notify_on_done:
            _send_notifications(job_id, db_info, report_file, error=error_msg,
                                context=inspection_ctx, issues=notification_issues)


def _collect_issues(db_type, context, issues=None):
    """从巡检结果中汇总问题列表（统计口径与 Web UI「智能分析」一致）。

    实现统一收敛到 modules.inspection.analyzer.collect_issues，避免定时通知
    与「数据库巡检历史 → 问题列表」两处口径漂移。
    返回元素为 dict 的问题列表。

    issues 不为 None 时，表示调用方（子进程路径）已经拿到与报告/历史同源的
    统一问题清单，此时直接复用，不再二次推导，避免口径再次漂移。
    """
    if issues is not None:
        return [it for it in issues if isinstance(it, dict)]

    if not isinstance(context, dict):
        return []

    try:
        from modules.inspection.analyzer import collect_issues
        return collect_issues(db_type, context)
    except Exception as e:
        logger.warning('智能分析统计问题数失败: %s', e)

    # 兜底：至少保留上下文里已有的问题，保证通知不出现“0 个问题”的误报
    items = []
    for key in ('auto_analyze', 'issues'):
        seq = context.get(key)
        if isinstance(seq, (list, tuple)):
            items.extend([it for it in seq if isinstance(it, dict)])
    return items


def _risk_level_from_count(count):
    """按问题数粗略划分风险等级（供分享报告展示）"""
    try:
        count = int(count or 0)
    except (TypeError, ValueError):
        return 'low'
    if count <= 5:
        return 'low'
    if count <= 15:
        return 'medium'
    return 'high'


def _report_base_url():
    """确定分享报告链接的基址。

    决策逻辑统一收敛在 ``notify.resolve_report_base_url``：
    1) 显式配置 notification.report_base_url（或 .env 的 REPORT_BASE_URL）
    2) 浏览器最近访问地址（app.config['REMEMBERED_BASE_URL']）——回环地址会被丢弃
    3) 自动探测本机出口 IP + Web 服务端口

    这里只负责把「记住的地址」传进去，避免后台线程各自维护一套判定。
    """
    from modules.notify import resolve_report_base_url
    remembered = ''
    try:
        from modules.web.app import app as _app
        remembered = _app.config.get('REMEMBERED_BASE_URL') or ''
    except Exception:
        pass
    return resolve_report_base_url(remembered_base_url=remembered)


def _create_report_share(job_id, db_info, report_file, issues, context=None):
    """为定时巡检结果创建只读分享报告，返回可访问的分享链接（失败返回 ''）。

    复用 Web UI 的分享机制（share_type='db_inspect'，页面 /share/<id>）；
    链接基址取 notification.report_base_url，未配置时自动探测本机地址。
    """
    try:
        from modules.notify import build_share_url
        base = _report_base_url()
        if not base:
            logger.warning('[%s] 未配置报告访问基址且无法自动探测，通知中将不包含报告链接', job_id)
            return ''

        label = db_info.get('label', db_info.get('host', '巡检'))
        db_type = db_info.get('db_type', '')
        issue_count = len(issues or [])

        result = {
            'db_type': db_type,
            'host': db_info.get('host', ''),
            'instance_name': label,
            'risk_count': issue_count,
            'risk_level': _risk_level_from_count(issue_count),
            'issues': [
                {
                    'level': it.get('level', '') or it.get('severity', ''),
                    'description': it.get('description') or it.get('title') or it.get('col1', ''),
                    'suggestion': it.get('suggestion') or it.get('advice', ''),
                }
                for it in (issues or [])
            ],
            'filename': os.path.basename(report_file) if report_file else '',
            'finished_at': datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        }
        if isinstance(context, dict):
            for k in ('health_score', 'risk_level', 'hostname', 'summary'):
                if context.get(k) is not None:
                    result[k] = context.get(k)

        from modules.server.inspect import create_share
        share_id = create_share('db_inspect', 'DBCheck 巡检报告 - %s' % label, {'result': result})
        url = build_share_url(base, share_id)
        logger.info('[%s] 已生成分享报告链接: %s', job_id, url)
        return url
    except Exception as e:
        logger.warning('[%s] 生成分享报告链接失败: %s', job_id, e)
        return ''


def _send_notifications(job_id, db_info, report_file, error=None, context=None,
                        issues=None, result_only=False):
    """发送邮件和 Webhook 通知"""
    from modules.notify import EmailNotifier, WebhookNotifier, _load_config

    label = db_info.get('label', db_info.get('host', '未知'))
    db_type = db_info.get('db_type', 'unknown')
    status = '失败' if error else ('结果已入库' if result_only else '完成')

    # 统一从 dbc_config.json 的 notification 节点加载配置（与 Web UI 保存/测试同一来源）。
    # 历史 bug：此处曾直接读取旧文件 notifier_config.json，而配置实际保存在
    # dbc_config.json 中，导致定时巡检的邮件/Webhook 通知永远读不到配置、静默不发。
    cfg = _load_config()

    # 统计问题数并生成分享报告链接（失败不影响通知发送）
    # issues 显式传入（子进程路径）时直接复用统一清单，数量必然与报告/历史一致；
    # 否则按上下文即时汇总。两者都拿不到时才置 None，通知不展示问题数，
    # 而不是误报为 0。
    _explicit_issues = issues is not None
    issues = _collect_issues(db_type, context, issues)
    if _explicit_issues or isinstance(context, dict):
        issue_count = len(issues)
    else:
        issue_count = None
    # 仅在有实际报告文件且非失败时生成分享链接（失败告警无报告可看）
    report_url = _create_report_share(job_id, db_info, report_file, issues, context) \
        if (report_file and not error) else ''
    logger.info('[%s] 本次巡检问题数: %s', job_id, issue_count if issue_count is not None else '未知')

    # 发送邮件通知（只要配置了收件人就发送，不强制要求 enabled 字段）
    email_cfg = cfg.get('email', {})
    if email_cfg.get('recipients') and not error:
        try:
            notifier = EmailNotifier(cfg['email'])
            if result_only:
                from html import escape
                from modules.core.data_security import ensure_egress_allowed, redact

                ensure_egress_allowed('https://' + notifier.host)
                if notifier.port != 465 and not notifier.use_tls:
                    raise ValueError('邮件通知须启用验证证书的TLS')
                source = escape(redact(label, mask_identity=True))
                issue_summary = f'，发现 {issue_count} 个问题' if issue_count is not None else ''
                sent, _ = notifier.send_alert_mail(
                    'DBPulse 定时巡检结果通知',
                    f'<p>{source} 的巡检结果已入库{issue_summary}。</p>'
                    '<p>请登录报告中心查看结果并按需导出。</p>',
                )
                if not sent:
                    raise RuntimeError('邮件通知发送失败')
            else:
                notifier.send_report(label, db_type, report_file,
                                     issue_count=issue_count, report_url=report_url)
            logger.info('[%s] 邮件通知已发送', job_id)
        except Exception as e:
            logger.error('[%s] 邮件发送失败: %s', job_id, e)

    # 发送 Webhook 告警（成功/失败均发送；只要配置了 URL 就发送，
    # 仅当显式设置 enabled=false 时才禁用，与邮件的判定语义保持一致）
    webhook_cfg = cfg.get('webhook', {})
    webhook_enabled = webhook_cfg.get('enabled', True) is not False
    if webhook_cfg.get('url') and webhook_enabled:
        try:
            notifier = WebhookNotifier(webhook_cfg)
            ok = notifier.send_alert(
                label=label,
                db_type=db_type,
                status=status,
                error=error,
                report_file=report_file,
                issue_count=issue_count,
                report_url=report_url
            )
            if ok:
                logger.info('[%s] Webhook 通知已发送（状态: %s）', job_id, status)
            else:
                logger.error('[%s] Webhook 通知发送失败（状态: %s），请检查代理/证书/URL 配置',
                             job_id, status)
        except Exception as e:
            logger.error('[%s] Webhook 发送失败: %s', job_id, e)


class SchedulerManager:
    """定时调度管理器（单例）"""
    
    _instance = None
    _lock = threading.Lock()
    
    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance
    
    def __init__(self):
        if self._initialized:
            return
        self._initialized = True
        
        # APScheduler 配置
        jobstores = {'default': MemoryJobStore()}
        job_defaults = {
            'coalesce': True,       # 合并错过的执行
            'max_instances': 1,      # 同一任务最多一个实例
            'misfire_grace_time': 300  # 5分钟内可补执行
        }
        self.scheduler = BackgroundScheduler(
            jobstores=jobstores,
            job_defaults=job_defaults,
            timezone=_INSPECTION_TIMEZONE  # 北京时间
        )
        self.scheduler.start()
        logger.info('调度器启动成功')

        # 把历史明文凭据迁移为密文，再恢复任务
        migrate_job_secrets()

        # 恢复持久化的任务
        self._restore_jobs()

        # 记录配置文件 mtime 并启动热加载守护（用户手工编辑 JSON 后自动生效）
        self._config_mtime = _config_mtime()
        self._start_config_watcher()

    def _restore_jobs(self):
        """从配置文件恢复任务"""
        jobs = _load_jobs()
        for job_cfg in jobs:
            if job_cfg.get('enabled', True):
                self.add_job(job_cfg, restore=True)

    # ── 配置文件热加载（用户手工编辑 scheduler_jobs.json 后自动生效）─────
    # 背景：调度器内存里的 job（trigger + args）是注册时的快照，用户手工改了
    # 配置文件后并不会自动生效——而 list_jobs() 每次都实时读文件，UI 显示的却是
    # 新配置，于是出现「界面显示已改、实际仍按老时间跑」的不一致。
    # 现在提供三条生效路径：
    #   ① 后台守护线程：每 30 秒比对配置文件 mtime，变了就整体重载；
    #   ② 触发前自检：任务被触发时再比一次 mtime，保证「下次触发」用的是新配置；
    #   ③ 显式重载接口：POST /api/scheduler/reload 立即生效。

    def _start_config_watcher(self):
        """启动配置文件监听线程（daemon，进程退出即止）"""
        t = threading.Thread(target=self._config_watcher_loop, daemon=True,
                             name='scheduler-config-watcher')
        t.start()

    def _config_watcher_loop(self):
        """守护循环：检测到配置文件变化即整体重载"""
        while True:
            try:
                time.sleep(_CONFIG_WATCH_INTERVAL)
                if self._config_changed():
                    logger.info('检测到调度配置文件变化，自动重载')
                    self.reload_from_disk()
            except Exception as e:
                logger.warning('调度配置监听异常: %s', e)

    def _config_changed(self):
        """配置文件是否被改动（mtime 比较）"""
        try:
            return _config_mtime() != self._config_mtime
        except Exception:
            return False

    @_lock_job_config
    def reload_from_disk(self):
        """从配置文件整体重载任务配置。

        对齐三件事：
          1. 文件里有的任务 → 按最新配置重新注册（trigger/参数随之更新）；
          2. 文件里标记为禁用的任务 → 从调度器摘除；
          3. 文件里已删除的任务 → 从调度器摘除。

        幂等：重复调用无副作用。返回受影响的任务数。
        """
        jobs = _load_jobs()
        valid_ids = set()
        affected = 0
        for job_cfg in jobs:
            jid = job_cfg.get('id')
            if not jid:
                continue
            valid_ids.add(jid)
            if job_cfg.get('enabled', True):
                if self.add_job(job_cfg, restore=True):
                    affected += 1
            else:
                if self.scheduler.get_job(jid):
                    self.scheduler.remove_job(jid)
                    affected += 1
        # 文件里已删除的任务：从调度器摘除
        for job in list(self.scheduler.get_jobs()):
            if job.id not in valid_ids:
                try:
                    self.scheduler.remove_job(job.id)
                    affected += 1
                except Exception:
                    pass
        self._config_mtime = _config_mtime()
        logger.info('调度配置已重载，受影响任务 %d 个', affected)
        return affected
    
    @_lock_job_config
    def _job_func(self, job_id, db_info, inspector_name, notify_on_done, job_options=None):
        """任务执行函数（包装器）

        每次执行登记 _RunHandle，供「中止当前执行」使用（#64）。
        防重复触发：同一任务已在执行中时，本次触发（到点触发或「立即执行」）
        直接跳过，不启动第二次巡检——执行中的任务不参与调度。

        热加载自检：执行前比对配置文件 mtime，若用户手工改过配置则先整体重载，
        保证「本次触发」用的是文件里的最新配置（连接信息、巡检人员等）。
        """
        # 触发前自检配置文件是否变化（用户手工编辑 JSON 的场景）
        try:
            if self._config_changed():
                logger.info('[%s] 检测到调度配置文件变化，执行前重载', job_id)
                self.reload_from_disk()
            # 调度回调可能在迁移前已进入执行队列。锁内读取最新参数后再登记运行。
            for config in _load_jobs():
                if config.get('id') == job_id:
                    db_info = config.get('db_info', db_info)
                    inspector_name = config.get('inspector_name', inspector_name)
                    notify_on_done = config.get('notify_on_done', notify_on_done)
                    job_options = _inspection_job_options(config)
                    break
        except Exception as e:
            logger.warning('[%s] 配置热加载自检失败，按原配置继续: %s', job_id, e)
        # 防重复触发：已有执行句柄说明该任务正在跑，本次直接跳过
        handle = _register_run(job_id)
        if handle is None:
            logger.info('[%s] 任务正在执行中，跳过本次触发（不重复启动巡检）', job_id)
            return
        # 在独立线程中运行，避免阻塞调度器
        t = threading.Thread(
            target=self._run_inspection_tracked,
            args=(job_id, db_info, inspector_name, notify_on_done, handle, job_options),
            daemon=True
        )
        handle.thread = t
        t.start()

    @staticmethod
    def _run_inspection_tracked(job_id, db_info, inspector_name, notify_on_done, handle, job_options=None):
        """带登记的巡检执行包装：无论成功/失败/中止都从登记表摘除"""
        try:
            _run_inspection(job_id, db_info, inspector_name, notify_on_done, handle=handle,
                            job_options=job_options)
        finally:
            _unregister_run(job_id)
    
    def _prune_orphan_jobs(self, extra_keep=None):
        """清理调度器中不属于已配置任务的孤儿 job。

        历史 bug（#65）：APScheduler 的 job 主键参数写成了 ``job_id=``（正确是
        ``id=``），参数被并入 ``**trigger_args`` 静默丢弃，于是每个定时任务的
        真实 id 是一个随机 UUID。后果是 ``get_job(业务 id)`` 永远返回 None，
        ``remove_job`` 从不执行——改配置不生效、禁用后仍按旧时间触发，且
        调度器里同时存在多份同一任务。

        修正参数名后，这些随机 id 的旧 job 仍留在**已运行进程的内存**里
        （不重启服务就升级，旧任务会继续按老时间跑），因此需要主动清理：
        调度器中 id 不在配置文件 job_id 集合内的 job 一律移除。

        extra_keep：额外保留的 job_id（当前正在注册的任务），避免刚注册、
        尚未落盘的任务被误判为孤儿。
        """
        try:
            valid = {j.get('id') for j in _load_jobs() if j.get('id')}
            if extra_keep:
                valid.add(extra_keep)
            removed = []
            for job in self.scheduler.get_jobs():
                if job.id in valid:
                    continue
                try:
                    self.scheduler.remove_job(job.id)
                    removed.append(job.id)
                except Exception:
                    pass
            if removed:
                logger.warning('清理孤儿定时任务 %d 个: %s',
                               len(removed), ', '.join(str(x) for x in removed[:5]))
        except Exception as e:
            logger.warning('清理孤儿定时任务失败: %s', e)

    @_lock_job_config
    def add_job(self, config, restore=False, create_only=False):
        """
        添加定时任务
        
        参数:
            config: 任务配置字典，包含:
                - id: str, 任务ID
                - name: str, 任务名称
                - db_type: str, 数据库类型
                - db_info: dict, 数据库连接信息
                - cron: dict, Cron 配置 {second, minute, hour, day, month, day_of_week}
                - enabled: bool, 是否启用
                - inspector_name: str, 巡检人员
                - notify_on_done: bool, 完成后是否发送通知
        
        返回:
            bool: 是否添加成功
        """
        job_id = config.get('id')
        if not job_id:
            return False

        # 构建 CronTrigger
        cron = config.get('cron', {})
        expr = cron.get('expression')
        trigger_kwargs = {}
        if not expr:
            # 非自定义表达式：从结构化字段（秒/分/时/日/月/周）构建；
            # 若全部为空则视为无效配置，提前返回。
            for unit in ('second', 'minute', 'hour', 'day', 'month', 'day_of_week'):
                if unit in cron and cron[unit] not in (None, '*'):
                    trigger_kwargs[unit] = cron[unit]
            if not trigger_kwargs:
                logger.warning('任务 %s 没有有效的 cron 配置', job_id)
                return False

        try:
            if expr:
                # 自定义 cron：支持标准 5 字段（分 时 日 月 周），并兼容 Quartz/Spring
                # 的 6 字段（秒 分 时 日 月 周，含 '?'）与 7 字段（含年）。先规范化再交给
                # APScheduler 校验；仍非法则抛异常，被下方 except 捕获并返回 400。
                trigger = CronTrigger.from_crontab(
                    _normalize_cron_expression(expr), timezone=self.scheduler.timezone
                )
            else:
                trigger = CronTrigger(timezone=self.scheduler.timezone, **trigger_kwargs)

            previous_configs = None
            if not restore:
                previous_configs = _load_jobs()
                existing = any(job['id'] == job_id for job in previous_configs)
                if create_only and existing:
                    return False
                jobs = [config if job['id'] == job_id else job for job in previous_configs]
                if not existing:
                    jobs.append(config)
                _save_jobs(jobs)

            try:
                self._apply_schedule(config, trigger)
            except Exception:
                if previous_configs is not None:
                    _save_jobs(previous_configs)
                raise
            self._prune_orphan_jobs(extra_keep=job_id)
            return True
        except Exception as e:
            logger.error('添加任务失败 %s: %s', job_id, e)
            return False

    def _apply_schedule(self, config, trigger):
        job_id = config['id']
        if config.get('enabled', True):
            self.scheduler.add_job(
                func=self._job_func,
                trigger=trigger,
                id=job_id,
                args=[job_id, config['db_info'], config.get('inspector_name', 'DBCheck'),
                      config.get('notify_on_done', True), _inspection_job_options(config)],
                name=config.get('name', job_id),
                replace_existing=True,
            )
            logger.info('添加定时任务: %s (%s)', job_id, config.get('name', ''))
        else:
            if self.scheduler.get_job(job_id):
                self.scheduler.remove_job(job_id)
            logger.info('定时任务 %s 已禁用，仅保存配置', job_id)

    @_lock_job_config
    def update_job(self, job_id, config):
        """
        更新已存在的定时任务配置

        与 add_job 的差异：保留任务原有的启用/禁用状态；当前端未重新输入密码
        （留空或返回掩码 ***）时沿用旧密码，避免把真实密码覆盖为空值。

        参数:
            job_id: 任务ID
            config: 新的任务配置（结构同 add_job）

        返回:
            bool: 是否更新成功（任务不存在或 cron 非法时返回 False）
        """
        jobs = _load_jobs()
        old = next((j for j in jobs if j.get('id') == job_id), None)
        if old is None:
            return False

        cfg = dict(config)
        cfg['id'] = job_id
        # 编辑任务不应改变其启用/禁用状态，继承原值
        cfg['enabled'] = old.get('enabled', True)

        # 密码未修改时沿用旧值（数据源模式无 password 字段，不受影响）
        old_db = old.get('db_info', {}) or {}
        new_db = dict(cfg.get('db_info', {}) or {})
        if ('result_only' not in cfg and 'result_only' in old
                and new_db.get('datasource_id') and old_db.get('datasource_id') == new_db['datasource_id']):
            cfg['result_only'] = old['result_only']
        new_pwd = new_db.get('password')
        if (not new_db.get('datasource_id') and (not new_pwd or new_pwd == '***')
                and old_db.get('password')):
            new_db['password'] = old_db['password']
        cfg['db_info'] = new_db

        return self.add_job(cfg)

    @_lock_job_config
    def migrate_job(self, job_id, actor, datasource_id=None):
        """Bind a legacy task to the chosen registered source without modifying its schedule."""
        from modules.access import get_owner, visible_to
        from modules.db_types.dbtype_registry import get_db_meta, inspection_type
        from modules.driver_registry import db_family
        from modules.inspection.dal import get_template
        from modules.jdbc_inspection_cli import JVM_INSPECTION_DB_TYPES
        from modules.pro import get_instance_manager

        old = next((job for job in _load_jobs() if job.get('id') == job_id), None)
        if old is None:
            raise LookupError('任务不存在')
        owner = _migration_owner(old, actor)
        old_db = old.get('db_info') or {}
        previous_source = old_db.get('datasource_id')
        datasource_id = datasource_id or previous_source
        if not datasource_id:
            raise ValueError('请明确选择一个已登记的数据源')
        if previous_source and datasource_id != previous_source:
            raise MigrationConflict('任务已绑定数据源，请刷新任务列表')
        if get_run_handle(job_id):
            raise MigrationConflict('任务正在执行，请在结束后重试迁移')

        ownership = get_owner('instance', datasource_id)
        if ((not ownership and (not owner.is_admin or owner.tenant_id != 1))
                or not visible_to(actor, ownership) or not visible_to(owner, ownership)):
            raise PermissionError('当前用户或任务归属用户无权访问该数据源')
        source = get_instance_manager().get_instance(datasource_id)
        if not source or not source.get('enabled', True):
            raise ValueError('数据源不存在或已停用')
        target = inspection_type(source)
        if target not in JVM_INSPECTION_DB_TYPES and get_db_meta(target) is None:
            raise ValueError('该数据源的巡检器暂不支持结果入库')
        if not previous_source:
            old_type = inspection_type({**old_db, 'db_type': old.get('db_type') or old_db.get('db_type')})
            if db_family(old_type) != db_family(target):
                raise ValueError('请选择与旧任务同库型的数据源')
        if old.get('template_id'):
            template = get_template(old['template_id'])
            if template is None or db_family(template['db_type']) != db_family(target):
                raise ValueError('原巡检模板已失效或与数据源不匹配，请先调整模板')

        if _inspection_job_options(old).get('result_only') is True and 'owner_user_id' in old:
            return
        config = {**old, 'owner_user_id': owner.id, 'owner_tenant_id': owner.tenant_id, 'result_only': True,
                  'db_info': {'datasource_id': datasource_id, 'label': source.get('name') or datasource_id}}
        if not self.add_job(config):
            raise MigrationConflict('无法保存迁移配置，请检查任务周期后重试')

    @_lock_job_config
    def remove_job(self, job_id):
        """
        移除定时任务
        
        返回:
            bool: 是否移除成功
        """
        try:
            jobs = _load_jobs()
            remaining = [job for job in jobs if job['id'] != job_id]
            if len(remaining) != len(jobs):
                _save_jobs(remaining)
            if self.scheduler.get_job(job_id):
                self.scheduler.remove_job(job_id)
            if len(remaining) != len(jobs):
                logger.info('已删除定时任务: %s', job_id)
                return True
            return False
        except Exception as e:
            logger.error('移除任务失败 %s: %s', job_id, e)
            return False
    
    def list_jobs(self):
        """
        列出所有定时任务

        返回:
            list: 任务配置列表（包含调度器中的运行状态）
        """
        jobs = _load_jobs()
        scheduled_jobs = {job.id: job for job in self.scheduler.get_jobs()}
        executing = running_snapshot()   # 正在执行的巡检（#64）

        result = []
        for job_cfg in jobs:
            job_cfg = dict(job_cfg)  # 拷贝
            if _inspection_job_options(job_cfg).get('result_only'):
                job_cfg['result_only'] = True
            scheduled = scheduled_jobs.get(job_cfg['id'])
            job_cfg['running'] = scheduled is not None
            next_run = getattr(scheduled, 'next_run_time', None)
            job_cfg['next_run_time'] = next_run.isoformat() if next_run is not None else None
            # 执行中状态（区别于「已启用/运行中调度」）：本次巡检是否真的在跑
            _ex = executing.get(job_cfg['id'])
            job_cfg['executing'] = bool(_ex)
            if _ex:
                job_cfg['executing_started_at'] = _ex.get('started_at')
                job_cfg['executing_stage'] = _ex.get('stage')
            # 隐藏敏感信息
            job_cfg['db_info'] = dict(job_cfg.get('db_info') or {})
            for field in ('password', 'ssh_password', 'ssh_key_password', 'jdbc_url'):
                if job_cfg['db_info'].get(field):
                    job_cfg['db_info'][field] = '***'
            # 如果使用了数据源，获取数据源名称用于显示
            if job_cfg.get('db_info', {}).get('datasource_id'):
                ds_id = job_cfg['db_info']['datasource_id']
                try:
                    from modules.pro import get_instance_manager
                    im = get_instance_manager()
                    ds = im.get_instance(ds_id, mask_password=False)
                    if ds:
                        job_cfg['db_info']['host'] = ds.get('name') or ds.get('host', ds_id)
                        job_cfg['db_info']['db_type'] = ds.get('db_type', '')
                        job_cfg['db_info']['port'] = ds.get('port', '')
                        job_cfg['db_info']['user'] = ds.get('user', '')
                        job_cfg['db_info']['password'] = ''
                except Exception:
                    pass
            result.append(job_cfg)
        return result
    
    @_lock_job_config
    def toggle_job(self, job_id, enabled):
        """
        启用/禁用任务
        
        参数:
            job_id: 任务ID
            enabled: True=启用, False=禁用
        """
        if not enabled:
            return self._disable_job(job_id)
        jobs = _load_jobs()
        for job_cfg in jobs:
            if job_cfg['id'] == job_id:
                job_cfg['enabled'] = enabled
                return self.add_job(job_cfg)
        return False
    
    @_lock_job_config
    def run_job_now(self, job_id):
        """
        立即执行一次任务（手动触发）

        返回:
            bool: 是否触发成功
        """
        jobs = _load_jobs()
        for job_cfg in jobs:
            if job_cfg['id'] == job_id:
                self._job_func(
                    job_id,
                    job_cfg['db_info'],
                    job_cfg.get('inspector_name', 'DBCheck'),
                    job_cfg.get('notify_on_done', True),
                    _inspection_job_options(job_cfg),
                )
                return True
        return False

    @_lock_job_config
    def _disable_job(self, job_id):
        """把任务置为禁用并从调度器摘除（持久化 enabled=false）。

        禁用后到点不再自动启动；重新「启用」即可恢复调度。
        """
        jobs = _load_jobs()
        changed = False
        for job_cfg in jobs:
            if job_cfg.get('id') == job_id:
                job_cfg['enabled'] = False
                changed = True
                break
        if changed:
            _save_jobs(jobs)
        try:
            if self.scheduler.get_job(job_id):
                self.scheduler.remove_job(job_id)
        except Exception:
            pass
        return changed

    def cancel_job(self, job_id):
        """
        中止该任务当前正在执行的巡检，并同时把该任务置为禁用（#64）

        与 toggle_job(enabled=False) 的区别：
          - 禁用：只阻止「下次触发」，已经开跑的那次照常跑完；
          - 中止：打断当前这次，并连带禁用该任务（到点不再自动启动）。

        返回:
            (ok, msg):
              ok=True  → 已发出中止信号；
              ok=False → 该任务当前没有在执行。
            msg 说明中止方式：JVM 子进程已秒级终止 / 原生驱动需等待当前查询返回。
        """
        handle = get_run_handle(job_id)
        if handle is None:
            return False, '该任务当前未在执行'
        killed = handle.cancel()
        # 中止即禁用：到点不再自动启动，按钮随后变为「启用」
        self._disable_job(job_id)
        if killed:
            logger.info('[%s] 已中止巡检（JVM 子进程已终止），并已禁用该任务', job_id)
            return True, '已中止：巡检子进程已终止，该任务已禁用'
        logger.info('[%s] 已发送中止信号（原生驱动类型将在当前数据库调用返回后停止），'
                    '并已禁用该任务', job_id)
        return True, '已发送中止信号：将在当前数据库调用返回后停止，该任务已禁用'

    def shutdown(self):
        """关闭调度器"""
        # 先中止所有正在执行的巡检，避免子进程残留（#64）
        with _running_lock:
            handles = list(_running_jobs.values())
        for h in handles:
            try:
                h.cancel()
            except Exception:
                pass
        if self.scheduler.running:
            self.scheduler.shutdown(wait=False)
            logger.info('调度器已关闭')


# ── 全局调度器实例（延迟初始化）──────────────────────────────
_scheduler = None

def get_scheduler():
    """获取全局调度器实例"""
    global _scheduler
    if _scheduler is None:
        _scheduler = SchedulerManager()
    return _scheduler


if __name__ == '__main__':
    # 测试：列出所有任务
    sm = get_scheduler()
    for job in sm.list_jobs():
        print(job)
