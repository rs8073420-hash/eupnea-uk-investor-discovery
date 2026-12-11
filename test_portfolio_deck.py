import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import crm_store  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from app import app  # noqa: E402


def run_tests():
    # Isolate DB for clean repeatable tests so investor_crm.db stays clean
    orig_db = crm_store.CRM_DB_PATH
    with tempfile.TemporaryDirectory() as tmpdir:
        test_db = os.path.join(tmpdir, "test_crm.db")
        crm_store.CRM_DB_PATH = test_db
        crm_store.init_investor_crm_db(test_db)
        try:
            c = TestClient(app)

            r0 = c.get("/api/portfolio-deck")
            assert r0.status_code == 200, r0.text
            d0 = r0.json()
            assert len(d0["startups"]) == 5, "Expected 5 startups A-E"
            assert len(d0["rubric"]) == 6, "Expected 6 scoring criteria"
            assert len(d0["roadmap_steps"]) == 6, "Expected 6 roadmap steps"

            # Verify Top 20 for all 5 startups and strict internal-notes exclusion from external one-pager
            forbidden = {
                "A": ["Romit Choudhury", "Pass – Intro Call", "Tracxn"],
                "B": ["Nick Reyes", "Intro call booked 30/11", "applicant-reported"],
                "C": ["Gabriel Duarte", "rating currently 0"],
                "D": ["paolo@airgoods.com", "+1 914-768-1289", "Aaron Farr"],
                "E": ["founder@serri.club", "+91 79832 45784", "Saad Jamal"],
            }
            for code in ("A", "B", "C", "D", "E"):
                rt = c.get(f"/api/portfolio-deck/{code}/top20")
                assert rt.status_code == 200, rt.text
                td = rt.json()
                assert td["top_count"] == 20, f"Expected Top 20 for {code}, got {td['top_count']}"
                for m in td["matches"]:
                    assert len(m["criteria_scores"]) == 6
                    assert all(1 <= v <= 5 for v in m["criteria_scores"].values())
                    assert m["warm_intro_route_effective"], f"Missing warm intro route for {m['investor_name']}"

                rp = c.get(f"/api/portfolio-deck/{code}/one-pager")
                assert rp.status_code == 200
                for term in forbidden[code]:
                    assert term not in rp.text, f"Privacy leak in {code} external one-pager: {term}"

            # Check HTML serves Cohort Startups A-E tab cleanly
            home = c.get("/")
            assert home.status_code == 200
            assert "tabPortfolioDeck" in home.text
            assert "Cohort Startups (A–E)" in home.text

            print("ALL_PROJECT_2_WORKING_DECK_TESTS_PASSED")
        finally:
            crm_store.CRM_DB_PATH = orig_db


if __name__ == "__main__":
    run_tests()
