"""dev / qa / qp copies: find the environment in a resource name and suggest the names of the missing copies,
following the convention the project already uses (prefix or suffix, and the separator)."""
import re
from collections import Counter

ENVS = ("dev", "qa", "qp")
_TOK = re.compile(r"(?<![A-Za-z0-9])(dev|qa|qp)(?![A-Za-z0-9])", re.I)
MAXLEN = {"google_service_account": 30, "google_storage_bucket": 63, "google_sql_database_instance": 98,
          "google_pubsub_topic": 255, "google_pubsub_subscription": 255, "google_compute_firewall": 63,
          "google_compute_network": 63, "google_compute_subnetwork": 63, "google_container_cluster": 40}


def split_env(name):
    """('dev', 'pricing-{env}-api') for 'pricing-dev-api'; None if no environment word, or more than one different one."""
    ms = list(_TOK.finditer(name or ""))
    if not ms or len({m.group(1).lower() for m in ms}) != 1:
        return None
    out, last = [], 0
    for m in ms:
        out += [name[last:m.start()], "{ENV}" if m.group(1).isupper() else "{env}"]
        last = m.end()
    out.append(name[last:])
    return ms[0].group(1).lower(), "".join(out)


def fill(template, env):
    return template.replace("{env}", env).replace("{ENV}", env.upper())


def convention(names):
    """The project's most common placement: ('prefix'|'suffix', separator). Default ('suffix', '-')."""
    c = Counter()
    for n in names:
        s = split_env(n)
        if not s:
            continue
        t = s[1]
        m = re.match(r"\{(?:env|ENV)\}(.)", t)
        if m:
            c[("prefix", m.group(1))] += 1
            continue
        m = re.search(r"(.)\{(?:env|ENV)\}$", t)
        if m:
            c[("suffix", m.group(1))] += 1
    return c.most_common(1)[0][0] if c else ("suffix", "-")


def with_env(name, env, conv):
    s = split_env(name)
    if s:
        return fill(s[1], env)
    pos, sep = conv
    return env + sep + name if pos == "prefix" else name + sep + env


def suggestions(name, tf_type, existing, conv, only_missing=False):
    """One row per environment other than the name's own: {env, name, exists, warn}.
    `existing` = lower-case names that already exist (in GCP or Terraform) for this resource type."""
    own = (split_env(name) or (None,))[0]
    rows = []
    for env in ENVS:
        if env == own:
            continue
        cand = with_env(name, env, conv)
        limit = MAXLEN.get(tf_type)
        rows.append({"env": env, "name": cand, "exists": cand.lower() in existing,
                     "warn": ("%d characters, the limit is %d" % (len(cand), limit)) if limit and len(cand) > limit else ""})
    return [r for r in rows if not r["exists"]] if only_missing else rows
