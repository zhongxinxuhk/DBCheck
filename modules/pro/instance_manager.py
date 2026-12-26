# -*- coding: utf-8 -*-
# SPDX-License-Identifier: Apache-2.0
# Copyright 2025-2026 fiyo (Jack Ge) <sdfiyon@gmail.com>
# Author: fiyo (Jack Ge) - https://github.com/fiyo/DBCheck

"""
DBCheck Pro Instance Manager
专业版多实例管理模块
支持实例分组、标签管理、批量巡检、汇总报告
"""

# SPDX-License-Identifier: Apache-2.0
# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# Author: sec.hn.cn  (X.U zx) - https://github.com/zhongxinxuhk/DBCheck




import json
import os
import platform
import shutil
import sqlite3
from threading import RLock
from datetime import datetime
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, asdict, fields as dc_fields
import hashlib
import base64

from modules.core import paths
from modules.db_types.connection_profile import FILE_FIELDS, normalize_source_fields
from modules.ssh import resolve_db_endpoint, tunnel_enabled

paths.ensure_migrated()

# Fernet 密码加密
try:
    from cryptography.fernet import Fernet
    _FERNET_AVAILABLE = True
except ImportError:
    _FERNET_AVAILABLE = False
    Fernet = None

def _get_fernet(create: bool = True):
    """返回凭据 Fernet。

    ``create=False`` 用于只读解密路径：密钥缺失时返回 ``None``，
    绝不自动生成新密钥（否则会把“密钥丢失”伪装成“解密失败”）。
    """
    if not _FERNET_AVAILABLE:
        raise RuntimeError('凭据加密组件不可用，已拒绝明文降级')
    import sys
    # .db_key 一律以 modules.core.paths.DB_KEY_PATH 为准，禁止用 __file__ 上溯推算：
    # pro/ 迁入 modules/pro/ 后，__file__ 上溯两级会错指 D:/DBCheck/modules，
    # 导致读取到错误位置的密钥、历史加密密码全部解密失败。
    # 该常量现锚定 data/ 运行时持久目录（源码态 <项目根>/data/.db_key，
    # 打包态 <exe>/_internal/data/.db_key），与 instances.db 同目录，
    # 重装 / 重新打包覆盖 _internal 时不会连带丢失密钥。
    # 旧版本把密钥放在项目根，因此首次启动需从旧位置自动迁移（见下）。
    key_file = str(paths.DB_KEY_PATH)

    # ── 旧位置迁移（幂等）────────────────────────────────────────
    # 仅当新位置缺失、旧位置存在时才迁移；采用 copy2 保留旧文件（保守策略），
    # 避免与仍读取旧路径的历史组件/用户备份脚本冲突。密钥内容不变，
    # 因此 instances.db 中已加密的密码迁移后仍可正常解密。
    legacy_key_file = str(paths.DB_KEY_PATH_LEGACY)
    if not os.path.exists(key_file) and os.path.exists(legacy_key_file):
        try:
            os.makedirs(os.path.dirname(key_file), exist_ok=True)
            shutil.copy2(legacy_key_file, key_file)
            print(
                f"[InstanceManager] 已将密码加密密钥迁移到持久目录: "
                f"{legacy_key_file} → {key_file}（内容不变，旧文件保留）"
            )
        except Exception as e:  # 降级：迁移失败则回退到"生成新密钥"分支前先告警
            print(
                f"[InstanceManager][WARN] 密钥迁移失败（{legacy_key_file} → "
                f"{key_file}）: {e}",
                file=sys.stderr,
            )

    if not os.path.exists(key_file):
        if not create:
            return None
        credential_store = paths.PRO_DATA_DIR / 'instances.db'
        if credential_store.exists():
            with sqlite3.connect(str(credential_store)) as existing:
                has_table = existing.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='instances'").fetchone()
                if has_table and existing.execute("SELECT 1 FROM instances WHERE COALESCE(password, '') <> '' OR COALESCE(ssh_password, '') <> '' LIMIT 1").fetchone():
                    raise RuntimeError('已有凭据但加密密钥缺失，请恢复原密钥后重试')
        service_store = paths.DATA_DIR / 'service_management' / 'services.db'
        if service_store.exists():
            with sqlite3.connect(str(service_store)) as existing:
                has_table = existing.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='service_records'").fetchone()
                if has_table and existing.execute('SELECT 1 FROM service_records LIMIT 1').fetchone():
                    raise RuntimeError('已有加密服务记录但密钥缺失，请恢复原密钥后重试')
        # 密钥缺失时自动生成。若此时已存在实例库，说明密钥与数据"走散"了
        # （典型场景：打包产物携带了 data/pro_data/instances.db 却没有携带
        # .db_key，首次启动便生成全新密钥），历史密码将全部无法解密。
        # 这种情况必须显式告警，否则会静默丢失所有已保存的数据源密码。
        try:
            _store = paths.PRO_DATA_DIR / 'instances.db'
            if _store.exists() and _store.stat().st_size > 0:
                print(
                    f"[InstanceManager][WARN] 未找到密钥文件 {key_file}，"
                    f"但检测到已存在实例库 {_store}；将生成新密钥，"
                    f"历史数据源密码将无法解密，需要重新录入。",
                    file=sys.stderr,
                )
        except Exception:
            pass
        key = Fernet.generate_key()
        # data/ 为运行时目录，打包首启时可能尚未创建，写入前必须先建目录，
        # 否则 open() 会抛 FileNotFoundError 导致整个 Pro 模块不可用。
        os.makedirs(os.path.dirname(key_file), exist_ok=True)
        try:
            fd = os.open(key_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            with open(key_file, 'rb') as f:
                key = f.read()
        else:
            with os.fdopen(fd, 'wb') as f:
                f.write(key)
                f.flush()
                os.fsync(f.fileno())
    else:
        with open(key_file, 'rb') as f:
            key = f.read()
    if os.name != 'nt':
        os.chmod(key_file, 0o600)
    return Fernet(key)

def _encrypt_pwd(password: str) -> str:
    if not password:
        return password
    f = _get_fernet()
    if f is None:
        raise RuntimeError('凭据加密不可用，拒绝明文存储')
    return base64.b64encode(f.encrypt(password.encode())).decode()


# ── 密文形态识别 ────────────────────────────────────────────────
# Fernet token 是 urlsafe-base64 文本，二进制布局为
#   version(1B, 固定 0x80) + timestamp(8B) + iv(16B) + ciphertext + hmac(32B)
# 因此 token 文本恒以 'gAAAA' 开头。
# DBCheck 的存储格式是 base64(Fernet token)（见 _encrypt_pwd），
# 外层再 base64 一次后恒以 'Z0FBQUF' 开头。
#
# 注意：不能用 "长度 > 50 且含 '=' 且含 '/'" 这类启发式判断——
# base64 结果是否含 '/' 完全取决于密文字节，含 '=' 也取决于长度是否对齐，
# 实测 IvorySQL 数据源密文（长度 136，含 '='、不含 '/'）会被误判为明文。
_FERNET_TOKEN_PREFIX = 'gAAAA'
_FERNET_B64_PREFIX = 'Z0FBQUF'
# Fernet token 最小原始长度：1 + 8 + 16 + 32 = 57 字节
_FERNET_MIN_RAW_LEN = 57


def _is_fernet_token(token: str) -> bool:
    """判断字符串是否为结构合法的 Fernet token（urlsafe base64 文本）。"""
    if not token or not token.startswith(_FERNET_TOKEN_PREFIX):
        return False
    try:
        raw = base64.urlsafe_b64decode(token.encode())
    except Exception:
        return False
    return len(raw) >= _FERNET_MIN_RAW_LEN and raw[0] == 0x80


def _looks_like_encrypted_pwd(value: str) -> bool:
    """判断字符串是否为 DBCheck 加密密文。

    识别两种形态：
      1. DBCheck 标准存储格式 ``base64(Fernet token)``（``_encrypt_pwd`` 产出）；
      2. 裸 Fernet token（兼容历史 / 外部写入的数据）。

    Args:
        value: 待判断的字符串（可为 None）。

    Returns:
        bool: True 表示该值是密文（尚未解密），False 表示是明文或非密文。
    """
    if not value or not isinstance(value, str):
        return False
    if len(value) < 40:
        return False
    # 形态 1：base64(Fernet token)
    if value.startswith(_FERNET_B64_PREFIX):
        try:
            inner = base64.b64decode(value.encode(), validate=True).decode('ascii')
        except Exception:
            return False
        return _is_fernet_token(inner)
    # 形态 2：裸 Fernet token
    return _is_fernet_token(value)


class StoredPasswordError(ValueError):
    """A nonempty saved password could not be read. Never send a substitute."""


def _saved_password(value):
    if not value:
        return ''
    try:
        plain = _decrypt_pwd(value, create_key=False)
    except ValueError:
        plain = ''
    if not plain:
        raise StoredPasswordError('原密码解密失败，请恢复原密钥或编辑数据源重新输入密码')
    return plain


def _decrypt_pwd(encrypted: str, *, create_key: bool = True) -> str:
    """仅解密已识别的现行及历史密文。拒绝明文，无法解密时返回空串。"""
    if not encrypted:
        return encrypted
    f = _get_fernet(create=create_key)
    if f is None:
        return ''
    if not _looks_like_encrypted_pwd(encrypted):
        raise ValueError('检测到历史明文凭据，请通过受控迁移重新加密录入')
    try:
        if encrypted.startswith(_FERNET_B64_PREFIX):
            token = base64.b64decode(encrypted.encode())
        else:
            token = encrypted.encode()
        return f.decrypt(token).decode()
    except Exception:
        # 密钥不匹配 / 密文损坏：明确返回空串，绝不回吐密文
        return ''


# ── JDBC URL 落盘加密 ─────────────────────────────────────────────
# jdbc_url 可能携带 user/password、access token 或带签名的查询参数，但此前
# 与普通连接参数一样明文落在 instances.db / 台账里。这里采用独立的显式前缀，
# 只影响落盘，不改变内存中的接口：_load_data 读出即解密，_save_data 写入前
# 加密，因此监控、巡检、插件等既有消费方仍然拿到明文 URL。
_JDBC_ENC_PREFIX = 'jdbc:enc:v1:'


def _encrypt_jdbc_url(value: str) -> str:
    if not value:
        return value
    if value.startswith(_JDBC_ENC_PREFIX):
        return value
    return _JDBC_ENC_PREFIX + _encrypt_pwd(value)


def _decrypt_jdbc_url(value: str) -> str:
    """解密落盘 JDBC URL；历史明文原样返回。

    密钥缺失或密文损坏时**保留原密文**，避免下一次保存把连接串覆盖为空；
    此时消费方连接会失败并提示重新录入，而不是静默丢数据。
    """
    if not value:
        return value
    if not value.startswith(_JDBC_ENC_PREFIX):
        return value
    try:
        plain = _decrypt_pwd(value[len(_JDBC_ENC_PREFIX):], create_key=False)
    except Exception:
        plain = ''
    if not plain:
        import sys
        print('[InstanceManager][WARN] jdbc_url 解密失败，保留密文；请恢复密钥或重新录入连接串',
              file=sys.stderr)
        return value
    return plain


@dataclass
class DatabaseInstance:
    """数据库实例"""
    id: str
    name: str
    db_type: str  # mysql, postgresql, oracle, sqlserver, dm, tidb
    host: str
    port: int
    user: str
    password: str = ""  # 加密存储
    database: str = ""  # PG/IvorySQL 数据库名
    service_name: str = ""  # Oracle 专用
    gbase_server_name: str = ""  # GBase 8s 服务器实例名
    tenant: str = ""  # OceanBase 租户（连接用户名构造为 user@tenant）
    sysdba: bool = False  # Oracle SYSDBA 连接
    jdbc_url: str = ""  # Oracle JDBC 专用连接串（EZConnect / TNS / TCPS），优先于 host/port/service_name
    ssh_host: str = ""     # SSH 跳板主机
    ssh_port: int = 22     # SSH 端口
    ssh_user: str = ""     # SSH 用户
    ssh_password: str = "" # SSH 密码（加密存储）
    ssh_key_file: str = "" # SSH 私钥路径
    ssh_key_password: str = "" # SSH 私钥密码
    ssh_enabled: bool = False  # 是否启用 SSH
    # 是否经 SSH 隧道连接数据库（Navicat 式「使用 SSH 隧道」）：
    # True  → 数据库连接先落到本地转发端口，适配堡垒机/仅监听 127.0.0.1 的场景
    # False → SSH 仅用于采集系统指标，数据库按 host/port 直连（默认）
    ssh_tunnel: bool = False
    tags: List[str] = None  # 标签列表
    group: str = "default"  # 分组
    enabled: bool = True
    description: str = ""
    created_at: str = ""
    updated_at: str = ""
    # MongoDB 专用连接配置
    connect_mode: str = ""  # standard / srv
    auth_source: str = ""  # 认证源（默认 admin）
    auth_mechanism: str = ""  # 认证机制：'' / SCRAM-SHA-256 / SCRAM-SHA-1
    replica_set: str = ""  # 副本集名称
    tls: int = 0  # 是否启用 TLS（0/1）
    tls_ca_file: str = ""  # TLS CA 证书路径
    tls_cert_key_file: str = ""  # TLS 客户端证书路径
    tls_allow_invalid_certs: int = 0  # 是否允许无效证书（0/1）
    # GBase 8a 专用：显式允许不经 TLS 的明文直连（默认 0 = 直连必须提供可信 CA）
    gbase8a_allow_plaintext: int = 0
    # Redis / Redis Cluster 专用
    seed_nodes: str = ""    # 集群种子节点（逗号分隔 host:port，或 JSON 数组）
    # SQL Server (JDBC) 专用
    connection_mode: str = "odbc"  # 'odbc' / 'jdbc' / 'auto'，控制 SQL Server JDBC 双轨路由，默认 odbc 向后兼容
    encrypt: bool = False  # JDBC 是否启用 TLS 加密（mssql-jdbc 13.x 默认 true，DBCheck 默认 false 兼容内网）
    trust_server_certificate: bool = True  # 是否信任服务器证书
    driver_version: str = ""  # JDBC 驱动版本（驱动管理登记；空=用激活驱动）
    use_sid: bool = False  # Oracle 连接串使用 SID 格式（jdbc:oracle:thin:@host:port:SID）而非服务名格式

    def __post_init__(self):
        if self.tags is None:
            self.tags = []
        if not self.created_at:
            self.created_at = datetime.now().isoformat()
        if not self.updated_at:
            self.updated_at = datetime.now().isoformat()
        # 归一化 db_type 为小写，避免 IvorySQL/PG 等大小写不匹配
        if self.db_type:
            self.db_type = self.db_type.lower().replace('oracle_full', 'oracle')

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "DatabaseInstance":
        """从字典创建"""
        return cls(**data)


class InstanceGroup:
    """实例分组"""

    def __init__(self, name: str, description: str = "", color: str = "#378ADD", created_at: str = ""):
        self.name = name
        self.description = description
        self.color = color
        self.created_at = created_at or datetime.now().isoformat()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "color": self.color,
            "created_at": self.created_at
        }


