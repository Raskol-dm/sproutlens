"""Материализация представления, не меняющая записанные пользователем значения."""

from decimal import Decimal
from functools import lru_cache

from owlrl import DeductiveClosure, OWLRL_Semantics
from pyshacl import validate
from rdflib import OWL, RDF, RDFS, XSD, Graph
from rdflib import Literal as L
from rdflib.namespace import SH

from network import B, X, edges, group, key, label, link, name, new_id, node, now, setv


def by(g, kind):
    return sorted(g.subjects(X.kind, L(kind)))


def classes(f):
    return sorted(by(f, "class") + by(f, "role"))


def parent(f, u):
    return (
        f.value(u, RDF.type)
        if f.value(u, X.kind) == L("instance")
        else f.value(u, RDFS.subClassOf)
    )


def lineage(f, u):
    out = []
    while u is not None:
        if u in out:
            raise ValueError("Циклический AKO")
        out.append(u)
        u = parent(f, u)
    return out


def schema(f, h, u):
    chain = lineage(f, u)
    out = {}
    for cls in chain:
        for p in sorted(f.objects(cls, X.slot)):
            constraint = h.value(predicate=SH.path, object=p)

            def spec(pred, constraint=constraint):
                return key(h.value(constraint, pred))

            mode = key(f.value(p, X.inheritance))
            src = next(
                (
                    v
                    for v in (chain[:1] if mode == "U" else chain)
                    if f.value(v, p) is not None
                ),
                None,
            )
            if mode == "S" and any(
                f.value(v, p) not in [None, f.value(src, p)] for v in chain
            ):
                raise ValueError("S запрещает переопределение " + key(p))
            out[key(p)] = dict(
                label=name(f, p),
                mode=mode,
                declared=key(cls),
                source=key(src),
                type=key(f.value(p, RDFS.range)),
                required=bool(h.value(constraint, SH.minCount)),
                lo=spec(SH.minInclusive),
                hi=spec(SH.maxInclusive),
                value=key(f.value(src, p)) if src else "",
                needed=key(f.value(p, X.ifNeeded)),
                added=key(f.value(p, X.onAdded)),
                removed=key(f.value(p, X.onRemoved)),
            )
    return out


def touch(f, u, author):
    if not f.value(u, X.created):
        setv(f, u, created=L(now()[:10], datatype=XSD.date))
    setv(f, u, author=author, modified=now())


def typed(dt, v):
    v = str(v).strip()
    if dt == "decimal":
        d = Decimal(v.replace(",", "."))
        if not d.is_finite() or abs(d.adjusted()) > 40:
            raise ValueError("Ожидается конечное число")
        return L(d)
    if dt == "integer":
        return L(int(v))
    if dt == "boolean":
        if v.lower() not in ("true", "false"):
            raise ValueError("Укажите true или false")
        return L(v.lower() == "true")
    if dt == "string":
        return L(v)
    return X[new_id(v)]


def assign(f, h, s, u, fields, author):
    info = schema(f, h, u)
    for k, v in fields.items():
        p = X[k]
        spec = info.get(k)
        if not spec or spec["needed"]:
            raise ValueError("Недоступный слот " + k)
        if u in classes(f) and spec["mode"] == "U":
            raise ValueError("U задаётся на экземпляре")
        if (
            spec["mode"] == "S"
            and spec["source"] not in ("", key(u))
            and spec["value"] != str(v)
        ):
            raise ValueError("Значение S зафиксировано у предка")
        rel = f.value(p, X.mirror)
        if rel:
            s.remove((B[key(u)], rel, None))
        f.remove((u, p, None))
        if str(v).strip():
            val = typed(spec["type"], v)
            f.add((u, p, val))
            if rel:
                link(s, B[key(u)], rel, B[key(val)])
        if p == X.green:
            f.remove((u, X.percent, None))
    touch(f, u, author)


def new_class(f, h, s, i, par, author, child="", fields=None):
    u = X[i]
    q = X[par] if par else None
    if s.value(B[i], B.isa):
        raise ValueError("Экземпляр нельзя сделать классом")
    if (u, None, None) in f or group(s, B[i]) not in ("I", "R", "F", "M"):
        raise ValueError("Класс существует или неподходящая группа")
    if q and (q not in classes(f) or group(s, B[par]) != group(s, B[i])):
        raise ValueError("Неверный родитель")
    if child:
        if X[child] not in classes(f) or not q or parent(f, X[child]) != q:
            raise ValueError("Вставка возможна только между прямыми соседями")
        f.set((X[child], RDFS.subClassOf, u))
        s.set((B[child], B.ako, B[i]))
        touch(f, X[child], author)
    if q:
        if (B[i], B.ako, B[par]) not in s:
            link(s, B[i], B.ako, B[par])
        f.add((u, RDFS.subClassOf, q))
    f.add((u, RDF.type, OWL.Class))
    label(f, u, name(s, B[i]))
    setv(f, u, concept=B[i], kind="role" if group(s, B[i]) == "R" else "class")
    assign(f, h, s, u, fields or {}, author)


