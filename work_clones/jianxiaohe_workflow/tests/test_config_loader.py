from __future__ import annotations

import sys
import tempfile
import unittest
from dataclasses import FrozenInstanceError, is_dataclass
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from bootstrap.config_loader import LoadedConfig, load_config


class ConfigLoaderTests(unittest.TestCase):
    """配置加载器验收测试。"""

    def test_generates_defaults_in_fresh_directory(self) -> None:
        """全新目录会生成 TOML 和空 YAML 模板。"""
        with tempfile.TemporaryDirectory() as tmp_dir:
            config_dir = Path(tmp_dir)
            loaded = load_config(config_dir)

            self.assertIsInstance(loaded, LoadedConfig)
            self.assertTrue((config_dir / "config.toml").exists())
            self.assertTrue((config_dir / "settings.toml").exists())
            self.assertEqual("", (config_dir / "templates_personal.yaml").read_text())
            self.assertEqual("", (config_dir / "templates_corporate.yaml").read_text())

            config_text = (config_dir / "config.toml").read_text(encoding="utf-8")
            settings_text = (config_dir / "settings.toml").read_text(encoding="utf-8")
            self.assertIn("app_name", config_text)
            self.assertIn("data_dir", config_text)
            self.assertIn("log_level", config_text)
            self.assertIn("[retrieval]", settings_text)
            self.assertIn("[safety_rules.salary]", settings_text)
            self.assertIn("[trace]", settings_text)

    def test_generates_only_missing_settings(self) -> None:
        """已有 config.toml 不会被覆盖，只补齐缺失文件。"""
        with tempfile.TemporaryDirectory() as tmp_dir:
            config_dir = Path(tmp_dir)
            config_path = config_dir / "config.toml"
            original = 'app_name = "Custom"\ndata_dir = "runtime"\nlog_level = "WARNING"\n'
            config_path.write_text(original, encoding="utf-8")

            loaded = load_config(config_dir)

            self.assertEqual(original, config_path.read_text(encoding="utf-8"))
            self.assertTrue((config_dir / "settings.toml").exists())
            self.assertEqual("Custom", loaded.app.app_name)
            self.assertEqual("WARNING", loaded.app.log_level)

    def test_mapping_and_frozen_dataclasses(self) -> None:
        """配置值会映射为强类型 frozen dataclass。"""
        with tempfile.TemporaryDirectory() as tmp_dir:
            config_dir = Path(tmp_dir)
            (config_dir / "config.toml").write_text(
                'app_name = "Typed"\ndata_dir = "runtime"\nlog_level = "ERROR"\n',
                encoding="utf-8",
            )
            (config_dir / "settings.toml").write_text(
                "[retrieval]\ninterval_seconds = 5\nbase_url = \"https://example.test\"\n"
                "timeout = 9\n\n[safety_rules.salary]\nkeywords = [\"alpha\"]\n"
                "min_amount = 12.5\n\n[trace]\nenabled = false\nretention_days = 7\n",
                encoding="utf-8",
            )

            loaded = load_config(config_dir)

            self.assertTrue(is_dataclass(loaded))
            self.assertEqual(config_dir / "runtime", loaded.app.data_dir)
            self.assertEqual(5, loaded.settings.retrieval.interval_seconds)
            self.assertEqual(["alpha"], loaded.settings.safety_rules_salary.keywords)
            self.assertEqual(12.5, loaded.settings.safety_rules_salary.min_amount)
            with self.assertRaises(FrozenInstanceError):
                loaded.app.app_name = "Changed"

    def test_default_config_dir_is_project_root(self) -> None:
        """config_dir 为 None 时使用项目根目录配置。"""
        loaded = load_config()

        self.assertEqual(PROJECT_ROOT / "data", loaded.app.data_dir)
        self.assertEqual("监小盒", loaded.app.app_name)

    def test_invalid_toml_raises_value_error(self) -> None:
        """TOML 格式错误会抛出明确异常而不是 KeyError。"""
        with tempfile.TemporaryDirectory() as tmp_dir:
            config_dir = Path(tmp_dir)
            (config_dir / "config.toml").write_text("app_name = [", encoding="utf-8")

            with self.assertRaises(ValueError):
                load_config(config_dir)


if __name__ == "__main__":
    unittest.main()
