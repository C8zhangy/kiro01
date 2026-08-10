"""模拟 classify_worker 子进程的完整 db 初始化和 cold_start 检查。"""
import multiprocessing
import sys
from pathlib import Path


def _child(result_queue: multiprocessing.Queue):
    """子进程：模拟 classify_worker 的初始化逻辑。"""
    # 模拟 _ensure_src_path
    root_dir = Path(__file__).resolve().parents[1]
    for p in (root_dir, root_dir / "src"):
        text = str(p)
        if text not in sys.path:
            sys.path.insert(0, text)

    from src.bootstrap.sqlite_schema import init_database
    from src.decision._pipeline_helpers import is_cold_start

    info = {}
    info["frozen"] = getattr(sys, "frozen", False)
    info["executable"] = sys.executable

    # 模拟 _default_base_dir (非frozen)
    from src.bootstrap.config_loader import load_config
    base_dir = load_config().app.data_dir
    info["base_dir"] = str(base_dir)

    db_file = base_dir / "jianxiaohe.db"
    info["db_file"] = str(db_file)
    info["db_exists"] = db_file.exists()

    conn = init_database(db_file)
    count = conn.execute("SELECT COUNT(*) FROM samples").fetchone()[0]
    info["samples_count_raw"] = count
    info["is_cold_start"] = is_cold_start(conn)
    conn.close()

    result_queue.put(info)


def main():
    multiprocessing.freeze_support()
    q = multiprocessing.Queue()
    p = multiprocessing.Process(target=_child, args=(q,))
    p.start()
    p.join(timeout=15)
    if not q.empty():
        result = q.get()
        print("=== 子进程诊断结果 ===")
        for k, v in result.items():
            print(f"  {k}: {v}")
    else:
        print(f"子进程无返回, exitcode={p.exitcode}")


if __name__ == "__main__":
    main()