def instance(f, h, s, i, n, cls, fields, author):
    u = X[new_id(i)]
    q = X[cls]
    if (u, None, None) in f or q not in classes(f):
        raise ValueError("Проверьте ID и класс")
    node(s, i, n, group(s, B[cls]), "Экземпляр «" + name(f, q) + "».")
    link(s, B[i], B.isa, B[cls])
    f.add((u, RDF.type, q))
    label(f, u, n)
    setv(f, u, concept=B[i], kind="instance")
    assign(f, h, s, u, fields, author)


@lru_cache(maxsize=32)
def membership(taxonomy):
    """Ограничиваем вход ризонера таксономией. Сохраняем только принадлежность к предметным классам."""
    g = Graph()
    for t in taxonomy:
        g.add(t)
    cls = set(g.subjects(RDF.type, OWL.Class))
    instances = set(g.subjects(RDF.type, None)) - cls
    DeductiveClosure(OWLRL_Semantics).expand(g)
    return sorted(
        (a, b) for a, b in g.subject_objects(RDF.type) if a in instances and b in cls
    )


QUADRANTS = ("q1", "q2", "q3", "q4")
EPSILON = Decimal("0.000001")


def uniformity(values):
    """Формула (7) из отчёта по практике. Все четыре равновеликие зоны."""
    mean = sum(values) / len(values)
    variance = sum((x - mean) ** 2 for x in values) / len(values)
    return mean, max(Decimal(0), 1 - variance.sqrt() / (mean + EPSILON))


def grids(f, out):
    """Текущая карта одна на лоток. Не усредняем карты разных наблюдений."""
    errors = []
    for grid in sorted(out.subjects(RDF.type, X.CoverageGrid)):
        tray = f.value(grid, X.observed)
        cells = [f.value(grid, X[k]) for k in QUADRANTS]
        if tray is None or any(x is None for x in cells):
            continue  # Пропуски диагностирует SHACL.
        if (tray, X.gridFrom, None) in out:
            errors.append(f"{key(tray)}: уже есть карта покрытия")
            continue
        mean, score = uniformity([x.toPython() for x in cells])
        green = f.value(tray, X.green)
        if green is not None and green.toPython() != mean:
            errors.append(f"{key(grid)}: среднее по зонам {mean} расходится с green = {green}")
        out.add((tray, X.uniformity, L(score)))
        out.add((tray, X.gridFrom, grid))
    return errors


def materialize(f, h, s):
    out = Graph()
    tax = (
        [(u, RDF.type, OWL.Class) for u in classes(f)]
        + list(f.triples((None, RDFS.subClassOf, None)))
        + [(u, RDF.type, parent(f, u)) for u in by(f, "instance")]
    )
    for u, t in membership(tuple(sorted(tax))):
        out.add((u, RDF.type, t))
    for u in classes(f) + by(f, "instance"):
        for k, v in schema(f, h, u).items():
            if v["source"] and v["source"] != key(u):
                out.add((u, X[k], f.value(X[v["source"]], X[k])))
    for a, p, b in edges(s):
        if p not in ("ako", "isa") and f.value(X[a], X.kind) and f.value(X[b], X.kind):
            out.add((X[a], X["rel_" + p], X[b]))
    for u in by(f, "instance"):
        if (u, RDF.type, X.Tray) in out:
            readings = [
                (f.value(sensor, X.reading), sensor)
                for sensor in f.subjects(X.mounted, u)
                if f.value(sensor, X.reading) is not None
            ]
            if readings:
                v, src = max(readings)
                out.add((u, X.rhMax, v))
                out.add((u, X.rhFrom, src))
    grid_errors = grids(f, out)
    full = f + out
    # Прототипы хранят значения по умолчанию. Проверяем их диапазоны даже без экземпляров.
    for u in classes(f):
        for k, v in schema(f, h, u).items():
            if (
                v["source"]
                and v["lo"]
                and not Decimal(v["lo"]) <= Decimal(v["value"]) <= Decimal(v["hi"])
            ):
                raise ValueError(f"SHACL {k}: диапазон {v['lo']}…{v['hi']}")
    ok, _report, msg = validate(full, shacl_graph=h, advanced=False)
    if not ok:
        raise ValueError("SHACL • " + msg.split("Results (")[-1][-1550:])
    if grid_errors:
        raise ValueError(" • ".join(grid_errors))
    return out


def coverage_percent(f, u):
    v = f.value(u, X.green)
    if v is None:
        raise ValueError("Нет значения green")
    f.set((u, X.percent, L(v.toPython() * 100)))


def references(graph, u):
    return sorted(
        (key(a), key(p), key(u)) for a, p in graph.subject_predicates(u) if a != u
    )
