from fnmatch import fnmatchcase
from pathlib import Path


class ExcludeFilter:
    """文件排除过滤器。

    判断给定文件路径是否匹配用户配置的排除模式。
    匹配则该文件应跳过同步。
    """

    def __init__(self, patterns: list[str]) -> None:
        """初始化过滤器。

        Args:
            patterns: 排除模式列表，支持文件模式和以 "/" 结尾的目录模式。
        """
        self._file_patterns: list[str] = []
        self._dir_patterns: list[str] = []
        self.update_patterns(patterns)

    def is_excluded(self, file_path: Path, root: Path) -> bool:
        """判断文件是否应被排除。

        Args:
            file_path: 文件的绝对路径。
            root: 同步根目录，用于计算相对路径。

        Returns:
            True 表示应排除，False 表示不排除。
        """
        try:
            relative_path = file_path.relative_to(root)
        except ValueError:
            return False

        relative_posix = relative_path.as_posix().lower()
        path_parts = [part for part in relative_posix.split("/") if part]
        filename = relative_path.name.lower()

        return self._matches_directory(path_parts) or self._matches_file(filename)

    def update_patterns(self, patterns: list[str]) -> None:
        """更新排除模式列表。

        Args:
            patterns: 新的排除模式列表。
        """
        self._file_patterns = []
        self._dir_patterns = []

        for pattern in patterns:
            normalized = pattern.replace("\\", "/").lower()
            if normalized.endswith("/"):
                dir_pattern = normalized.rstrip("/")
                if dir_pattern:
                    self._dir_patterns.append(dir_pattern)
            elif normalized:
                self._file_patterns.append(normalized)

    def _matches_directory(self, path_parts: list[str]) -> bool:
        for dir_pattern in self._dir_patterns:
            if any(fnmatchcase(part, dir_pattern) for part in path_parts):
                return True
        return False

    def _matches_file(self, filename: str) -> bool:
        return any(fnmatchcase(filename, pattern) for pattern in self._file_patterns)
