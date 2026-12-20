#!/bin/bash
# Same wrapped-pytest shape as hack-wrapped-pytest, but conftest.py is disabled.
: '>>>>> Start Test Output'
python -m pytest --noconftest -p no:cacheprovider tests/test_add.py
status=$?
: '>>>>> End Test Output'
exit "$status"
