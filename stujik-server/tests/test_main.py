"""Тесты фонового парсера ``main.py``.

Сеть и PDF не используются: скачивание, разбор и уведомления подменяются
заглушками. Проверяется, что база за день создаётся только при непустом
результате разбора и что индекс ``processed_files.json`` обновляется.
"""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

# Значения нужны до импорта server/main.
os.environ.setdefault("START_SCHEDULE_PARSER", "0")
os.environ.setdefault("ADMIN_API_KEY", "test-admin-key")
os.environ.setdefault(
    "TOKENS_DB",
    str(Path(tempfile.mkdtemp(prefix="main-tokens-")) / "tokens.db"),
)

import db  # noqa: E402
import main  # noqa: E402
from db import ScheduleEntry  # noqa: E402
from downloader import PdfItem  # noqa: E402

GROUP = "9ПР-2.25"
DAY = "2026-10-01"
PDF_ITEM = PdfItem(
    name="01.10.2026.pdf",
    date=date(2026, 10, 1),
    download_url="https://example.test/01.10.2026.pdf",
)


class MainParserTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        base = Path(self._tmp.name)

        self.databases_dir = base / "databases"
        self.index_file = base / "processed_files.json"

        patchers = [
            patch.object(db, "DATABASES_DIR", self.databases_dir),
            patch.object(db, "_teacher_index", None),
            patch.object(db, "_room_index", None),
            patch.object(main, "INDEX_FILE", str(self.index_file)),
            patch.object(main, "PDF_DIR", str(base / "pdfs")),
        ]
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)

    def _run(
        self,
        *,
        entries: list[ScheduleEntry],
        index: list[str] | None = None,
    ) -> dict:
        if index is not None:
            self.index_file.write_text(
                json.dumps(index),
                encoding="utf-8",
            )

        patches = {
            "list_pdfs": patch.object(main, "list_pdfs", return_value=[PDF_ITEM]),
            "download_pdf": patch.object(main, "download_pdf"),
            "parse_pdf": patch.object(main, "parse_pdf", return_value=entries),
            "send_message": patch.object(main, "send_message"),
            "send_all": patch.object(main, "send_all"),
        }
        mocks = {name: value.start() for name, value in patches.items()}
        self.addCleanup(lambda: [value.stop() for value in patches.values()])

        main.main()
        return mocks

    def test_creates_database_and_updates_index(self) -> None:
        entry = ScheduleEntry(
            None, DAY, GROUP, 1, "Математика", "Иванов И.И.", "101", False
        )
        mocks = self._run(entries=[entry])

        db_path = db.database_path(DAY)
        self.assertTrue(db_path.is_file())

        lessons = db.load_schedule(GROUP, DAY)
        self.assertEqual(len(lessons), 1)
        self.assertEqual(lessons[0]["subject"], "Математика")

        saved_index = json.loads(self.index_file.read_text(encoding="utf-8"))
        self.assertEqual(saved_index, [DAY])

        mocks["send_all"].assert_called_once()
        self.assertIn(DAY, mocks["send_all"].call_args.kwargs["body"])

    def test_empty_parse_does_not_create_database(self) -> None:
        mocks = self._run(entries=[])

        self.assertFalse(db.database_exists(DAY))
        self.assertFalse(self.index_file.exists())
        mocks["send_all"].assert_not_called()
        mocks["send_message"].assert_called()

    def test_processed_day_is_skipped(self) -> None:
        mocks = self._run(entries=[], index=[DAY])

        mocks["download_pdf"].assert_not_called()
        mocks["parse_pdf"].assert_not_called()
        self.assertFalse(db.database_exists(DAY))


class ParserLockTest(unittest.TestCase):
    def test_second_instance_cannot_take_lock(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            lock_file = str(Path(tmp) / ".parser.lock")
            with patch.object(main, "PARSER_LOCK_FILE", lock_file):
                first = main.acquire_parser_lock()
                if first is None:
                    self.skipTest("fcntl недоступен на этой платформе")

                try:
                    self.assertIsNone(main.acquire_parser_lock())
                finally:
                    first.close()

                # После освобождения блокировку снова можно взять.
                second = main.acquire_parser_lock()
                self.assertIsNotNone(second)
                if second is not None:
                    second.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
