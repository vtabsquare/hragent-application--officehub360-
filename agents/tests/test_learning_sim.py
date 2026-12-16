"""Learn: a planted pattern is found, pure noise proposes nothing, one person never changes everyone (06 plan)."""
import random
import unittest
from datetime import timedelta

from agents.learning.adapters import adapter_for
from agents.learning.learners import Learners, wilson
from agents.tests.fixtures_corrections import NOW, make

FIX_TYPES = ("timer_trimmed", "duplicate_removed", "moved_to_right_day")


def seed(rt, n, *, people=10, fix=None, precursor=None, variant=None, fixed=None, response=None, hour=11,
         excess=None, issue="logged_over_shift", sid="H13", rng=None, start=0, minutes=None):
    rng = rng or random.Random(0)
    for i in range(start, start + n):
        raised = NOW - timedelta(days=40) + timedelta(hours=8 * i)
        delivered = raised.replace(hour=hour(i) if callable(hour) else hour)
        is_fixed = fixed(i, rng) if fixed else True
        rt.store.write_experience({
            "workflow_id": f"WF-SIM-{issue}-{i}", "scenario_id": sid, "module": "time_tracker", "issue_type": issue,
            "employee_id": f"EMP{100 + i % people:03d}", "team_id": "team:EMP003", "level": "L1",
            "features": {"timer_past_shift_end": precursor(i, rng) if precursor else rng.random() < 0.5,
                         "excess_hours": excess(i, rng) if excess else round(1 + rng.random() * 2, 2)},
            "assist_id": "review_entries_A", "assist_variant": variant(i, rng) if variant else "A",
            "raised_at": raised, "delivered_at": delivered, "response": response(i, rng) if response else "fixed_it",
            "resolution": "fixed_by_user" if is_fixed else "not_fixed",
            "fix_type": (fix(i, rng) if fix else rng.choice(FIX_TYPES)) if is_fixed else None,
            "minutes_to_fix": (minutes(i, rng) if minutes else 30 + (i * 37) % 600) if is_fixed else None,
            "recheck_after": None, "recurred_within_days": None})


def kinds(rt, status="proposed"):
    return sorted((e["kind"], e["issue_type"], e["scope_type"]) for e in rt.store.playbook_entries(status=status))


# A precursor needs data that exists in Supabase. The only one the project knew (a timer past shift end, K15)
# has none, so H13 declares no precursor. The prevention learner itself is still tested, with this one injected.
INJECTED = {"timer_past_shift_end": {"scenario_id": "K15", "settings": {"audience_scope": "everyone"},
                                     "text": "Warn people when a task timer is still running after their shift ends"}}


