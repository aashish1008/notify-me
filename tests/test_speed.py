import os
import time
from tests import test_end_to_end


class SpeedTest(test_end_to_end.PluginCase):
    def test_hook_speed(self):
        limit = 0.5 if os.environ.get("CI") else 0.15
        self.send("UserPromptSubmit")
        times = []
        for _ in range(20):
            start = time.perf_counter()
            self.send("PreToolUse")
            times.append(time.perf_counter() - start)
        self.send("SessionEnd")
        self.assertLess(max(times), limit, times)
