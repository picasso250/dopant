"""Fast host-only checks for the Linux VM exit-code and poweroff protocol."""

import contextlib
import importlib.util
import io
import tempfile
import unittest
from pathlib import Path

RUN = Path(__file__).with_name("run.py")
spec = importlib.util.spec_from_file_location("qi_linux_vm_runner", RUN)
assert spec and spec.loader
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


class VMResultProtocolTests(unittest.TestCase):
    def setUp(self):
        self.token = "specific-run-token"
        self.work = tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.logfile = Path(self.work.name) / "serial.log"

    def read(self, log, host_returncode=0):
        return runner.parse_guest_status(log.encode(), self.token, host_returncode, self.logfile)

    def test_valid_success(self):
        self.assertEqual(self.read("QI_VM_RESULT:specific-run-token:0\nreboot: Power down\n"), 0)

    def test_real_nonzero_exit_is_preserved(self):
        self.assertEqual(self.read("QI_VM_RESULT:specific-run-token:7\nreboot: Power down\n"), 7)

    def test_wrong_tag_cannot_fake_success(self):
        with self.assertRaisesRegex(runner.VMError, "one tagged guest exit code"):
            self.read("QI_VM_RESULT:other-run:0\nreboot: Power down\n")

    def test_duplicate_tag_is_rejected(self):
        with self.assertRaises(runner.VMError):
            self.read("QI_VM_RESULT:specific-run-token:0\n" * 2 + "reboot: Power down\n")

    def test_vm_crash_rejected_even_with_success_marker(self):
        with self.assertRaisesRegex(runner.VMError, "kernel panicked"):
            self.read("QI_VM_RESULT:specific-run-token:0\nKernel panic\n")

    def test_failed_shutdown_rejected(self):
        with self.assertRaisesRegex(runner.VMError, "poweroff syscall failed"):
            self.read("QI_VM_RESULT:specific-run-token:0\n"
                      "QI_VM_POWER_OFF_FAILED:specific-run-token:-1\n"
                      "reboot: Power down\n")

    def test_absent_poweroff_rejected(self):
        with self.assertRaisesRegex(runner.VMError, "No clean Linux poweroff"):
            self.read("QI_VM_RESULT:specific-run-token:0\n")

    def test_qemu_host_failure_rejected(self):
        with self.assertRaisesRegex(runner.VMError, "QEMU exited with status 2"):
            self.read("QI_VM_RESULT:specific-run-token:0\nreboot: Power down\n", 2)


class BatchProtocolTests(unittest.TestCase):
    def setUp(self):
        self.token = "batch-token"
        self.work = tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.folder = Path(self.work.name)
        self.cases = [
            ("alpha", self.folder / "alpha.dp", b"ALPHA_OK"),
            ("beta", self.folder / "beta.dp", b"BETA_OK"),
        ]

    def checked(self, *args):
        # Silence expected PASS messages in host-only protocol unit tests.
        with contextlib.redirect_stdout(io.StringIO()):
            return runner.check_batch_cases(*args)

    def make_log(self, alpha_status=0, beta_status=0, beta_output="BETA_OK"):
        newline = chr(10)
        return (newline.join([
            "QI_VM_CASE_START:batch-token:alpha",
            "ALPHA_OK",
            f"QI_VM_CASE_END:batch-token:alpha:{alpha_status}",
            "QI_VM_CASE_START:batch-token:beta",
            beta_output,
            f"QI_VM_CASE_END:batch-token:beta:{beta_status}",
        ]) + newline).encode()

    def test_generated_runner_preserves_separate_executables(self):
        source = runner.batch_runner_source(self.cases, self.token)
        self.assertIn('os.run_unchecked("/alpha")', source)
        self.assertIn('os.run_unchecked("/beta")', source)
        self.assertIn("if failed != 0 { exit(1) }", source)

    def test_success_and_independent_case_logs(self):
        self.assertEqual(self.checked(self.make_log(), self.token,
                                                  self.cases, self.folder), [])
        alpha = (self.folder / "linux-vm-alpha.log").read_text()
        beta = (self.folder / "linux-vm-beta.log").read_text()
        self.assertIn("ALPHA_OK", alpha)
        self.assertNotIn("BETA_OK", alpha)
        self.assertIn("BETA_OK", beta)
        self.assertNotIn("ALPHA_OK", beta)

    def test_nonzero_case_is_detected(self):
        failures = self.checked(self.make_log(beta_status=7), self.token,
                                            self.cases, self.folder)
        self.assertEqual(len(failures), 1)
        self.assertIn("beta (exit=7", failures[0])

    def test_wrong_case_output_is_not_accepted(self):
        failures = self.checked(self.make_log(beta_output="ALPHA_OK"),
                                            self.token, self.cases, self.folder)
        self.assertEqual(len(failures), 1)
        self.assertIn("beta", failures[0])

    def test_missing_case_is_rejected(self):
        only_alpha = self.make_log().split(b"QI_VM_CASE_START:batch-token:beta")[0]
        with self.assertRaisesRegex(runner.VMError, "exactly one start and end"):
            self.checked(only_alpha, self.token, self.cases, self.folder)

    def test_duplicate_case_is_rejected(self):
        log = self.make_log() + self.make_log()
        with self.assertRaisesRegex(runner.VMError, "exactly one start and end"):
            self.checked(log, self.token, self.cases, self.folder)

    def test_out_of_order_cases_are_rejected(self):
        log = self.make_log()
        first, second = log.split(b"QI_VM_CASE_START:batch-token:beta")
        with self.assertRaisesRegex(runner.VMError, "wrong case order"):
            self.checked(b"QI_VM_CASE_START:batch-token:beta" + second + first,
                                     self.token, self.cases, self.folder)


if __name__ == "__main__":
    unittest.main()
