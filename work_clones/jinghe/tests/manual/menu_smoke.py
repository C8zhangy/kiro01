from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.gui.tray import MenuItem, TrayIcon, TrayMenu  # noqa: E402


def _app_data_dir() -> Path:
    base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    return base / "镜合"


def _open_logs() -> None:
    path = _app_data_dir() / "logs"
    path.mkdir(parents=True, exist_ok=True)
    subprocess.Popen(["explorer", str(path)])


def _open_config() -> None:
    path = _app_data_dir() / "app.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch(exist_ok=True)
    os.startfile(str(path))


def _make_menu() -> TrayMenu:
    autostart = MenuItem(label="开机自启", checked=False)

    def toggle_autostart() -> None:
        autostart.checked = not autostart.checked
        print(f"[开机自启] {autostart.checked}")

    autostart.callback = toggle_autostart
    return TrayMenu(
        [
            MenuItem(label="镜合", enabled=False),
            MenuItem(separator=True),
            MenuItem(label="状态：运行中", enabled=False),
            MenuItem(label="开始/暂停同步", callback=lambda: print("[切换运行]")),
            MenuItem(label="立即手动同步", callback=lambda: print("[手动同步]")),
            MenuItem(separator=True),
            MenuItem(
                label="同步模式",
                submenu=[
                    MenuItem(label="实时自动", radio=True, checked=True),
                    MenuItem(label="手动触发", radio=True),
                ],
            ),
            MenuItem(
                label="冲突处理",
                submenu=[
                    MenuItem(label="时间戳优先", radio=True, checked=True),
                    MenuItem(label="用户选择", radio=True),
                ],
            ),
            MenuItem(
                label="删除策略",
                submenu=[
                    MenuItem(label="移入回收站", radio=True, checked=True),
                    MenuItem(label="直接删除", radio=True),
                ],
            ),
            MenuItem(separator=True),
            MenuItem(
                label="同步文件夹对",
                submenu=[
                    MenuItem(label="暂无文件夹对", enabled=False),
                    MenuItem(separator=True),
                    MenuItem(label="管理文件夹对...", callback=lambda: print("[管理文件夹对]")),
                ],
            ),
            MenuItem(
                label="排除规则",
                submenu=[MenuItem(label="编辑排除规则...", callback=lambda: print("[排除规则]"))],
            ),
            MenuItem(separator=True),
            autostart,
            MenuItem(separator=True),
            MenuItem(
                label="日志级别",
                submenu=[
                    MenuItem(label="DEBUG", radio=True),
                    MenuItem(label="INFO", radio=True, checked=True),
                    MenuItem(label="WARNING", radio=True),
                    MenuItem(label="ERROR", radio=True),
                ],
            ),
            MenuItem(separator=True),
            MenuItem(label="打开日志目录", callback=_open_logs),
            MenuItem(label="打开配置文件", callback=_open_config),
            MenuItem(separator=True),
            MenuItem(label="异常测试", callback=lambda: (_ for _ in ()).throw(RuntimeError("boom"))),
            MenuItem(label="退出", callback=lambda: print("[退出] 请按 Ctrl+C 关闭脚本")),
        ]
    )


def main() -> int:
    """Run a manual tray menu smoke test."""
    icon_path = ROOT / "assets" / "icons" / "idle.ico"
    tray = TrayIcon(icon_path, tooltip="镜合 菜单测试", on_double_click=lambda: print("[双击]"))
    tray.set_menu(_make_menu())
    try:
        tray.show()
        print("右键托盘图标测试菜单；按 Ctrl+C 退出。")
        tray.run()
    except KeyboardInterrupt:
        tray.stop()
    finally:
        tray.hide()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
