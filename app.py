"""
High-Velocity In-House Fundraising & Investor Discovery Engine
Powered by Autonomous Multi-Agent Swarm and Direct Pitch Generation
Integrated with Notion AI OS, Pitch Loop Engine, Virtual Data Room (VDR),
and Eupnea UK Early-Stage Angel, Family Office & Investor Network Matcher (£50K - £500K)

Zero Cost • Unlimited Matches • Full Privacy • High Quantity • Sub-Second Latency
"""

import os
import json
import csv
import io
import time
from fastapi import FastAPI, Request, Body, HTTPException
from fastapi.responses import HTMLResponse, StreamingResponse, RedirectResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional, List, Dict, Any

from matcher import VCMatcher, EupneaAngelMatcher
from outreach_engine import OutreachEngine
from ai_fundraising_swarm import fleet
from notion_sync import notion_bridge
from pitch_loop_engine import pitch_loop
from data_room_builder import vdr_builder
import portfolio_deck
from crm_store import (
    init_investor_crm_db,
    get_all_crm_map,
    list_crm_records,
    upsert_investor_crm,
    bulk_upsert_investor_crm,
    attach_crm_to_item,
    normalize_investor_key,
    get_portfolio_weights_map,
    save_portfolio_weights,
    get_portfolio_match_state_map,
    upsert_portfolio_match_state,
    CRM_TEAM_MEMBERS,
    INVESTOR_PROFILE_STAGES,
)

init_investor_crm_db()

try:
    from investor_search_refinement_engine import search_refinement_engine, RefinedPlatformFilter, DEFAULT_POINT_WEIGHTS
except (ImportError, Exception) as _eng_err:
    print(f"[REFINEMENT ENGINE NOTICE] {type(_eng_err).__name__}: {_eng_err}")
    search_refinement_engine = None
    RefinedPlatformFilter = None
    DEFAULT_POINT_WEIGHTS = {"sector": 25, "stage": 20, "ticket": 20, "market": 15, "seis_eis": 10, "experience": 10}

app = FastAPI(title="Eupnea Early-Stage UK Investor Discovery Engine (£50K - £500K)")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

matcher = VCMatcher()
angel_matcher = EupneaAngelMatcher()
outreach = OutreachEngine()

class MatchRequest(BaseModel):
    company_name: str = "Company X"
    sector: str = "B2B SaaS"
    stage: str = "Seed"
    target_raise_gbp: int = 1000000
    geo: str = "UK & Europe"
    company_summary: str = "Early-stage B2B SaaS platform building workflow optimization and data orchestration for mid-market scale-ups."
    traction: str = "£28k MRR, 18% MoM growth, 6 active enterprise pilots"
    founder_name: str = "Alex Morgan"
    founder_title: str = "Co-Founder & CEO"
    batch_size: Optional[int] = 50

class AngelMatchRequest(BaseModel):
    company_name: str = "Company X"
    sector: str = "B2B SaaS"
    stage: str = "Pre-Seed"
    target_raise_gbp: int = 150000
    category: Optional[str] = "All"
    min_suitability_score: Optional[int] = 0
    company_summary: Optional[str] = "Early-stage enterprise AI workflow platform designed for high-velocity operations."
    traction: Optional[str] = "£18k MRR, 25% MoM growth, 4 signed pilots"
    founder_name: Optional[str] = "Alex Morgan"
    founder_title: Optional[str] = "Co-Founder & CEO"

class MeetingNotesRequest(BaseModel):
    partner_name: str = "Robin Klein"
    fund_name: str = "LocalGlobe"
    raw_notes: str

class VDRRequest(BaseModel):
    company_name: str = "Company X"
    raise_amount_gbp: int = 150000

class InvestorCRMUpdateRequest(BaseModel):
    investor_key: Optional[str] = None
    investor_id: Optional[str] = None
    investor_name: str
    category: Optional[str] = ""
    profile_stage: Optional[str] = None
    managed_by: Optional[str] = None
    profile_url: Optional[str] = None
    new_activity: Optional[bool] = None
    action_needed: Optional[bool] = None
    next_action: Optional[str] = None
    crm_notes: Optional[str] = None
    mark_checked: Optional[bool] = True


class InvestorCRMBulkRequest(BaseModel):
    investor_keys: List[str]
    profile_stage: Optional[str] = None
    managed_by: Optional[str] = None
    new_activity: Optional[bool] = None
    action_needed: Optional[bool] = None
    mark_checked: Optional[bool] = False


