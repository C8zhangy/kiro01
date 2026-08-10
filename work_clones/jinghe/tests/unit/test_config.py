import tomllib

from src.config import Config, get_default_config


def test_default_creation(tmp_path):
    cfg = Config(tmp_path / "app.toml")

    cfg.load()

    assert (tmp_path / "app.toml").exists()
    assert cfg.get("sync.mode") == "auto"


def test_dot_path_get_set(tmp_path):
    cfg = Config(tmp_path / "app.toml")
    cfg.load()
    cfg.set("sync.mode", "manual")

    cfg2 = Config(tmp_path / "app.toml")
    cfg2.load()

    assert cfg2.get("sync.mode") == "manual"


def test_get_missing_key(tmp_path):
    cfg = Config(tmp_path / "app.toml")
    cfg.load()

    assert cfg.get("nonexist.key", "fallback") == "fallback"


def test_listener_called(tmp_path):
    cfg = Config(tmp_path / "app.toml")
    cfg.load()
    called = []
    cfg.on_change("sync.mode", lambda v: called.append(v))

    cfg.set("sync.mode", "manual")

    assert called == ["manual"]


def test_listener_no_recursion(tmp_path):
    cfg = Config(tmp_path / "app.toml")
    cfg.load()
    cfg.on_change("sync.mode", lambda v: cfg.set("sync.mode", "loop"))

    cfg.set("sync.mode", "trigger")

    assert cfg.get("sync.mode") in ("trigger", "loop")


def test_atomic_write_no_corruption(tmp_path):
    cfg = Config(tmp_path / "app.toml")
    cfg.load()
    cfg.set("sync.mode", "manual")

    assert not (tmp_path / "app.toml.tmp").exists()
    cfg2 = Config(tmp_path / "app.toml")
    cfg2.load()
    assert cfg2.get("sync.mode") == "manual"


def test_corrupt_recovery(tmp_path):
    config_path = tmp_path / "app.toml"
    config_path.write_text("这不是有效的 TOML [[[", encoding="utf-8")
    cfg = Config(config_path)

    cfg.load()

    assert cfg.get("sync.mode") == "auto"
    assert (tmp_path / "app.toml.bak").exists()


def test_tmp_residue_ignored(tmp_path):
    config_path = tmp_path / "app.toml"
    tmp_path.joinpath("app.toml.tmp").write_text("broken tmp", encoding="utf-8")
    cfg = Config(config_path)

    cfg.load()

    assert cfg.get("sync.mode") == "auto"


def test_default_config_top_level_keys():
    data = get_default_config()

    assert set(data) == {"sync", "paths", "delete", "logging", "exclude"}


def test_saved_toml_can_be_read(tmp_path):
    cfg = Config(tmp_path / "app.toml")
    cfg.load()
    cfg.set("logging.level", "DEBUG")

    with (tmp_path / "app.toml").open("rb") as f:
        data = tomllib.load(f)

    assert data["logging"]["level"] == "DEBUG"
