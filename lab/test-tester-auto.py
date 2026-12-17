#!/usr/bin/env python3
"""Offline regression tests. No real GPU, sudo, journal or sysfs access."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


def load(name):
    spec = spec_from_file_location(name, Path(__file__).with_name(name + ".py"))
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


check = load("tester-validate")
dell = load("tester-gf116-ddr3")
levels = {"03": (50, 135), "07": (202, 324), "0f": (590, 900)}


def step(level, mhz, kind="DDR3"):
    # The common execution log precedes the generator's own result.
    prefix = "auto" if kind == "GDDR5" else "built"
    lines = [f"LAB replay {prefix} step: executed, ret 0; memory; память теперь {mhz} МГц"]
    if kind == "DDR3":
        lines.append(f"LAB gen built step: memory at the target, {mhz * 1000} kHz on the PLL")
    elif kind == "GDDR5":
        lines.append(f"LAB g5 auto step: memory now {mhz * 1000} kHz on the PLL")
    lines.append(f"LAB gov: -> {level} (load), ret 0, режим теперь {level}")
    return "\n".join(lines) + "\n"


class General(unittest.TestCase):
    def test_ddr3(self):
        path = check.check_governor(levels, step("0f", 902), step("07", 324) + step("03", 135))
        flags = check.boot_options(path, {"lab_mem_gen": "1", "lab_gov_nv": "1"})
        self.assertIn("nouveau.lab_mem_gen=1", flags)
        self.assertNotIn("lab_mem_g5", flags)

    def test_two_levels(self):
        table = {k: levels[k] for k in ("07", "0f")}
        path = check.check_governor(table, step("0f", 902, "GDDR5"), step("07", 324, "GDDR5"))
        flags = check.boot_options(path, {"lab_mem_g5": "4", "lab_gov_nv": "0"})
        self.assertIn("nouveau.lab_mem_g5=4", flags)
        self.assertIn("nouveau.lab_gov_nv=0", flags)
        self.assertNotIn("lab_mem_gen", flags)

    def test_no_promotion_from_replay(self):
        with self.assertRaises(check.Incomplete):
            check.check_governor(levels, step("0f", 900, "missing"), step("03", 135))
        params = dict(lab_mem_gen="2", lab_mem_g5="2", lab_gov_nv="0",
                      lab_mem_replay="15", lab_mem_new="1")
        flags = check.boot_options("replay", params)
        self.assertNotIn("lab_mem_g5=4", flags)
        self.assertNotIn("lab_mem_gen=1", flags)

    def test_missing_idle_and_clock_mismatch(self):
        with self.assertRaises(check.Incomplete):
            check.check_governor(levels, step("0f", 902), "")
        with self.assertRaises(check.Fault):
            check.check_governor(levels, step("0f", 135), step("03", 135))
        with self.assertRaises(check.Fault):
            check.check_governor(levels, step("0f", 902).replace("теперь 0f", "теперь 07"), "")

    def test_all_manual_requests_and_both_clocks(self):
        tags = ["03", "07", "0f", "07", "03"] + ["0f", "03"] * 50
        samples = []
        for tag in tags + ["load"] * 4 + ["rest"] * 4:
            level = {"load": "0f", "rest": "03"}.get(tag, tag)
            core, mem = levels[level]
            samples.append(f"{tag} AC: core {core} MHz memory {mem} MHz")
        check.check_samples(levels, "\n".join(samples[:5]), "sweep")
        check.check_samples(levels, "\n".join(samples[:105]), "cycles")
        with self.assertRaises(check.Incomplete):
            check.check_samples(levels, "\n".join(samples[:5]), "cycles")
        check.check_samples(levels, "\n".join(samples))
        with self.assertRaises(check.Incomplete):
            check.check_samples(levels, "\n".join(samples[2:]))
        with self.assertRaises(check.Fault):
            check.check_samples(levels, "\n".join(samples).replace("core 590", "core 50", 1))


class Dell(unittest.TestCase):
    def test_only_a_clean_exit_keeps_the_governor(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(dell, "PARAM", Path(tmp)):
            setting = Path(tmp) / "lab_gov"

            def write(cmd, path, data):
                self.assertEqual((cmd, path), ("tee", setting))
                path.write_text(data)

            with patch.object(dell, "root", write):
                setting.write_text("0")
                with dell.manual_start(Path(tmp)):
                    dell.governor(2)
                self.assertEqual(dell.read(setting), "2")
                for error in (KeyboardInterrupt, dell.Incomplete, dell.Stop, OSError):
                    setting.write_text("0")
                    with self.assertRaises(error), dell.manual_start(Path(tmp)):
                        dell.governor(2)
                        raise error()
                    self.assertEqual(dell.read(setting), "0")


if __name__ == "__main__":
    unittest.main()
