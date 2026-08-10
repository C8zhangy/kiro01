"""Full tray menu construction and callbacks for TrayApp."""

from __future__ import annotations

import logging
import os
import subprocess
from pathlib import Path

from src import startup
from src.gui.dialogs import FolderPairDialog
from src.gui.exclude_dialog import ExcludeRulesDialog
from src.gui.tray import MenuItem, TrayMenu
from src.utils.paths import get_config_path, get_log_dir


class TrayAppMenuMixin:
    """菜单结构和回调 mixin，由 TrayApp 提供 manager/config/icon/_log 属性。"""

    def _init_menu_state(self) -> None:
        self._sync_paused = False
        self._menu_items: dict[str, MenuItem] = {}

    def _build_default_menu(self) -> TrayMenu:
        self._menu_items = {}
        return TrayMenu(
            [
                MenuItem(label="镜合", enabled=False),
                MenuItem(separator=True),
                self._remember("status", MenuItem(label=self._status_menu_label(), enabled=False)),
                self._remember(
                    "toggle_sync",
                    MenuItem(label=self._sync_toggle_label(), callback=self._on_toggle_sync),
                ),
                MenuItem(label="立即手动同步", callback=self._on_manual_sync),
                MenuItem(separator=True),
                self._build_sync_mode_menu(),
                self._build_conflict_menu(),
                self._build_delete_menu(),
                MenuItem(separator=True),
                MenuItem(label="同步文件夹对", submenu=self._folder_pair_menu_items()),
                MenuItem(
                    label="排除规则",
                    submenu=[
                        MenuItem(label="编辑排除规则...", callback=self._on_edit_exclude_rules)
                    ],
                ),
                MenuItem(separator=True),
                self._remember(
                    "startup",
                    MenuItem(
                        label="开机自启",
                        checked=self._is_startup_enabled_safely(),
                        callback=self._on_toggle_startup,
                    ),
                ),
                MenuItem(separator=True),
                self._build_log_level_menu(),
                MenuItem(separator=True),
                MenuItem(label="打开日志目录", callback=self._on_open_logs),
                MenuItem(label="打开配置文件", callback=self._on_open_config),
                MenuItem(separator=True),
                MenuItem(label="退出", callback=self._on_exit),
            ]
        )

    def _build_sync_mode_menu(self) -> MenuItem:
        mode = str(self.config.get("sync.mode", "auto"))
        return MenuItem(
            label="同步模式",
            submenu=[
                self._radio(
                    "mode_auto", "实时自动", mode == "auto",
                    lambda: self._on_set_sync_mode("auto"),
                ),
                self._radio(
                    "mode_manual", "手动触发", mode == "manual",
                    lambda: self._on_set_sync_mode("manual"),
                ),
            ],
        )

    def _build_conflict_menu(self) -> MenuItem:
        strategy = str(self.config.get("sync.conflict_strategy", "timestamp"))
        return MenuItem(
            label="冲突处理",
            submenu=[
                self._radio(
                    "conflict_timestamp", "时间戳优先", strategy == "timestamp",
                    lambda: self._on_set_conflict_strategy("timestamp"),
                ),
                self._radio(
                    "conflict_ask", "用户选择", strategy == "ask",
                    lambda: self._on_set_conflict_strategy("ask"),
                ),
            ],
        )

    def _build_delete_menu(self) -> MenuItem:
        strategy = str(self.config.get("delete.strategy", "recycle"))
        return MenuItem(
            label="删除策略",
            submenu=[
                self._radio(
                    "delete_recycle", "移入回收站", strategy == "recycle",
                    lambda: self._on_set_delete_strategy("recycle"),
                ),
                self._radio(
                    "delete_permanent", "直接删除", strategy == "permanent",
                    lambda: self._on_set_delete_strategy("permanent"),
                ),
            ],
        )

    def _build_log_level_menu(self) -> MenuItem:
        level = str(self.config.get("logging.level", "INFO")).upper()
        return MenuItem(
            label="日志级别",
            submenu=[
                self._radio(
                    f"log_{name.lower()}", name, level == name,
                    lambda value=name: self._on_set_log_level(value),
                )
                for name in ("DEBUG", "INFO", "WARNING", "ERROR")
            ],
        )

    def _folder_pair_menu_items(self) -> list[MenuItem]:
        pairs = self.manager.get_pairs()
        items: list[MenuItem] = []
        mode_labels = {"auto": "自动", "manual": "手动", "disabled": "停用"}
        if pairs:
            for pair in pairs:
                mode = getattr(pair, "sync_mode", "auto")
                label = f"[{mode_labels.get(mode, mode)}] {self._pair_label(pair)}"
                items.append(
                    MenuItem(
                        label=label,
                        enabled=False,
                        checked=bool(pair.enabled),
                    )
                )
        else:
            items.append(MenuItem(label="暂无文件夹对", enabled=False))
        items.extend(
            [
                MenuItem(separator=True),
                MenuItem(label="管理文件夹对...", callback=self._on_manage_folder_pairs),
            ]
        )
        return items

    def _remember(self, key: str, item: MenuItem) -> MenuItem:
        self._menu_items[key] = item
        return item

    def _radio(self, key: str, label: str, checked: bool, callback) -> MenuItem:
        return self._remember(
            key,
            MenuItem(label=label, radio=True, checked=checked, callback=callback),
        )

    def _status_menu_label(self) -> str:
        state = self.get_current_state()
        labels = {
            "syncing": "状态：正在同步",
            "paused": "状态：已暂停",
            "error": "状态：有错误",
        }
        return labels.get(state, "状态：运行中")

    def _sync_toggle_label(self) -> str:
        return "开始同步" if self._sync_paused else "暂停同步"

    def _pair_label(self, pair: object) -> str:
        folder_a = Path(getattr(pair, "folder_a"))
        folder_b = Path(getattr(pair, "folder_b"))
        return f"{folder_a.name or folder_a} ↔ {folder_b.name or folder_b}"

    def _refresh_menu_status(self, _state: str | None = None) -> None:
        status_item = self._menu_items.get("status")
        if status_item is not None:
            status_item.label = self._status_menu_label()
        toggle_item = self._menu_items.get("toggle_sync")
        if toggle_item is not None:
            toggle_item.label = self._sync_toggle_label()

    def _rebuild_menu(self) -> None:
        self._menu = self._build_default_menu()
        self.icon.set_menu(self._menu)

    def _on_toggle_sync(self) -> None:
        if self._sync_paused:
            self.manager.resume_all()
            self._sync_paused = False
            self._log.info("用户恢复同步")
        else:
            self.manager.pause_all()
            self._sync_paused = True
            self._log.info("用户暂停同步")
        self._refresh_menu_status()

    def _on_manual_sync(self) -> None:
        pairs = self.manager.get_pairs()
        if not pairs:
            self._log.info("手动同步跳过：暂无文件夹对")
            return
        for pair in pairs:
            self.manager.trigger_manual_sync(pair.id)
        self._log.info("用户触发手动同步：%d 个文件夹对", len(pairs))

    def _on_set_sync_mode(self, mode: str) -> None:
        self.config.set("sync.mode", mode)
        self._set_checked({"mode_auto": mode == "auto", "mode_manual": mode == "manual"})
        if mode == "manual":
            self.manager.pause_all()
        elif not self._sync_paused:
            self.manager.resume_all()
        self._log.info("同步模式切换为：%s", mode)

    def _on_set_conflict_strategy(self, strategy: str) -> None:
        self.config.set("sync.conflict_strategy", strategy)
        self._set_checked(
            {
                "conflict_timestamp": strategy == "timestamp",
                "conflict_ask": strategy == "ask",
            }
        )
        resolver = getattr(self.manager, "_resolver", None)
        if resolver is not None and hasattr(resolver, "set_strategy"):
            resolver.set_strategy(strategy)
        self._log.info("冲突处理策略切换为：%s", strategy)

    def _on_set_delete_strategy(self, strategy: str) -> None:
        self.config.set("delete.strategy", strategy)
        self._set_checked(
            {
                "delete_recycle": strategy == "recycle",
                "delete_permanent": strategy == "permanent",
            }
        )
        syncer = getattr(self.manager, "_syncer", None)
        if syncer is not None:
            syncer.delete_strategy = strategy
        self._log.info("删除策略切换为：%s", strategy)

    def _on_manage_folder_pairs(self) -> None:
        try:
            FolderPairDialog(self.manager).show(
                on_close=lambda: self.icon.post_callback(self._rebuild_menu)
            )
        except Exception:
            self._log.exception("管理文件夹对弹窗异常")

    def _on_edit_exclude_rules(self) -> None:
        try:
            ExcludeRulesDialog(self.config).show()
        except Exception:
            self._log.exception("排除规则弹窗异常")

    def _on_toggle_startup(self) -> None:
        item = self._menu_items.get("startup")
        try:
            if startup.is_enabled():
                startup.disable()
            else:
                startup.enable()
            enabled = startup.is_enabled()
        except OSError:
            self._log.exception("切换开机自启失败")
            return
        if item is not None:
            item.checked = enabled

    def _on_set_log_level(self, level: str) -> None:
        self.config.set("logging.level", level)
        logging.getLogger().setLevel(getattr(logging, level, logging.INFO))
        self._set_checked(
            {
                f"log_{name.lower()}": name == level
                for name in ("DEBUG", "INFO", "WARNING", "ERROR")
            }
        )
        self._log.info("日志级别切换为：%s", level)

    def _on_open_logs(self) -> None:
        subprocess.Popen(["explorer", str(get_log_dir())])

    def _on_open_config(self) -> None:
        path = get_config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch(exist_ok=True)
        os.startfile(str(path))

    def _set_checked(self, values: dict[str, bool]) -> None:
        for key, checked in values.items():
            item = self._menu_items.get(key)
            if item is not None:
                item.checked = checked

    def _is_startup_enabled_safely(self) -> bool:
        try:
            return startup.is_enabled()
        except OSError:
            self._log.exception("读取开机自启状态失败")
            return False
