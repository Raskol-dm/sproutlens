"""Деловые понятия и проверяемые связи. Обходы не зависят от визуализации."""

import re
from collections import defaultdict, deque
from datetime import datetime, timezone

from rdflib import RDFS, Namespace, URIRef
from rdflib import Literal as L

X = Namespace("https://sprout.local/kb#")
B = Namespace("https://sprout.local/biz#")


def key(u):
    return (
        str(u).rsplit("#", 1)[-1]
        if isinstance(u, URIRef)
        else str(u)
        if u is not None
        else ""
    )


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def setv(g, u, **fields):
    for k, v in fields.items():
        g.set((u, X[k], v if isinstance(v, (URIRef, L)) else L(v)))


def name(g, u):
    return str(g.value(u, RDFS.label) or key(u))


def label(g, u, n):
    if not n.strip():
        raise ValueError("Укажите название")
    g.set((u, RDFS.label, L(n.strip(), lang="ru")))


def new_id(i):
    if not re.fullmatch("[A-Za-z][A-Za-z0-9_]{0,40}", i):
        raise ValueError("ID начинается с латинской буквы, далее буквы, цифры или _")
    return i


def group(s, a):
    return key(s.value(a, X.group))


def relations(s):
    return {
        key(p): dict(
            title=name(s, p),
            inverse=key(s.value(p, X.inverse)),
            domain=key(s.value(p, X.domains)),
            range=key(s.value(p, X.ranges)),
            transitive=bool(s.value(p, X.transitive)),
        )
        for p in sorted(s.subjects(X.inverse))
    }


def edges(s):
    return sorted(
        (key(a), key(p), key(b))
        for p in s.subjects(X.inverse)
        for a, b in s.subject_objects(p)
    )


def check_edge(s, a, p, b):
    if not s.value(p, X.inverse):
        raise ValueError("Связь вне словаря")
    ga, gb = group(s, a), group(s, b)
    if (
        not ga
        or not gb
        or ga not in str(s.value(p, X.domains))
        or gb not in str(s.value(p, X.ranges))
        or (p in (B.ako, B.isa) and ga != gb)
    ):
        raise ValueError(
            f"{key(a)} → {name(s, p)} → {key(b)}: недопустимые группы {ga} → {gb}"
        )
    if a == b:
        raise ValueError("Самоссылка " + key(a))


def link(s, a, p, b):
    check_edge(s, a, p, b)
    if (a, p, b) in s:
        raise ValueError("Дубликат связи")
    if p in (B.ako, B.isa) and (s.value(a, B.ako) or s.value(a, B.isa)):
        raise ValueError("Уже задан родитель или тип")
    s.add((a, p, b))


def node(s, i, n, g, d):
    a = B[new_id(i)]
    if (a, None, None) in s:
        raise ValueError("Занятый ID")
    if g not in list("RGPIFNM") or not d.strip():
        raise ValueError("Нужны группа и определение")
    label(s, a, n)
    setv(s, a, group=B[g], definition=d.strip())


def audit(s):
    issues = []
    seen = set()
    attached = set()
    for a, p, b in edges(s):
        attached.update([a, b])
        try:
            check_edge(s, B[a], B[p], B[b])
        except ValueError as e:
            issues.append(str(e))
    for u in sorted(s.subjects(X.group)):
        k = name(s, u).casefold().strip()
        if k in seen:
            issues.append("Дубликат названия " + k)
        seen.add(k)
        if key(u) not in attached:
            issues.append("Изолированная вершина " + key(u))
        stack = list(s.objects(u, B.ako))
        visited = set()
        while stack:
            v = stack.pop()
            if v == u:
                issues.append("Цикл AKO " + key(u))
                break
            if v not in visited:
                visited.add(v)
                stack.extend(s.objects(v, B.ako))
    return issues


def card(s, i):
    u = B[i]
    rels = relations(s)
    out = []
    seen = set()
    queue = [u]
    while queue:
        a = queue.pop(0)
        if a in seen:
            continue
        seen.add(a)
        for p, b in sorted(s.predicate_objects(a)):
            if key(p) in rels and (u == a or p not in [B.ako, B.isa]):
                out.append([name(s, p), key(b), key(a)])
        queue.extend(s.objects(a, B.ako))
        queue.extend(s.objects(a, B.isa))
    for a, p in sorted(s.subject_predicates(u)):
        if key(p) in rels:
            out.append([rels[key(p)]["inverse"], key(a), i])
    return out


def search(s, start, end, mode="BFS", both=True):
    """Порядок фиксируется при извлечении. Первый путь DFS не обязан быть кратчайшим."""
    adj = defaultdict(set)
    for a, p, b in edges(s):
        adj[a].add(b)
        if both:
            adj[b].add(a)
    if mode not in ("BFS", "DFS") or any(not group(s, B[v]) for v in [start, end]):
        raise ValueError("Проверьте метод и вершины")
    queue = deque([(start, None)])
    parents = {}
    order = []
    while queue:
        v, prev = queue.popleft() if mode == "BFS" else queue.pop()
        if v in parents:
            continue
        parents[v] = prev
        order.append(v)
        if v == end:
            break
        queue.extend(
            (n, v) for n in sorted(adj[v], reverse=mode == "DFS") if n not in parents
        )
    path = []
    if end in parents:
        while end is not None:
            path.append(end)
            end = parents[end]
    return dict(order=order, path=path[::-1], count=len(order))