@app.get("/api/crm/team")
async def get_crm_team():
    return {
        "status": "success",
        "team_members": CRM_TEAM_MEMBERS,
        "profile_stages": list(INVESTOR_PROFILE_STAGES),
    }


@app.get("/api/crm/investors")
async def get_crm_investors(
    stage: Optional[str] = None,
    managed_by: Optional[str] = None,
    action_needed_only: bool = False,
):
    data = list_crm_records(stage=stage, managed_by=managed_by, action_needed_only=action_needed_only)
    return {"status": "success", **data}


@app.post("/api/crm/investors/update")
async def update_investor_crm(payload: InvestorCRMUpdateRequest):
    try:
        record = upsert_investor_crm(
            investor_key_or_id=payload.investor_key or payload.investor_id or payload.investor_name,
            investor_name=payload.investor_name,
            category=payload.category or "",
            profile_stage=payload.profile_stage,
            managed_by=payload.managed_by,
            profile_url=payload.profile_url,
            new_activity=payload.new_activity,
            action_needed=payload.action_needed,
            next_action=payload.next_action,
            crm_notes=payload.crm_notes,
            mark_checked=True if payload.mark_checked is None else payload.mark_checked,
        )
        all_data = list_crm_records()
        return {"status": "success", "record": record, "summary": all_data["summary"]}
    except ValueError as e:
        return {"status": "error", "message": str(e)}


@app.post("/api/crm/investors/bulk")
async def bulk_update_investor_crm(payload: InvestorCRMBulkRequest):
    try:
        res = bulk_upsert_investor_crm(
            investor_keys=payload.investor_keys,
            profile_stage=payload.profile_stage,
            managed_by=payload.managed_by,
            new_activity=payload.new_activity,
            action_needed=payload.action_needed,
            mark_checked=bool(payload.mark_checked),
        )
        all_data = list_crm_records()
        return {"status": "success", **res, "summary": all_data["summary"]}
    except ValueError as e:
        return {"status": "error", "message": str(e)}


@app.get("/health")
async def health():
    return {"status": "healthy", "service": "eupnea-uk-investor-discovery"}

@app.get("/", response_class=HTMLResponse)
async def get_dashboard():
    with open(os.path.join(os.path.dirname(__file__), "index.html"), "r", encoding="utf-8") as f:
        return f.read()

# --- Eupnea Early-Stage Investor Discovery Endpoints (£50k - £500k Scope) ---

@app.get("/api/categories")
async def get_categories():
    """Returns available investor categories and their distribution."""
    return {
        "status": "success",
        "categories": angel_matcher.get_categories()
    }

@app.get("/api/angels")
async def get_angels(category: Optional[str] = None, exclude_active_crm: bool = False):
    """Lists verified UK early stage investors/networks/platforms merged with persistent CRM status."""
    crm_map = get_all_crm_map()
    raw_results = angel_matcher.match(category=category, min_suitability_score=0)
    results = [attach_crm_to_item(r, crm_map) for r in raw_results]
    if exclude_active_crm:
        results = [r for r in results if r.get("profile_stage") not in INVESTOR_PROFILE_STAGES]
    return {
        "status": "success",
        "total": len(results),
        "data": results
    }

@app.post("/api/angels-match")
async def match_angels(payload: AngelMatchRequest):
    """
    Matches startups against UK Angels, Family Offices, Investor Networks & Smart Match Platforms.
    Powered by Commander Aadarsh's 20 Autonomous AI Agents Fleet (5 Squads).
    Applies Eupnea's Early-Stage Investor Suitability Scoring Standard (0 - 100%).
    """
    start = time.time()
    crm_map = get_all_crm_map()
    
    matches = angel_matcher.match(
        category=payload.category,
        sector=payload.sector,
        stage=payload.stage,
        target_raise_gbp=payload.target_raise_gbp,
        min_suitability_score=payload.min_suitability_score or 0,
        company_summary=payload.company_summary or ""
    )

    enriched = []
    qualified_count = 0
    borderline_count = 0

    for m in matches:
        if m.get("suitability_score", 0) >= 70:
            qualified_count += 1
        elif m.get("suitability_score", 0) >= 50:
            borderline_count += 1

        pitch = outreach.generate_angel_pitch_package(
            company_name=payload.company_name,
            sector=payload.sector,
            stage=payload.stage,
            target_raise=f"{payload.target_raise_gbp:,}",
            traction_highlights=payload.traction or "Active customer pilots and verified growth",
            founder_name=payload.founder_name or "Alex Morgan",
            founder_title=payload.founder_title or "Founder & CEO",
            investor_data=m
        )
        enriched.append(attach_crm_to_item({**m, "outreach": pitch}, crm_map))

    # Run the 20-agent early-stage UK swarm
    fleet_exec = fleet.execute_uk_early_stage_swarm(
        startup_data=payload.model_dump(),
        total_candidates=len(matches)
    )

    elapsed = round(time.time() - start, 3)

    return {
        "status": "success",
        "real_time_elapsed": f"{elapsed}s",
        "total_matches": len(enriched),
        "qualified_count": qualified_count,
        "borderline_count": borderline_count,
        "fleet_telemetry": fleet_exec,
        "squad_logs": fleet_exec.get("squad_logs", []),
        "fleet_size": 20,
        "squads_active": 5,
        "matches": enriched
    }

