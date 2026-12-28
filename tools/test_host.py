"""Offline tests using only built-in Python modules and synthetic fixtures."""
from pathlib import Path
import unittest


def main():
    tools = Path(__file__).resolve().parent
    suite = unittest.TestSuite()
    for pattern in ('test_decode*.py', 'test_lab2c_reference.py', 'test_check_lab2c_layout.py'):
        suite.addTests(unittest.TestLoader().discover(str(tools), pattern=pattern))
    return 0 if unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful() else 1


if __name__ == '__main__':
    raise SystemExit(main())
