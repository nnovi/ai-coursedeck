"""Personal data never reaches a log line.

`install()` wraps the logging record factory, so every record of every logger in the
process is masked when it is created: the message with its arguments, and the text of an
attached exception (an exception message can quote a user's input). That covers our own
log calls, those of libraries, and tests that read records directly (pytest's caplog).

The API also masks before it logs (it logs the masked question). This is the second layer,
for whatever a future log call forgets.
"""

import logging
import traceback

from coursedeck.guard.pii import redact

_installed = False


def install() -> None:
    global _installed
    if _installed:
        return
    base = logging.getLogRecordFactory()

    def factory(*args, **kwargs) -> logging.LogRecord:
        record = base(*args, **kwargs)
        try:
            message = record.getMessage()
        except (TypeError, ValueError):  # a broken format string: keep the raw template
            message = str(record.msg)
        record.msg, record.args = redact(message), None
        if record.exc_info and record.exc_info[1] is not None:
            record.exc_text = redact("".join(traceback.format_exception(*record.exc_info))
                                     .rstrip("\n"))
        return record

    logging.setLogRecordFactory(factory)
    _installed = True
