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
        """Store the callable and the arguments to invoke it with."""
        super().__init__()
        self._job = job
        self._args = args
        self._kwargs = kwargs

    def run(self) -> None:
        """Run the job, emitting ``finished`` with its result or ``failed``."""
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
        """Start with no running threads."""
        self._threads: List[tuple] = []

    def start(self, job, on_done, on_error, on_log=None, *args, **kwargs) -> None:
        """Run *job* on a worker thread, wiring up the done/error/log callbacks.

        Parameters
        ----------
        job : callable
            The work to run off the UI thread.
        on_done : callable
            Called with the job's result on success.
        on_error : callable
            Called with the error message string on failure.
        on_log : callable, optional
            Called with progress lines, if the job emits any.
        *args, **kwargs
            Forwarded to *job*.
        """
        thread = QThread()
        worker = Worker(job, *args, **kwargs)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)

        def cleanup() -> None:
            """Stop the thread and drop our references to it."""
            thread.quit()
            thread.wait()
            if (thread, worker) in self._threads:
                self._threads.remove((thread, worker))

        def on_finished(result) -> None:
            """Clean up, then forward the result to *on_done*."""
            cleanup()
            on_done(result)

        def on_failed(message) -> None:
            """Clean up, then forward the error to *on_error*."""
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
        """Whether any worker thread is currently running."""
        return bool(self._threads)
