"""Bounded speech look-ahead: synthesize while the previous sentence plays."""
from contextlib import contextmanager
from queue import Empty, Full, Queue
from threading import Event, Thread


@contextmanager
def prefetched_sentences(source, cancelled):
    queue = Queue(maxsize=2)
    stopped = Event()

    def put(kind, value=None):
        while not stopped.is_set() and not cancelled.is_set():
            try:
                queue.put((kind, value), timeout=.05)
                return True
            except Full:
                pass
        return False

    def produce():
        try:
            for chunk in source:
                if not put('audio', chunk):
                    return
        except Exception as error:
            put('error', error)
        finally:
            put('end')

    def consume():
        while not cancelled.is_set():
            try:
                kind, value = queue.get(timeout=.05)
            except Empty:
                continue
            if kind == 'end':
                return
            if kind == 'error':
                raise value
            yield value

    thread = Thread(target=produce, name='help-synthesis', daemon=True)
    thread.start()
    try:
        yield consume()
    finally:
        stopped.set()
        # Short help sentences bound in-progress synthesis. Join before the
        # cancellation reply uses the same voice/phonemizer again.
        thread.join(timeout=10)
        if thread.is_alive():
            raise RuntimeError('Help synthesis did not stop')


def confirmation_question(proposal):
    # This voice gives the short final question a clear rising contour. Keep
    # it a separate sentence so arbitrary frequencies/models do not change it.
    return proposal.rstrip(' .?!') + '. Is that correct?'
