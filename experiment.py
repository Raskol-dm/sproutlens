"""Сравнение двух лотков во временной базе. Пользовательский снимок не открывается."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from frames import QUADRANTS
from network import X, key
from store import ROOT, Knowledge, rule_template

PAIR = ("P2_07", "P2_08")


def inputs():
    return json.loads((ROOT / "examples/inputs.json").read_text(encoding="utf-8"))


def snapshot(k):
    results = {}
    for tray in PAIR:
        u = X[tray]
        source = k.mat.value(u, X.gridFrom)
        facts = {
            field: key(k.base.value(u, X[field]))
            for field in ("crop", "day", "green", "limit", "delta", "imageOK", "risk",
                          "reviewed", "rhMax", "shelf")
        }
        decision = k.why[u, X.action]
        results[tray] = dict(
            fixed=facts,
            grid=key(source),
            cells=[key(k.f.value(source, X[q])) for q in QUADRANTS],
            uniformity=key(k.mat.value(u, X.uniformity)),
            issue=key(k.delta.value(u, X.issue)),
            action=decision["value"],
            rule=decision["rule"],
            rejected=decision["rejected"],
        )
    return results


def compare(k):
    for operation in inputs():
        k.write(operation)
    base = snapshot(k)
    k.write(dict(op="rule", **rule_template()))
    trial = snapshot(k)
    proof = [t for t in k.trace if t["subject"] == PAIR[1]]
    reverse = k.read(dict(op="backward", id=PAIR[1], slot="action", value="inspect"))
    for dest, other in zip(PAIR, reversed(PAIR)):
        k.write(dict(op="edit", id=trial[dest]["grid"],
                     fields=dict(zip(QUADRANTS, trial[other]["cells"]))))
    swap = snapshot(k)
    stages = {"base": base, "trial": trial, "swap": swap}
    same = all(row["fixed"] == base[PAIR[0]]["fixed"]
               for stage in stages.values() for row in stage.values())
    observed = [[stage[t]["action"] for t in PAIR] for stage in stages.values()]
    expected = [["review", "review"], ["review", "inspect"], ["inspect", "review"]]
    return dict(stages=stages, forward=proof, backward=reverse, fixed_equal=same,
                passed=same and observed == expected and reverse["proved"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Показать полный протокол")
    args = parser.parse_args()
    with TemporaryDirectory() as folder:
        result = compare(Knowledge(Path(folder) / "comparison.trig"))
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print("Этап           Лоток    День    green       U     Вывод     Правило")
        for stage, label in zip(result["stages"].values(), ["Без R23", "С R23", "Обмен карт"]):
            for tray, row in stage.items():
                print(f"{label:14} {tray:8} {row['fixed']['day']:>4}   "
                      f"{row['fixed']['green']:>6}   {float(row['uniformity']):.4f}   "
                      f"{row['action']:10} {row['rule']}")
        print("OK" if result["passed"] else "Расхождение с ожидаемым результатом")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