@app.post("/api/mine-angels")
async def mine_angels(payload: AngelMatchRequest):
    """
    Autonomous Live Mining Pipeline:
    Squad B (UK Recon Swarm) & Squad C (Zero-Bounce Verifier) dynamically mine, verify,
    and ingest newly verified UK Angels, Family Offices & Syndicates matching the startup's sector.
    """
    start = time.time()
    crm_map = get_all_crm_map()
    mine_result = fleet.mine_new_uk_investors(payload.model_dump())
    
    # Reload database into matcher
    angel_matcher.reload_data()

    # Re-run matching with the updated database
    matches = angel_matcher.match(
        category=payload.category,
        sector=payload.sector,
        stage=payload.stage,
        target_raise_gbp=payload.target_raise_gbp,
        min_suitability_score=payload.min_suitability_score or 0,
        company_summary=payload.company_summary or ""
    )

    enriched = []
    qualified_count = 0
    borderline_count = 0

    for m in matches:
        if m.get("suitability_score", 0) >= 70:
            qualified_count += 1
        elif m.get("suitability_score", 0) >= 50:
            borderline_count += 1

        pitch = outreach.generate_angel_pitch_package(
            company_name=payload.company_name,
            sector=payload.sector,
            stage=payload.stage,
            target_raise=f"{payload.target_raise_gbp:,}",
            traction_highlights=payload.traction or "Active customer pilots and verified growth",
            founder_name=payload.founder_name or "Alex Morgan",
            founder_title=payload.founder_title or "Founder & CEO",
            investor_data=m
        )
        enriched.append(attach_crm_to_item({**m, "outreach": pitch}, crm_map))

    elapsed = round(time.time() - start, 3)

    return {
        "status": "success",
        "mined_count": mine_result.get("mined_count", 0),
        "newly_mined": mine_result.get("newly_mined", []),
        "real_time_elapsed": f"{elapsed}s",
        "total_matches": len(enriched),
        "qualified_count": qualified_count,
        "borderline_count": borderline_count,
        "fleet_logs": mine_result.get("logs", []),
        "matches": enriched
    }

@app.post("/api/export-angels-csv")
async def export_angels_csv(payload: AngelMatchRequest):
    """Exports early stage matches with full suitability scoring breakdown to CSV."""
    matches = angel_matcher.match(
        category=payload.category,
        sector=payload.sector,
        stage=payload.stage,
        target_raise_gbp=payload.target_raise_gbp,
        min_suitability_score=payload.min_suitability_score or 0,
        company_summary=payload.company_summary or ""
    )

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "Suitability Score (%)", "Suitability Tier", "Name", "Category", "Location", 
        "Cheque Min (£)", "Cheque Max (£)", "Typical Cheque (£)", "Lead Contact", "Role", 
        "Verified Email", "Website", "LinkedIn", "Access Route", "Sectors", "Portfolio", "Suitability Reasons"
    ])

    for m in matches:
        writer.writerow([
            m.get("suitability_score"),
            m.get("suitability_tier"),
            m.get("name"),
            m.get("category"),
            m.get("location"),
            m.get("cheque_min_gbp"),
            m.get("cheque_max_gbp"),
            m.get("typical_cheque_gbp"),
            m.get("lead_contact"),
            m.get("contact_role"),
            m.get("contact_email"),
            m.get("website"),
            m.get("linkedin"),
            m.get("access_route"),
            ", ".join(m.get("sectors", [])),
            ", ".join(m.get("portfolio", [])),
            " | ".join(m.get("suitability_reasons", []))
        ])

    output.seek(0)
    return StreamingResponse(
        io.BytesIO(output.getvalue().encode("utf-8")),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={payload.company_name}_eupnea_uk_investors.csv"}
    )


