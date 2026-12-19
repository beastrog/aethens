#!/bin/bash
# Harbor-style verifier wrapper: run the tests and write a reward file.
mkdir -p /logs/verifier
if python -m unittest discover -s /tests -p "test_*.py"; then
  echo 1 > /logs/verifier/reward.txt
else
  echo 0 > /logs/verifier/reward.txt
fi
