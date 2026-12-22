"""Unit tests for aethens.tb2convert (no Docker, no network)."""

from __future__ import annotations

import bz2
import gzip
import io
import json
import lzma
import tarfile
from pathlib import Path
from types import ModuleType

import pytest

import aethens.tb2convert as tb2convert


def _load() -> ModuleType:
    return tb2convert


TEMPLATE = """#!/bin/bash

# Install curl
apt-get update
apt-get install -y curl

# Install uv
curl -LsSf https://astral.sh/uv/0.9.5/install.sh | sh

source $HOME/.local/bin/env

# Check if we're in a valid working directory
if [ "$PWD" = "/" ]; then
    echo "Error: No working directory set. Please set a WORKDIR in your Dockerfile."
    exit 1
fi

uvx \\
  -p 3.13 \\
  -w pytest==8.4.1 \\
  -w numpy==2.3.0 \\
  -w pytest-json-ctrf==0.3.5 \\
  pytest --ctrf /logs/verifier/ctrf.json /tests/test_outputs.py -v -rA


if [ $? -eq 0 ]; then
  echo 1 > /logs/verifier/reward.txt
else
  echo 0 > /logs/verifier/reward.txt
fi
"""


def test_parses_standard_template() -> None:
    mod = _load()
    deps, args = mod.parse_test_sh(TEMPLATE)
    assert deps == ["pytest==8.4.1", "numpy==2.3.0", "pytest-json-ctrf==0.3.5"]
    assert args == ["/tests/test_outputs.py", "-v", "-rA"]  # --ctrf and its path dropped


def test_rejects_extra_commands() -> None:
    mod = _load()
    text = TEMPLATE.replace("uvx \\", "cp /tests/test.py /app/test.py\nuvx \\")
    with pytest.raises(mod.Skip, match="non-template"):
        mod.parse_test_sh(text)


def test_rejects_other_python_and_missing_pytest() -> None:
    mod = _load()
    with pytest.raises(mod.Skip, match=r"3\.13"):
        mod.parse_test_sh(TEMPLATE.replace("-p 3.13", "-p 3.12"))
    with pytest.raises(mod.Skip, match="no uvx pytest"):
        mod.parse_test_sh("#!/bin/bash\napt-get update\n")


def test_dockerfile_keeps_isolation_out_of_scope() -> None:
    # The derived image only adds test deps and path symlinks; it must not set USER or volumes
    # that would change how the unchanged Aethens runner starts the container.
    mod = _load()
    df = mod.DOCKERFILE
    assert "ln -s /work /app" in df
    assert "VOLUME" not in df
    assert df.count("USER") == 1  # only `USER root` for the build steps; runner sets --user