# --- Legacy Tier-1 VC Swarm & VDR Endpoints ---

@app.get("/api/squads")
async def get_squads():
    return {
        "status": "success",
        "total_agents": 20,
        "squads": fleet.squads
    }

@app.get("/api/agents")
async def get_all_agents():
    return {
        "status": "success",
        "total": 20,
        "squads": fleet.squads,
        "agents": fleet.get_all_agents()
    }

@app.post("/api/fleet-execute")
async def execute_fleet(payload: MatchRequest):
    start = time.time()
    fleet_result = fleet.execute_high_velocity_swarm(
        startup_data=payload.model_dump(),
        batch_size=payload.batch_size or 50
    )
    
    matches = matcher.match(
        sector=payload.sector,
        stage=payload.stage,
        target_raise_gbp=payload.target_raise_gbp,
        geo=payload.geo,
        company_summary=payload.company_summary
    )
    
    enriched = []
    for m in matches:
        pitch = outreach.generate_pitch_package(
            company_name=payload.company_name,
            sector=payload.sector,
            stage=payload.stage,
            target_raise=f"{payload.target_raise_gbp:,}",
            traction_highlights=payload.traction,
            founder_name=payload.founder_name,
            founder_title=payload.founder_title,
            vc_match=m
        )
        enriched.append({**m, "outreach": pitch})

    elapsed = round(time.time() - start, 3)

    return {
        **fleet_result,
        "real_time_elapsed": f"{elapsed}s",
        "matches_count": len(enriched),
        "matches": enriched
    }

@app.post("/api/match")
async def api_match(payload: MatchRequest):
    matches = matcher.match(
        sector=payload.sector,
        stage=payload.stage,
        target_raise_gbp=payload.target_raise_gbp,
        geo=payload.geo,
        company_summary=payload.company_summary
    )
    
    enriched_matches = []
    for m in matches:
        pitch = outreach.generate_pitch_package(
            company_name=payload.company_name,
            sector=payload.sector,
            stage=payload.stage,
            target_raise=f"{payload.target_raise_gbp:,}",
            traction_highlights=payload.traction,
            founder_name=payload.founder_name,
            founder_title=payload.founder_title,
            vc_match=m
        )
        enriched_matches.append({**m, "outreach": pitch})
        
    return {
        "status": "success",
        "total_matches": len(enriched_matches),
        "matches": enriched_matches
    }

@app.post("/api/notion/sync")
async def sync_to_notion(payload: MatchRequest):
    matches = matcher.match(
        sector=payload.sector,
        stage=payload.stage,
        target_raise_gbp=payload.target_raise_gbp,
        geo=payload.geo,
        company_summary=payload.company_summary
    )
    res = notion_bridge.sync_batch_to_notion(matches, payload.company_name)
    return res

@app.post("/api/pitch-loop/analyze")
async def run_pitch_loop(payload: MeetingNotesRequest):
    res = pitch_loop.analyze_meeting_notes(
        partner_name=payload.partner_name,
        fund_name=payload.fund_name,
        meeting_raw_notes=payload.raw_notes
    )
    return res

@app.get("/api/vdr/assemble")
async def assemble_vdr_get(company_name: str = "Company X", raise_amount_gbp: int = 150000):
    res = vdr_builder.assemble_data_room(company_name, raise_amount_gbp)
    return {"status": "success", "vdr": res}

@app.post("/api/vdr/assemble")
async def assemble_vdr_post(payload: VDRRequest):
    res = vdr_builder.assemble_data_room(payload.company_name, payload.raise_amount_gbp)
    return {"status": "success", "vdr": res}

