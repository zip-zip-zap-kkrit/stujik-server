"""Тесты скачивания PDF с Яндекс.Диска.

Сеть не используется: HTTP-ответ подменяется заглушкой. Проверяется
поведение ``list_pdfs`` на пустом ответе, битых элементах и валидном PDF.
"""

from __future__ import annotations

import unittest
from datetime import date
from unittest.mock import patch

import downloader


class _FakeResponse:
    def __init__(self, payload: dict) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self._payload


def _items(*items: dict) -> dict:
    return {"_embedded": {"items": list(items)}}


class ListPdfsTest(unittest.TestCase):
    def _call(self, payload: dict):
        response = _FakeResponse(payload)
        with patch.object(
            downloader.requests,
            "get",
            return_value=response,
        ) as get:
            result = downloader.list_pdfs("public-key", "/path")
        return result, get

    def test_missing_embedded_returns_empty(self) -> None:
        result, _ = self._call({"name": "disk"})
        self.assertEqual(result, [])

    def test_empty_items_returns_empty(self) -> None:
        result, _ = self._call(_items())
        self.assertEqual(result, [])

    def test_broken_items_are_skipped(self) -> None:
        payload = _items(
            {"type": "dir", "name": "folder"},
            {"type": "file", "name": "readme.txt"},
            {"type": "file", "name": "no-date.pdf", "file": "https://x/1"},
            {"type": "file", "name": "02.12.2025.pdf"},
        )
        result, _ = self._call(payload)
        self.assertEqual(result, [])

    def test_valid_pdf_is_returned(self) -> None:
        payload = _items(
            {"type": "file", "name": "02.12.2025.pdf", "file": "https://x/2"},
        )
        result, get = self._call(payload)

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].name, "02.12.2025.pdf")
        self.assertEqual(result[0].date, date(2025, 12, 2))
        self.assertEqual(result[0].download_url, "https://x/2")

        get.assert_called_once()
        self.assertEqual(get.call_args.kwargs["timeout"], 30)

    def test_result_is_sorted_by_date(self) -> None:
        payload = _items(
            {"type": "file", "name": "03.12.2025.pdf", "file": "a"},
            {"type": "file", "name": "01.12.2025.pdf", "file": "b"},
        )
        result, _ = self._call(payload)
        self.assertEqual(
            [item.name for item in result],
            ["01.12.2025.pdf", "03.12.2025.pdf"],
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
