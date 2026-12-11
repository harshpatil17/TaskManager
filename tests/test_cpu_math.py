import unittest

from taskmanager.domain.cpu_math import (
    CpuMath,
    parse_adb_top_output,
    parse_proc_pid_stat,
    parse_proc_stat,
)


class CpuMathTests(unittest.TestCase):
    def test_system_and_process_cpu_percentages(self) -> None:
        # delta_total = 1000, delta_idle = 400 -> busy = 600 -> 60%
        sys_cpu = CpuMath.system_cpu_percent(10_000, 5_000, 11_000, 5_400)
        self.assertAlmostEqual(60.0, sys_cpu, places=2)

        proc_cpu = CpuMath.process_cpu_percent(200, 450, 10_000, 11_000)
        self.assertAlmostEqual(25.0, proc_cpu, places=2)

    def test_proc_stat_and_pid_stat_parsers(self) -> None:
        s1 = parse_proc_stat("cpu  1000 100 300 8000 100 0 0 0")
        self.assertIsNotNone(s1)
        self.assertEqual(9500, s1.total)
        self.assertEqual(1400, s1.active)

        ticks = parse_proc_pid_stat(
            "2104 (Render Craft (3D)) S 1 2 3 0 -1 4194304 100 0 20 0 340 160 0 0 20"
        )
        self.assertEqual(500, ticks)

    def test_parse_adb_top_output(self) -> None:
        sample = """
        Tasks: 2 total, 1 running, 1 sleeping
        PID USER PR NI VIRT RES SHR S %CPU %MEM TIME+ ARGS
        2104 u0_a120 20 0 1.4G 320M 100M R 160.0 4.0 0:12.34 com.video.streambox
        101 system 20 0 1.0G 120M 50M S 16.0 1.5 1:02.11 system_server
        """
        procs = parse_adb_top_output(sample, core_count=8)
        self.assertEqual(2, len(procs))
        self.assertEqual("com.video.streambox", procs[0].process_name)
        self.assertAlmostEqual(20.0, procs[0].cpu_percent, places=1)
        self.assertAlmostEqual(320.0, procs[0].memory_mb, places=1)
        self.assertTrue(procs[1].is_protected)


if __name__ == "__main__":
    unittest.main()