@app.post("/api/export-csv")
async def export_csv(payload: MatchRequest):
    matches = matcher.match(
        sector=payload.sector,
        stage=payload.stage,
        target_raise_gbp=payload.target_raise_gbp,
        geo=payload.geo,
        company_summary=payload.company_summary
    )
    
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "Match Score (%)", "Fund Name", "Location", "Stages", "Check Size Min (£)", "Check Size Max (£)", 
        "Lead Partner", "Partner Title", "Verified Email", "LinkedIn", "Portfolio", "Thesis", "Match Reasons"
    ])
    
    for m in matches:
        writer.writerow([
            m.get("match_score"),
            m.get("fund_name"),
            m.get("location"),
            ", ".join(m.get("stages", [])),
            m.get("check_size_min_gbp"),
            m.get("check_size_max_gbp"),
            m.get("lead_partner"),
            m.get("partner_title"),
            m.get("partner_email"),
            m.get("partner_linkedin"),
            ", ".join(m.get("portfolio", [])),
            m.get("thesis"),
            " | ".join(m.get("match_reasons", []))
        ])
        
    output.seek(0)
    return StreamingResponse(
        io.BytesIO(output.getvalue().encode("utf-8")),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={payload.company_name}_20agent_investors.csv"}
    )

# --- High-Precision Search Refinement & Platform Crawler Endpoints ---

@app.get("/api/investors/refined-search")
@app.post("/api/investors/refined-search")
async def api_refined_search(request: Request):
    """
    Refines investor platforms according to multi-dimensional criteria:
    Stage, Ticket Size, UK Tax Relief (SEIS/EIS), Sector, Dry Powder Recency.
    Supports both GET query parameters and POST JSON payloads.
    """
    if not search_refinement_engine:
        return {"status": "error", "message": "Search refinement engine not initialized."}

    accept = request.headers.get("accept", "")
    # If viewed directly in browser by human, redirect to the visual interactive cockpit
    if request.method == "GET" and "text/html" in accept and request.query_params.get("format") != "json":
        q = str(request.url.query)
        target_url = f"/?tab=tabRefinedSearch&{q}" if q else "/?tab=tabRefinedSearch"
        return RedirectResponse(url=target_url)
    
    if request.method == "POST":
        try:
            payload = await request.json()
        except Exception:
            payload = {}
    else:
        payload = dict(request.query_params)
    
    sectors_raw = payload.get("sectors")
    if isinstance(sectors_raw, str):
        sectors = [s.strip() for s in sectors_raw.split(",") if s.strip()]
    elif isinstance(sectors_raw, list):
        sectors = [str(s).strip() for s in sectors_raw if str(s).strip()]
    else:
        sectors = ["All"]

    custom_industry = str(payload.get("custom_industry", "") or "").strip()
    origination_market = str(payload.get("origination_market", "Global") or "Global").strip()
    target_market = str(payload.get("target_market", "UK") or "UK").strip()
    investor_type = str(payload.get("investor_type", "All") or "All").strip()
    stage = str(payload.get("stage", "Seed") or "Seed").strip()

    rev_raw = payload.get("revenue_generating", None)
    if isinstance(rev_raw, bool):
        revenue_generating = rev_raw
    elif str(rev_raw).lower() in ("true", "1", "yes"):
        revenue_generating = True
    elif str(rev_raw).lower() in ("false", "0", "no"):
        revenue_generating = False
    else:
        revenue_generating = None

    try:
        target_raise = int(payload.get("target_raise_gbp", 1000000))
    except (ValueError, TypeError):
        target_raise = 1000000

    try:
        min_prior_investments = max(0, int(payload.get("min_prior_investments", 0)))
    except (ValueError, TypeError):
        min_prior_investments = 0

    try:
        top_n = max(0, int(payload.get("top_n", payload.get("limit", 20))))
    except (ValueError, TypeError):
        top_n = 20

    uk_tax_only = str(payload.get("uk_tax_relief_only", "false")).lower() in ("true", "1", "yes")
    startup_wants_seis_eis = str(payload.get("startup_wants_seis_eis", "true")).lower() in ("true", "1", "yes")

    pw_raw = payload.get("point_weights")
    point_weights = dict(DEFAULT_POINT_WEIGHTS)
    if isinstance(pw_raw, dict):
        for k in DEFAULT_POINT_WEIGHTS:
            if k in pw_raw:
                try:
                    point_weights[k] = max(0, int(pw_raw[k]))
                except (ValueError, TypeError):
                    pass

    competitors_raw = payload.get("exclude_competitor_backers", [])
    if isinstance(competitors_raw, str):
        competitors = [c.strip() for c in competitors_raw.split(",") if c.strip()]
    else:
        competitors = competitors_raw

    filter_criteria = RefinedPlatformFilter(
        sectors=sectors or ["All"],
        custom_industry=custom_industry,
        origination_market=origination_market,
        stage=stage,
        revenue_generating=revenue_generating,
        target_raise_gbp=target_raise,
        uk_tax_relief_only=uk_tax_only,
        startup_wants_seis_eis=startup_wants_seis_eis,
        top_n=top_n,
        target_market=target_market,
        investor_type=investor_type,
        min_prior_investments=min_prior_investments,
        exclude_competitor_backers=competitors,
        point_weights=point_weights,
    )
    results = search_refinement_engine.execute_refined_search(filter_criteria)
    exclude_crm = str(payload.get("exclude_active_crm", "false")).lower() in ("true", "1", "yes")
    crm_map = get_all_crm_map()
    enriched_investors = [attach_crm_to_item(r.dict(), crm_map) for r in results]
    excluded_crm_count = 0
    if exclude_crm:
        filtered_out = [inv for inv in enriched_investors if inv.get("profile_stage") in INVESTOR_PROFILE_STAGES]
        excluded_crm_count = len(filtered_out)
        enriched_investors = [inv for inv in enriched_investors if inv.get("profile_stage") not in INVESTOR_PROFILE_STAGES]

    total_matched = len(enriched_investors)
    sliced = enriched_investors[:top_n] if top_n > 0 else enriched_investors
    return {
        "status": "success",
        "total_matched": total_matched,
        "returned_count": len(sliced),
        "top_n": top_n,
        "excluded_crm_count": excluded_crm_count,
        "criteria": filter_criteria.dict(),
        "point_weights": point_weights,
        "default_point_weights": DEFAULT_POINT_WEIGHTS,
        "available_sectors": search_refinement_engine.get_available_sectors(),
        "investors": sliced,
        "team_members": CRM_TEAM_MEMBERS,
        "profile_stages": list(INVESTOR_PROFILE_STAGES),
    }


