"""在子进程中模拟 classify_worker 的数据库连接，确认 samples 计数。"""
import multiprocessing
import os
import sys
from pathlib import Path


def _child_check(result_queue: multiprocessing.Queue):
    """子进程入口：模拟 classify_worker 的路径解析和 db 连接。"""
    info = {}
    info["sys.frozen"] = getattr(sys, "frozen", False)
    info["sys.executable"] = sys.executable
    info["_MEIPASS"] = getattr(sys, "_MEIPASS", None)

    # 模拟 _default_base_dir
    if getattr(sys, "frozen", False):
        base_dir = Path(os.path.dirname(os.path.abspath(sys.executable))) / "data"
    else:
        # 非 frozen: 使用项目根目录 data
        base_dir = Path(__file__).resolve().parents[1] / "data"

    db_path = base_dir / "jianxiaohe.db"
    info["base_dir"] = str(base_dir)
    info["db_path"] = str(db_path)
    info["db_exists"] = db_path.exists()

    if db_path.exists():
        import sqlite3
        conn = sqlite3.connect(db_path)
        row = conn.execute("SELECT COUNT(*) FROM samples").fetchone()
        info["samples_count"] = row[0] if row else -1
        conn.close()
    else:
        info["samples_count"] = "DB NOT FOUND"

    result_queue.put(info)


def main():
    multiprocessing.freeze_support()
    q = multiprocessing.Queue()
    p = multiprocessing.Process(target=_child_check, args=(q,))
    p.start()
    p.join(timeout=10)
    if not q.empty():
        result = q.get()
        print("=== 子进程诊断 ===")
        for k, v in result.items():
            print(f"  {k}: {v}")
    else:
        print("子进程无返回")
        print(f"exitcode: {p.exitcode}")


if __name__ == "__main__":
    main()
