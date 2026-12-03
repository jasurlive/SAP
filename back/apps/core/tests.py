from rest_framework.test import APITestCase


class CoreApiTests(APITestCase):
    def test_health_is_public(self):
        res = self.client.get("/api/health/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["database"], "ok")

    def test_meta_is_public_and_lists_roles(self):
        res = self.client.get("/api/meta/")
        self.assertEqual(res.status_code, 200)
        self.assertIn("app_name", res.data)
        self.assertEqual([r["value"] for r in res.data["accounts"]["roles"]], ["admin", "manager", "member", "viewer"])


from datetime import date  # noqa: E402
from decimal import Decimal  # noqa: E402

from django.test import SimpleTestCase  # noqa: E402

from . import expr  # noqa: E402


class ExpressionTests(SimpleTestCase):
    def run_expr(self, source, **env):
        return expr.evaluate(expr.compile_expr(source), env)

    def test_arithmetic_uses_decimals_and_none_propagates(self):
        self.assertEqual(self.run_expr("qty * price", qty=3, price=Decimal("2.10")), Decimal("6.30"))
        self.assertEqual(self.run_expr("0.1 + 0.2"), Decimal("0.3"))
        self.assertEqual(self.run_expr('price * 2', price="1.25"), Decimal("2.50"))  # stored decimals are strings
        self.assertIsNone(self.run_expr("qty * price", qty=None, price=Decimal(1)))
        self.assertEqual(self.run_expr("round(10 / 3, 2)"), Decimal("3.33"))
        self.assertEqual(self.run_expr("round(2.5)"), 3)  # business rounding, not banker's
        self.assertEqual(self.run_expr("coalesce(discount, 0) + 1", discount=None), 1)

    def test_logic_comparisons_and_text(self):
        self.assertTrue(self.run_expr('status in ["draft", "rejected"] and total > 100', status="draft", total=Decimal(101)))
        self.assertFalse(self.run_expr("total > 100", total=None))  # comparisons with nothing are false
        self.assertTrue(self.run_expr("total == null", total=None))
        self.assertTrue(self.run_expr("not done", done=False))
        self.assertEqual(self.run_expr('"big" if total > 10 else "small"', total=11), "big")
        self.assertEqual(self.run_expr('concat(upper(code), "-", n)', code="ab", n=7), "AB-7")
        self.assertTrue(self.run_expr('contains(tags, "vip")', tags=["vip", "new"]))

    def test_dates(self):
        self.assertEqual(self.run_expr("d + days(30)", d=date(2026, 1, 15)), date(2026, 2, 14))
        self.assertEqual(self.run_expr("b - a", a=date(2026, 1, 1), b=date(2026, 1, 31)), 30)
        self.assertTrue(self.run_expr('d >= "2026-01-01"', d=date(2026, 3, 1)))
        self.assertEqual(self.run_expr("year(d)", d=date(2026, 3, 1)), 2026)

    def test_links_are_read_through_refs(self):
        ref = expr.Ref(5, lambda pk: {"segment": "ent"})
        self.assertTrue(self.run_expr('customer.segment == "ent"', customer=ref))
        self.assertTrue(self.run_expr("customer == 5", customer=ref))

    def test_dangerous_input_is_refused(self):
        bad = [
            "__import__('os').system('ls')", "().__class__.__bases__", "lambda: 1", "[x for x in items]",
            "open('/etc/passwd')", "a.b.c", "x[0]", "f(**k)", "a := 1", "'a' * 1000000", "eval('1')", "a._secret",
        ]
        for source in bad:
            with self.subTest(source=source):
                try:
                    tree = expr.compile_expr(source)
                except expr.ExprError:
                    continue
                with self.assertRaises(expr.EvalError):  # compiles but can't do harm when run
                    expr.evaluate(tree, {"a": 1})

    def test_names_are_checked_against_the_page(self):
        names = {"qty": None, "customer": {"segment"}}
        self.assertIsNone(expr.check("qty * 2", names))
        self.assertIn("Unknown name", expr.check("qyt * 2", names))
        self.assertIn("no field", expr.check("customer.colour", names))
        self.assertIn("Syntax error", expr.check("qty *", names))
        self.assertIn("too long", expr.check(" + ".join(["1"] * 150), names))

    def test_runtime_errors(self):
        for source in ["1 / 0", '"a" + 1', "len(5)"]:
            with self.subTest(source=source), self.assertRaises(expr.EvalError):
                self.run_expr(source)
