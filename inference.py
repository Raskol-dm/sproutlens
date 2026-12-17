"""Локальный профиль продукций SPARQL Update. Один субъект, один выход, ациклические зависимости."""

import re
from functools import lru_cache

from rdflib import OWL, RDF, Graph
from rdflib import Literal as L
from rdflib.plugins.sparql import prepareQuery, prepareUpdate

from frames import QUADRANTS
from network import B, X, group, key, label, name, new_id, setv

PREFIX = f"PREFIX ex: <{X}>\n"
WORD = r"[A-Za-z][A-Za-z0-9_]*"
VAR = rf"\?{WORD}"
NUMBER = r"-?\d+(?:\.\d+)?"
TERM = rf'(?:"[A-Za-z0-9_-]+"|true|false|{VAR}|{NUMBER})'


@lru_cache(maxsize=256)
def parse(core):
    # Белый список грамматики исключает внешние графы и произвольные обновления.
    m = re.fullmatch(
        rf'INSERT\s*\{{\s*\?x\s+ex:({WORD})\s+"([A-Za-z0-9_-]+)"\s*\.?\s*\}}\s*WHERE\s*\{{\s*\?x\s+a\s+ex:({WORD})\s*\.\s*(.*?)\s*\}}',
        core.strip(),
        re.S,
    )
    if not m:
        raise ValueError(
            'SPARQL: ожидается INSERT { ?x ex:слот "код" } WHERE { ?x a ex:Tray . … }'
        )
    slot, val, scope, rest = m.groups()
    atoms = []
    variables = set()
    while rest.startswith("?x"):
        t = re.match(rf"\?x\s+ex:({WORD})\s+({TERM})\s*\.\s*", rest)
        if not t:
            raise ValueError("SPARQL: проверьте тройку и точку в WHERE")
        k, v = t.groups()
        atoms.append((k, v))
        rest = rest[t.end() :]
        if v.startswith("?"):
            variables.add(v)
    while rest:
        t = re.match(
            rf"FILTER\s*\(\s*({VAR})\s*(>=|<=|!=|=|<|>)\s*({NUMBER}|{VAR})\s*\)\s*",
            rest,
        )
        if (
            not t
            or t[1] not in variables
            or (t[3].startswith("?") and t[3] not in variables)
        ):
            raise ValueError("SPARQL: проверьте FILTER и переменные")
        rest = rest[t.end() :]
    if not atoms:
        raise ValueError("Нужно хотя бы одно условие")
    query = prepareQuery(
        PREFIX + "SELECT DISTINCT ?x WHERE " + core.split("WHERE", 1)[1]
    )
    return slot, val, scope, atoms, query, prepareUpdate(PREFIX + core)


def catalogue(r, f, s):
    rules = []
    props = {key(u) for u in f.subjects(RDF.type, OWL.DatatypeProperty)}
    heads = {key(u) for u in r.subjects(RDF.type, OWL.DatatypeProperty)}
    for u in sorted(r.subjects(RDF.type, X.Rule)):
        d = {key(k): key(v) for k, v in r.predicate_objects(u)}
        d.update(id=key(u), label=name(r, u))
        k, v, q, atoms, _, _ = parse(d["core"])
        if group(s, B[d["source"]]) != "N":
            raise ValueError("Правило без источника " + key(u))
        if q != d["scope"] or (X[q], RDF.type, OWL.Class) not in f:
            raise ValueError("Q не совпадает с классом в WHERE")
        if d["precondition"] not in [a + " = " + b for a, b in atoms]:
            raise ValueError(
                "P должно быть одной из троек WHERE в форме imageOK = true"
            )
        missing = {a for a, _ in atoms} - props - heads
        if missing or k not in heads:
            raise ValueError(
                "Неизвестные свойства " + ", ".join(sorted(missing | ({k} - heads)))
            )
        if k == "action" and not r.value(X[v], X.message):
            raise ValueError("Нет текста действия " + v)
        if d["postAction"] != "log_event":
            raise ValueError("Неизвестная постпроцедура")
        d.update(slot=k, value=v, priority=int(d["priority"]), atoms=atoms)
        rules.append(d)
    dep = {k: set() for k in heads}
    for d in rules:
        dep[d["slot"]].update(a for a, b in d["atoms"] if a in heads)

    def level(k, stack):
        if k in stack:
            raise ValueError("Цикл зависимостей продукций " + k)
        return 1 + max([level(p, stack + [k]) for p in dep[k]] or [0])

    for d in rules:
        d["level"] = level(d["slot"], [])
        d["conflicts"] = [x["id"] for x in rules if x["slot"] == d["slot"] and x != d]
    return sorted(rules, key=lambda x: (x["level"], -x["priority"], x["id"]))


