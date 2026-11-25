"""Optional running commentary of a scan: every command it runs, how long it took and (when it failed) the end of its error output.
Off unless DRIFT_TRACE=1 (the web page's scan sets it, so its dialog can show the commands); a plain command line scan stays as quiet as before."""
import os, subprocess, sys, time


def on():
    return os.environ.get("DRIFT_TRACE") == "1"


def say(line):
    if on():
        print(line, flush=True)


def run(cmd, **kw):
    """subprocess.run that reports itself when tracing is on."""
    if not on():
        return subprocess.run(cmd, **kw)
    cwd = kw.get("cwd")
    say("$ %s%s" % (" ".join(str(c) for c in cmd)[:400], ("   (in %s)" % os.path.basename(str(cwd).rstrip("/"))) if cwd else ""))
    t = time.time()
    try:
        r = subprocess.run(cmd, **kw)
    except Exception as e:
        say("  -> could not run: %s" % str(e)[:200]); raise
    say("  -> exit %s in %.0fs" % (r.returncode, time.time() - t))
    if r.returncode not in (0, 2) and isinstance(getattr(r, "stderr", None), str):
        tail = [l for l in r.stderr.strip().splitlines() if l.strip()][-6:]
        for l in tail: say("     " + l[:240])
    return r