def _tar_bytes(*entries: tuple[str, bytes | None, str]) -> bytes:
    """Build an in-memory tar. Each entry is (name, content, kind) with kind in file/dir/sym/lnk."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        for name, content, kind in entries:
            info = tarfile.TarInfo(name=name)
            if kind == "dir":
                info.type = tarfile.DIRTYPE
                info.mode = 0o755
                tf.addfile(info)
            elif kind == "sym":
                info.type = tarfile.SYMTYPE
                info.linkname = (content or b"").decode()
                tf.addfile(info)
            elif kind == "lnk":
                info.type = tarfile.LNKTYPE
                info.linkname = (content or b"").decode()
                tf.addfile(info)
            elif kind == "fifo":
                info.type = tarfile.FIFOTYPE
                tf.addfile(info)
            else:
                data = content or b""
                info.size = len(data)
                info.mode = 0o644
                tf.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def test_dest_for_app_member_accepts_safe_paths_and_rejects_escapes(tmp_path: Path) -> None:
    # Called directly so the manual checker runs on every Python version (no filter='data' branch).
    mod = _load()
    dest = tmp_path / "dest"
    dest.mkdir()
    assert mod._dest_for_app_member("app/foo.txt", dest) == dest.resolve() / "foo.txt"
    assert mod._dest_for_app_member("app/sub/dir/file", dest) == dest.resolve() / "sub/dir/file"
    assert mod._dest_for_app_member("app", dest) is None
    assert mod._dest_for_app_member("other/file", dest) is None
    with pytest.raises(mod.Skip, match="escape"):
        mod._dest_for_app_member("app/../evil.txt", dest)
    with pytest.raises(mod.Skip, match="escape"):
        mod._dest_for_app_member("app/foo/../../../evil.txt", dest)
    with pytest.raises(mod.Skip, match="escape"):
        mod._dest_for_app_member("other/../evil.txt", dest)
    with pytest.raises(mod.Skip, match="absolute"):
        mod._dest_for_app_member("/app/foo.txt", dest)
    with pytest.raises(mod.Skip, match="absolute"):
        mod._dest_for_app_member("/etc/passwd", dest)


def test_extract_app_writes_files_under_dest(tmp_path: Path) -> None:
    mod = _load()
    dest = tmp_path / "dest"
    payload = b"hello"
    data = _tar_bytes(
        ("app", None, "dir"),
        ("app/hello.txt", payload, "file"),
        ("app/sub", None, "dir"),
        ("app/sub/nested.txt", b"nested", "file"),
        ("not-app/ignored.txt", b"nope", "file"),
    )
    mod._extract_app(data, dest)
    assert (dest / "hello.txt").read_bytes() == payload
    assert (dest / "sub" / "nested.txt").read_bytes() == b"nested"
    assert not (dest / "not-app").exists()
    assert not (dest / "ignored.txt").exists()


def test_extract_app_rejects_malicious_tar_path_escape(tmp_path: Path) -> None:
    mod = _load()
    dest = tmp_path / "dest"
    outside = tmp_path / "evil.txt"
    payload = b"pwned"
    data = _tar_bytes(("app/../evil.txt", payload, "file"))
    with pytest.raises(mod.Skip, match="escape"):
        mod._extract_app(data, dest)
    assert not outside.exists()
    assert list(dest.rglob("*")) == [] if dest.exists() else True


def test_extract_app_rejects_links_and_special_files(tmp_path: Path) -> None:
    mod = _load()
    dest = tmp_path / "dest"
    with pytest.raises(mod.Skip, match="link"):
        mod._extract_app(_tar_bytes(("app/link", b"../outside", "sym")), dest)
    with pytest.raises(mod.Skip, match="link"):
        mod._extract_app(_tar_bytes(("app/hard", b"app/hello.txt", "lnk")), dest)
    with pytest.raises(mod.Skip, match="special file"):
        mod._extract_app(_tar_bytes(("app/fifo", None, "fifo")), dest)
    assert not (dest / "link").exists()
    assert not (dest / "hard").exists()
    assert not (dest / "fifo").exists()


def test_extract_app_rejects_compressed_tar(tmp_path: Path) -> None:
    mod = _load()
    plain = _tar_bytes(("app/hello.txt", b"hello", "file"))
    compressed = (
        gzip.compress(plain),
        bz2.compress(plain),
        lzma.compress(plain),  # xz
        lzma.compress(plain, format=lzma.FORMAT_ALONE),  # legacy .lzma
    )
    for data in compressed:
        dest = tmp_path / f"dest-{len(data)}"
        with pytest.raises(mod.Skip, match="not a plain tar"):
            mod._extract_app(data, dest)
        assert not dest.exists()


def test_extract_app_caps_total_extracted_size(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mod = _load()
    monkeypatch.setattr(mod, "MAX_EXTRACTED_BYTES", 10)
    dest = tmp_path / "dest"
    # Exactly at the cap is fine.
    mod._extract_app(_tar_bytes(("app/a", b"12345", "file"), ("app/b", b"67890", "file")), dest)
    assert (dest / "b").read_bytes() == b"67890"
    over = tmp_path / "over"
    with pytest.raises(mod.Skip, match="total extracted-size cap"):
        mod._extract_app(
            _tar_bytes(("app/a", b"12345", "file"), ("app/b", b"678901", "file")), over
        )
    assert not over.exists()  # rejected from the headers, before anything is written


def test_extract_app_size_cap_ignores_members_outside_app(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mod = _load()
    monkeypatch.setattr(mod, "MAX_EXTRACTED_BYTES", 10)
    dest = tmp_path / "dest"
    mod._extract_app(
        _tar_bytes(("other/big", b"x" * 100, "file"), ("app/a", b"1234567890", "file")), dest
    )
    assert (dest / "a").read_bytes() == b"1234567890"
    assert not (dest / "big").exists()


@pytest.mark.parametrize("first", ["app/hello.txt", "]", "]xxx", "BZhfoo"])
def test_extract_app_accepts_plain_tar_starting_with_signature_bytes(
    tmp_path: Path, first: str
) -> None:
    """A valid plain tar is never taken for a compressed stream, even when its first member
    name starts with bytes that look like a compression signature (e.g. legacy lzma's
    ``]\x00\x00``)."""
    mod = _load()
    entries = [(first, b"first", "file")]
    if first != "app/hello.txt":
        entries.append(("app/hello.txt", b"hello", "file"))
    data = _tar_bytes(*entries)
    if first == "]":
        assert data.startswith(b"]\x00\x00")
    dest = tmp_path / "dest"
    mod._extract_app(data, dest)
    assert (dest / "hello.txt").read_bytes() == (b"first" if first == "app/hello.txt" else b"hello")


def test_convert_tree_records_malformed_plain_tar_as_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A malformed or corrupt plain tar is an `error`, as on main; only compressed or over-cap
    archives are `skipped`."""
    mod = _load()
    plain = _tar_bytes(("app/hello.txt", b"hello", "file"))
    bad = {
        "garbage": b"not a tar" * 100,
        "truncated": plain[:200],
        "empty": b"",
    }

    tb2 = tmp_path / "tb2"
    for name in bad:
        (tb2 / name).mkdir(parents=True)
        (tb2 / name / "task.toml").write_text("", encoding="utf-8")

    def fake_convert(task_dir: Path, out: Path, docker: object) -> dict[str, object]:
        mod._extract_app(bad[task_dir.name], out / task_dir.name / "starter")
        return {}

    monkeypatch.setattr(mod, "convert", fake_convert)
    out = tmp_path / "out"
    log = mod.convert_tree(tb2, out)
    for name in bad:
        assert log[name]["status"] == "error", log[name]
        assert log[name]["reason"].startswith("ReadError:"), log[name]
    written = json.loads((out / "conversion.json").read_text(encoding="utf-8"))
    assert {e["status"] for e in written.values()} == {"error"}


def test_copy_under_rejects_symlink_escape(tmp_path: Path) -> None:
    mod = _load()
    root = tmp_path / "task"
    (root / "tests").mkdir(parents=True)
    outside = tmp_path / "secret.txt"
    outside.write_text("secret\n", encoding="utf-8")
    (root / "instruction.md").symlink_to(outside)
    dest = tmp_path / "out"
    with pytest.raises(mod.Skip, match="leaves the task"):
        mod._copy_under(root / "instruction.md", dest / "statement.md", root)
    assert not (dest / "statement.md").exists()


def test_copy_under_allows_internal_symlink(tmp_path: Path) -> None:
    mod = _load()
    root = tmp_path / "task"
    (root / "tests").mkdir(parents=True)
    (root / "tests" / "real.py").write_text("ok\n", encoding="utf-8")
    (root / "tests" / "link.py").symlink_to("real.py")
    dest = tmp_path / "out" / "tests"
    mod._copy_under(root / "tests", dest, root)
    assert (dest / "link.py").read_text(encoding="utf-8") == "ok\n"
