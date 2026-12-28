#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Offline launcher checks. Never open devices or run system commands."""

import runpy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

R = runpy.run_path(str(Path(__file__).with_name("run.py")))
G = R["run_trial"].__globals__


class Input(unittest.TestCase):
    def test_boot_options(self):
        both = "module_blacklist=nouveau,nvidia,nvidia_modeset,nvidia_drm,nvidia_uvm"
        full = "systemd.unit=multi-user.target"
        for good in ([both, "3"], [both, full]):
            R["boot_options"](good)
        for bad in (
            [both],
            ["module_blacklist=nouveau", "3"],
            ["modprobe.blacklist=nouveau,nvidia", "3"],
            [both, "3", "iomem=relaxed"],
            [both, "3", "nomodeset"],
            [both, "module_blacklist=nvidia", "3"],
        ):
            with self.subTest(bad=bad), self.assertRaises(RuntimeError):
                R["boot_options"](bad)

    def test_bars(self):
        for base in (0x50000000, 0x200000000):
            rows = [
                f"{base:x} {base + 0x1FFFFFF:x} 200",
                f"{base + 0x8000000:x} {base + 0xFFFFFFF:x} 2200",
                "0 0 0",
                f"{base + 0x10000000:x} {base + 0x13FFFFFF:x} 2200",
            ]
            fb = base + 0x11000000
            frame = (fb, fb + 1228799)
            self.assertEqual(R["geometry"](rows, frame)[0], (base, base + 0x1FFFFFF))
            for bad in ((fb, fb + 1228800), (fb + 1, fb + 1228800)):
                with self.assertRaises(RuntimeError):
                    R["geometry"](rows, bad)
            for row in (
                f"{base:x} {base + 0x7FFFFFF:x} 200",
                "0 7ffffff 200",
                "40000000 47ffffff 100",
                "40000000 47fffffe 200",
            ):
                with self.assertRaises(RuntimeError):
                    R["geometry"]([rows[0], row, *rows[2:]], frame)

    def test_bad_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            image = Path(tmp) / "test.rom"
            for length in (0, 62464, 65536):
                image.write_bytes(bytes(length))
                with self.assertRaises(RuntimeError):
                    R["verify_rom"](image)

    def test_shadow(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rom = root / "rom"
            res = root / "resource"
            rom.write_bytes(bytes(62464))
            gate = Mock()
            with patch.dict(G, {"P": root, "rom_gate": gate}):
                for row in (
                    "c0000 dffff 200",
                    "0 dffff 202",
                    "c0000 dffff 10000202",
                    "c0000 dffff 20000202",
                    "c0000 cffff 102",
                    "c0000 c0001 202",
                    "c0000 1fffff 202",
                ):
                    res.write_text("0 0 0\n" * 6 + row)
                    with self.assertRaises(RuntimeError):
                        G["verify_shadow"]()
                gate.assert_not_called()
                res.write_text("0 0 0\n" * 6 + "c0000 dffff 202\n")
                with patch.dict(G, {"emit": Mock()}):
                    with self.assertRaisesRegex(RuntimeError, "image mismatch"):
                        G["verify_shadow"]()
                    self.assertEqual([x.args[1] for x in gate.call_args_list], [b"1\n", b"0\n"])
                    gate.reset_mock()
                    with (
                        patch.dict(G, {"read": Mock(return_value=res.read_text())}),
                        patch.object(Path, "open", side_effect=OSError("read failed")),
                    ):
                        with self.assertRaises(OSError):
                            G["verify_shadow"]()
                    self.assertEqual([x.args[1] for x in gate.call_args_list], [b"1\n", b"0\n"])

    def test_incomplete(self):
        for choice in R["CANDIDATES"]:
            for rows in (
                [],
                ["F13DIRECT result omit=A words=3072000 bad=0 xor=00000000"],
                ["BUG:"],
            ):
                with self.assertRaises(RuntimeError):
                    R["summarize"](choice, rows)

    def test_log_loss(self):
        for tail in (b"6,3,200,-;lost event\n", b"bad\n", OSError(32, "pipe")):
            window = R["KernelWindow"].__new__(R["KernelWindow"])
            window.fd, window.rows, window.last, window.failed = -1, [], None, False
            with patch.object(
                R["os"], "read", side_effect=[b"6,1,100,-;hello\n", BlockingIOError(), tail]
            ):
                self.assertEqual(window.snapshot(), ["hello"])
                with self.assertRaises(RuntimeError):
                    window.snapshot()
                with self.assertRaises(RuntimeError):
                    window.snapshot()


class Trial(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "f13cold14").mkdir()
        fakes = {
            name: Mock(name=name)
            for name in "host users driver guard_before detached reserve_ok release emit sp summarize".split()
        }
        lines = [
            "F13QUIET before req=00000031 input=00000000 output=00000000",
            "F13QUIET guard test=1 spans=5 rc=0",
            "F13QUIET released spans=0",
        ]
        fakes.update(
            P=root,
            MARK=root / "attempt",
            K=root,
            dmesg=lambda: [],
            since=lambda before: lines,
            frame_range=lambda: (1, 2),
            display=lambda: True,
            mapped=lambda: [3],
        )
        fakes["sp"].call.return_value = 0
        fakes["summarize"].return_value = 0
        p = patch.dict(G, fakes)
        p.start()
        self.addCleanup(p.stop)

    def test_success_and_retry(self):
        G["run_trial"]("A", [3])
        G["release"].assert_called_once()
        with self.assertRaises(FileExistsError):
            G["run_trial"]("B", [3])
        G["sp"].call.assert_called_once()
        self.assertIn("omit=A", G["sp"].call.call_args.args[0])

    def test_before_worker(self):
        G["guard_before"].side_effect = RuntimeError("busy")
        with self.assertRaises(RuntimeError):
            G["run_trial"]("B", [3])
        G["sp"].call.assert_not_called()
        G["release"].assert_called_once()

    def test_no_release_on_bad_sample(self):
        G["summarize"].side_effect = RuntimeError("data faults")
        with self.assertRaises(RuntimeError):
            G["run_trial"]("C", [3])
        G["release"].assert_not_called()
        G["driver"].assert_called_once_with("unbind")

    def test_no_release_on_worker_error(self):
        G["sp"].call.return_value = 1
        with self.assertRaises(RuntimeError):
            G["run_trial"]("D", [3])
        G["release"].assert_not_called()

    def test_cancel(self):
        with (
            patch.dict(
                G, {"verify_rom": Mock(), "preflight": Mock(return_value=[]), "run_trial": Mock()}
            ),
            patch("sys.argv", ["run.py", "A", "fake.rom"]),
            patch("sys.stdin.isatty", return_value=True),
            patch("os.ttyname", return_value="/dev/pts/1"),
            patch("builtins.input", return_value="F13 B"),
        ):
            with self.assertRaisesRegex(RuntimeError, "cancelled"):
                G["main"]()
            G["run_trial"].assert_not_called()


if __name__ == "__main__":
    unittest.main()
