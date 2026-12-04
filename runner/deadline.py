"""Trusted evaluator entry point that also stops execution if Runner exits."""

# The frozen images include GNU timeout. The shim runs before artifact input is
# read, so time spent waiting for Docker to start reduces the child's allowance.
WATCHDOG = """\
import os
import sys
import time

remaining = float(sys.argv[1]) - time.time()
if remaining <= 0:
    sys.exit(124)
os.execvp("timeout", ["timeout", "--foreground", "--signal=KILL",
                     "%.9fs" % remaining, "python", "-IBu", *sys.argv[2:]])
"""
