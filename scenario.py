"""Состояние и снимки шагов каждого запуска остаются в именованном графе runs."""

import json
from uuid import uuid4

from rdflib import RDF
from rdflib import Literal as L

from frames import touch
from network import B, X, key, label, name, now, setv


def start(c, runs, tray, author):
    u = X["run_" + uuid4().hex[:10]]
    runs.add((u, RDF.type, X.Run))
    label(runs, u, "Обход " + key(tray))
    setv(
        runs,
        u,
        kind="run",
        concept=B.Monitor,
        scenario=X.Round,
        focus=tray,
        current=c.value(X.Round, X.firstScene),
        position=0,
    )
    setv(runs, X.session, active=u)
    touch(runs, u, author)


def route(c, runs, why):
    u = runs.value(X.session, X.active)
    if not u:
        return "", "", ""
    sc = runs.value(u, X.current)
    tray = runs.value(u, X.focus)
    if not sc:
        return "", "", ""
    rec = why.get((tray, X.action), {})
    for t in sorted(c.objects(sc, X.transition)):
        if key(c.value(t, X.whenAction)) == rec.get("value") or (
            not c.value(t, X.whenAction)
            and key(c.value(t, X.byRule)) == rec.get("rule")
        ):
            return key(sc), key(c.value(t, X.toScene)), rec["rule"]
    return (
        key(sc),
        key(c.value(sc, X.nextScene)),
        ("по умолчанию" if c.value(sc, X.nextScene) else "завершение"),
    )


def status(c, runs, why):
    u = runs.value(X.session, X.active)
    cur, nxt, rule = route(c, runs, why)
    return dict(
        id=key(u),
        tray=key(runs.value(u, X.focus)) if u else "",
        current=cur,
        next=nxt,
        rule=rule,
        log=[
            json.loads(str(v))
            for v in sorted(
                runs.objects(u, X.entry), key=lambda v: json.loads(str(v))["step"]
            )
        ]
        if u
        else [],
        slots={key(p): key(v) for p, v in runs.predicate_objects(u) if p != X.entry}
        if u
        else {},
    )


def advance(k, answer, author):
    data = status(k.c, k.runs, k.why)
    cur = data["current"]
    if not cur:
        raise ValueError("Сначала запустите сценарий")
    u = X[data["id"]]
    tray = X[data["tray"]]
    sc = X[cur]
    slot = key(k.c.value(sc, X.output))
    demon = []
    if slot == "answer":
        if not answer.strip():
            return False
        v = answer.strip()
    else:
        if k.f.value(X[slot], X.ifNeeded):
            k.need(tray, X[slot], author)
            demon.append("IF-NEEDED или кэш")
        v = (
            key(k.f.value(tray, X[slot]))
            or key(k.base.value(tray, X[slot]))
            or key(k.delta.value(tray, X[slot]))
        )
        if not v and slot in ("issue", "task"):
            v = k.why.get((tray, X.action), {}).get("rule", "")
        if not v:
            raise ValueError("Не заполнен слот " + slot + " у " + key(tray))
    if slot in ("imageOK", "action"):
        demon.append("IF-ADDED → вывод")
    step = len(data["log"]) + 1
    row = dict(
        step=step,
        scene=cur,
        title=name(k.c, sc),
        slot=slot,
        value=v,
        rule=data["rule"],
        next=data["next"],
        demons=demon,
        basis=k.why.get((tray, X.action), {}).get("rule", ""),
        time=now(),
    )
    k.runs.add((u, X.entry, L(json.dumps(row, ensure_ascii=False))))
    setv(k.runs, u, position=step, **{slot: v})
    k.runs.remove((u, X.current, None))
    if data["next"]:
        setv(k.runs, u, current=X[data["next"]])
    else:
        setv(k.runs, u, finished=now())
    touch(k.runs, u, author)
    return True
