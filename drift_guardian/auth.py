"""Is the person's own Google login still valid? `review serve` uses it to show a sign-in popup and to start `gcloud auth login` when it has expired.
Two logins matter: gcloud itself (the acknowledged list, deletes, describes) and Application Default Credentials (what Terraform uses)."""
import os, re, subprocess, threading
from . import acks, config

MARK = re.compile(r"reauthenticat|invalid_grant|invalid_rapt|Invalid Credentials|HTTP 401|UNAUTHENTICATED|gcloud auth|default credentials", re.I)
# what gcloud says when the login itself is gone or refused (as opposed to a timeout or a network problem, which says nothing about the login)
LOGIN_GONE = re.compile(MARK.pattern + r"|active account|authenticated account|not currently have|credentials.*(expired|revoked|invalid)", re.I)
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


_CHK = threading.Lock()


def status():
    """What the page's /auth poll gets. While a sign-in is in progress, answer from the last check at once (no gcloud started every 2 seconds); otherwise a check, reusing an all-good one up to 60 s old."""
    if STATE["running"]:
        return dict(LAST.get("full") or {"gcloud": False, "adc": False, "why": {}, "unsure": [], "account": ""}, running=True, msg=STATE["msg"], url=STATE["url"])
    return check(max_age=60)


def check(run=subprocess.run, max_age=0):
    """-> {gcloud, adc, account, running, msg, unsure}: whether each login can mint an access token right now.
    A login only counts as BROKEN when gcloud or Google says so. A timeout, a missing gcloud or a network problem says nothing about the login, so it is reported as fine
    (and listed under "unsure") instead of raising a sign-in popup. One check runs at a time; max_age (seconds) reuses a recent all-good answer."""
    import time
    def cached(age):
        c = LAST.get("full")
        if c and c["gcloud"] and c["adc"] and time.time() - LAST["at"] < age and not STATE["running"]:
            return dict(c, running=STATE["running"], msg=STATE["msg"], url=STATE["url"])
    if run is subprocess.run and max_age and cached(max_age): return cached(max_age)
    with _CHK:
        if run is subprocess.run and cached(max(max_age, 3)): return cached(max(max_age, 3))      # another request just did it
        return _check(run)


def _check(run):
    env, g = acks.own_login_env(), config.tool({}, "gcloud")

    why, unsure = {}, []

    def ok(args, key):
        for attempt in (0, 1):
            try:
                r = run([g] + args, capture_output=True, text=True, timeout=20, env=env, stdin=subprocess.DEVNULL)
                if r.returncode == 0 and r.stdout.strip(): return True
                msg = ((r.stderr or r.stdout or "no token returned").strip().splitlines() or ["no token returned"])
                why[key] = " ".join(msg[-3:])[:240]
                if LOGIN_GONE.search(" ".join(msg)):
                    _log("%s login check failed: %s" % (key, why[key])); return False        # the login really is gone: no point retrying
            except subprocess.TimeoutExpired:
                why[key] = "gcloud did not answer within 20 seconds"; break                 # the machine or the network is slow: not a login problem
            except Exception as e:
                why[key] = ("could not run gcloud: %s" % e)[:240]; break
        _log("%s login check could not tell (treated as signed in, no popup): %s" % (key, why.get(key))); unsure.append(key)
        return True
    res = {}

    def adc():
        v = _adc_fast() if run is subprocess.run else None
        if v is False: why["adc"] = "the saved Application Default Credentials login was refused or is missing"; _log("adc login check failed: " + why["adc"])
        res["adc"] = v if v is not None else ok(["auth", "application-default", "print-access-token"], "adc")
    th = threading.Thread(target=adc); th.start()          # both logins are checked at the same time
    res["gcloud"] = ok(["auth", "print-access-token"], "gcloud"); th.join()
    out = {"gcloud": res["gcloud"], "adc": res.get("adc", False)}
    out["why"] = why; out["unsure"] = unsure
    out["account"] = acks.account() if out["gcloud"] else ""
    out.update(running=STATE["running"], msg=STATE["msg"], url=STATE["url"])
    import time
    LAST.update(at=time.time(), v={"gcloud": out["gcloud"], "adc": out["adc"]}, full=dict(out))
    return out


def _login(g, args, env, open_real=True, opener=subprocess.run):
    """Run one gcloud login. It prints the Google sign-in link, which is kept in STATE (the holding page that is already open navigates to it). Only when no
    holding page could be opened (open_real) is the link opened here with macOS `open`, and gcloud may open its own tab; otherwise gcloud is told not to. -> (returncode, output)"""
    if not open_real: env = dict(env, BROWSER="/usr/bin/true")      # the holding page opens the link; gcloud must not open a second tab
    p = subprocess.Popen([g] + args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True, env=env)
    timer = threading.Timer(600, p.kill); timer.start()
    out, opened = [], False
    try:
        for line in p.stdout:
            out.append(line)
            m = URL.search(line)
            if m and not opened:
                opened = True; STATE["url"] = m.group(0).rstrip(".,)")
                if open_real:
                    try: opener(["open", STATE["url"]], capture_output=True, timeout=20)
                    except Exception: pass
        p.wait()
    finally:
        timer.cancel()
    return p.returncode, "".join(out)


HOLDING = r"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Google sign-in</title><meta name="viewport" content="width=device-width,initial-scale=1">
<style>:root{color-scheme:dark light}body{font:16px system-ui,-apple-system,sans-serif;display:flex;min-height:100vh;align-items:center;justify-content:center;margin:0;background:#12161d;color:#e6e9ef}
@media(prefers-color-scheme:light){body{background:#f6f7f9;color:#1c2330}}.b{text-align:center;max-width:420px;padding:16px}.s{display:inline-block;width:22px;height:22px;border:3px solid #7a869a;border-top-color:#7cb0ff;border-radius:50%;animation:r .8s linear infinite}@keyframes r{to{transform:rotate(360deg)}}</style></head>
<body><div class="b"><div class="s" id="s"></div><p id="m">Opening the Google sign-in page...</p></div>
<script>const T=new URLSearchParams(location.search).get('t')||'';let n=0;
const tick=async()=>{try{const j=await (await fetch('/signin/state?t='+encodeURIComponent(T))).json();
 if(j.url){location.replace(j.url);return}
 if(!j.running&&++n>3){document.getElementById('s').style.display='none';document.getElementById('m').textContent=j.msg||'No sign-in is waiting. You can close this tab.';return}}catch(e){}setTimeout(tick,300)};tick()</script></body></html>"""


def open_holding(url, opener=subprocess.run):
    """Open the local "signing in..." page in the browser at once; it navigates to Google's page as soon as gcloud has produced the link. -> True when it was opened."""
    try:
        return opener(["open", url], capture_output=True, timeout=10).returncode == 0
    except Exception:
        return False


def start_reauth(run=subprocess.run, now=None, login=None, force=False, holding=None, opener=subprocess.run):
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
                shown = bool(holding) and open_holding(holding, opener)       # the browser tab opens now, not when gcloud has started
                rc, out = login(g, args, env, not shown)
                if rc:
                    STATE["msg"] = "%s did not finish: %s" % (label, out.strip()[-200:]); break
        except Exception as e:
            STATE["msg"] = "sign-in failed: %s" % str(e)[:200]
        finally:
            acks._TOK["v"] = None; LAST["at"] = 0
            STATE["running"] = False
    threading.Thread(target=work, daemon=True).start()
