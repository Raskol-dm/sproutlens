"""Одна локальная сессия. Атомарный снимок TriG включает знания, прогоны, вывод и аудит."""

import json
from pathlib import Path
from uuid import uuid4

from rdflib import OWL, RDF, RDFS, Dataset, Graph, URIRef
from rdflib import Literal as L
from rdflib.plugins.sparql import prepareQuery
from rdflib.plugins.sparql.parserutils import CompValue

import frames as fr
import inference as inf
import scenario as sc
from network import (
    B,
    X,
    audit,
    card,
    edges,
    group,
    key,
    link,
    name,
    node,
    now,
    relations,
    search,
    setv,
)

ROOT = Path(__file__).parent
NAMES = [
    "semantic",
    "frames",
    "shapes",
    "rules",
    "scenes",
    "runs",
    "materialized",
    "derived",
    "history",
]


def ident(k):
    return URIRef("urn:sprout:" + k)


def line(a, p, b):
    return " · ".join(map(key, (a, p, b)))


def readable(t):
    return [line(*v) for v in sorted(t)]


def check_query(obj):
    if isinstance(obj, CompValue) and obj.name in {
        "ServiceGraphPattern",
        "DatasetClause",
    }:
        raise ValueError("Только локальные данные")
    if isinstance(obj, dict):
        for v in obj.values():
            check_query(v)
    if isinstance(obj, (list, tuple)):
        for v in obj:
            check_query(v)


def rule_template():
    """Шаблон для ручного ввода и воспроизводимого опыта, вне исходных 22 правил."""
    g = Graph().parse(ROOT / "kb" / "experiment.ttl", format="turtle")
    rule = g.value(predicate=RDF.type, object=X.Rule)
    return dict(id=key(rule), **{
        key(k): key(v) for k, v in g.predicate_objects(rule) if k != RDF.type
    })


