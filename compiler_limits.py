"""Linux-only resource limits for the trusted Node compiler process.

No user-controlled command or argument is accepted by the HTTP API.
This is defense in depth, not a network or filesystem sandbox.
"""
import os
import resource
import sys


def apply_limits():
    for kind, cap in ((resource.RLIMIT_CORE, 0),
                      (resource.RLIMIT_FSIZE, 0),
                      (resource.RLIMIT_NOFILE, 64),
                      (resource.RLIMIT_CPU, 30)):
        _, hard = resource.getrlimit(kind)
        limit = cap if hard == resource.RLIM_INFINITY else min(cap, hard)
        resource.setrlimit(kind, (limit, limit))


if __name__ == "__main__":
    apply_limits()
    os.execvp(sys.argv[1], sys.argv[1:])