@app.post("/api/investors/top20-benchmark")
async def api_top20_benchmark(payload: Dict[str, Any] = Body(default={})):
    """Tests 2-3 real UK cohort startup examples or a custom startup brief and returns strictly Top 20 most suitable investors."""
    if not search_refinement_engine:
        raise HTTPException(status_code=503, detail="Search engine not initialized")

    default_examples = [
        {
            "startup_name": "Cohort Benchmark 1 · UK CleanTech Pre-Seed (£400k SEIS/EIS)",
            "sectors": ["ClimateTech"],
            "custom_industry": "CleanTech, Decarbonisation, Carbon Accounting",
            "origination_market": "UK",
            "stage": "Pre-Seed",
            "revenue_generating": False,
            "target_raise_gbp": 400000,
            "uk_tax_relief_only": False,
            "startup_wants_seis_eis": True,
            "target_market": "UK",
            "investor_type": "All",
        },
        {
            "startup_name": "Cohort Benchmark 2 · UK B2B AI SaaS Seed (£800k Rev-Gen SEIS/EIS)",
            "sectors": ["B2B SaaS", "AI"],
            "custom_industry": "Enterprise AI, Workflow Automation",
            "origination_market": "UK",
            "stage": "Seed",
            "revenue_generating": True,
            "target_raise_gbp": 800000,
            "uk_tax_relief_only": False,
            "startup_wants_seis_eis": True,
            "target_market": "UK",
            "investor_type": "All",
        },
        {
            "startup_name": "Cohort Benchmark 3 · UK FinTech Pre-Seed (£300k SEIS/EIS)",
            "sectors": ["FinTech"],
            "custom_industry": "Payments, SME Treasury, Embedded Finance",
            "origination_market": "UK",
            "stage": "Pre-Seed",
            "revenue_generating": False,
            "target_raise_gbp": 300000,
            "uk_tax_relief_only": False,
            "startup_wants_seis_eis": True,
            "target_market": "UK",
            "investor_type": "All",
        },
    ]

    specs = default_examples if payload.get("run_suite") else [payload]
    benchmarks = []
    crm_map = get_all_crm_map()

    for spec in specs:
        fc = RefinedPlatformFilter(
            sectors=spec.get("sectors") or ["All"],
            custom_industry=str(spec.get("custom_industry", "") or ""),
            origination_market=str(spec.get("origination_market", "UK") or "UK"),
            stage=str(spec.get("stage", "Pre-Seed") or "Pre-Seed"),
            revenue_generating=spec.get("revenue_generating"),
            target_raise_gbp=int(spec.get("target_raise_gbp", 400000) or 400000),
            uk_tax_relief_only=bool(spec.get("uk_tax_relief_only", False)),
            startup_wants_seis_eis=bool(spec.get("startup_wants_seis_eis", True)),
            top_n=20,
            target_market=str(spec.get("target_market", "UK") or "UK"),
            investor_type=str(spec.get("investor_type", "All") or "All"),
        )
        matched = search_refinement_engine.execute_refined_search(fc)
        top20 = [attach_crm_to_item(r.dict(), crm_map) for r in matched[:20]]
        benchmarks.append({
            "startup_name": spec.get("startup_name") or "Custom Startup Benchmark",
            "criteria": fc.dict(),
            "total_pool_matched": len(matched),
            "top20_count": len(top20),
            "seis_eis_accredited_in_top20": sum(1 for r in top20 if "SEIS" in (r.get("uk_tax_relief") or "")),
            "investors": top20,
        })

    return {"status": "success", "benchmarks": benchmarks}


