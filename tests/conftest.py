# -*- coding: utf-8 -*-
"""PV14 夹具：保证从仓库根目录或 tests/ 目录运行 pytest 均可导入 backend 包，
并为每个用例提供独立临时库（db 模块在 import 期固化 DATA，需热改路径）。"""
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))


@pytest.fixture(autouse=True)
def _isolated_db(tmp_path, monkeypatch):
    monkeypatch.setenv("PVLAMIN_DATA", str(tmp_path))
    import db
    monkeypatch.setattr(db, "DATA", tmp_path)
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "pvlamin.sqlite3")
    yield