class InstanceManager:
    """实例管理器"""

    def __init__(self, data_dir: str = str(paths.PRO_DATA_DIR)):
        self.data_dir = data_dir
        self._import_lock = RLock()
        self.instances_db = os.path.join(data_dir, "instances.db")
        self.groups_db = os.path.join(data_dir, "groups.db")
        # 兼容旧版 JSON 路径（迁移时回退用）
        self.instances_file = os.path.join(data_dir, "instances.json")
        self.groups_file = os.path.join(data_dir, "groups.json")
        self.db_file = os.path.join(data_dir, "pro_history.db")

        # 确保数据目录存在
        os.makedirs(data_dir, exist_ok=True)

        # 初始化存储
        self._instances: Dict[str, DatabaseInstance] = {}
        self._groups: Dict[str, InstanceGroup] = {}
        self._cache_lock = RLock()
        self._instances_rev = 0
        self._groups_rev = 0
        # 低版本备份/升级前的库可能缺列，先补齐再加载，避免 SELECT/ORDER BY 失败。
        has_instances_table = False
        if os.path.exists(self.instances_db):
            try:
                with sqlite3.connect(self.instances_db) as instances:
                    has_instances_table = instances.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='instances'"
                    ).fetchone() is not None
                    if has_instances_table:
                        self._ensure_instances_table(instances)
            except sqlite3.Error as error:
                # 修复失败不阻断启动；_load_data 仍会按原有兼容路径尝试读取。
                print(f"[InstanceManager] 旧库列迁移跳过: {error}")
        self._load_data()
        if not has_instances_table:
            self._save_data()
        elif not os.path.exists(self.groups_db):
            self._save_groups()

        # 初始化数据库
        self._init_database()
        # 存量 jdbc_url 可能还是明文：启动时一次性加密，避免“升级后旧行仍可直接读”。
        self._encrypt_legacy_jdbc_urls()
        self._encrypt_legacy_json_jdbc_urls()

    def _encrypt_legacy_jdbc_urls(self) -> int:
        """把 instances.db 中历史明文 jdbc_url 原地加密。

        只在启动时执行；失败仅告警，不阻断启动。返回迁移行数。
        """
        if not os.path.exists(self.instances_db):
            return 0
        changed = 0
        try:
            with sqlite3.connect(self.instances_db) as conn:
                columns = {
                    row[1] for row in conn.execute("PRAGMA table_info(instances)")
                }
                if "jdbc_url" not in columns:
                    return 0
                rows = conn.execute(
                    "SELECT id, jdbc_url FROM instances WHERE COALESCE(jdbc_url, '') <> ''"
                ).fetchall()
                for instance_id, value in rows:
                    if str(value).startswith(_JDBC_ENC_PREFIX):
                        continue
                    conn.execute(
                        "UPDATE instances SET jdbc_url=? WHERE id=?",
                        (_encrypt_jdbc_url(str(value)), instance_id),
                    )
                    changed += 1
                conn.commit()
        except Exception as exc:
            print(f"[InstanceManager][WARN] jdbc_url 存量加密迁移失败（不阻断启动）: {exc}")
            return 0
        if changed:
            print(f"[InstanceManager] 已将 {changed} 条历史 jdbc_url 迁移为加密存储")
        return changed

    def _encrypt_legacy_json_jdbc_urls(self) -> int:
        """加密旧版 instances.json / .bak 中的 jdbc_url。

        SQLite 迁移完成后，旧 JSON 通常会被改名为 .bak；它仍可能被直接打开，
        因此这里一并处理。失败只告警，不影响主流程。
        """
        changed = 0
        for path in (self.instances_file, self.instances_file + ".bak"):
            if not os.path.exists(path):
                continue
            try:
                with open(path, "r", encoding="utf-8") as handle:
                    data = json.load(handle)
                rows = data.get("instances") if isinstance(data, dict) else None
                if not isinstance(rows, list):
                    continue
                dirty = False
                for row in rows:
                    if not isinstance(row, dict):
                        continue
                    value = row.get("jdbc_url")
                    if isinstance(value, str) and value and not value.startswith(
                        (_JDBC_ENC_PREFIX, "enc:v1:")
                    ):
                        row["jdbc_url"] = _encrypt_jdbc_url(value)
                        dirty = True
                if not dirty:
                    continue
                tmp = path + ".tmp"
                with open(tmp, "w", encoding="utf-8") as handle:
                    json.dump(data, handle, ensure_ascii=False, indent=2)
                    handle.flush()
                    os.fsync(handle.fileno())
                if os.name != "nt":
                    os.chmod(tmp, 0o600)
                os.replace(tmp, path)
                changed += 1
            except Exception as exc:
                print(f"[InstanceManager][WARN] 旧 JSON jdbc_url 加密迁移失败（不阻断启动）: {exc}")
        return changed

    def _load_data(self, *, require_instances=False):
        """加载数据（优先从 SQLite，回退到 JSON 兼容旧数据）"""
        instances_rev = 0
        groups_rev = self._read_rev(self.groups_db)
        loaded_from_sqlite = False
        # ── 加载实例 ──
        if os.path.exists(self.instances_db):
            from contextlib import closing

            try:
                with closing(sqlite3.connect(self.instances_db)) as conn:
                    conn.row_factory = sqlite3.Row
                    conn.execute("BEGIN")
                    instances_rev = self._instances_revision(conn)
                    c = conn.cursor()
                    c.execute("SELECT * FROM instances ORDER BY created_at")
                    loaded = {}
                    for row in c.fetchall():
                        d = dict(row)
                        # 兼容旧数据：oracle_full → oracle
                        if d.get('db_type') == 'oracle_full':
                            d['db_type'] = 'oracle'
                        # tags 从 JSON 字符串还原为列表
                        if isinstance(d.get('tags'), str):
                            try:
                                d['tags'] = json.loads(d['tags'])
                            except Exception:
                                d['tags'] = []
                        # sysdba / ssh_enabled / ssh_tunnel / enabled / encrypt / trust_server_certificate / use_sid 从 INTEGER 还原为 bool
                        for bool_field in ('sysdba', 'ssh_enabled', 'ssh_tunnel', 'enabled', 'encrypt', 'trust_server_certificate', 'use_sid'):
                            # ssh_tunnel 缺省为「关闭」：列刚 ALTER 出来时可能是 NULL，
                            # NULL 与缺失都按 False 处理（与 UI 开关默认值一致）。
                            d[bool_field] = bool(d.get(bool_field, False))
                        # 存量行 connection_mode 可能为 NULL/''，按类型归一化：
                        # sqlserver_jdbc 语义即 JDBC，缺省必须归 'jdbc'，否则会被固化成
                        # 'odbc'，测试连接时错误走到 pyodbc 报 "ODBC Driver 17" 错误；
                        # 其余类型保持 'odbc'（向后兼容）。须与保存路径(下方 save)一致。
                        if not d.get('connection_mode'):
                            d['connection_mode'] = 'jdbc' if d.get('db_type') == 'sqlserver_jdbc' else 'odbc'
                        # jdbc_url 可能含账号口令：落盘密文，读入内存时透明解密。
                        d['jdbc_url'] = _decrypt_jdbc_url(d.get('jdbc_url') or '')
                        inst = DatabaseInstance.from_dict(d)
                        loaded[inst.id] = inst
                # 整体替换（而非增量 merge）：反映 DB 中的「删除」——增量写法会让已删除
                # 实例永久残留在内存，导致跨进程缓存失效后仍返回旧快照。
                self._instances = loaded
                loaded_from_sqlite = True
            except Exception:
                if require_instances:
                    raise

        # JSON 回退（兼容旧数据）
        # 注意：一旦从 instances.db 成功加载，立即把 instances.json 重命名为 .bak，
        # 防止 DB 损坏时旧数据回流，导致已删除实例"复活"。
        if not loaded_from_sqlite and not self._instances and os.path.exists(self.instances_file):
            try:
                with open(self.instances_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    for inst_data in data.get("instances", []):
                        if inst_data.get('db_type') == 'oracle_full':
                            inst_data['db_type'] = 'oracle'
                        inst_data['jdbc_url'] = _decrypt_jdbc_url(
                            inst_data.get('jdbc_url') or ''
                        )
                        inst = DatabaseInstance.from_dict(inst_data)
                        self._instances[inst.id] = inst
            except Exception:
                pass
        elif loaded_from_sqlite and os.path.exists(self.instances_file):
            # 已从 instances.db 成功加载，把旧 JSON 文件重命名为 .bak，避免回流
            try:
                bak_file = self.instances_file + '.bak'
                if os.path.exists(bak_file):
                    os.remove(bak_file)
                os.rename(self.instances_file, bak_file)
            except Exception:
                pass

        # ── 加载分组 ──
        if os.path.exists(self.groups_db):
            try:
                conn = sqlite3.connect(self.groups_db)
                conn.row_factory = sqlite3.Row
                c = conn.cursor()
                c.execute("SELECT * FROM groups ORDER BY created_at")
                loaded_groups = {}
                for row in c.fetchall():
                    d = dict(row)
                    grp = InstanceGroup(**d)
                    loaded_groups[grp.name] = grp
                conn.close()
                # 整体替换，确保被删除的分组不残留
                self._groups = loaded_groups
            except Exception:
                pass

        # JSON 回退（兼容旧数据）
        if not self._groups and os.path.exists(self.groups_file):
            try:
                with open(self.groups_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    for grp_data in data.get("groups", []):
                        grp = InstanceGroup(**grp_data)
                        self._groups[grp.name] = grp
            except Exception:
                pass

        # 默认分组
        if not self._groups:
            self._groups["default"] = InstanceGroup("default", "默认分组", "#888888")
            self._groups["production"] = InstanceGroup("production", "生产环境", "#E24B4A")
            self._groups["test"] = InstanceGroup("test", "测试环境", "#639922")

        # ── 跨进程缓存失效依据：读取 rev 戳 ──
        if loaded_from_sqlite or not os.path.exists(self.instances_db):
            self._instances_rev = instances_rev
        self._groups_rev = groups_rev

    # ── 跨进程缓存失效机制 ──────────────────────────────────
    @staticmethod
    def _rev_path(db_path):
        return db_path + ".rev"

    @staticmethod
    def _read_rev(db_path):
        """读取分组 revision 戳文件。

        每次本类写库都会更新该值，用于跨进程（Web / MCP 独立进程）感知数据源变更。
        文件不存在或损坏返回 0。
        """
        try:
            p = InstanceManager._rev_path(db_path)
            if os.path.exists(p):
                with open(p, "r", encoding="utf-8") as f:
                    return int((f.read() or "0").strip() or 0)
        except Exception:
            pass
        return 0

    def _bump_rev(self, db_path):
        """Atomically publish a unique revision after a committed write."""
        from uuid import uuid4

        p = self._rev_path(db_path)
        revision = uuid4().int
        tmp = f'{p}.{revision}.tmp'
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(str(revision))
            os.replace(tmp, p)
        except OSError as e:
            print(f"[InstanceManager] 更新 revision 戳失败: {e}")
            if os.path.exists(tmp):
                os.unlink(tmp)

    @staticmethod
    def _instances_revision(conn):
        return conn.execute("SELECT version FROM instance_revision WHERE id=1").fetchone()[0]

    def _ensure_instances_fresh(self):
        """Compare the committed source revision before serving a cached snapshot."""
        from contextlib import closing

        with self._cache_lock, closing(sqlite3.connect(self.instances_db)) as conn:
            if self._instances_revision(conn) != self._instances_rev:
                self._load_data(require_instances=True)

    def _ensure_groups_fresh(self):
        with self._cache_lock:
            if self._read_rev(self.groups_db) != self._groups_rev:
                self._load_data()

    @staticmethod
    def prepare_source_write(updates):
        """Validate and protect source fields for both data-source and ledger writes."""
        values = normalize_source_fields(updates)
        if paths.PORTABLE_ROOT is not None:
            from modules.core.portable import preserve_file_reference

            for field in FILE_FIELDS:
                if values.get(field):
                    values[field] = preserve_file_reference(values[field], field)
        for field in ('password', 'ssh_password', 'ssh_key_password'):
            if values.get(field):
                values[field] = _encrypt_pwd(values[field])
        if 'jdbc_url' in values:
            values['jdbc_url'] = _encrypt_jdbc_url(values['jdbc_url'] or '')
        return values

    @staticmethod
    def _instance_db_values(values):
        values = dict(values)
        if 'tags' in values:
            values['tags'] = json.dumps(values['tags'], ensure_ascii=False)
        if 'jdbc_url' in values:
            values['jdbc_url'] = _encrypt_jdbc_url(values['jdbc_url'] or '')
        return values

    def _ensure_instances_table(self, conn):
        conn.execute("CREATE TABLE IF NOT EXISTS instances (id TEXT PRIMARY KEY)")
        self._ensure_instance_columns(conn)
        conn.execute("CREATE TABLE IF NOT EXISTS instance_revision "
                     "(id INTEGER PRIMARY KEY CHECK (id=1), version TEXT NOT NULL)")
        conn.execute("INSERT OR IGNORE INTO instance_revision VALUES (1, hex(randomblob(16)))")
        for operation in ('INSERT', 'UPDATE', 'DELETE'):
            conn.execute(f"""CREATE TRIGGER IF NOT EXISTS instance_revision_{operation.lower()}
                AFTER {operation} ON instances BEGIN
                    UPDATE instance_revision SET version=hex(randomblob(16)) WHERE id=1;
                END""")

    def _insert_instance(self, conn, instance, *, migrate=False):
        values = instance.to_dict()
        if not migrate:
            values = self.prepare_source_write(values)
        values['connection_mode'] = values['connection_mode'] or (
            'jdbc' if values['db_type'] == 'sqlserver_jdbc' else 'odbc'
        )
        values = self._instance_db_values(values)
        columns = ', '.join(f'"{name}"' for name in values)
        placeholders = ', '.join('?' for _ in values)
        verb = 'INSERT OR IGNORE' if migrate else 'INSERT'
        conn.execute(f'{verb} INTO instances ({columns}) VALUES ({placeholders})',
                     tuple(values.values()))

    def _save_data(self):
        """Bootstrap SQLite from the legacy in-memory data when needed."""
        from contextlib import closing

        with closing(sqlite3.connect(self.instances_db, timeout=30)) as conn, conn:
            self._ensure_instances_table(conn)
            for instance in self._instances.values():
                self._insert_instance(conn, instance, migrate=True)
        self._save_groups()

    def _save_groups(self):
        from contextlib import closing

        with closing(sqlite3.connect(self.groups_db, timeout=30)) as conn, conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS groups (
                    name TEXT PRIMARY KEY,
                    description TEXT DEFAULT '',
                    color TEXT DEFAULT '#378ADD',
                    created_at TEXT DEFAULT ''
                )
            """)
            for group in self._groups.values():
                conn.execute("""
                    INSERT OR IGNORE INTO groups (name, description, color, created_at)
                    VALUES (:name, :description, :color, :created_at)
                """, group.to_dict())
        self._bump_rev(self.groups_db)

    def _ensure_instance_columns(self, conn):
        """为旧版备份/升级前的 instances 表补齐当前版本需要的列。

        备份是文件级恢复，低版本数据目录中的表可能缺少后来新增的列。
        这里只做幂等 ADD COLUMN，不重写已有行；真正的数据迁移仍由
        ``_save_data`` 和业务读取路径按缺省值处理。
        """
        if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='instances'"
        ).fetchone():
            return
        columns = {row[1] for row in conn.execute("PRAGMA table_info(instances)")}
        additions = {
            "name": "TEXT DEFAULT ''",
            "db_type": "TEXT DEFAULT ''",
            "host": "TEXT DEFAULT ''",
            "port": "INTEGER DEFAULT 0",
            "user": "TEXT DEFAULT ''",
            "password": "TEXT DEFAULT ''",
            "database": "TEXT DEFAULT ''",
            "service_name": "TEXT DEFAULT ''",
            "gbase_server_name": "TEXT DEFAULT ''",
            "tenant": "TEXT DEFAULT ''",
            "sysdba": "INTEGER DEFAULT 0",
            "connect_mode": "TEXT DEFAULT ''",
            "auth_source": "TEXT DEFAULT ''",
            "auth_mechanism": "TEXT DEFAULT ''",
            "replica_set": "TEXT DEFAULT ''",
            "tls": "INTEGER DEFAULT 0",
            "tls_ca_file": "TEXT DEFAULT ''",
            "tls_cert_key_file": "TEXT DEFAULT ''",
            "tls_allow_invalid_certs": "INTEGER DEFAULT 0",
            "seed_nodes": "TEXT DEFAULT ''",
            "gbase8a_allow_plaintext": "INTEGER DEFAULT 0",
            "ssh_host": "TEXT DEFAULT ''",
            "ssh_port": "INTEGER DEFAULT 22",
            "ssh_user": "TEXT DEFAULT ''",
            "ssh_password": "TEXT DEFAULT ''",
            "ssh_key_file": "TEXT DEFAULT ''",
            "ssh_key_password": "TEXT DEFAULT ''",
            "ssh_enabled": "INTEGER DEFAULT 0",
            "ssh_tunnel": "INTEGER DEFAULT 0",
            "tags": "TEXT DEFAULT '[]'",
            "group": "TEXT DEFAULT 'default'",
            "enabled": "INTEGER DEFAULT 1",
            "description": "TEXT DEFAULT ''",
            "created_at": "TEXT DEFAULT ''",
            "updated_at": "TEXT DEFAULT ''",
            "connection_mode": "TEXT DEFAULT ''",
            "encrypt": "INTEGER DEFAULT 0",
            "trust_server_certificate": "INTEGER DEFAULT 1",
            "driver_version": "TEXT DEFAULT ''",
            "use_sid": "INTEGER DEFAULT 0",
            "jdbc_url": "TEXT DEFAULT ''",
        }
        for name, definition in additions.items():
            if name in columns:
                continue
            try:
                conn.execute(
                    f'ALTER TABLE instances ADD COLUMN "{name}" {definition}'
                )
                columns.add(name)
            except sqlite3.OperationalError:
                # 并发进程可能已补齐同一列；不能把这种幂等冲突当成失败。
                pass

    def _init_database(self):
        """初始化数据库"""
        conn = sqlite3.connect(self.db_file)
        cursor = conn.cursor()

        # 巡检历史表
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS inspection_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                instance_id TEXT NOT NULL,
                instance_name TEXT,
                db_type TEXT,
                inspect_time TEXT,
                health_score INTEGER,
                risk_count INTEGER,
                risk_level TEXT,
                report_path TEXT,
                duration REAL,
                auto_analyze TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # 实例健康趋势表
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS instance_trend (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                instance_id TEXT NOT NULL,
                date TEXT NOT NULL,
                health_score INTEGER,
                risk_count INTEGER,
                connection_time REAL,
                query_count INTEGER,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(instance_id, date)
            )
        """)

        # 首页巡检日历按近一年范围读取 inspection_history，数据量上来后靠此索引
        # 避免全表扫描；IF NOT EXISTS 保证老库启动即自动补齐，无需迁移。
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_insp_history_time
            ON inspection_history(inspect_time)
        """)

        conn.commit()
        conn.close()

    def _generate_id(self, name: str, db_type: str) -> str:
        """生成唯一ID"""
        raw = f"{name}-{db_type}-{datetime.now().isoformat()}".encode()
        return hashlib.md5(raw).hexdigest()[:12]

    def export_csv(self) -> str:
        """导出所有实例为 CSV 格式（密码为空）"""
        import csv
        import io
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=[
            'name', 'db_type', 'host', 'port', 'user', 'password',
            'service_name', 'sysdba', 'group', 'tags', 'description'
        ])
        writer.writeheader()
        for inst in self._instances.values():
            row = {
                'name': inst.name,
                'db_type': inst.db_type,
                'host': inst.host,
                'port': inst.port,
                'user': inst.user,
                'password': '',  # 不导出明文密码
                'service_name': inst.service_name,
                'gbase_server_name': inst.gbase_server_name,
                'sysdba': inst.sysdba,
                'group': inst.group,
                'tags': ','.join(inst.tags or []),
                'description': inst.description,
            }
            writer.writerow(row)
        return output.getvalue()

    # ── JSON 全量导出/导入（升级迁移用） ──────────────────────────

    EXPORT_SCHEMA = 'dbcheck.instances'
    # 密码类字段：导出时解密/剥离，导入时由 add/update 自动重新加密
    _SECRET_FIELDS = ('password', 'ssh_password', 'ssh_key_password')

    def export_json(self, include_password: bool = False,
                    ids: Optional[List[str]] = None) -> Dict[str, Any]:
        """导出全部实例为可迁移 JSON。

        升级/换机迁移场景：全保真导出所有连接参数（CSV 做不到——它不含密码、
        也不含 SSH/MongoDB/Redis/TLS 等扩展字段）。

        Args:
            include_password: True 时导出**明文密码**（调用方必须警示用户妥善
                保管文件）；False 时彻底剥离密码字段，导入后需重新录入。
                该策略同样适用于可能内嵌账号口令的 ``jdbc_url``，避免导出文件
                成为旁路明文凭据。
            ids: 只导出这些实例 id（None=全部）。路由层用它传"当前身份可见集合"，
                避免越权带走他人数据源。

        Returns:
            dict: {schema, app, exported_at, with_password, groups, instances}
        """
        if include_password:
            raise ValueError('数据安全策略禁止导出明文凭据，请使用加密数据备份')
        self._ensure_instances_fresh()
        out = []
        for iid, inst in self._instances.items():
            if ids is not None and iid not in ids:
                continue
            d = dict(inst) if isinstance(inst, dict) else inst.to_dict()
            if include_password:
                for k in self._SECRET_FIELDS:
                    if d.get(k):
                        try:
                            d[k] = _decrypt_pwd(d[k])
                        except Exception:
                            d[k] = ''  # 解密失败（db_key 变更）→ 留空由用户重录
            else:
                for k in self._SECRET_FIELDS:
                    d.pop(k, None)
                d.pop('jdbc_url', None)
            out.append(d)
        return {
            'schema': self.EXPORT_SCHEMA,
            'app': 'RaccoonX/DBCheck',
            'exported_at': datetime.now().isoformat(timespec='seconds'),
            'with_password': bool(include_password),
            'groups': [g.to_dict() for g in self.get_all_groups()],
            'instances': out,
        }

    @staticmethod
    def import_identity(data, *, include_jdbc=True):
        def field(key):
            return str(data.get(key) or "").strip()

        return (
            field("db_type").lower(), field("host").rstrip(".").lower(),
            field("port"), field("user"), field("database"), field("service_name"),
            field("sid"), bool(data.get("use_sid")), bool(data.get("sysdba")),
            field("tenant"), field("gbase_server_name"), field("auth_source"), field("seed_nodes"),
            field("ssh_host").lower() if data.get("ssh_tunnel") else "",
            (field("ssh_port") or "22") if data.get("ssh_tunnel") else "",
            field("ssh_user") if data.get("ssh_tunnel") else "",
            field("jdbc_url") if include_jdbc else "",
        )

    def _import_matches(self, visible_ids):
        matches = {}
        for iid, instance in self._instances.items():
            if visible_ids is not None and iid not in visible_ids:
                continue
            record = instance.to_dict()
            record["jdbc_url"] = _decrypt_jdbc_url(record.get("jdbc_url") or "")
            matches.setdefault(self.import_identity(record), []).append(iid)
        return matches

    def import_json(self, payload: Dict[str, Any], *, visible_ids=None) -> Dict[str, Any]:
        with self._import_lock:
            self._ensure_instances_fresh()
            return self._import_json(payload, visible_ids=visible_ids)

    def _import_json(self, payload: Dict[str, Any], *, visible_ids=None) -> Dict[str, Any]:
        """导入 export_json 产出的 JSON（merge 模式，同 id 覆盖更新、新数据源新增）。

        密码字段自动走 add_instance/update_instance 的加密链路重新加密，
        与本机 .db_key 绑定，无需关心导出方使用的密钥。
        未知字段自动忽略（向后/向前兼容），缺 name/db_type/host 的条目跳过。
        """
        if not isinstance(payload, dict):
            return {'ok': False, 'message': '导入内容格式错误（应为 JSON 对象）'}
        items = payload.get('instances')
        if not isinstance(items, list) or not items:
            return {'ok': False, 'message': '文件中没有 instances 数据（请确认是数据源导出文件）'}
        valid_fields = {f.name for f in dc_fields(DatabaseInstance)}
        added = updated = skipped = failed = 0
        errors: List[str] = []
        created_ids = []
        matches = self._import_matches(visible_ids)

        # 分组先落（导入数据源时组引用才不悬空）
        existing_groups = {g.name for g in self.get_all_groups()}
        for g in (payload.get('groups') or []):
            try:
                name = (g or {}).get('name')
                if name and name not in existing_groups:
                    self.add_group(InstanceGroup(
                        name=name, description=g.get('description', ''),
                        color=g.get('color', '#378ADD')))
                    existing_groups.add(name)
            except Exception as e:
                errors.append('分组 %s 导入失败: %s' % (g.get('name'), e))

        for idx, raw in enumerate(items):
            label = '#%d' % (idx + 1)
            try:
                if not isinstance(raw, dict):
                    skipped += 1
                    errors.append(label + ' 条目不是对象')
                    continue
                data = {k: v for k, v in raw.items() if k in valid_fields}
                data['db_type'] = str(data.get('db_type') or '').lower()
                if not (data.get('name') and data.get('db_type') and data.get('host')):
                    skipped += 1
                    errors.append(label + ' 缺少 name/db_type/host，已跳过')
                    continue
                label = data['name']
                iid = data.get('id') or ''
                identity = self.import_identity(data)
                if iid in self._instances and visible_ids is not None and iid not in visible_ids:
                    raise ValueError('导入 ID 与现有记录冲突')
                candidates = matches.get(identity, [])
                if not data.get('jdbc_url'):
                    candidates = [candidate for key, ids in matches.items()
                                  if key[:-1] == identity[:-1] for candidate in ids]
                if iid not in self._instances:
                    if len(candidates) > 1:
                        raise ValueError('存在多条相同连接，请指定准确的数据源 ID')
                    if candidates:
                        iid = candidates[0]
                if iid in self._instances:
                    data.pop('id', None)
                    if not data.get('jdbc_url'):
                        data.pop('jdbc_url', None)
                    for field in ('password', 'ssh_password', 'ssh_key_password'):
                        if data.get(field) in (None, '', '***'):
                            data.pop(field, None)
                    result = self.update_instance(iid, data)
                    if not result.get('ok'):
                        raise ValueError(result.get('message'))
                    if not data.get('jdbc_url'):
                        identity = (*identity[:-1], _decrypt_jdbc_url(self._instances[iid].jdbc_url or ''))
                    for key in list(matches):
                        if iid in matches[key] and key != identity:
                            matches[key].remove(iid)
                    if iid not in matches.setdefault(identity, []):
                        matches[identity].append(iid)
                    updated += 1
                    continue
                data['id'] = iid
                instance = DatabaseInstance(**data)
                result = self.add_instance(instance)
                if not result.get('ok'):
                    raise ValueError(result.get('message'))
                if visible_ids is not None:
                    visible_ids = {*visible_ids, instance.id}
                matches.setdefault(identity, []).append(instance.id)
                created_ids.append(instance.id)
                added += 1
            except Exception as e:
                failed += 1
                errors.append('%s 异常: %s' % (label, e))

        msg = '新增 %d，更新 %d' % (added, updated)
        if skipped:
            msg += '，跳过 %d' % skipped
        if failed:
            msg += '，失败 %d' % failed
        return {'ok': failed == 0, 'added': added, 'updated': updated,
                'skipped': skipped, 'failed': failed, 'created_ids': created_ids,
                'errors': errors[:20], 'message': msg}

    def test_connection(self, instance_id: str) -> dict:
        """测试实例连接，返回 {'ok': bool, 'message': str}"""
        inst = self._instances.get(instance_id)
        if not inst:
            return {'ok': False, 'message': '实例不存在'}

        from modules.inspection.sql_safety import (
            DatabaseSessionDeferred, inspection_lease, record_session_limit,
        )

        profile = inst.to_dict()
        db_type = inst.db_type.lower()
        try:
            with inspection_lease(profile, db_type, wait=0):
                result = self._test_connection(inst, instance_id)
                if not result.get('ok'):
                    record_session_limit(profile, db_type, result.get('error') or result.get('message'))
                return result
        except DatabaseSessionDeferred as error:
            return {'ok': False, 'message': str(error)}

    def _test_connection(self, inst, instance_id):
        try:
            password = _saved_password(inst.password)
        except StoredPasswordError as exc:
            return {'ok': False, 'message': str(exc)}
        db_type = inst.db_type.lower()

        # SSH 隧道：数据源列表「测试」按钮落到本函数，此前完全按 host/port
        # 直连，导致「经 SSH 隧道」的实例测试永远报
        #   connection to server at "127.0.0.1", port 5432 failed: Connection refused
        # 而巡检（app.py / api.py 显式 open_db_tunnel）却正常。
        # 先把实例端点替换为隧道本地转发端点，后续所有分支自动生效。
        # 注意 ssh_password 在库中是加密存储，必须解密后再交给隧道，
        # 否则 SSH 认证失败会被误报成「数据库连不上」。
        _orig_host, _orig_port = inst.host, inst.port
        # sqlserver / gbase8a 由 modules.db_types.compatibility.verified_tunnel
        # 内部自建隧道（含 TDS / TLS 强制校验），此处不接管，避免双重端口转发。
        if db_type not in ('sqlserver', 'gbase8a') and tunnel_enabled(inst.to_dict()):
            from dataclasses import replace as _dc_replace
            try:
                _rhost, _rport, _ = resolve_db_endpoint({
                    **inst.to_dict(),
                    'host': inst.host,
                    'ip': inst.host,
                    'password': password,
                    'ssh_password': (_decrypt_pwd(inst.ssh_password)
                                     if inst.ssh_password else ''),
                })
            except Exception as e:
                # 隧道建不起来时必须如实报「SSH 层失败」，不能让它冒泡成 HTTP 500，
                # 更不能回退直连 —— 回退只会让用户看到
                # 「Connection refused」，把 SSH 认证/网络问题误认成数据库没启动。
                return {'ok': False,
                        'message': 'SSH隧道建立失败（%s）: %s: %s'
                                   % ('%s:%s' % (inst.ssh_host, inst.ssh_port or 22),
                                      type(e).__name__, e)}
            inst = _dc_replace(inst, host=_rhost, port=_rport)

        try:
            if db_type == 'mysql':
                import pymysql
                conn = pymysql.connect(
                    host=inst.host, port=inst.port,
                    user=inst.user, password=password,
                    connect_timeout=10,
                )
                conn.close()
                return {'ok': True, 'message': '连接成功 (MySQL %s:%d)' % (_orig_host, _orig_port)}

            elif db_type == 'oceanbase':
                import pymysql
                # OceanBase MySQL 租户：默认端口 2881，database 即租户名（默认 sys）。
                conn = pymysql.connect(
                    host=inst.host, port=inst.port or 2881,
                    user=inst.user, password=password,
                    database=inst.database or 'sys',
                    connect_timeout=10,
                )
                conn.close()
                return {'ok': True, 'message': '连接成功 (OceanBase %s:%d)' % (_orig_host, _orig_port)}

            if db_type in ('postgresql', 'pg'):
                import psycopg2
                conn = psycopg2.connect(
                    host=inst.host, port=inst.port,
                    user=inst.user, password=password,
                    connect_timeout=10,
                )
                conn.close()
                return {'ok': True, 'message': '连接成功 (PostgreSQL %s:%d)' % (_orig_host, _orig_port)}

            elif db_type == 'ivorysql':
                import psycopg2
                conn = psycopg2.connect(
                    host=inst.host, port=inst.port,
                    user=inst.user, password=password,
                    dbname='postgres', connect_timeout=10,
                )
                conn.close()
                return {'ok': True, 'message': '连接成功 (IvorySQL %s:%d)' % (_orig_host, _orig_port)}

            elif db_type == 'oracle':
                import oracledb
                dsn = inst.service_name or '%s:%d/orcl' % (inst.host, inst.port)
                mode = oracledb.SYSDBA if inst.sysdba else oracledb.AUTH_MODE_DEFAULT
                try:
                    conn = oracledb.connect(user=inst.user, password=password, dsn=dsn, mode=mode)
                except Exception as e:
                    err_str = str(e)
                    if 'DPY-3010' in err_str or 'DPY-3015' in err_str:
                        print('[Oracle Thick Mode] DPY-3010/3015 detected, attempting thick mode fallback...', flush=True)
                        # thin mode 不支持 11g / 老密码验证器(0x939)，尝试 thick mode
                        _ok = False
                        try:
                            oracledb.init_oracle_client()
                            _ok = True
                            print('[Oracle Thick Mode] Auto-detect OK', flush=True)
                        except Exception as ae:
                            print(f'[Oracle Thick Mode] Auto-detect failed: {ae}', flush=True)
                        if not _ok:
                            _sys = platform.system().lower()
                            if _sys == 'windows':
                                _sub, _mk = 'windows_x64', 'oci.dll'
                            elif _sys == 'linux':
                                _sub, _mk = 'linux_x64', 'libclntsh.so'
                            elif _sys == 'darwin':
                                _sub, _mk = 'darwin_x64', 'libclntsh.dylib'
                            else:
                                _sub, _mk = None, None
                            if _sub:
                                # 随包 Instant Client 目录一律以 paths.PROJECT_ROOT 为准，
                                # 禁止用 __file__ 上溯推算：pro/ 迁入 modules/pro/ 后，
                                # 上溯两级只到 D:/DBCheck/modules，会去找不存在的
                                # modules/drivers/oracle_client/<平台>，导致厚模式回退失败。
                                _bd = str(paths.PROJECT_ROOT / 'drivers' / 'oracle_client' / _sub)
                                _dir_exists = os.path.isdir(_bd)
                                _marker_exists = os.path.isfile(os.path.join(_bd, _mk)) if _dir_exists else False
                                print(f'[Oracle Thick Mode] Bundled dir={_bd}, dir_exists={_dir_exists}, marker_exists={_marker_exists}', flush=True)
                                if _dir_exists and _marker_exists:
                                    try:
                                        oracledb.init_oracle_client(lib_dir=_bd)
                                        _ok = True
                                        print(f'[Oracle Thick Mode] Bundled init OK: {_bd}', flush=True)
                                    except Exception as be:
                                        print(f'[Oracle Thick Mode] Bundled init failed: {be}', flush=True)
                        if not _ok:
                            return {'ok': False, 'message': 'Oracle 11g 需要 Instant Client，请将包解压到 drivers/oracle_client/windows_x64 目录'}
                        print('[Oracle Thick Mode] Reconnecting with thick mode...', flush=True)
                        conn = oracledb.connect(user=inst.user, password=password, dsn=dsn, mode=mode)
                    else:
                        raise
                conn.close()
                sysdba_msg = " (SYSDBA)" if inst.sysdba else ""
                # 消息里展示用户配置的原始端点，而非隧道本地随机端口（dsn 用于连接）
                return {'ok': True, 'message': '连接成功 (Oracle%s %s:%s)' % (
                    sysdba_msg, _orig_host, _orig_port)}

            elif db_type == 'sqlserver':
                from modules.db_types.compatibility import connect_sqlserver
                options={**inst.to_dict(),'password':password}
                options['ssh_password']=_decrypt_pwd(inst.ssh_password) if inst.ssh_password else ''
                conn=connect_sqlserver(options)
                conn.close()
                return {'ok':True,'message':'SQL Server连接成功'}

            elif db_type == 'dm':
                # Web 端必须把 JVM 放到未被 gevent monkey-patch 的隔离子进程，
                # 与巡检引擎共用 jdbc_test_cli；此前直接 import dmPython，
                # 未安装达梦客户端时数据源“测试连接”永远失败，而巡检本身可用。
                try:
                    from modules.web.app import run_jdbc_test_subprocess
                    ok, msg = run_jdbc_test_subprocess(
                        'dm',
                        {'host': inst.host, 'port': inst.port,
                         'user': inst.user, 'password': password},
                        {'driver_version': getattr(inst, 'driver_version', '') or ''},
                    )
                    if ok:
                        return {'ok': True, 'message': '连接成功 (DM %s:%d)' % (_orig_host, _orig_port)}
                    return {'ok': False, 'message': msg}
                except Exception as e:  # noqa: BLE001
                    return {'ok': False, 'message': 'DM JDBC 连接测试失败: %s' % e}

            elif db_type == 'tidb':
                import pymysql
                conn = pymysql.connect(
                    host=inst.host, port=inst.port,
                    user=inst.user, password=password,
                    connect_timeout=10,
                )
                conn.close()
                return {'ok': True, 'message': '连接成功 (TiDB %s:%d)' % (_orig_host, _orig_port)}

            elif db_type == 'yashandb':
                from modules.db_types.connection_tests import test_yashandb_connection
                ok, message = test_yashandb_connection(
                    inst.host, inst.port, inst.user, password,
                    inst.database or 'yashandb', getattr(inst, 'driver_version', '') or '')
                return {'ok': ok, 'message': message}

            elif db_type == 'kingbase':
                import psycopg2
                conn = psycopg2.connect(
                    host=inst.host, port=inst.port,
                    user=inst.user, password=password,
                    dbname=inst.database or 'kingbase', connect_timeout=10,
                )
                conn.close()
                return {'ok': True, 'message': '连接成功 (KingbaseES %s:%d)' % (_orig_host, _orig_port)}

            elif db_type == 'gbase8a':
                from modules.db_types.connection_tests import test_gbase8a_connection

                options = self.get_instance_decrypted(instance_id)
                if options is None:
                    return {'ok': False, 'message': '实例不存在'}
                ok, version = test_gbase8a_connection(options)
                return {'ok': ok, 'message': version}
            elif db_type == 'gbase':
                try:
                    import pymysql
                    conn = pymysql.connect(
                        host=inst.host, port=inst.port,
                        user=inst.user, password=password,
                        database=inst.database or 'gbase01',
                        connect_timeout=10, charset='utf8mb4'
                    )
                    conn.close()
                    return {'ok': True, 'message': '连接成功 (GBase 8s %s:%d)' % (_orig_host, _orig_port)}
                except ImportError as e:
                    return {'ok': False, 'message': 'pymysql 驱动未安装: %s' % str(e)}
                except Exception as e:
                    err = str(e)
                    if 'Lost connection' in err or 'Can not get' in err:
                        return {'ok': False, 'message': '连接失败: %s\n提示：GBase 8s 需要开启 MySQL 协议支持' % err}
                    return {'ok': False, 'message': '连接失败: %s' % err}
            
            # 插件数据库类型：尝试委托给插件
            try:
                from modules.pluginkit.loader import discover_plugins
                plugins = discover_plugins()
                plugin_meta = None
                for p in plugins:
                    if p.get('enabled') and p.get('db_type') == db_type:
                        plugin_meta = p
                        break
                
                if plugin_meta:
                    # 加载插件并尝试测试连接
                    plugin_path = plugin_meta.get('path')
                    main_file = plugin_meta.get('main_file', 'main_plugin.py')
                    
                    import importlib.util
                    spec = importlib.util.spec_from_file_location(
                        f"plugin_{db_type}",
                        f"{plugin_path}/{main_file}"
                    )
                    if spec:
                        module = importlib.util.module_from_spec(spec)
                        spec.loader.exec_module(module)
                        
                        # 查找引擎类（名称包含 Engine 的类）
                        engine_class = None
                        for attr_name in dir(module):
                            attr = getattr(module, attr_name)
                            if (isinstance(attr, type)
                                    and getattr(attr, '__module__', '') == getattr(module, '__name__', '')
                                    and ('Inspector' in attr_name or 'Engine' in attr_name)):
                                engine_class = attr
                                break
                        
                        if engine_class:
                            try:
                                engine = engine_class(
                                    inst.host, inst.port, inst.user, password,
                                    database=inst.database or '')
                            except TypeError:
                                engine = engine_class(
                                    inst.host, inst.port, inst.user, password)
                            from modules.inspection.sql_safety import close_inspection_sessions

                            try:
                                if hasattr(engine, 'test_connection'):
                                    ok, message = engine.test_connection()
                                    return {'ok': bool(ok), 'message': message}
                                if not hasattr(engine, 'connect'):
                                    return {'ok': False, 'message': '插件 %s 不支持连接测试' % db_type}
                                connected = engine.connect()
                                if isinstance(connected, tuple):
                                    ok, message = connected
                                    return {'ok': bool(ok), 'message': message}
                                if (
                                    callable(getattr(connected, 'close', None))
                                    and connected is not getattr(engine, 'conn', None)
                                    and connected is not getattr(engine, 'client', None)
                                ):
                                    connected.close()
                                if connected:
                                    return {'ok': True, 'message': '连接成功 (插件 %s)' % db_type}
                                return {'ok': False, 'message': '连接失败: 插件返回空连接'}
                            finally:
                                close_inspection_sessions(engine)
            except Exception as plugin_e:
                return {'ok': False, 'message': '插件连接测试失败: %s' % str(plugin_e)}
            
            else:
                return {'ok': False, 'message': '不支持的数据库类型: %s' % db_type}

        except ImportError as e:
            return {'ok': False, 'message': '驱动未安装: %s' % str(e)}
        except Exception as e:
            return {'ok': False, 'message': '连接失败: %s' % str(e)}

    def add_instance(self, instance: DatabaseInstance) -> Dict[str, Any]:
        """添加实例（密码自动加密）"""
        if not instance.id:
            instance.id = self._generate_id(instance.name, instance.db_type)
        self._ensure_instances_fresh()
        if instance.id in self._instances:
            return {"ok": False, "message": "实例ID已存在"}
        from contextlib import closing

        try:
            with closing(sqlite3.connect(self.instances_db, timeout=30)) as conn, conn:
                self._insert_instance(conn, instance)
        except sqlite3.IntegrityError:
            return {"ok": False, "message": "实例ID已存在"}
        return {"ok": True, "message": "实例添加成功", "instance_id": instance.id}

    def update_instance(self, instance_id: str, updates: Dict[str, Any]) -> Dict[str, Any]:
        """更新实例（密码变更时自动加密）"""
        from contextlib import closing

        updates = {key: value for key, value in updates.items()
                   if key in DatabaseInstance.__dataclass_fields__
                   and key not in ('id', 'created_at', 'updated_at') and value is not None
                   and (value != '' or key in ('jdbc_url', 'ssh_host', 'ssh_user', 'ssh_key_file',
                                                'tls_ca_file', 'tls_cert_key_file'))}
        updates = self.prepare_source_write(updates)
        updates['updated_at'] = datetime.now().isoformat()
        values = self._instance_db_values(updates)
        assignments = ', '.join(f'"{key}"=?' for key in values)
        with closing(sqlite3.connect(self.instances_db, timeout=30)) as conn, conn:
            result = conn.execute(f'UPDATE instances SET {assignments} WHERE id=?',
                                  (*values.values(), instance_id))
            if not result.rowcount:
                return {"ok": False, "message": "实例不存在"}
        return {"ok": True, "message": "实例更新成功"}

    def delete_instance(self, instance_id: str) -> Dict[str, Any]:
        """删除实例，同时清理巡检历史和趋势数据；失败回滚，不静默部分成功"""
        from contextlib import closing

        with closing(sqlite3.connect(self.instances_db, timeout=30)) as conn, conn:
            conn.execute("ATTACH DATABASE ? AS history", (self.db_file,))
            result = conn.execute("DELETE FROM instances WHERE id=?", (instance_id,))
            if not result.rowcount:
                return {"ok": False, "message": "实例不存在"}
            if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                            "AND name='operations_inventory'").fetchone():
                conn.execute("DELETE FROM operations_inventory WHERE instance_id=?", (instance_id,))
            conn.execute("DELETE FROM history.inspection_history WHERE instance_id=?", (instance_id,))
            conn.execute("DELETE FROM history.instance_trend WHERE instance_id=?", (instance_id,))
        return {"ok": True, "message": "实例及历史数据删除成功"}

    def get_all_instances(self, mask_password: bool = True) -> List[Dict]:
        """获取所有实例，密码脱敏"""
        self._ensure_instances_fresh()
        result = []
        for inst in self._instances.values():
            # 统一转为字典（兼容对象和字典两种存储格式）
            if isinstance(inst, dict):
                d = inst.copy()
            else:
                d = inst.to_dict()
            if mask_password and d.get('password'):
                d['password'] = '********'
            result.append(d)
        return result

    def get_instance(self, instance_id: str, mask_password: bool = True) -> Optional[Dict]:
        """获取单个实例，密码脱敏"""
        self._ensure_instances_fresh()
        inst = self._instances.get(instance_id)
        if not inst:
            return None
        if isinstance(inst, dict):
            d = inst.copy()
        else:
            d = inst.to_dict()
        if mask_password and d.get('password'):
            d['password'] = '********'
        return d

    def get_instance_decrypted(self, instance_id: str, *, for_edit=False) -> Optional[Dict]:
        """获取单个实例，密码解密（供巡检使用）"""
        self._ensure_instances_fresh()
        inst = self._instances.get(instance_id)
        if not inst:
            return None
        return self._decrypt_instance(inst, for_edit=for_edit)

    @staticmethod
    def _decrypt_instance(inst, *, for_edit=False):
        if isinstance(inst, dict):
            d = inst.copy()
        else:
            d = inst.to_dict()
        if d.get('password'):
            try:
                d['password'] = _saved_password(d['password'])
            except StoredPasswordError:
                if not for_edit:
                    raise
                d['password'] = ''
                d['_password_unreadable'] = True
        if d.get('ssh_password'):
            d['ssh_password'] = _decrypt_pwd(d['ssh_password'])
        if d.get('ssh_key_password'):
            d['ssh_key_password'] = _decrypt_pwd(d['ssh_key_password'])
        if paths.PORTABLE_ROOT is not None:
            for field in FILE_FIELDS:
                if d.get(field):
                    d[field] = str(paths.resolve_portable_file(d[field]))
        return d

    def get_all_instances_decrypted(self) -> List[Dict]:
        """获取所有实例，``password`` / ``ssh_password`` 已解密。

        专供**服务端后台连接**场景使用（实时监控采集器、监控引擎、调度器等），
        这些场景需要真实明文密码才能建立数据库 / SSH 连接。

        与 ``get_all_instances(mask_password=False)`` 的区别：后者只是"不脱敏"，
        返回的仍是加密密文；若直接把它交给驱动去认证，会表现为
        ``ORA-01005: null password given`` / ``password authentication failed``
        等认证错误（密文被当成密码提交）。

        未能解密的实例不进入后台连接队列。保留原记录，供编辑时恢复。

        Returns:
            List[Dict]: 实例字典列表，密码字段为明文。
        """
        self._ensure_instances_fresh()
        instances = list(self._instances.values())
        ready = []
        for inst in instances:
            try:
                ready.append(self._decrypt_instance(inst))
            except StoredPasswordError:
                # Keep unrelated instances available. Never log credentials.
                continue
        return ready

    def get_instances_by_group(self, group: str) -> List[DatabaseInstance]:
        """按分组获取实例"""
        self._ensure_instances_fresh()
        return [inst for inst in self._instances.values() if inst.group == group]

    def get_instances_by_tag(self, tag: str) -> List[DatabaseInstance]:
        """按标签获取实例"""
        self._ensure_instances_fresh()
        return [inst for inst in self._instances.values() if tag in inst.tags]

    def get_instances_by_type(self, db_type: str) -> List[DatabaseInstance]:
        """按数据库类型获取实例"""
        self._ensure_instances_fresh()
        return [inst for inst in self._instances.values() if inst.db_type == db_type]

    def get_enabled_instances(self) -> List[DatabaseInstance]:
        """获取启用的实例"""
        self._ensure_instances_fresh()
        return [inst for inst in self._instances.values() if inst.enabled]

    # 分组管理
    def add_group(self, group: InstanceGroup) -> Dict[str, Any]:
        """添加分组"""
        from contextlib import closing

        with closing(sqlite3.connect(self.groups_db, timeout=30)) as conn, conn:
            result = conn.execute("""
                INSERT OR IGNORE INTO groups (name, description, color, created_at)
                VALUES (:name, :description, :color, :created_at)
            """, group.to_dict())
            if not result.rowcount:
                return {"ok": False, "message": "分组已存在"}
        self._bump_rev(self.groups_db)
        return {"ok": True, "message": "分组添加成功"}

    def delete_group(self, group_name: str) -> Dict[str, Any]:
        """删除分组"""
        if group_name == "default":
            return {"ok": False, "message": "默认分组不能删除"}

        self._ensure_groups_fresh()
        if group_name in self._groups:
            from contextlib import closing

            with closing(sqlite3.connect(self.instances_db, timeout=30)) as conn, conn:
                conn.execute("ATTACH DATABASE ? AS group_store", (self.groups_db,))
                conn.execute('UPDATE instances SET "group"=?, updated_at=? WHERE "group"=?',
                             ('default', datetime.now().isoformat(), group_name))
                conn.execute('DELETE FROM group_store.groups WHERE name=?', (group_name,))
            self._bump_rev(self.groups_db)
            return {"ok": True, "message": "分组删除成功"}

        return {"ok": False, "message": "分组不存在"}

    def get_all_groups(self) -> List[InstanceGroup]:
        """获取所有分组"""
        self._ensure_groups_fresh()
        return list(self._groups.values())

    # 统计信息
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        self._ensure_instances_fresh()
        total = len(self._instances)
        enabled = len([i for i in self._instances.values() if i.enabled])

        # 按类型统计
        by_type = {}
        for inst in self._instances.values():
            by_type[inst.db_type] = by_type.get(inst.db_type, 0) + 1

        # 按分组统计
        by_group = {}
        for inst in self._instances.values():
            by_group[inst.group] = by_group.get(inst.group, 0) + 1

        # 计算风险项总数
        total_risks = 0
        try:
            conn = sqlite3.connect(self.db_file)
            cursor = conn.cursor()
            cursor.execute("SELECT SUM(risk_count) FROM inspection_history")
            result = cursor.fetchone()
            if result and result[0]:
                total_risks = result[0]
            conn.close()
        except Exception:
            pass

        return {
            "total_instances": total,
            "enabled_instances": enabled,
            "by_type": by_type,
            "by_group": by_group,
            "total_groups": len(self._groups),
            "total_risks": total_risks,
        }

    # 巡检历史记录
    def record_inspection(
        self,
        instance_id: str,
        instance_name: str,
        db_type: str,
        health_score: int,
        risk_count: int,
        risk_level: str,
        report_path: str,
        duration: float,
        host: str = '',
        auto_analyze: Optional[List[Dict]] = None
    ) -> Dict[str, Any]:
        """记录巡检历史"""
        conn = sqlite3.connect(self.db_file)
        cursor = conn.cursor()

        # 确保 auto_analyze 字段存在
        try:
            cursor.execute("ALTER TABLE inspection_history ADD COLUMN auto_analyze TEXT")
        except Exception:
            pass

        # 确保 host 字段存在
        try:
            cursor.execute("ALTER TABLE inspection_history ADD COLUMN host TEXT")
        except Exception:
            pass

        try:
            auto_analyze_json = json.dumps(auto_analyze, ensure_ascii=False) if auto_analyze else None

            # 插入历史记录
            cursor.execute("""
                INSERT INTO inspection_history
                (instance_id, instance_name, db_type, inspect_time, health_score,
                 risk_count, risk_level, report_path, duration, auto_analyze, host)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                instance_id, instance_name, db_type, datetime.now().isoformat(),
                health_score, risk_count, risk_level, report_path, duration,
                auto_analyze_json, host
            ))

            # 更新趋势数据
            today = datetime.now().strftime("%Y-%m-%d")
            cursor.execute("""
                INSERT OR REPLACE INTO instance_trend
                (instance_id, date, health_score, risk_count)
                VALUES (?, ?, ?, ?)
            """, (instance_id, today, health_score, risk_count))

            conn.commit()
            return {"ok": True, "message": "巡检记录已保存"}

        except Exception as e:
            conn.rollback()
            return {"ok": False, "message": f"记录失败: {str(e)}"}
        finally:
            conn.close()

    def get_inspection_history(
        self,
        instance_id: Optional[str] = None,
        limit: int = 100
    ) -> List[Dict[str, Any]]:
        """获取巡检历史"""
        conn = sqlite3.connect(self.db_file)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        if instance_id:
            cursor.execute("""
                SELECT * FROM inspection_history
                WHERE instance_id = ?
                ORDER BY inspect_time DESC
                LIMIT ?
            """, (instance_id, limit))
        else:
            cursor.execute("""
                SELECT * FROM inspection_history
                ORDER BY inspect_time DESC
                LIMIT ?
            """, (limit,))

        rows = cursor.fetchall()
        conn.close()

        return [dict(row) for row in rows]

    def get_instance_trend(self, instance_id: str, days: int = 30) -> List[Dict[str, Any]]:
        """获取实例健康趋势"""
        conn = sqlite3.connect(self.db_file)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("""
            SELECT * FROM instance_trend
            WHERE instance_id = ?
            ORDER BY date DESC
            LIMIT ?
        """, (instance_id, days))

        rows = cursor.fetchall()
        conn.close()

        return [dict(row) for row in rows]

    def get_period_health_score(self, since: Optional[str] = None) -> Dict[str, Any]:
        """按时间窗计算健康分。

        口径：窗口内「每个实例最近一次巡检」的 health_score 求平均。
        - 空分（health_score IS NULL）不计入分母，避免被拉低；
        - 窗口内没有巡检记录 → score=0 / samples=0，由调用方决定如何展示；
        - since 为 ISO 时间字符串（如本月 1 日 00:00），None 表示不限时间。

        注意：不按「是否在线」扣分。离线属于连接性状态，单列展示，
        不参与评分——需求明确要求健康分不压。
        """
        where = "WHERE inspect_time >= ?" if since else ""
        sql = """
            SELECT h.instance_id, h.health_score
            FROM (
                SELECT instance_id, MAX(inspect_time) AS latest
                FROM inspection_history
                {where}
                GROUP BY instance_id
            ) latest
            JOIN inspection_history h
              ON h.instance_id = latest.instance_id
             AND h.inspect_time = latest.latest
        """.format(where=where)
        params = (since,) if since else ()
        try:
            conn = sqlite3.connect(self.db_file)
            cursor = conn.cursor()
            cursor.execute(sql, params)
            rows = cursor.fetchall()
            conn.close()
        except Exception as e:
            print(f"[InstanceManager] 计算周期健康分失败: {e}")
            return {'score': 0, 'samples': 0, 'instances': 0, 'since': since}

        scores = [r[1] for r in rows if r[1] is not None]
        return {
            'score': int(sum(scores) / len(scores)) if scores else 0,
            'samples': len(scores),
            'instances': len(rows),
            'since': since,
        }

    def get_global_health_score(self) -> int:
        """全量健康分（不限时间窗），保留给统计类接口使用"""
        return self.get_period_health_score()['score']

    def resolve_instance_id_by_endpoint(self, db_type: str, host: str, port=None) -> Optional[str]:
        """按 (db_type, host, port) 反查已注册实例主键。

        巡检记录必须落在实例主键上，否则历史无法与实例表关联，
        删除实例时也清理不掉（历史遗留的幽灵记录就是这么来的）。
        多实例命中同一端点时返回 None——不猜。
        """
        try:
            self._ensure_instances_fresh()
        except Exception:
            pass
        dt = str(db_type or '').strip().lower().replace('oracle_full', 'oracle')
        h = str(host or '').strip()
        if not h:
            return None
        try:
            p = int(port) if port not in (None, '') else None
        except (TypeError, ValueError):
            p = None

        hits = []
        for inst in self._instances.values():
            if str(inst.host or '').strip() != h:
                continue
            if p is not None and int(inst.port or 0) != p:
                continue
            inst_dt = str(inst.db_type or '').strip().lower()
            if dt and inst_dt and inst_dt != dt:
                # pg / postgresql、oracle / oracle_full 等别名兜底
                if not (inst_dt.startswith(dt) or dt.startswith(inst_dt)):
                    continue
            hits.append(inst.id)
        return hits[0] if len(hits) == 1 else None

    def migrate_legacy_history_ids(self) -> Dict[str, Any]:
        """把历史遗留的 md5(db_type-host-port) 形式 instance_id 收敛到实例主键。

        早期 _record_inspection 用 md5(f"{db_type}-{host}-{port}")[:12] 当主键，
        与 instances 表的 uuid 不是同一命名空间，导致：
          · 仪表盘风险分布统计到的是对不上实例的幽灵行；
          · delete_instance 的 DELETE WHERE instance_id=<uuid> 永远删不掉。
        本方法幂等：已收敛的记录不会再被处理。
        """
        import hashlib

        report = {'mapped': {}, 'history_rows': 0, 'trend_rows': 0, 'skipped': []}
        try:
            self._ensure_instances_fresh()
        except Exception:
            pass
        known = set(self._instances.keys())

        # 端点指纹 → 实例主键（同端点多实例时不映射，避免张冠李戴）
        legacy_map: Dict[str, str] = {}
        ambiguous = set()
        for inst in self._instances.values():
            raw = f"{inst.db_type}-{inst.host}-{inst.port}".encode()
            fp = hashlib.md5(raw).hexdigest()[:12]
            if fp in legacy_map and legacy_map[fp] != inst.id:
                ambiguous.add(fp)
                continue
            legacy_map[fp] = inst.id
        for fp in ambiguous:
            legacy_map.pop(fp, None)

        conn = None
        try:
            conn = sqlite3.connect(self.db_file)
            cursor = conn.cursor()
            cursor.execute("SELECT DISTINCT instance_id FROM inspection_history")
            legacy_ids = [r[0] for r in cursor.fetchall() if r[0] and r[0] not in known]

            for lid in legacy_ids:
                target = legacy_map.get(lid)
                if not target:
                    report['skipped'].append(lid)
                    continue
                cursor.execute(
                    "UPDATE inspection_history SET instance_id = ? WHERE instance_id = ?",
                    (target, lid))
                report['history_rows'] += cursor.rowcount
                # instance_trend 有 UNIQUE(instance_id, date)：先清掉与目标同日冲突的旧行
                cursor.execute("""
                    DELETE FROM instance_trend
                    WHERE instance_id = ?
                      AND date IN (SELECT date FROM instance_trend WHERE instance_id = ?)
                """, (lid, target))
                cursor.execute(
                    "UPDATE instance_trend SET instance_id = ? WHERE instance_id = ?",
                    (target, lid))
                report['trend_rows'] += cursor.rowcount
                report['mapped'][lid] = target
            conn.commit()
        except Exception as e:
            if conn:
                conn.rollback()
            raise RuntimeError(f"历史 instance_id 收敛失败: {e}")
        finally:
            if conn:
                conn.close()
        return report

    # 批量操作
    def batch_add_from_csv(self, csv_content: str, *, visible_ids=None) -> Dict[str, Any]:
        with self._import_lock:
            self._ensure_instances_fresh()
            return self._batch_add_from_csv(csv_content, visible_ids=visible_ids)

    def _batch_add_from_csv(self, csv_content: str, *, visible_ids=None) -> Dict[str, Any]:
        """从CSV批量导入实例"""
        import csv
        import io

        added = skipped = 0
        matches = self._import_matches(visible_ids)
        errors = []
        created_ids = []

        reader = csv.DictReader(io.StringIO(csv_content))
        for row in reader:
            try:
                instance = DatabaseInstance(
                    id="",
                    name=row.get("name", ""),
                    db_type=row.get("db_type", "mysql"),
                    host=row.get("host", ""),
                    port=int(row.get("port", 3306)),
                    user=row.get("user", ""),
                    password=row.get("password", ""),
                    service_name=row.get("service_name", ""),
                    database=row.get("database", ""),
                    tags=row.get("tags", "").split(","),
                    group=row.get("group", "default"),
                    description=row.get("description", "")
                )
                identity = self.import_identity(instance.to_dict())
                if any(key[:-1] == identity[:-1] for key in matches):
                    skipped += 1
                    continue
                result = self.add_instance(instance)
                if result["ok"]:
                    added += 1
                    created_ids.append(instance.id)
                    matches[identity] = [instance.id]
                else:
                    errors.append(f"{row.get('name', 'unknown')}: {result['message']}")
            except Exception as e:
                errors.append(f"{row.get('name', 'unknown')}: {str(e)}")

        return {
            "ok": True,
            "added": added,
            "skipped": skipped,
            "created_ids": created_ids,
            "errors": errors,
            "message": f"成功导入 {added} 个实例，跳过重复 {skipped} 个"
        }


# 全局单例
_instance_manager: Optional[InstanceManager] = None


def get_instance_manager() -> InstanceManager:
    """获取实例管理器单例"""
    global _instance_manager
    if _instance_manager is None:
        _instance_manager = InstanceManager()
    return _instance_manager
