"""Background workers.

Scanning 59 shot folders and querying Notion both take long enough to freeze
the window, and applying a plan can take much longer, so everything that
touches disk, network or Adobe runs on a QThread and reports back by signal.
"""

from __future__ import annotations

from typing import Callable, List

from PySide6.QtCore import QObject, QThread, Signal


class Worker(QObject):
    """Runs one callable off the UI thread."""

    finished = Signal(object)
    failed = Signal(str)
    logged = Signal(str)

    def __init__(self, job: Callable[..., object], *args, **kwargs):
        super().__init__()
        self._job = job
        self._args = args
        self._kwargs = kwargs

    def run(self) -> None:
        try:
            result = self._job(*self._args, **self._kwargs)
        except Exception as exc:  # noqa: BLE001 - shown to the user verbatim
            self.failed.emit(str(exc))
            return
        self.finished.emit(result)


class WorkerRunner:
    """Keeps a worker and its thread alive for the duration of the job.

    Without holding these references Qt garbage-collects the thread mid-run
    and the app dies with 'QThread: Destroyed while thread is still running'.
    """

    def __init__(self) -> None:
        self._threads: List[tuple] = []

    def start(self, job, on_done, on_error, on_log=None, *args, **kwargs) -> None:
        thread = QThread()
        worker = Worker(job, *args, **kwargs)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)

        def cleanup() -> None:
            thread.quit()
            thread.wait()
            if (thread, worker) in self._threads:
                self._threads.remove((thread, worker))

        def on_finished(result) -> None:
            cleanup()
            on_done(result)

        def on_failed(message) -> None:
            cleanup()
            on_error(message)

        worker.finished.connect(on_finished)
        worker.failed.connect(on_failed)
        if on_log is not None:
            worker.logged.connect(on_log)
        self._threads.append((thread, worker))
        thread.start()

    @property
    def busy(self) -> bool:
        return bool(self._threads)
