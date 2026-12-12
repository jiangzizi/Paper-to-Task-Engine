"""Retry transient failures on read-only CF operations."""
import re
import subprocess
import time

BALANCE_RETRY_SECONDS = 600
BALANCE_ERROR = re.compile(r"(?:\b402\s+Payment Required|\b(?:HTTP(?:/\d(?:\.\d)?)?|status(?: code)?)\s*[:=]?\s*402\b|\bInsufficient Balance\b)", re.I)

TRANSIENT = re.compile(
    r"RemoteProtocolError|IncompleteRead|connection (?:closed|reset|refused|aborted)|"
    r"timed out|ssh tunnel failed|temporarily unavailable|(?:HTTP|status)\s+(?:429|502|503|504)\b", re.I)


def cf_read(operation, command, **kwargs):
    retries = 0
    while True:
        try:
            return operation(command, stderr=subprocess.PIPE, **kwargs)
        except subprocess.CalledProcessError as exc:
            detail = (exc.stderr or b"").decode(errors="replace")
            if BALANCE_ERROR.search(detail):
                print(f"CF {command[1]} returned HTTP 402. Retrying in {BALANCE_RETRY_SECONDS}s.", flush=True)
                time.sleep(BALANCE_RETRY_SECONDS)
                continue
            if retries == 3 or not TRANSIENT.search(detail):
                if detail:
                    print(detail.rstrip(), flush=True)
                raise
            retries += 1
            delay = 2 ** retries
            print(f"CF {command[1]} connection interrupted. Retrying in {delay}s.", flush=True)
            time.sleep(delay)