class Knowledge:
    def __init__(self, path=None):
        self.path = Path(path or ROOT / "state" / "knowledge.trig")
        self.load()

    def load(self):
        self.ds = Dataset()
        for a, b in [("ex", X), ("b", B)]:
            self.ds.bind(a, b)
        if self.path.exists():
            self.ds.parse(self.path, format="trig")
        (
            self.s,
            self.f,
            self.h,
            self.r,
            self.c,
            self.runs,
            self.mat,
            self.out,
            self.hist,
        ) = [self.ds.graph(ident(k)) for k in NAMES]
        if not self.path.exists():
            for k in NAMES[:5]:
                self.ds.graph(ident(k)).parse(
                    ROOT / "kb" / (k + ".ttl"), format="turtle"
                )
        self.last = json.loads(str(self.hist.value(X.session, X.latest) or "{}"))
        self.refresh()
        if not self.path.exists():
            self.save()

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        self.ds.serialize(destination=tmp, format="trig")
        tmp.replace(self.path)

    def refresh(self):
        self.rules = inf.catalogue(self.r, self.f, self.s)
        mat = fr.materialize(self.f, self.h, self.s)
        self.mat.remove((None, None, None))
        self.mat += mat
        self.base = self.f + self.mat
        self.delta, self.trace, self.why = inf.forward(self.base, self.r, self.rules)
        self.out.remove((None, None, None))
        self.out += self.delta

    def need(self, u, p, author):
        if self.f.value(u, p) is not None:
            return
        proc = key(self.f.value(p, X.ifNeeded))
        if proc != "coverage_percent" or u not in fr.by(self.f, "instance"):
            raise ValueError("Процедура не найдена")
        fr.coverage_percent(self.f, u)
        fr.touch(self.f, u, author)
        self.events.append("IF-NEEDED → " + proc + " = " + key(self.f.value(u, p)))

    def discrepancies(self):
        seen = set()
        problems = []
        for g in [self.f, self.c, self.runs]:
            for u in g.subjects(X.kind):
                b = g.value(u, X.concept)
                if not b or not group(self.s, b):
                    problems.append("Фрейм без понятия " + key(u))
                else:
                    seen.add(b)
        for u in self.r.subjects(RDF.type, X.Rule):
            src = self.r.value(u, X.source)
            if not src or group(self.s, src) != "N":
                problems.append("Нет регламента " + key(u))
            else:
                seen.add(src)
        for b in sorted(self.s.subjects(X.group)):
            if group(self.s, b) in "RIFMN" and b not in seen:
                problems.append("Нет соответствия " + key(b))
        for a, p, b in edges(self.s):
            if (
                p in ["ako", "isa"]
                and self.f.value(X[a], X.kind)
                and (X[a], RDFS.subClassOf if p == "ako" else RDF.type, X[b])
                not in self.f
            ):
                problems.append("Расхождение AKO " + a)
        return problems

    def references(self, i):
        refs = []
        for g, u in [
            (self.s, B[i]),
            (self.f, X[i]),
            (self.runs, X[i]),
            (self.r, X[i]),
            (self.r, B[i]),
            (self.c, B[i]),
        ]:
            refs.extend(fr.references(g, u))
        refs.extend(fr.references(self.mat, X[i]))
        for a in self.trace:
            if a["subject"] == i or i in (a["facts"].get("rhFrom"), a["facts"].get("gridFrom")):
                refs.append((a["subject"], a["rule"], a["slot"]))
        return [" · ".join(t) for t in sorted(set(refs))]

    def delete(self, i, confirmed):
        u = X[i]
        if not self.f.value(u, X.kind) and not group(self.s, B[i]):
            raise ValueError("Не найдено")
        refs = self.references(i)
        if refs and not confirmed:
            raise ValueError(
                "IF-REMOVED • выберите каскад или отмену: " + ", ".join(refs)
            )
        doomed = {u}
        while True:
            before = len(doomed)
            for v in list(doomed):
                if (
                    (None, X.source, B[key(v)]) in self.r
                    or (None, X.concept, B[key(v)]) in self.c
                    or (None, X.scope, v) in self.r
                ):
                    raise ValueError("Сначала отвяжите правила или сцены")
                for a, p in self.f.subject_predicates(v):
                    if p in [RDFS.subClassOf, RDF.type] or (
                        self.f.value(p, X.onRemoved) == L("references")
                        and a in fr.by(self.f, "instance")
                        and fr.schema(self.f, self.h, a)[key(p)]["required"]
                    ):
                        doomed.add(a)
                for run in self.runs.subjects(X.focus, v):
                    doomed.add(run)
            if len(doomed) == before:
                break
        for v in doomed:
            for g, a in [(self.f, v), (self.s, B[key(v)]), (self.runs, v)]:
                g.remove((a, None, None))
                g.remove((None, None, a))
        self.events.append(
            "IF-REMOVED → "
            + ", ".join(sorted(map(key, doomed)))
            + " • зависимостей "
            + str(len(refs))
        )

    def snapshot(self):
        return {
            k: set(self.ds.graph(ident(k)))
            for k in ["semantic", "frames", "rules", "runs", "materialized"]
        }

    def conclusions(self):
        return {
            line(u, p, L(t["value"])) + " ← " + t["rule"]
            for (u, p), t in self.why.items()
        }

    def write(self, d):
        try:
            return self.change(d)
        except Exception:
            self.load()
            raise

    def change(self, d):
        op = d["op"]
        author = d.get("author", "").strip() or "Оператор"
        i = d.get("id", "")
        before = self.snapshot()
        old = self.conclusions()
        route0 = sc.route(self.c, self.runs, self.why)
        self.events = []
        conflicts = []
        s, f, h = self.s, self.f, self.h
        fields = d.get("fields", {})
        if op in ("class", "instance", "node", "rule"):
            if (
                (X[i], None, None) in self.c
                or (X[i], None, None) in self.runs
                or (op != "rule" and (X[i], None, None) in self.r)
            ):
                raise ValueError("Занятый ID")
        if op == "node":
            node(s, i, d["label"], d["group"], d["definition"])
            link(s, B[i], B[d["rel"]], B[d["target"]])
            if d["rel"] == "isa" and d.get("create"):
                raise ValueError("Создайте экземпляр на экране «Фреймы»")
            if d.get("create"):
                fr.new_class(
                    f, h, s, i, d["target"] if d["rel"] == "ako" else "", author
                )
        elif op == "edge":
            link(s, B[i], B[d["rel"]], B[d["target"]])
            if d["rel"] in ("ako", "isa") and f.value(X[i], X.kind):
                if d["rel"] == "isa" or X[d["target"]] not in fr.classes(f):
                    raise ValueError("Для экземпляров используйте форму класса")
                f.add((X[i], RDFS.subClassOf, X[d["target"]]))
                fr.touch(f, X[i], author)
        elif op == "class":
            par = d.get("parent", "")
            if not group(s, B[i]):
                node(s, i, d["label"], group(s, B[par]), d["definition"])
            else:
                par = key(s.value(B[i], B.ako)) or par
            fr.new_class(f, h, s, i, par, author, d.get("child", ""), fields)
        elif op == "instance":
            fr.instance(f, h, s, i, d["label"], d["parent"], fields, author)
        elif op == "edit":
            if not f.value(X[i], X.kind):
                raise ValueError("Фрейм не найден")
            fr.assign(f, h, s, X[i], fields, author)
        elif op == "need":
            self.need(X[i], X[d["slot"]], author)
        elif op == "delete":
            self.delete(i, d.get("cascade") is True)
        elif op == "rule":
            conflicts = inf.save_rule(self.r, f, s, d)
        elif op == "start":
            if (X[i], RDF.type, X.Tray) not in self.mat:
                raise ValueError("Выберите лоток")
            sc.start(self.c, self.runs, X[i], author)
        elif op == "reset":
            self.runs.remove((X.session, X.active, None))
        elif op in ["step", "finish"]:
            for j in range(1 if op == "step" else 32):
                if (
                    not sc.advance(self, d.get("answer", ""), author)
                    or not sc.route(self.c, self.runs, self.why)[0]
                ):
                    break
        elif op != "infer":
            raise ValueError("Неизвестная операция")
        errors = audit(s)
        if errors:
            raise ValueError(" • ".join(errors))
        fresh = set(f) - before["frames"]
        changed = {key(p) for a, p, b in fresh if f.value(p, X.onAdded) == L("infer")}
        # Диспетчер обрабатывает пакет записей один раз, включая записи в экземпляр прогона.
        if changed or op in ["instance", "step", "finish", "start", "rule"]:
            handler = {"infer": self.refresh}
            proc = next((key(f.value(X[p], X.onAdded)) for p in changed), "infer")
            handler[proc]()
            self.events.append(
                "IF-ADDED → "
                + (", ".join(sorted(changed)) or op)
                + " → вывод, "
                + str(len(self.trace))
                + " циклов"
            )
        else:
            self.refresh()
        after = self.snapshot()
        current = self.conclusions()
        route1 = sc.route(self.c, self.runs, self.why)
        changes = {
            k: dict(
                added=readable(after[k] - before[k]),
                removed=readable(before[k] - after[k]),
            )
            for k in before
        }
        self.last = dict(
            op=op,
            id=i,
            author=author,
            time=now(),
            shacl=True,
            changes=changes,
            events=self.events,
            added=sorted(current - old),
            removed=sorted(old - current),
            route0=route0,
            route1=route1,
            conflicts=conflicts,
            cycles=len(self.trace),
        )
        event = X["event_" + uuid4().hex]
        setv(
            self.hist,
            event,
            entry=json.dumps(self.last, ensure_ascii=False),
            trace=json.dumps(self.trace, ensure_ascii=False),
        )
        setv(self.hist, X.session, latest=json.dumps(self.last, ensure_ascii=False))
        self.save()
        return self.last

    def query(self, q, graph):
        if len(q) > 5000:
            raise ValueError("Слишком длинный запрос")
        query = prepareQuery(
            q, initNs={"ex": X, "b": B, "rdfs": RDFS, "rdf": RDF, "owl": OWL}
        )
        if query.algebra.name != "SelectQuery":
            raise ValueError("Поддерживается SELECT")
        check_query(query.algebra)
        g = {
            "semantic": self.s,
            "frames": self.base + self.delta + self.c + self.runs,
            "dataset": self.ds,
        }[graph]
        result = g.query(query)
        return [[str(v) for v in result.vars]] + [
            [key(v) for v in row] for row in result
        ]

    def read(self, d):
        i = d.get("id", "")
        op = d["op"]
        if op == "search":
            return search(self.s, i, d["end"], d["mode"], d.get("both", True))
        if op == "query":
            return self.query(d["query"], d["graph"])
        if op == "backward":
            return inf.backward(self.base, self.rules, i, d["slot"], d["value"])
        if op == "refs":
            return self.references(i)
        if op == "audit":
            return audit(self.s) + self.discrepancies()
        if op == "preview":
            return [
                x["id"]
                for x in self.rules
                if x["slot"] == inf.parse(d["core"])[0] and x["id"] != i
            ]
        raise ValueError("Команда не найдена")

    def view(self):
        s, f, c = self.s, self.f, self.c
        ff = f + c + self.runs
        nodes = {
            key(u): dict(
                title=name(s, u),
                group=group(s, u),
                definition=key(s.value(u, X.definition)),
                card=card(s, key(u)),
                frames=[],
            )
            for u in sorted(s.subjects(X.group))
        }
        frames = {}
        links = []
        for u in sorted(ff.subjects(X.kind)):
            k = key(u)
            b = key(ff.value(u, X.concept))
            kind = key(ff.value(u, X.kind))
            if b in nodes:
                nodes[b]["frames"].append(k)
            par = fr.parent(f, u) if kind in ["instance", "class", "role"] else None
            frames[k] = dict(
                title=name(ff, u),
                concept=b,
                kind=kind,
                parent=key(par),
                chain=list(map(key, fr.lineage(f, u)))[1:],
                slots=fr.schema(f, self.h, u),
                author=key(ff.value(u, X.author)),
                created=key(ff.value(u, X.created)),
                data=[
                    [key(p), key(v)]
                    for p, v in sorted(ff.predicate_objects(u))
                    if p
                    not in [X.entry, X.kind, X.concept, X.created, X.author, RDFS.label]
                ],
            )
        for a, p, b in ff + self.mat:
            if (
                key(a) in frames
                and isinstance(b, URIRef)
                and key(b) in frames
                and p != X.concept
            ):
                links.append(
                    [
                        key(a),
                        "AKO"
                        if p == RDFS.subClassOf
                        else "тип"
                        if p == RDF.type
                        else name(f, p),
                        key(b),
                    ]
                )
        scenes = {}
        for a in fr.by(c, "scene"):
            scenes[key(a)] = dict(
                title=name(c, a),
                pre=key(c.value(a, X.requirement)),
                action=key(c.value(a, X.actionName)),
                out=key(c.value(a, X.output)),
                default=key(c.value(a, X.nextScene)),
                moves=[
                    [key(c.value(t, X.byRule)), key(c.value(t, X.toScene))]
                    for t in sorted(c.objects(a, X.transition))
                ],
            )
        return dict(
            nodes=nodes,
            edges=edges(s),
            rel=relations(s),
            groups={i: name(s, B[i]) for i in "RGPIFNM"},
            frames=frames,
            links=sorted(links),
            rules=self.rules,
            template=rule_template(),
            grids={
                key(tray): dict(
                    id=key(grid),
                    values=[key(f.value(grid, X[q])) for q in fr.QUADRANTS],
                    score=key(self.mat.value(tray, X.uniformity)),
                )
                for tray, grid in sorted(self.mat.subject_objects(X.gridFrom))
            },
            scenes=scenes,
            run=sc.status(c, self.runs, self.why),
            last=self.last,
            trace=self.trace,
            problems=audit(s) + self.discrepancies(),
            actions={
                key(u): key(
                    self.r.value(v if isinstance(v, URIRef) else X[str(v)], X.message)
                )
                for u, v in self.out.subject_objects(X.action)
            },
            trays=sorted(key(u) for u in self.mat.subjects(RDF.type, X.Tray)),
        )
