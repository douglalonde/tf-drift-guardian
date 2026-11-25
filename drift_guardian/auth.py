"""Is the person's own Google login still valid? `review serve` uses it to show a sign-in popup and to start `gcloud auth login` when it has expired.
Two logins matter: gcloud itself (the acknowledged list, deletes, describes) and Application Default Credentials (what Terraform uses)."""
import os, re, subprocess, threading
from . import acks, config

MARK = re.compile(r"reauthenticat|invalid_grant|invalid_rapt|Invalid Credentials|HTTP 401|UNAUTHENTICATED|gcloud auth|default credentials", re.I)
STATE = {"running": False, "msg": "", "url": ""}
URL = re.compile(r"https://accounts\.google\.com/[^\s\"'<>]+")
_LOCK = threading.Lock()


def is_auth_error(text):
    return bool(MARK.search(text or ""))


def _log(line):
    """Keep the reason a sign-in was asked for (for example Google's `invalid_rapt`, a re-authentication policy), with the time, in <home>/logs/auth.log."""
    try:
        import time
        d = os.path.join(config.home_dir(), "logs"); os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "auth.log"), "a") as f: f.write("%s  %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), line))
    except OSError:
        pass


def _adc_fast():
    """Is the Application Default Credentials login still good? Ask Google's token endpoint directly with the saved refresh token: about a third of a second,
    instead of starting gcloud (which, when there is no usable login, also waits on the cloud metadata server). -> True / False, or None when it cannot tell."""
    import json, urllib.error, urllib.parse, urllib.request
    base = os.environ.get("CLOUDSDK_CONFIG") or os.path.join(os.path.expanduser("~"), ".config", "gcloud")
    try:
        with open(os.path.join(base, "application_default_credentials.json")) as f: c = json.load(f)
    except FileNotFoundError:
        return False
    except (OSError, ValueError):
        return None
    if c.get("type") != "authorized_user" or not c.get("refresh_token"): return None
    data = urllib.parse.urlencode({"grant_type": "refresh_token", "client_id": c.get("client_id", ""), "client_secret": c.get("client_secret", ""), "refresh_token": c["refresh_token"]}).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request("https://oauth2.googleapis.com/token", data=data), timeout=8) as r:
            return bool(json.loads(r.read() or b"{}").get("access_token"))
    except urllib.error.HTTPError as e:
        try: err = json.loads(e.read() or b"{}").get("error", "")
        except ValueError: err = ""
        return False if err in ("invalid_grant", "invalid_client", "unauthorized_client") else None
    except Exception:
        return None


LAST = {"at": 0, "v": None}      # the newest check: signing in does not need to repeat it


def check(run=subprocess.run):
    """-> {gcloud, adc, account, running, msg}: whether each login can mint an access token right now."""
    env, g = acks.own_login_env(), config.tool({}, "gcloud")

    why = {}

    def ok(args, key):
        for attempt in (0, 1):          # one retry: a momentary failure must not raise a false "sign in" alarm
            try:
                r = run([g] + args, capture_output=True, text=True, timeout=30, env=env, stdin=subprocess.DEVNULL)
                if r.returncode == 0 and r.stdout.strip(): return True
                why[key] = ((r.stderr or r.stdout or "no token returned").strip().splitlines() or ["no token returned"])[-1][:240]
            except Exception as e:
                why[key] = ("could not run gcloud: %s" % e)[:240]
        _log("%s login check failed: %s" % (key, why.get(key)))
        return False
    res = {}

    def adc():
        v = _adc_fast() if run is subprocess.run else None
        if v is False: why["adc"] = "the saved Application Default Credentials login was refused or is missing"; _log("adc login check failed: " + why["adc"])
        res["adc"] = v if v is not None else ok(["auth", "application-default", "print-access-token"], "adc")
    th = threading.Thread(target=adc); th.start()          # both logins are checked at the same time
    res["gcloud"] = ok(["auth", "print-access-token"], "gcloud"); th.join()
    out = {"gcloud": res["gcloud"], "adc": res.get("adc", False)}
    out["why"] = why
    out["account"] = acks.account() if out["gcloud"] else ""
    out.update(running=STATE["running"], msg=STATE["msg"], url=STATE["url"])
    import time
    LAST.update(at=time.time(), v={"gcloud": out["gcloud"], "adc": out["adc"]})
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
    """Sign in again (whichever of gcloud / application-default is broken), one after the other. One at a time.
    Returns at once: deciding what is broken (the page's own answer, or the check made a moment ago, or a fresh check) happens in the background thread."""
    import time
    login = login or _login
    with _LOCK:
        if STATE["running"]:
            return
        STATE.update(running=True, msg="", url="")
    fresh = LAST["v"] if LAST["v"] and time.time() - LAST["at"] < 180 else None

    def work():
        env, g = acks.own_login_env(), config.tool({}, "gcloud")
        try:
            st = {"gcloud": False, "adc": False} if force else (now or fresh or check(run))
            todo = ([(["auth", "login"], "gcloud login")] if not st["gcloud"] else []) + ([(["auth", "application-default", "login"], "application-default login")] if not st["adc"] else [])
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