class PlantedPatternTest(unittest.TestCase):
    def test_h13_declares_no_precursor_while_timers_are_not_in_supabase(self):
        self.assertEqual(adapter_for("H13").precursors, {})

    def test_finds_the_usual_fix_and_the_prevention(self):
        rt, _, _, _ = make()
        # 70% a timer left running; 75% began with a timer past shift end
        seed(rt, 40, fix=lambda i, r: "timer_trimmed" if i % 10 < 7 else FIX_TYPES[1 + i % 2],
             precursor=lambda i, r: i % 4 != 0)
        a = adapter_for("H13")
        a.precursors = INJECTED
        try:
            out = Learners(rt).run()
        finally:
            a.precursors = {}
        got = {e["kind"]: e for e in rt.store.playbook_entries(status="proposed")}
        self.assertIn("assist", got, out)
        self.assertEqual(got["assist"]["recommendation"]["likely_cause"], "timer_trimmed")
        self.assertIn("prevention", got)
        self.assertEqual(got["prevention"]["recommendation"]["scenario_id"], "K15")
        for e in got.values():
            self.assertIn("replay", e["evidence"], "replayed on the last 30 days before an L3 sees it")
            self.assertTrue(e["reason"])
        self.assertIn("70%", got["assist"]["reason"])
        # nothing is applied until an L3 approves
        self.assertEqual(rt.store.playbook_entries(status="approved"), [])

    def test_does_not_repeat_itself_or_nag_after_a_rejection(self):
        rt, _, _, _ = make()
        seed(rt, 40, fix=lambda i, r: "timer_trimmed" if i % 10 < 7 else "duplicate_removed")
        Learners(rt).run()
        first = len(rt.store.playbook_entries())
        Learners(rt).run()
        self.assertEqual(len(rt.store.playbook_entries()), first, "no duplicates while pending")
        for e in rt.store.playbook_entries(status="proposed"):
            rt.loop.playbook.decide(e["id"], False, "EMP001")
        Learners(rt).run()
        self.assertEqual(kinds(rt), [], "cool-off after a rejection")

    def test_better_variant_is_recommended_only_when_clearly_better(self):
        rt, _, _, _ = make()
        # B fixes 85%, A 40%
        seed(rt, 80, variant=lambda i, r: "B" if i % 2 else "A",
             fixed=lambda i, r: (i % 20 < 17) if i % 2 else (i % 10 < 4), fix=lambda i, r: FIX_TYPES[i % 3])
        Learners(rt).run()
        assist = [e for e in rt.store.playbook_entries(status="proposed") if e["kind"] == "assist"]
        self.assertEqual(len(assist), 1)
        self.assertEqual(assist[0]["recommendation"]["variant"], "B")

    def test_tie_keeps_the_default(self):
        rt, _, _, _ = make()
        seed(rt, 80, variant=lambda i, r: "B" if i % 2 else "A", fixed=lambda i, r: (i // 2) % 5 < 3,
             fix=lambda i, r: FIX_TYPES[i % 3])
        Learners(rt).run()
        self.assertFalse([e for e in rt.store.playbook_entries() if e["kind"] == "assist"])

    def test_threshold_from_labelled_outcomes(self):
        rt, _, _, _ = make()
        # real problems are 2+ hours over; "not applicable" ones are small overruns
        seed(rt, 24, excess=lambda i, r: 2.0 + (i % 5) * 0.2, fix=lambda i, r: FIX_TYPES[i % 3])
        seed(rt, 12, start=24, excess=lambda i, r: 0.6 + (i % 3) * 0.1, fixed=lambda i, r: False,
             response=lambda i, r: "not_applicable")
        Learners(rt).run()
        th = [e for e in rt.store.playbook_entries(status="proposed") if e["kind"] == "threshold"
              and e["scope_type"] == "global"]
        self.assertEqual(len(th), 1)
        rec = th[0]["recommendation"]
        self.assertEqual(rec["param"], "tolerance_hours")
        self.assertTrue(0.75 <= rec["value"] < 2.0, rec)
        self.assertEqual(th[0]["evidence"]["keeps_true_pct"], 100)

    def test_retire_an_alert_people_dismiss(self):
        rt, _, _, _ = make()
        seed(rt, 35, fixed=lambda i, r: i % 10 == 0, response=lambda i, r: "not_applicable" if i % 10 else "fixed_it")
        Learners(rt).run()
        self.assertIn(("retire", "logged_over_shift", "global"), kinds(rt))


class NoiseTest(unittest.TestCase):
    def test_pure_noise_proposes_nothing(self):
        for s in range(6):
            rt, _, _, _ = make()
            rng = random.Random(s)
            seed(rt, 60, rng=rng, variant=lambda i, r: r.choice("AB"), fixed=lambda i, r: r.random() < 0.6,
                 response=lambda i, r: r.choice(["fixed_it", "none", "used_assist", "not_applicable"]),
                 hour=lambda i: 9 + (i * 7) % 9, excess=lambda i, r: round(0.6 + r.random() * 2.4, 2),
                 minutes=lambda i, r: int(r.random() * 3 * 24 * 60))
            Learners(rt).run()
            self.assertEqual(kinds(rt), [], f"seed {s}: {[(e['kind'], e['reason']) for e in rt.store.playbook_entries()]}")


class EscalationWaitTest(unittest.TestCase):
    def test_fast_fixes_shorten_the_wait(self):
        rt, _, _, _ = make()
        seed(rt, 30, fix=lambda i, r: FIX_TYPES[i % 3], minutes=lambda i, r: 20 + (i * 13) % 300)
        Learners(rt).run()
        e = [x for x in rt.store.playbook_entries(status="proposed") if x["kind"] == "escalation_wait"]
        self.assertEqual(len(e), 1)
        self.assertLess(e[0]["recommendation"]["fix_window_days"], 3)


class GuardrailTest(unittest.TestCase):
    def test_one_persons_fixes_never_change_everyone(self):
        rt, _, _, _ = make()
        seed(rt, 30, people=1, fix=lambda i, r: "timer_trimmed", precursor=lambda i, r: True)
        Learners(rt).run()
        self.assertEqual(kinds(rt), [], "8 experiences from at least 5 people are needed")
        from agents.learning.adapters import adapter_for

        a = adapter_for("H13")
        self.assertEqual(rt.loop.personal_hint(a, "EMP100"), "Last time, trimming a long timer fixed this.")
        self.assertIsNone(rt.loop.personal_hint(a, "EMP101"), "only that person's hint changes")

    def test_wilson_interval(self):
        lo, hi = wilson(0, 10)
        self.assertEqual(lo, 0.0)
        self.assertTrue(0.15 < hi < 0.3)
        lo, hi = wilson(7, 10)
        self.assertTrue(lo < 0.7 < hi)


if __name__ == "__main__":
    unittest.main()
