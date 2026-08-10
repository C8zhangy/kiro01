"""允许 python -m src 启动程序。"""

from __future__ import annotations

import sys

from src.main import main

sys.exit(main())
