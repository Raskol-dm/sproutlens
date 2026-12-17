from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from rdflib import RDF, Literal

from app import create_app
from frames import by, schema
from network import X, audit, card, edges, relations, search
from store import Knowledge, rule_template
from experiment import compare, inputs


class Stand(TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "test.trig"
        self.k = Knowledge(self.path)

    def change(self, op, i="P2_07", **kw):
        return self.k.write(dict(op=op, id=i, **kw))

    def edit(self, i="P2_07", **fields):
        return self.change("edit", i, fields=fields)

    def action(self, i="P2_07"):
        return str(self.k.out.value(X[i], X.action))

    def test_size_integrity(self):
        v = self.k.view()
        self.assertEqual(len(v["nodes"]), 74)
        self.assertEqual(len(edges(self.k.s)), 162)
        self.assertEqual(len(relations(self.k.s)), 19)
        self.assertEqual(v["problems"], [])
        self.assertGreaterEqual(len(by(self.k.f, "class")), 10)
        self.assertEqual(len(by(self.k.f, "instance")), 20)
        self.assertEqual(len(by(self.k.f, "situation")), 3)
        self.assertGreaterEqual(len(by(self.k.f, "role")), 2)
        self.assertEqual(len(self.k.rules), 22)

    def test_search(self):
        for i, j, n, m in [
            ("Operator", "Log", 14, 33),
            ("Sensor", "Decision", 58, 20),
            ("Tray", "Decision", 16, 14),
        ]:
            for method, num in [("BFS", n), ("DFS", m)]:
                r = search(self.k.s, i, j, method)
                self.assertEqual(r["count"], num)
                self.assertEqual(len(set(r["order"])), num)
                self.assertEqual(r["path"][0], i)
                self.assertEqual(r["path"][-1], j)
        self.assertEqual(search(self.k.s, "Operator", "Operator")["path"], ["Operator"])
        self.assertIn(
            ["имеет свойство", "Code", "Equipment"], card(self.k.s, "Hygrometer")
        )

    def test_query(self):
        self.assertEqual(
            self.k.query(
                "SELECT ?r ?p WHERE { ?r b:does ?p . ?p b:makes b:Log } ORDER BY ?p",
                "semantic",
            )[1:],
            [["Operator", "Inspect"], ["Operator", "Record"]],
        )
        self.assertEqual(
            len(self.k.query("SELECT ?s WHERE { ?s a ex:Sensor }", "frames")), 3
        )
        for q in [
            "SELECT * FROM <urn:test> WHERE { ?s ?p ?o }",
            "SELECT * WHERE { SERVICE <urn:test> { ?s ?p ?o } }",
        ]:
            with self.assertRaises(ValueError):
                self.k.query(q, "semantic")

    def test_veto_and_cycle(self):
        for i, rel, target in [
            ("Tray", "ako", "PeaTray"),
            ("Operator", "makes", "Tray"),
            ("Operator", "does", "Monitor"),
        ]:
            with self.assertRaises(ValueError):
                self.change("edge", i, rel=rel, target=target)
        self.assertFalse(audit(self.k.s))

    def test_shacl_transaction(self):
        before = self.path.read_bytes()
        with self.assertRaisesRegex(ValueError, "SHACL"):
            self.edit(green="1.1")
        self.assertEqual(before, self.path.read_bytes())
        with self.assertRaisesRegex(ValueError, "SHACL"):
            self.change(
                "instance",
                "New",
                parent="Hygrometer",
                label="Без связи",
                fields={"reading": 34},
            )
        with self.assertRaisesRegex(ValueError, "SHACL"):
            self.edit("RH1", mounted="Shelf1")
        self.assertNotIn("New", self.k.view()["frames"])

    def test_defaults(self):
        self.change(
            "class",
            "AirProbe",
            parent="AirSensor",
            child="Hygrometer",
            label="Зонд",
            definition="Выносной прибор",
            fields={"period": "6"},
        )
        info = schema(self.k.f, self.k.h, X.RH1)
        self.assertEqual(info["period"]["source"], "AirProbe")
        self.assertEqual(info["period"]["value"], "6")
        self.assertIn((X.RH1, RDF.type, X.AirProbe), self.k.mat)
        self.edit("RH1", period="5")
        self.assertEqual(self.k.f.value(X.RH1, X.period), Literal(5))
        with self.assertRaises(ValueError):
            self.edit("RH1", unit="kg")
        with self.assertRaises(ValueError):
            self.edit("AirProbe", deviceCode="test")

    def test_lazy(self):
        d = self.change("need", "P2_08", slot="percent")
        self.assertIn("IF-NEEDED", str(d["events"]))
        self.assertEqual(float(self.k.f.value(X.P2_08, X.percent)), 76)
        self.assertFalse(self.change("need", "P2_08", slot="percent")["events"])
        self.edit("P2_08", green="0.6")
        self.assertIsNone(self.k.f.value(X.P2_08, X.percent))

    def test_decisions(self):
        self.assertEqual(
            [self.action(i) for i in ["P2_07", "P2_08", "P2_09", "P1_01"]],
            ["review", "review", "repeat", "watch"],
        )
        self.assertIn("R16", self.k.why[(X.P2_07, X.action)]["rejected"])
        self.assertEqual(
            len(list(self.k.out.subjects(RDF.type, RDF.Statement))), len(self.k.trace)
        )
        self.edit("RH1", reading="91")
        self.assertEqual(self.k.why[(X.P2_07, X.issue)]["rule"], "R21")

    def test_backward(self):
        q = dict(op="backward", id="P2_07", slot="action", value="record")
        a = self.k.read(q)
        self.assertFalse(a["proved"])
        self.assertEqual(a["questions"][0]["slot"], "reviewed")
        self.edit(reviewed="true")
        self.assertTrue(self.k.read(q)["proved"])
        self.assertEqual(self.action(), "record")

    def test_scenario_rebuild(self):
        self.change("start")
        self.change("step")
        self.change("step")
        event = self.edit("RH1", reading="83")
        self.assertEqual(event["route0"], ("S3", "S4", "R17"))
        self.assertEqual(event["route1"], ("S3", "Manual", "R10"))
        self.change("finish")
        self.assertEqual(self.k.view()["run"]["current"], "S5")
        self.change("finish", answer="Сверить канал")
        self.assertEqual(len(Knowledge(self.path).view()["run"]["log"]), 6)

    def test_fault_and_normal(self):
        for t, dest in [("P2_09", "Fault"), ("P2_07", "S4")]:
            self.change("start", t)
            self.change("finish", answer="Проверено")
            self.assertIn(dest, [a["scene"] for a in self.k.view()["run"]["log"]])
            self.change("reset")

    def add_grids(self):
        for operation in inputs():
            self.k.write(operation)

    def test_new_entities(self):
        self.change("start", "P2_08")
        self.change("step")
        self.change("step")
        self.add_grids()
        self.assertIn("IF-ADDED", str(self.k.last["events"]))
        self.assertEqual(self.action("P2_08"), "review")
        self.assertIn((X.Grid8, RDF.type, X.Observation), self.k.mat)
        rule = rule_template()
        d = self.k.write(dict(op="rule", **rule))
        self.assertIn("R08", d["conflicts"])
        self.assertEqual(d["route0"], ("S3", "S4", "R17"))
        self.assertEqual(d["route1"], ("S3", "Manual", "R10"))
        self.assertEqual(self.action("P2_08"), "inspect")
        evidence = self.k.why[X.P2_08, X.issue]["facts"]
        self.assertEqual((evidence["gridFrom"], evidence["q4"]), ("Grid8", "0.19"))
        self.assertEqual(self.k.why[X.P2_08, X.action]["rejected"], ["R17", "R16"])
        for bad in [
            "bad",
            rule["core"].replace("ex:uniformity", "ex:unknown"),
            rule["core"].replace("ex:uniformity", "ex:issue"),
        ]:
            with self.assertRaises(ValueError):
                self.k.write(dict(op="rule", **{**rule, "core": bad}))
        self.assertEqual(self.action("P2_08"), "inspect")
        self.change("finish", answer="Осмотреть нижнюю правую зону P2-08.")
        with self.assertRaises(ValueError):
            self.change("delete", "Grid8")
        d = self.change("delete", "Grid8", cascade=True)
        self.assertIn("IF-REMOVED", str(d["events"]))
        self.assertEqual(self.action("P2_08"), "review")
        self.assertIsNone(self.k.mat.value(X.P2_08, X.uniformity))
        after = Knowledge(self.path)
        self.assertEqual(len(after.rules), 23)
        self.assertEqual(after.view()["run"]["slots"]["issue"], "uneven")
        self.assertFalse(after.view()["problems"])

    def test_counterfactual(self):
        data = compare(self.k)
        self.assertTrue(data["fixed_equal"])
        self.assertTrue(data["passed"])
        self.assertEqual(data["backward"]["actual"], "inspect")
        for t, score in (("P2_07", .981392), ("P2_08", .566988)):
            row = data["stages"]["trial"][t]
            self.assertAlmostEqual(float(row["uniformity"]), score, places=6)
        self.assertEqual(data["stages"]["swap"]["P2_07"]["issue"], "uneven")
        self.assertEqual(data["stages"]["swap"]["P2_08"]["issue"], "")

    def test_grid_consistency(self):
        self.add_grids()
        before = self.path.read_bytes()
        for value in ["1.01", "-0.1", ""]:
            with self.assertRaisesRegex(ValueError, "SHACL"):
                self.edit("Grid8", q1=value)
        with self.assertRaisesRegex(ValueError, "среднее"):
            self.edit("Grid8", q4="0.20")
        with self.assertRaisesRegex(ValueError, "уже есть"):
            self.edit("Grid8", observed="P2_07")
        self.assertEqual(before, self.path.read_bytes())

    def test_exact_threshold(self):
        self.add_grids()
        self.k.write(dict(op="rule", **rule_template()))
        # μ = 0.76, σ = 0.1520002, поэтому U ровно 0.8 с учётом ε.
        for lo, hi, result in [
            ("0.6079998", "0.9120002", "review"),
            ("0.6079997", "0.9120003", "inspect"),
            ("0.6079999", "0.9120001", "review"),
        ]:
            self.edit("Grid8", q1=lo, q2=lo, q3=hi, q4=hi)
            self.assertEqual(self.action("P2_08"), result)

    def test_invalid_image_and_early_day(self):
        self.add_grids()
        self.k.write(dict(op="rule", **rule_template()))
        self.edit("P2_08", day=6)
        self.assertEqual(self.action("P2_08"), "watch")
        self.edit("P2_08", imageOK="false", day=9)
        self.assertEqual(self.action("P2_08"), "repeat")
        self.assertIsNone(self.k.out.value(X.P2_08, X.issue))

    def test_local_permutation(self):
        self.add_grids()
        self.k.write(dict(op="rule", **rule_template()))
        score = self.k.mat.value(X.P2_08, X.uniformity)
        self.edit("Grid8", q1="0.19", q4="0.95")
        self.assertEqual(score, self.k.mat.value(X.P2_08, X.uniformity))
        self.assertEqual(self.action("P2_08"), "inspect")
        self.assertEqual(self.k.why[X.P2_08, X.issue]["facts"]["q1"], "0.19")

    def test_original_risk_example(self):
        self.edit("P2_08", risk="true", day=6, green="0.42", delta="0.01")
        self.edit("RH2", reading=86)
        self.assertEqual(self.action("P2_08"), "inspect")
        self.assertEqual(self.k.why[X.P2_08, X.issue]["rule"], "R09")
        self.assertEqual(self.action("P2_07"), "review")

    def test_web(self):
        c = create_app(self.path).test_client()
        self.assertEqual(c.get("/state").status_code, 200)
        self.assertEqual(
            c.post(
                "/api", json={"op": "edit", "id": "P2_07", "fields": {"day": "78"}}
            ).status_code,
            400,
        )
        self.assertEqual(c.get("/export").json["trace"], self.k.trace)
