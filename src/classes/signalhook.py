"""
SignalHook is to allow the logging functions
to also be sent to the PySide UI
"""
import logging

from log import log


class SignalHook(logging.StreamHandler):
    """
    SignalHook is to allow the logging functions
    to also be sent to the PySide UI
    """
    signal = None

    def __init__(self, stream=None, signal=None):
        self.signal = signal
        super().__init__(stream)

    def emit(self, record: log.LogRecord):
        """
            emit: extend the StreamHandler.emit() 
            to also send the signal to the PySide UI

            :param record: a log record
            :type loging.LogRecord
        """
        if self.signal is not None:
            if record.levelno >= logging.ERROR:
                color = "red"
            elif record.levelno >= logging.WARNING:
                color = "yellow"
            else:
                color = "lightgreen"
            prefix = "" if record.levelno == logging.INFO else f"{record.levelname} "
            self.signal.emit(f'<div style="white-space: pre;"><span style="color: {color};">{prefix}</span>{record.message}</div>')
