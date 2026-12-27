"""插件持久化存储（位于 `plugin_data/cultivate_planner/`，更新插件不丢失）。

凭据保护策略：
- Windows 平台：自动使用当前登录用户的 DPAPI（`CryptProtectData` / `CryptUnprotectData`）加密 Cookie 后落盘，
  避免配置文件中出现明文凭据；
- macOS / Linux 开发环境：文件权限设为 `0600` 并保留明文标记前缀，便于本地测试。
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import sys
import threading
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from ..core.models import CultivateTarget, GameRole, ServerRegion
from ..core.snapshot import CultivateSnapshot

_logger = logging.getLogger(__name__)
_STATE_IO_LOCK = threading.RLock()


def _atomic_write_text(path: Path, content: str, *, private: bool = False) -> Path:
    """安全落盘 UTF-8 文本：优先同目录临时文件原子替换，Windows 遇短暂占用时自动回退直接覆写。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f'{path.name}.{os.getpid()}.{threading.get_ident()}.tmp')
    try:
        tmp.write_text(content, encoding='utf-8')
        if private and sys.platform != 'win32':
            try:
                os.chmod(tmp, 0o600)
            except OSError:
                pass
        try:
            tmp.replace(path)
        except PermissionError:
            path.write_text(content, encoding='utf-8')
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
    except BaseException:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return path


def _dpapi_protect(plaintext: str) -> str:
    if not plaintext:
        return ''
    if sys.platform != 'win32':
        return 'plain:' + plaintext
    try:
        import ctypes
        from ctypes import wintypes

        class DATA_BLOB(ctypes.Structure):
            _fields_ = [('cbData', wintypes.DWORD), ('pbData', ctypes.POINTER(ctypes.c_char))]

        raw = plaintext.encode('utf-8')
        buf = ctypes.create_string_buffer(raw, len(raw))
        in_blob = DATA_BLOB(len(raw), buf)
        out_blob = DATA_BLOB()
        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        if not crypt32.CryptProtectData(
            ctypes.byref(in_blob),
            'cultivate_planner',
            None,
            None,
            None,
            0,
            ctypes.byref(out_blob),
        ):
            return 'plain:' + plaintext
        try:
            encrypted = ctypes.string_at(out_blob.pbData, out_blob.cbData)
            return 'dpapi:' + base64.b64encode(encrypted).decode('ascii')
        finally:
            kernel32.LocalFree(out_blob.pbData)
    except (OSError, ValueError, AttributeError):
        return 'plain:' + plaintext


def _dpapi_unprotect(stored: str) -> str:
    if not stored:
        return ''
    if stored.startswith('plain:'):
        return stored[len('plain:') :]
    if not stored.startswith('dpapi:'):
        return stored
    if sys.platform != 'win32':
        return ''
    try:
        import ctypes
        from ctypes import wintypes

        class DATA_BLOB(ctypes.Structure):
            _fields_ = [('cbData', wintypes.DWORD), ('pbData', ctypes.POINTER(ctypes.c_char))]

        encrypted = base64.b64decode(stored[len('dpapi:') :])
        buf = ctypes.create_string_buffer(encrypted, len(encrypted))
        in_blob = DATA_BLOB(len(encrypted), buf)
        out_blob = DATA_BLOB()
        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        if not crypt32.CryptUnprotectData(
            ctypes.byref(in_blob),
            None,
            None,
            None,
            None,
            0,
            ctypes.byref(out_blob),
        ):
            return ''
        try:
            return ctypes.string_at(out_blob.pbData, out_blob.cbData).decode('utf-8')
        finally:
            kernel32.LocalFree(out_blob.pbData)
    except (OSError, ValueError, AttributeError):
        return ''