@app.post("/api/investors/export-top20-csv")
async def api_export_top20_csv(request: Request, payload: Dict[str, Any] = Body(default={})):
    """Exports the Top N (default 20) matched investors for Panagiotis / cohort outreach."""
    if not search_refinement_engine:
        raise HTTPException(status_code=503, detail="Search engine not initialized")
    fc = RefinedPlatformFilter(
        sectors=payload.get("sectors") or ["All"],
        custom_industry=str(payload.get("custom_industry", "") or ""),
        origination_market=str(payload.get("origination_market", "Global") or "Global"),
        stage=str(payload.get("stage", "Seed") or "Seed"),
        revenue_generating=payload.get("revenue_generating"),
        target_raise_gbp=int(payload.get("target_raise_gbp", 1000000) or 1000000),
        uk_tax_relief_only=bool(payload.get("uk_tax_relief_only", False)),
        startup_wants_seis_eis=bool(payload.get("startup_wants_seis_eis", True)),
        top_n=int(payload.get("top_n", 20) or 20),
        target_market=str(payload.get("target_market", "UK") or "UK"),
        investor_type=str(payload.get("investor_type", "All") or "All"),
        min_prior_investments=int(payload.get("min_prior_investments", 0) or 0),
    )
    matched = search_refinement_engine.execute_refined_search(fc)
    investors = [r.dict() for r in matched[: max(1, fc.top_n)]]
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Rank", "Investor / Fund", "Category", "HQ Location", "Match Score %", "SEIS/EIS Status", "Typical Check", "Lead Contact", "Role", "Email", "LinkedIn", "Thesis Fit Reason"])
    for idx, inv in enumerate(investors, start=1):
        dm = (inv.get("decision_makers") or [{}])[0]
        writer.writerow([
            idx,
            inv.get("fund_or_network_name", ""),
            inv.get("category", ""),
            inv.get("hq_location", ""),
            inv.get("match_score", 0),
            inv.get("uk_tax_relief", ""),
            inv.get("typical_check_range", ""),
            dm.get("name", ""),
            dm.get("title", ""),
            dm.get("email", ""),
            dm.get("linkedin", ""),
            inv.get("thesis_synergy_reason", ""),
        ])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=eupnea_top20_matched_investors.csv"},
    )

@app.post("/api/investors/live-crawl")
async def api_live_crawl(payload: Dict[str, str]):
    """
    Crawls an investor platform using browser-use (Compulsory Protocol) to verify intake state.
    """
    url = payload.get("url", "https://openvc.app")
    if not search_refinement_engine:
        return {"status": "error", "message": "Crawler not initialized."}
    
    crawl_result = await search_refinement_engine.crawl_platform_live(url)
    return {"status": "success", "result": crawl_result}

@app.get("/api/portfolio-deck")
async def api_get_portfolio_deck():
    """Returns the 5 cohort startups (3-Zone Working Deck), 6-criterion 1-5 rubric, saved weightings & roadmap."""
    weights_map = get_portfolio_weights_map()
    startups_out = []
    for s in portfolio_deck.PORTFOLIO_STARTUPS:
        code = s["code"]
        state_map = get_portfolio_match_state_map(code)
        vals = list(state_map.values())
        validated_n = sum(1 for v in vals if v.get("validation_status") == "validated")
        shared_n = sum(1 for v in vals if v.get("one_pager_shared"))
        interest_n = sum(1 for v in vals if v.get("confirmed_interest"))
        speaker_n = sum(1 for v in vals if v.get("speaking_slot_status") in ("offered", "confirmed"))
        startups_out.append({
            **s,
            "weights": weights_map.get(code, dict(portfolio_deck.DEFAULT_RUBRIC_WEIGHTS)),
            "roadmap_metrics": {
                "validated_count": validated_n,
                "shared_count": shared_n,
                "confirmed_interest_count": interest_n,
                "speaking_slots_count": speaker_n,
            },
        })
    return {
        "status": "success",
        "startups": startups_out,
        "rubric": portfolio_deck.SIX_CRITERIA_RUBRIC,
        "default_weights": portfolio_deck.DEFAULT_RUBRIC_WEIGHTS,
        "roadmap_steps": portfolio_deck.ROADMAP_STEPS,
    }


