"""Typed exception hierarchy. Core code raises these; only the CLI maps them to exit codes."""

from __future__ import annotations


class AethensError(Exception):
    """Base class for every error Aethens raises on purpose."""


# --- task loading -----------------------------------------------------------------------------


class TaskLoadError(AethensError):
    """A task directory could not be loaded or validated."""


class MissingFileError(TaskLoadError):
    """A file or directory the task format requires does not exist."""


class SchemaError(TaskLoadError):
    """Data does not match its schema (task.yaml, label sidecar, or a serialized model)."""


class DuplicateIdError(TaskLoadError):
    """Two tasks, or two candidates in one task, share an id."""


class UnsafePathError(TaskLoadError):
    """A path is absolute or uses '..' to leave the task directory."""


class SymlinkEscapeError(TaskLoadError):
    """A symlink inside the task directory points outside it."""


class OversizedFileError(TaskLoadError):
    """A file in the task directory is larger than the allowed limit."""


# --- running ----------------------------------------------------------------------------------


class RunnerError(AethensError):
    """The runner could not execute a verifier (as opposed to the verifier failing)."""


class DockerUnavailableError(RunnerError):
    """The docker CLI or daemon is not available."""


class ContainerStartError(RunnerError):
    """Docker could not create or start the container (for example a missing image)."""


class RunCancelledError(RunnerError):
    """A run was stopped, or not started, because the audit is being interrupted."""


class UnsafeLocalNotAllowedError(RunnerError):
    """Local (non-container) execution was requested without the explicit opt-in."""


# --- checks -----------------------------------------------------------------------------------


class CheckError(AethensError):
    """A check could not run (for example the gold solution has no Python files to mutate)."""


class AuditConfigError(AethensError):
    """Audit settings are invalid (for example ``jobs`` < 1, or a docker cache with no image id)."""


class CacheError(AethensError):
    """The result cache could not be read or written, or an image fingerprint was unusable."""


class UncacheableTaskError(CacheError):
    """The task holds more than the cache hashes. It is audited without the cache."""


# --- importers --------------------------------------------------------------------------------


class ImporterError(AethensError):
    """A benchmark record could not be converted into an aethens-task/v1 directory."""


class FieldMapError(ImporterError):
    """A SWE-style field map is missing a field, names the wrong source field, or is invalid."""
