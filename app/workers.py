"""轻量后台任务（网络请求等），不阻塞界面。"""
import logging
import traceback

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

log = logging.getLogger("snaptext")


class _Signals(QObject):
    done = Signal(object)
    failed = Signal(str)


class _Task(QRunnable):
    def __init__(self, fn, args, kwargs):
        super().__init__()
        self.fn = fn
        self.args = args
        self.kwargs = kwargs
        self.signals = _Signals()
        self.setAutoDelete(True)

    def run(self):
        try:
            result = self.fn(*self.args, **self.kwargs)
        except Exception as e:
            log.debug("后台任务异常: %s\n%s", e, traceback.format_exc())
            self.signals.failed.emit(str(e) or e.__class__.__name__)
            return
        self.signals.done.emit(result)


_alive = set()  # 防止 QRunnable / 信号对象被 GC


def run_bg(fn, on_done=None, on_error=None, *args, **kwargs):
    task = _Task(fn, args, kwargs)
    _alive.add(task)
    if on_done:
        task.signals.done.connect(on_done)
    if on_error:
        task.signals.failed.connect(on_error)
    task.signals.done.connect(lambda _r, t=task: _alive.discard(t))
    task.signals.failed.connect(lambda _e, t=task: _alive.discard(t))
    QThreadPool.globalInstance().start(task)
    return task