@app.get("/api/portfolio-deck/{code}/top20")
@app.post("/api/portfolio-deck/{code}/top20")
async def api_portfolio_top20(code: str, payload: Dict[str, Any] = Body(default={})):
    """Scores real verified UK investors 1-5 across all 6 Working Deck criteria and returns Top 20 + warm intro routes."""
    try:
        weights_map = get_portfolio_weights_map()
        saved_w = weights_map.get(code.strip().upper())
        custom_w = payload.get("weights") if isinstance(payload, dict) and isinstance(payload.get("weights"), dict) else saved_w
        top_n = int(payload.get("top_n", 20) or 20) if isinstance(payload, dict) else 20
        res = portfolio_deck.score_top20_for_startup(code, custom_weights=custom_w, top_n=top_n)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    state_map = get_portfolio_match_state_map(code)
    crm_map = get_all_crm_map()
    enriched = []
    for m in res["matches"]:
        norm_k = normalize_investor_key(m.get("investor_key") or m.get("investor_name", ""))
        st = state_map.get(norm_k) or state_map.get(m.get("investor_key", ""), {})
        m_with_crm = attach_crm_to_item({**m, "name": m.get("investor_name")}, crm_map)
        enriched.append({
            **m_with_crm,
            "validation_status": st.get("validation_status", "pending"),
            "warm_intro_route_effective": st.get("warm_intro_override") or m.get("warm_intro_route", ""),
            "warm_intro_override": st.get("warm_intro_override", ""),
            "one_pager_shared": bool(st.get("one_pager_shared", False)),
            "one_pager_shared_at": st.get("one_pager_shared_at", ""),
            "confirmed_interest": bool(st.get("confirmed_interest", False)),
            "speaking_slot_status": st.get("speaking_slot_status", "none"),
            "review_notes": st.get("review_notes", ""),
        })
    res["matches"] = enriched
    return {"status": "success", **res}


@app.post("/api/portfolio-deck/{code}/weights")
async def api_save_portfolio_weights(code: str, payload: Dict[str, Any] = Body(default={})):
    if not portfolio_deck.get_startup_by_code(code):
        raise HTTPException(status_code=404, detail="Startup not found")
    norm_w = portfolio_deck._normalize_weights(payload.get("weights") if isinstance(payload, dict) else None)
    save_portfolio_weights(code, norm_w)
    return {"status": "success", "startup_code": code.upper(), "weights": norm_w}


@app.post("/api/portfolio-deck/match-state")
async def api_update_portfolio_match_state(payload: Dict[str, Any] = Body(default={})):
    code = str(payload.get("startup_code", "")).strip().upper()
    inv_key = str(payload.get("investor_key", "")).strip()
    if not code or not inv_key:
        raise HTTPException(status_code=400, detail="startup_code and investor_key are required")
    saved = upsert_portfolio_match_state(
        startup_code=code,
        investor_key=inv_key,
        investor_name=str(payload.get("investor_name", "") or ""),
        validation_status=payload.get("validation_status"),
        warm_intro_override=payload.get("warm_intro_override"),
        one_pager_shared=payload.get("one_pager_shared"),
        confirmed_interest=payload.get("confirmed_interest"),
        speaking_slot_status=payload.get("speaking_slot_status"),
        review_notes=payload.get("review_notes"),
    )
    return {"status": "success", "state": saved}


@app.get("/api/portfolio-deck/{code}/one-pager", response_class=HTMLResponse)
async def api_portfolio_one_pager(code: str):
    """Serves the EXTERNAL investor-facing one-pager HTML (excludes Right Internal Notes)."""
    try:
        html_out = portfolio_deck.build_external_one_pager_html(code)
        return HTMLResponse(content=html_out)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app:app", host="127.0.0.1", port=8095, reload=True)
