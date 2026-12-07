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


def mask(record: logging.LogRecord, message: str) -> None:
    """Mask a record that holds personal data, keeping its template and arguments where it
    can: some formatters read `record.args` themselves (uvicorn's access log unpacks its
    five arguments), so a record whose args became None breaks them. Arguments are masked
    one by one; only if the data is still visible after that (it sits in a non-string
    argument, or spans two of them) does the record become the masked text alone."""
    if isinstance(record.args, tuple) and isinstance(record.msg, str):
        msg = redact(record.msg)
        args = tuple(redact(a) if isinstance(a, str) else a for a in record.args)
        try:
            masked = msg % args if args else msg
        except (TypeError, ValueError):
            masked = None
        if masked is not None and redact(masked) == masked:
            record.msg, record.args = msg, args
            return
    record.msg, record.args = redact(message), None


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
        if redact(message) != message:
            mask(record, message)
        if record.exc_info and record.exc_info[1] is not None:
            record.exc_text = redact("".join(traceback.format_exception(*record.exc_info))
                                     .rstrip("\n"))
        return record

    logging.setLogRecordFactory(factory)
    _installed = True
