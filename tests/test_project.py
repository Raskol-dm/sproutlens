from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from rdflib import RDF, Literal

from app import create_app
from frames import by, schema
from network import X, audit, card, edges, relations, search
from store import Knowledge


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
        self.assertEqual(len(v["nodes"]), 71)
        self.assertEqual(len(edges(self.k.s)), 158)
        self.assertEqual(len(relations(self.k.s)), 19)
        self.assertEqual(v["problems"], [])
        self.assertGreaterEqual(len(by(self.k.f, "class")), 10)
        self.assertEqual(len(by(self.k.f, "instance")), 19)
        self.assertEqual(len(by(self.k.f, "situation")), 3)
        self.assertGreaterEqual(len(by(self.k.f, "role")), 2)
        self.assertEqual(len(self.k.rules), 22)

    def test_search(self):
        for i, j, n, m in [
            ("Operator", "Log", 14, 38),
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
        d = self.change("need", slot="percent")
        self.assertIn("IF-NEEDED", str(d["events"]))
        self.assertEqual(float(self.k.f.value(X.P2_07, X.percent)), 76)
        self.assertFalse(self.change("need", slot="percent")["events"])
        self.edit(green="0.6")
        self.assertIsNone(self.k.f.value(X.P2_07, X.percent))

    def test_decisions(self):
        self.assertEqual(
            [self.action(i) for i in ["P2_07", "P2_08", "P2_09", "P1_01"]],
            ["review", "inspect", "repeat", "watch"],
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

    def test_new_entities(self):
        self.change(
            "node",
            "Probe",
            label="Зонд",
            group="F",
            definition="Новый датчик",
            rel="ako",
            target="Hygrometer",
            create=True,
        )
        d = self.change(
            "instance",
            "RH3",
            parent="Probe",
            label="Третий датчик",
            fields={"mounted": "P2_07", "reading": "77"},
        )
        self.assertEqual(self.action(), "review")
        self.assertIn("IF-ADDED", str(d["events"]))
        rule = dict(
            label="Проверка",
            scope="Tray",
            precondition="imageOK = true",
            postAction="log_event",
            source="RiskPolicy",
            priority="85",
            core='INSERT { ?x ex:issue "humidity" } WHERE { ?x a ex:Tray . ?x ex:imageOK true . ?x ex:rhMax ?rhMax . FILTER (?rhMax >= 75) }',
        )
        d = self.change("rule", "R23", **rule)
        self.assertIn("R08", d["conflicts"])
        self.assertEqual(self.action(), "inspect")
        for bad in [
            "bad",
            rule["core"].replace("ex:rhMax", "ex:unknown"),
            rule["core"].replace("ex:rhMax", "ex:issue"),
        ]:
            with self.assertRaises(ValueError):
                self.change("rule", "R23", **{**rule, "core": bad})
        self.assertEqual(self.action(), "inspect")
        with self.assertRaises(ValueError):
            self.change("delete", "RH3")
        d = self.change("delete", "RH3", cascade=True)
        self.assertIn("IF-REMOVED", str(d["events"]))
        self.assertEqual(self.action(), "review")
        self.assertEqual(len(Knowledge(self.path).rules), 23)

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