@dataclass
class InstancePlannerState:
    """单个 OneDragon 账号实例对应的插件持久化状态。"""

    server: str = ServerRegion.CN.value
    cookie: str = ''
    role_uid: str = ''
    role_region: str = ''
    role_nickname: str = ''
    role_level: int = 0
    strip_mindscape_bonus: bool = True
    targets: list[CultivateTarget] = field(default_factory=list)
    priority_avatar_ids: list[int] = field(default_factory=list)
    managed_charge_plan_ids: list[str] = field(default_factory=list)
    managed_notorious_hunt_ids: list[str] = field(default_factory=list)
    written_charge_plan_ids: list[str] = field(default_factory=list)
    written_notorious_hunt_ids: list[str] = field(default_factory=list)
    last_sync_at: str = ''
    last_written_snapshot_at: str = ''
    last_written_plan_hash: str = ''

    def ensure_priority_order(self, avatar_ids: Iterable[int] | None = None) -> list[int]:
        """整理并补齐代理人培养顺位列表（去重、保留既有顺位，缺失角色追加至末尾）。"""
        seen: set[int] = set()
        normalized: list[int] = []
        for raw_id in self.priority_avatar_ids:
            try:
                aid = int(raw_id)
            except (TypeError, ValueError):
                continue
            if aid not in seen:
                seen.add(aid)
                normalized.append(aid)

        candidates = (
            avatar_ids
            if avatar_ids is not None
            else (t.avatar_id for t in self.targets)
        )
        for raw_id in candidates:
            try:
                aid = int(raw_id)
            except (TypeError, ValueError):
                continue
            if aid not in seen:
                seen.add(aid)
                normalized.append(aid)

        self.priority_avatar_ids = normalized
        return self.priority_avatar_ids

    def ordered_enabled_targets(self) -> list[CultivateTarget]:
        """按 `priority_avatar_ids` 顺位返回已勾选的培养目标（未收录项按原序排在末尾）。"""
        rank_map: dict[int, int] = {}
        for raw_id in self.priority_avatar_ids:
            try:
                aid = int(raw_id)
            except (TypeError, ValueError):
                continue
            if aid not in rank_map:
                rank_map[aid] = len(rank_map)
        fallback_rank = len(rank_map)
        enabled = [(idx, t) for idx, t in enumerate(self.targets) if t.enabled]
        enabled.sort(key=lambda pair: (rank_map.get(pair[1].avatar_id, fallback_rank), pair[0]))
        return [t for _, t in enabled]

    def reset_priority_order(self, avatar_ids: Iterable[int] | None = None) -> list[int]:
        """重置代理人培养顺位为当前目标列表默认顺序（或显式给定顺序）。"""
        candidates = (
            avatar_ids
            if avatar_ids is not None
            else (t.avatar_id for t in self.targets)
        )
        seen: set[int] = set()
        normalized: list[int] = []
        for raw_id in candidates:
            try:
                aid = int(raw_id)
            except (TypeError, ValueError):
                continue
            if aid not in seen:
                seen.add(aid)
                normalized.append(aid)
        self.priority_avatar_ids = normalized
        return self.priority_avatar_ids

    def to_game_role(self) -> GameRole | None:
        if not self.role_uid or not self.role_region:
            return None
        return GameRole(
            uid=self.role_uid,
            region=self.role_region,
            nickname=self.role_nickname,
            level=self.role_level,
            server=ServerRegion(self.server) if self.server in ('cn', 'global') else ServerRegion.CN,
        )

    def set_game_role(self, role: GameRole) -> None:
        self.server = role.server.value
        self.role_uid = role.uid
        self.role_region = role.region
        self.role_nickname = role.nickname
        self.role_level = role.level