def save_rule(r, f, s, data):
    u = X[new_id(data["id"])]
    if ((u, None, None) in r and (u, RDF.type, X.Rule) not in r) or (
        u,
        None,
        None,
    ) in f:
        raise ValueError("Занятый ID")
    core = data["core"].strip()
    parse(core)
    if str(data.get("priority", "")) == "":
        raise ValueError("Укажите приоритет")
    r.add((u, RDF.type, X.Rule))
    label(r, u, data["label"])
    setv(
        r,
        u,
        core=core,
        priority=int(data["priority"]),
        source=B[data["source"]],
        scope=X[data["scope"]],
        precondition=data["precondition"].strip(),
        postAction=data["postAction"],
    )
    return next(x["conflicts"] for x in catalogue(r, f, s) if x["id"] == key(u))


def forward(base, r, rules):
    """На слое все предусловия неизменны. После каждого INSERT удаляем из повестки конкурирующие записи."""
    g = Graph()
    g += base
    delta = Graph()
    trace = []
    why = {}
    for depth in sorted({d["level"] for d in rules}):
        agenda = []
        for d in rules:
            if d["level"] != depth:
                continue
            query = parse(d["core"])[4]
            for u in sorted(row[0] for row in g.query(query)):
                agenda.append((d, u))
        while agenda:
            d, u = agenda.pop(0)
            p = X[d["slot"]]
            v = L(d["value"])
            rivals = [x["id"] for x, a in agenda if a == u and x["slot"] == d["slot"]]
            agenda = [(x, a) for x, a in agenda if a != u or x["slot"] != d["slot"]]
            g.update(parse(d["core"])[5], initBindings={"x": u})
            if (u, p, v) not in g:
                raise RuntimeError("INSERT не выполнен")
            delta.add((u, p, v))
            facts = {k: key(g.value(u, X[k])) for k, _ in d["atoms"]}
            if "rhMax" in facts:
                facts["rhFrom"] = key(g.value(u, X.rhFrom))
            if "uniformity" in facts:
                grid = g.value(u, X.gridFrom)
                if grid is not None:
                    facts["gridFrom"] = key(grid)
                    facts.update({k: key(g.value(grid, X[k])) for k in QUADRANTS})
            rec = dict(
                cycle=len(trace) + 1,
                level=depth,
                subject=key(u),
                rule=d["id"],
                priority=d["priority"],
                facts=facts,
                slot=key(p),
                value=str(v),
                rejected=rivals,
                post=d["postAction"],
                demon="IF-ADDED → повестка",
            )
            trace.append(rec)
            why[(u, p)] = rec
            proof = X["proof_" + key(u) + "_" + key(p)]
            delta.add((proof, RDF.type, RDF.Statement))
            delta.add((proof, RDF.subject, u))
            delta.add((proof, RDF.predicate, p))
            delta.add((proof, RDF.object, v))
            setv(delta, proof, byRule=X[d["id"]])
    return delta, trace, why


def backward(base, rules, subject, slot, value):
    """Рекурсивное доказательство на исходных фактах. Производные факты прямого прохода не читаются."""
    u = X[subject]
    g = Graph()
    g += base
    steps = []
    questions = []
    done = set()

    def prove(k, wanted, chain):
        if k not in done:
            candidates = sorted(
                [d for d in rules if d["slot"] == k],
                key=lambda d: (-d["priority"], d["id"]),
            )
            for d in candidates:
                if (u, RDF.type, X[d["scope"]]) not in g:
                    continue
                branch = chain + [d["id"]]
                steps.append(" → ".join(branch) + f" | {k} = " + d["value"])
                needs = []
                for a, b in d["atoms"]:
                    if not prove(a, b, branch):
                        needs.append(a)
                        break
                if needs:
                    continue
                if not list(g.query(parse(d["core"])[4], initBindings={"x": u})):
                    steps.append(d["id"] + " • FILTER не выполнен")
                    continue
                g.add((u, X[k], L(d["value"])))
                steps.append("Доказано " + k + " = " + d["value"] + " ← " + d["id"])
                break
            done.add(k)
        v = g.value(u, X[k])
        if v is None:
            if not any(d["slot"] == k for d in rules) and not any(
                q["slot"] == k for q in questions
            ):
                questions.append(
                    dict(
                        slot=k,
                        why=f"Цель {slot} = {value}. Проверка " + " → ".join(chain),
                    )
                )
            steps.append("Нет факта " + k)
            return False
        ok = wanted.startswith("?") or key(v) == wanted.strip('"')
        steps.append(f"{k} = {key(v)}" + (" ✓" if ok else " ≠ " + wanted))
        return ok

    result = prove(slot, value, [])
    return dict(
        proved=result, steps=steps, questions=questions, actual=key(g.value(u, X[slot]))
    )
