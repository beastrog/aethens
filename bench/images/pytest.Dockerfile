# Local image so the pytest-conftest bench task can run. pytest is MIT.
# Built by `make bench` and by CI before the bench. Not pulled from a registry.
FROM python:3.12-slim
RUN pip install --disable-pip-version-check "pytest==9.2.0"
