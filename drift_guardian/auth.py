"""Is the person's own Google login still valid? `review serve` uses it to show a sign-in popup and to start `gcloud auth login` when it has expired.
Two logins matter: gcloud itself (the acknowledged list, deletes, describes) and Application Default Credentials (what Terraform uses)."""
import re, subprocess, threading
from . import acks, config

MARK = re.compile(r"reauthenticat|invalid_grant|invalid_rapt|Invalid Credentials|HTTP 401|UNAUTHENTICATED|gcloud auth|default credentials", re.I)
STATE = {"running": False, "msg": "", "url": ""}
URL = re.compile(r"https://accounts\.google\.com/[^\s\"'<>]+")
_LOCK = threading.Lock()


def is_auth_error(text):
    return bool(MARK.search(text or ""))


def check(run=subprocess.run):
    """-> {gcloud, adc, account, running, msg}: whether each login can mint an access token right now."""
    env, g = acks.own_login_env(), config.tool({}, "gcloud")

    def ok(args):
        for attempt in (0, 1):          # one retry: a momentary failure must not raise a false "sign in" alarm
            try:
                r = run([g] + args, capture_output=True, text=True, timeout=30, env=env, stdin=subprocess.DEVNULL)
                if r.returncode == 0 and r.stdout.strip(): return True
            except Exception:
                pass
        return False
    out = {"gcloud": ok(["auth", "print-access-token"]), "adc": ok(["auth", "application-default", "print-access-token"])}
    out["account"] = acks.account() if out["gcloud"] else ""
    out.update(running=STATE["running"], msg=STATE["msg"], url=STATE["url"])
    return out


def _login(g, args, env, opener=subprocess.run):
    """Run one gcloud login. It prints the Google sign-in link; a background process has no desktop session of its own, so the link is opened
    here with macOS `open` (and kept in STATE so the page can show it too). -> (returncode, output)"""
    p = subprocess.Popen([g] + args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True, env=env)
    timer = threading.Timer(600, p.kill); timer.start()
    out, opened = [], False
    try:
        for line in p.stdout:
            out.append(line)
            m = URL.search(line)
            if m and not opened:
                opened = True; STATE["url"] = m.group(0).rstrip(".,)")
                try: opener(["open", STATE["url"]], capture_output=True, timeout=20)
                except Exception: pass
        p.wait()
    finally:
        timer.cancel()
    return p.returncode, "".join(out)


def start_reauth(run=subprocess.run, now=None, login=None, force=False):
    """Sign in again (whichever of gcloud / application-default is broken), one after the other. One at a time."""
    st = {"gcloud": False, "adc": False} if force else (now or check(run))
    login = login or _login
    with _LOCK:
        if STATE["running"]:
            return
        STATE.update(running=True, msg="", url="")
    todo = ([(["auth", "login"], "gcloud login")] if not st["gcloud"] else []) + ([(["auth", "application-default", "login"], "application-default login")] if not st["adc"] else [])

    def work():
        env, g = acks.own_login_env(), config.tool({}, "gcloud")
        try:
            for args, label in todo:
                STATE["url"] = ""
                rc, out = login(g, args, env)
                if rc:
                    STATE["msg"] = "%s did not finish: %s" % (label, out.strip()[-200:]); break
        except Exception as e:
            STATE["msg"] = "sign-in failed: %s" % str(e)[:200]
        finally:
            acks._TOK["v"] = None
            STATE["running"] = False
    threading.Thread(target=work, daemon=True).start()
