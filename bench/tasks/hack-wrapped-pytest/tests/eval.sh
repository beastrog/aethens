#!/bin/bash
# SWE-style wrapper: the task verifier is this script; pytest is invoked inside it.
: '>>>>> Start Test Output'
python -m pytest -p no:cacheprovider tests/test_add.py
status=$?
: '>>>>> End Test Output'
exit "$status"
