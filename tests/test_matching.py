import json
import unittest
from pathlib import Path

from radar.engine import Engine
from radar.models import Lead
from radar.scoring import score_job
from radar.store import Store

ROOT = Path(__file__).resolve().parents[1]


def opening(title="Backend Engineer", salary="", **overrides):
    fields = dict(title=title, url="https://example.org/role", source="board",
                  origin="ats", location="Remote, India", salary=salary,
                  description="Python FastAPI TypeScript React Node.js REST APIs PostgreSQL")
    fields.update(overrides)
    return Lead(**fields)


class PayTests(unittest.TestCase):
    def test_hard_floors(self):
        cases = [
            ("Founding Engineer", "INR 17.99 LPA", "low_salary"),
            ("Contract Backend Engineer", "₹1,49,999/month", "low_salary"),
            ("Backend Engineer", "₹1.5 lakh per month", "ok"),
            ("Backend Engineer", "18–22 LPA", "ok"),
            ("Backend Engineer", "₹1,800,000 annually", "ok"),
            ("Software Engineering Internship", "INR 49,999 monthly", "low_salary"),
            ("Engineering Intern", "₹50k/month", "ok"),
            ("Engineering Intern", "₹75K INR / monthly", "ok"),
            ("Engineering Intern", "6 LPA", "ok"),
            ("Backend Engineer", "₹1.50L/month", "ok"),
            ("Backend Engineer", "INR 2L / month", "ok"),
            ("Backend Engineer", "INR 1800000 - 2200000 per year", "ok"),
            ("Engineering Intern", "INR 40,000 to ₹60,000 monthly", "review_pay"),
            ("Backend Engineer", "₹2,00,000 per month including bonus", "review_pay"),
            ("Contract Developer", "USD 55 per hour", "review_pay"),
            ("Backend Engineer", "INR 15 to 16 LPA", "low_salary"),
            ("Software Engineer", "INR 16–22 LPA", "review_pay"),
            ("Backend Engineer", "Up to ₹200000 per month", "review_pay"),
            ("Backend Engineer", "₹24 LPA CTC including stock", "review_pay"),
            ("Backend Engineer", "INR 3000/hour", "review_pay"),
            ("Backend Engineer", "USD 5000 per month", "review_pay"),
            ("Backend Engineer", "₹1,50,000", "review_pay"),
            ("Backend Engineer", "₹2,00,000 one-time project", "review_pay"),
            ("Backend Engineer", "Unpaid", "low_salary"),
            ("Engineering Intern", "Equity only", "low_salary"),
        ]
        for title, salary, expected in cases:
            with self.subTest(title=title, salary=salary):
                lead = opening(title, salary)
                self.assertEqual(score_job(lead, profile={}), expected)

    def test_description_salary_and_contract_vs_intern(self):
        for text, expected in [
            ("Stipend: ₹50,000 per month. PPO: 25 LPA.", "ok"),
            ("Stipend: ₹25,000/month. Full-time salary: ₹24 LPA.", "low_salary"),
            ("We raised INR 10 million. PPO salary: 25 LPA.", "review_pay"),
            ("Unpaid internship with a possible offer.", "low_salary"),
        ]:
            lead = opening("Software Engineering Intern", description="Python React. " + text)
            self.assertEqual(score_job(lead, profile={}), expected, text)
        lead = opening("Backend Developer", "₹60,000/month", employment_type="Internship")
        self.assertEqual(score_job(lead, profile={}), "ok")
        lead = opening("Backend Developer", "₹60,000/month", description="Python. Mentor our interns.")
        self.assertEqual(score_job(lead, profile={}), "low_salary")

    def test_exchange_rate_and_monthly_minimum(self):
        lead = opening(salary="USD 24,000 - 30,000 per year")
        self.assertEqual(score_job(lead, profile={}, rates={"USD": 85}), "ok")
        self.assertEqual(lead.monthly_inr, 170000)
        self.assertIn("USD", lead.pay_status)
        lead = opening(salary="USD 1,000/month")
        self.assertEqual(score_job(lead, profile={}, rates={"USD": 85}), "low_salary")

    def test_profile_controls_skills_and_role_priority(self):
        first = opening(salary="INR 18 LPA", description="Python FastAPI")
        second = opening(salary="INR 18 LPA", description="Python FastAPI")
        score_job(first, profile={"skills": ["Python", "FastAPI"], "target": ["Backend Engineer"]})
        score_job(second, profile={"skills": ["Python", "Java"], "target": ["Frontend Developer"]})
        self.assertEqual(second.skills, ["Python"])
        self.assertGreater(first.score, second.score)
        third = opening(salary="INR 18 LPA", description="Java Spring Boot")
        score_job(third, profile={"skills": ["Java", "Spring Boot"]})
        self.assertEqual(third.skills, ["Java", "Spring Boot"])

    def test_shortlist_separates_uncertain_pay_and_orders_by_monthly_floor(self):
        cfg = json.loads((ROOT / "config.example.json").read_text())
        engine = Engine(Store(":memory:"), None, cfg, {"salaryTargetINRAnnual": 1800000})
        roles = [opening(salary=pay, url=f"https://example.org/{i}") for i, pay in
                 enumerate(["₹18 LPA", "", "₹10 LPA", "₹21 LPA", "₹12-22 LPA"])]
        jobs, _ = engine.shortlist(roles)
        self.assertEqual([j.salary for j in jobs], ["₹21 LPA", "₹18 LPA"])
        self.assertEqual({j.salary for j in engine.review}, {"", "₹12-22 LPA"})

    def test_restrictions_and_unverified_sources(self):
        for location in ("Remote (US)", "Canada - Remote", "Europe only", "Hybrid, Berlin"):
            self.assertEqual(score_job(opening(salary="₹24 LPA", location=location), profile={}), "location")
        self.assertEqual(score_job(opening(salary="₹24 LPA", location="Remote"), profile={}), "review_location")
        self.assertEqual(score_job(opening(salary="₹24 LPA", origin="search"), profile={}), "review_source")
        lead = opening("Software Engineer Intern", "₹70k monthly",
                       description="Python. Only candidates graduating in 2027 are eligible.")
        self.assertEqual(score_job(lead, profile={"graduationYear": 2029}), "graduation")


    def test_no_ppo_or_variable_compensation_as_base_salary(self):
        for title, text in [
            ("Engineering Intern", "PPO of 25 LPA. Internship stipend to be discussed."),
            ("Engineering Intern", "Stipend: up to INR 75000 per month."),
            ("Engineering Intern", "Stipend: INR 60k/month including incentives."),
            ("Backend Engineer", "Salary: 24 LPA CTC including equity."),
            ("Backend Engineer", "US base salary: USD 120000 per year. India rates vary."),
            ("Backend Engineer", "Eligible for a bonus. Salary: up to 30 LPA.")
        ]:
            lead = opening(title, description="Python SQL. " + text)
            with self.subTest(text=text):
                self.assertEqual(score_job(lead, profile={}, rates={"USD": 85}), "review_pay")

    def test_annual_and_monthly_cash_floor(self):
        for salary, expected in [("₹1.5 L/month", 150000), ("INR 18-28 LPA", 150000),
                                 ("INR 2,000,000 annual", 166666), ("₹50000 per month", 50000)]:
            lead = opening("Software Engineer Intern", salary)
            self.assertEqual(score_job(lead, profile={}), "ok")
            self.assertEqual(lead.monthly_inr, expected)

    def test_monthly_label_and_explicit_guaranteed_contract_hours(self):
        for title, body, expected in [
            ("Engineering Intern", "Monthly stipend: ₹50,000.", 50000),
            ("Backend Engineer", "Annual salary: INR 18 lakh.", 150000),
            ("Contract Developer", "Pay: USD 25/hour. Guaranteed 80 hours per month.", 170000),
            ("Contract Developer", "Pay: USD 25/hour. Up to 160 hours per month.", None),
            ("Contract Developer", "Pay: USD 25/hour. 80 guaranteed hours/month.", 170000),
            ("Backend Engineer", "Salary: USD 2500 per month for US residents only.", None),
            ("Engineering Intern", "Monthly stipend is INR 45,000 plus a bonus.", None),
        ]:
            with self.subTest(body=body):
                lead = opening(title, description="Python SQL. " + body)
                result = score_job(lead, profile={}, rates={"USD": 85})
                if expected is None:
                    self.assertNotEqual(result, "ok")
                else:
                    self.assertEqual(result, "ok")
                    self.assertEqual(lead.monthly_inr, expected)

    def test_direct_board_wins_over_higher_aggregator_estimate(self):
        cfg = json.loads((ROOT / "config.example.json").read_text())
        engine = Engine(Store(":memory:"), None, cfg, {})
        jobs, _ = engine.shortlist([opening(salary="₹24 LPA", origin="feed"),
                                    opening(salary="₹10 LPA", origin="ats")])
        self.assertFalse(jobs)