class PlannerStateStore:
    """管理 `plugin_data/cultivate_planner/` 下的多实例 JSON 状态与自定义材料映射。"""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.last_snapshot_error: str = ''
        self.last_state_error: str = ''

    @property
    def custom_material_map_file(self) -> Path:
        return self.data_dir / 'custom_material_map.json'

    def _state_file(self, instance_idx: int) -> Path:
        return self.data_dir / f'state_{instance_idx:02d}.json'

    def _snapshot_file(self, instance_idx: int) -> Path:
        return self.data_dir / f'snapshot_{instance_idx:02d}.json'

    def snapshot_file(self, instance_idx: int) -> Path:
        """返回指定实例对应的持久化快照文件路径。"""
        return self._snapshot_file(instance_idx)

    def has_snapshot(self, instance_idx: int) -> bool:
        return self._snapshot_file(instance_idx).exists()

    def snapshot_mtime_ns(self, instance_idx: int) -> int | None:
        path = self._snapshot_file(instance_idx)
        try:
            return path.stat().st_mtime_ns
        except OSError:
            return None

    def snapshot_stamp(self, instance_idx: int) -> tuple[int, int] | None:
        """返回快照文件的 `(mtime_ns, size)` 变更指纹（不存在时返回 `None`）。"""
        path = self._snapshot_file(instance_idx)
        try:
            st = path.stat()
            return (st.st_mtime_ns, st.st_size)
        except OSError:
            return None

    def state_mtime_ns(self, instance_idx: int) -> int | None:
        path = self._state_file(instance_idx)
        try:
            return path.stat().st_mtime_ns
        except OSError:
            return None

    def state_stamp(self, instance_idx: int) -> tuple[int, int, str] | None:
        """返回状态文件的 `(mtime_ns, size, blake2b_8)` 变更指纹，规避 Windows 时间片同值与等长 UUID 替换漏检。"""
        path = self._state_file(instance_idx)
        with _STATE_IO_LOCK:
            try:
                st = path.stat()
                digest = hashlib.blake2b(path.read_bytes(), digest_size=8).hexdigest()
                return (st.st_mtime_ns, st.st_size, digest)
            except OSError:
                return None

    def load_snapshot_raw_text(self, instance_idx: int) -> str:
        path = self._snapshot_file(instance_idx)
        with _STATE_IO_LOCK:
            if not path.exists():
                return ''
            try:
                return path.read_text(encoding='utf-8-sig')
            except OSError:
                return ''

    def load_snapshot(self, instance_idx: int) -> CultivateSnapshot | None:
        self.last_snapshot_error = ''
        path = self._snapshot_file(instance_idx)
        with _STATE_IO_LOCK:
            if not path.exists():
                return None
            try:
                return CultivateSnapshot.from_json_text(path.read_text(encoding='utf-8-sig'))
            except (OSError, ValueError, TypeError) as exc:
                self.last_snapshot_error = f'读取上次导入的快照文件（{path.name}）失败：{exc}'
                _logger.warning('%s', self.last_snapshot_error)
                return None

    def save_snapshot(self, instance_idx: int, snapshot: CultivateSnapshot) -> Path:
        path = self._snapshot_file(instance_idx)
        content = json.dumps(snapshot.to_dict(), ensure_ascii=False, indent=2)
        with _STATE_IO_LOCK:
            return _atomic_write_text(path, content, private=False)

    def load(self, instance_idx: int) -> InstancePlannerState:
        self.last_state_error = ''
        path = self._state_file(instance_idx)
        with _STATE_IO_LOCK:
            if not path.exists():
                return InstancePlannerState()
            try:
                raw = json.loads(path.read_text(encoding='utf-8-sig'))
            except (OSError, json.JSONDecodeError, ValueError, TypeError) as exc:
                self.last_state_error = f'读取插件状态文件（{path.name}）失败：{exc}'
                _logger.warning('%s', self.last_state_error)
                return InstancePlannerState()

        targets = [
            CultivateTarget.from_dict(item)
            for item in raw.get('targets') or []
            if isinstance(item, dict) and 'avatar_id' in item
        ]
        raw_priority_ids: list[int] = []
        seen_priority: set[int] = set()
        for raw_id in raw.get('priority_avatar_ids') or []:
            try:
                aid = int(raw_id)
            except (TypeError, ValueError):
                continue
            if aid not in seen_priority:
                seen_priority.add(aid)
                raw_priority_ids.append(aid)

        return InstancePlannerState(
            server=str(raw.get('server') or ServerRegion.CN.value),
            cookie=_dpapi_unprotect(str(raw.get('cookie_enc') or '')),
            role_uid=str(raw.get('role_uid') or ''),
            role_region=str(raw.get('role_region') or ''),
            role_nickname=str(raw.get('role_nickname') or ''),
            role_level=int(raw.get('role_level') or 0),
            strip_mindscape_bonus=bool(raw.get('strip_mindscape_bonus', True)),
            targets=targets,
            priority_avatar_ids=raw_priority_ids,
            managed_charge_plan_ids=[str(x) for x in raw.get('managed_charge_plan_ids') or []],
            managed_notorious_hunt_ids=[str(x) for x in raw.get('managed_notorious_hunt_ids') or []],
            written_charge_plan_ids=[str(x) for x in raw.get('written_charge_plan_ids') or []],
            written_notorious_hunt_ids=[str(x) for x in raw.get('written_notorious_hunt_ids') or []],
            last_sync_at=str(raw.get('last_sync_at') or ''),
            last_written_snapshot_at=str(raw.get('last_written_snapshot_at') or ''),
            last_written_plan_hash=str(raw.get('last_written_plan_hash') or ''),
        )

    def save(self, instance_idx: int, state: InstancePlannerState) -> Path:
        path = self._state_file(instance_idx)
        payload = {
            'server': state.server,
            'cookie_enc': _dpapi_protect(state.cookie),
            'role_uid': state.role_uid,
            'role_region': state.role_region,
            'role_nickname': state.role_nickname,
            'role_level': state.role_level,
            'strip_mindscape_bonus': state.strip_mindscape_bonus,
            'targets': [t.to_dict() for t in state.targets],
            'priority_avatar_ids': [int(aid) for aid in state.priority_avatar_ids],
            'managed_charge_plan_ids': list(state.managed_charge_plan_ids),
            'managed_notorious_hunt_ids': list(state.managed_notorious_hunt_ids),
            'written_charge_plan_ids': list(state.written_charge_plan_ids),
            'written_notorious_hunt_ids': list(state.written_notorious_hunt_ids),
            'last_sync_at': state.last_sync_at,
            'last_written_snapshot_at': state.last_written_snapshot_at,
            'last_written_plan_hash': state.last_written_plan_hash,
        }
        content = json.dumps(payload, ensure_ascii=False, indent=2)
        with _STATE_IO_LOCK:
            return _atomic_write_text(path, content, private=True)
