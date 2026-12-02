"""
Regression: preplan validation must not treat a psycopg2 connection as DatabaseManager.
"""

import os
import sys
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from api.routers import schedule as schedule_router


class TestPreplanScreeningValidation(unittest.TestCase):
    def test_screening_validation_uses_order_screening_not_database_manager(self):
        """FastAPI injects a raw connection; screening must use cursor helpers."""
        raw_db = MagicMock(spec=["cursor", "commit", "rollback", "close"])
        self.assertFalse(
            hasattr(raw_db, "load_master_data"),
            "psycopg2 connection must not implement load_master_data",
        )

        settings = {"order_screening": {}}
        tasks = [{"order_id": "ORD-TEST-1"}]
        screening_result = {"items": []}

        with patch.object(
            schedule_router,
            "_run_order_screening",
            return_value=screening_result,
        ) as screening_call:
            with patch.object(
                schedule_router,
                "_order_screening_policy",
                return_value={"prohibited_override_codes": []},
            ):
                items = schedule_router._scheduled_order_screening_validation_items(
                    raw_db,
                    None,
                    settings,
                    tasks,
                    "DRAFT",
                )

        screening_call.assert_called_once_with(
            raw_db,
            order_ids=["ORD-TEST-1"],
            scope="preplan",
        )
        self.assertEqual(items, [])


if __name__ == "__main__":
    unittest.main()