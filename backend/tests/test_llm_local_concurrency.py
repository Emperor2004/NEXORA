import threading
import unittest
from unittest.mock import patch

from app.services import llm_service
from app.services.llm_service import ProviderExecutionError


class LocalModelConcurrencyTests(unittest.TestCase):
    def test_local_model_slot_rejects_concurrent_second_request_at_capacity_one(self):
        entered = threading.Event()
        release = threading.Event()

        def first_request():
            with llm_service._local_model_slot(timeout_seconds=1):
                entered.set()
                release.wait(timeout=2)

        with patch.object(
            llm_service, "_LOCAL_MODEL_SEMAPHORE", threading.BoundedSemaphore(1)
        ):
            first = threading.Thread(target=first_request)
            first.start()
            self.assertTrue(entered.wait(timeout=1))
            try:
                with self.assertRaises(ProviderExecutionError) as raised:
                    with llm_service._local_model_slot(timeout_seconds=0):
                        self.fail("second local request entered while the first held the slot")
                self.assertEqual(raised.exception.reason, "local_model_busy")
                self.assertEqual(raised.exception.resource_failure, "local_concurrency_limit")
            finally:
                release.set()
                first.join(timeout=2)
        self.assertFalse(first.is_alive())


if __name__ == "__main__":
    unittest.main()
