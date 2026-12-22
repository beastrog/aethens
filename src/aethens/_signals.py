"""Let cleanup finish when SIGINT, SIGTERM or SIGHUP arrives in the middle of it."""

from __future__ import annotations

import contextlib
import signal
import sys
import threading
import time
import types
from collections.abc import Callable, Iterator

STOP_SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
# A signal this long after the first one is delivered at once: cleanup is stuck (for example a
# Docker daemon that stopped answering), and the user must be able to leave.
HOLD_S = 30.0


@contextlib.contextmanager
def hold_signals(on_signal: Callable[[], object] | None = None) -> Iterator[None]:
    """Delay the stop signals until the block ends, then deliver the first one.

    ``on_signal`` is called as soon as one arrives, for example to cut short what the block waits
    for. If an interrupt is already unwinding the stack, repeated signals add nothing and are
    dropped. Only the main thread receives signals, so on another thread this does nothing.
    Ignored signals (``nohup``) stay ignored.
    """
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    unwinding = _is_interrupt(sys.exc_info()[1])
    since = time.monotonic() if unwinding else None
    held: list[int] = []
    previous: dict[int, Callable[[int, types.FrameType | None], object] | int] = {}

    def hold(signum: int, frame: types.FrameType | None) -> None:
        nonlocal since
        now = time.monotonic()
        if since is None:
            since = now
        if now - since < HOLD_S:
            held.append(signum)
            if on_signal is not None:
                on_signal()
            return
        handler = previous[signum]
        if callable(handler):
            handler(signum, frame)
        else:
            signal.signal(signum, handler)
            signal.raise_signal(signum)

    for signum in STOP_SIGNALS:
        handler = signal.getsignal(signum)
        if handler is not None and handler != signal.SIG_IGN:
            previous[signum] = handler
            signal.signal(signum, hold)
    try:
        yield
    except BaseException as exc:
        unwinding = unwinding or _is_interrupt(exc)
        raise
    finally:
        for number, handler in previous.items():
            signal.signal(number, handler)
        if held and not unwinding:
            signal.raise_signal(held[0])


def _is_interrupt(exc: BaseException | None) -> bool:
    """KeyboardInterrupt and the CLI's own stop exception are not ``Exception``."""
    return exc is not None and not isinstance(exc, Exception)
