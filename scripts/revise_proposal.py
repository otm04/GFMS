"""Build the revised GFMS proposal with ReportLab (bundled artifact Python)."""

from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output/pdf/GFMS_Capstone_Proposal_Revised.pdf"
OUT.parent.mkdir(parents=True, exist_ok=True)
GREEN = colors.HexColor("#075e43")
INK = colors.HexColor("#172c24")
MUTED = colors.HexColor("#53665e")
PALE = colors.HexColor("#edf5f0")
styles = {
    "body": ParagraphStyle(
        "body", fontName="Helvetica", fontSize=9.5, leading=14, textColor=INK, spaceAfter=7
    ),
    "small": ParagraphStyle(
        "small", fontName="Helvetica", fontSize=8, leading=11.5, textColor=MUTED
    ),
    "heading": ParagraphStyle(
        "heading",
        fontName="Helvetica-Bold",
        fontSize=12,
        leading=16,
        textColor=GREEN,
        spaceBefore=13,
        spaceAfter=8,
    ),
    "title": ParagraphStyle(
        "title", fontName="Helvetica-Bold", fontSize=24, leading=28, textColor=GREEN, spaceAfter=10
    ),
    "label": ParagraphStyle(
        "label", fontName="Helvetica-Bold", fontSize=8, leading=11, textColor=GREEN, spaceAfter=8
    ),
    "white": ParagraphStyle(
        "white", fontName="Helvetica-Bold", fontSize=9, leading=13, textColor=colors.white
    ),
}
story = []


def p(text, style="body"):
    return Paragraph(text, styles[style])


def add(text, style="body"):
    story.append(p(text, style))


def heading(text):
    add(text, "heading")


def table(headers, rows, widths):
    data = [[p(x, "white") for x in headers]] + [[p(x, "small") for x in row] for row in rows]
    t = Table(data, colWidths=widths, hAlign="LEFT", repeatRows=1)
    t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), GREEN),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [PALE, colors.white]),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 9),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
                ("LINEBELOW", (0, 1), (-1, -1), 0.4, colors.HexColor("#d5e3da")),
            ]
        )
    )
    story.append(t)
    story.append(Spacer(1, 8))


add("COMPUTER SCIENCE  /  INDIVIDUAL SENIOR CAPSTONE", "label")
add("Gamified Financial<br/>Markets Simulator", "title")
add("<b>GFMS</b> | Software engineering, financial analytics, and game design")
add(
    "Revised proposal - 30 September 2026 | Scope changes proposed for supervisor approval", "small"
)
heading("1. Project abstract")
add(
    "GFMS is an educational web platform for simulated stock trading using virtual capital. It combines a professional trading dashboard, auditable order execution, portfolio analytics, and defined trading challenges. Students can evaluate trading decisions without committing real money. The project emphasizes reliable full-stack engineering and correct implementation of faculty-reviewed financial models."
)
heading("2. Scope and delivery approach")
add(
    "One Computer Science student will deliver a tested, deployable educational prototype over 14 weeks. The required scope below is the delivery baseline; stretch goals are attempted only after the baseline passes its acceptance checks. The interface will be in English, with a dark theme, dark emerald accents, and GFMS branding."
)
table(
    ["Required component", "Minimum deliverable"],
    [
        [
            "Accounts and trading",
            "Registration, authentication, virtual USD accounts, whole-share stock market orders, holdings, order history, and a cash ledger. No borrowing, short selling, or partial fills in the baseline.",
        ],
        [
            "Market data",
            "One provider adapter, timestamps, quote freshness checks, caching, and explicit unavailable/stale states. A synthetic-data mode supports repeatable demonstrations and tests.",
        ],
        [
            "Analytics",
            "Portfolio valuation, realized/unrealized P&amp;L, maximum drawdown, and Sharpe ratio from stored valuation observations. A separate Black-Scholes calculator for European options, including Delta and Gamma, uses faculty-reviewed inputs and reference cases.",
        ],
        [
            "Gamification",
            "One defined trading challenge, a leaderboard, and at least three rule-based badges. Rules reward disciplined participation and risk constraints, not trade volume alone.",
        ],
        [
            "Instructor controls",
            "A minimal instructor workflow to create a competition, set initial virtual capital, enroll students, and view standings. Role-based access separates instructor and student actions.",
        ],
    ],
    [117, 394],
)
add(
    "Stretch goals: historical replay, limit and stop-loss orders, options trading and portfolio Greeks, XP/levels, configurable asset restrictions, and streaming updates.",
    "small",
)

story.append(PageBreak())
add("GFMS  /  TECHNICAL DESIGN AND VALIDATION", "label")
heading("3. Technology and execution model")
table(
    ["Layer", "Selected approach"],
    [
        [
            "Frontend",
            "Responsive HTML, CSS, and JavaScript served by FastAPI. React/Next.js and Tailwind remain optional architectural changes, rather than baseline requirements.",
        ],
        [
            "Backend",
            "Python, FastAPI, SQLAlchemy, and Alembic migrations. Separate authentication, market-data, trading, and portfolio modules.",
        ],
        [
            "Database",
            "PostgreSQL for application data. SQLite remains available for local fallback and testing; it is not the primary deployed database.",
        ],
        [
            "Market updates",
            "Provider quotes fetched on demand with an in-process cache. Display the data source and quote age. Redis and WebSockets are optional extensions.",
        ],
        [
            "Security and arithmetic",
            "Hashed passwords, expiring sessions, ownership checks, transactional updates, and fixed-scale monetary arithmetic. Deployment requires HTTPS and authentication throttling.",
        ],
    ],
    [117, 394],
)
add(
    "Orders simulate fills at a server-validated reference quote; they are not routed to an exchange and do not reproduce liquidity, spread, or slippage. Data availability and latency depend on the selected provider and access plan. The final specification will define quote-age thresholds and the market-hours policy."
)
heading("4. Financial-model specification")
add(
    "Before implementation, the student and supervisor will agree on model inputs, assumptions, observation frequency, and validation cases. Sharpe ratio requires a specified return series, risk-free rate, annualization convention, and minimum sample count; insufficient observations or zero variance must return an explicit unavailable result. Maximum drawdown uses the observed portfolio-value series."
)
add(
    "Competition participants must use the same valuation schedule and scoring rules. The proposed leaderboard uses Sharpe ratio only after eligibility requirements are met; otherwise it displays insufficient history. Badges require explicit, testable thresholds. A Black-Scholes calculator does not imply executable options trading or portfolio-level Greeks."
)
heading("5. Acceptance criteria")
for text in [
    "<b>Account integrity:</b> initial funding occurs once; users cannot access another user's account; logout and expiry invalidate sessions.",
    "<b>Trading integrity:</b> insufficient cash/shares and stale quotes cannot produce fills. Concurrent orders cannot overspend; repeated request keys cannot execute twice.",
    "<b>Auditability:</b> orders, fills, holdings, and cash changes commit together or roll back together. Cash balances reconcile with ledger entries.",
    "<b>Analytical accuracy:</b> valuation and model results match agreed reference cases within documented tolerances; missing data is visibly identified.",
    "<b>Educational workflow:</b> challenge participation, badge rules, leaderboard eligibility, and instructor permissions pass scenario-based tests.",
    "<b>Usability:</b> registration, sign-in, buy/sell, portfolio, and history flows are checked on desktop and mobile layouts; deployment and setup are reproducible.",
]:
    add(text)

story.append(PageBreak())
add("GFMS  /  DELIVERY PLAN AND EVALUATION", "label")
heading("6. Individual roadmap")
table(
    ["Timeline", "Core deliverables and completion evidence"],
    [
        [
            "Weeks 1-3\nCore engine",
            "Schema and migrations; authentication; virtual cash execution; provider connection. Demonstrate register, buy, sell, and ledger reconciliation with valid provider quotes.",
        ],
        [
            "Weeks 4-7\nAnalytics",
            "Dashboard refinement; stored valuation observations; P&amp;L, drawdown, and Sharpe calculations; standalone options calculator. Validate against faculty reference cases.",
        ],
        [
            "Weeks 8-11\nGamification",
            "One competition, leaderboard eligibility, three badges, minimal instructor controls, and role checks. Verify the complete student/instructor workflow.",
        ],
        [
            "Weeks 12-14\nDelivery",
            "Deployment hardening, end-to-end checks, final report, user manual, and defense preparation. Produce a reproducible demonstration and document limitations.",
        ],
    ],
    [117, 394],
)
add(
    "Testing, version control, design notes, and documentation run throughout all phases. Stretch work must not displace baseline validation or final reporting.",
    "small",
)
heading("7. Expected outcomes and deliverables")
add(
    "A functional, deployed educational prototype; a documented source repository with automated tests; a technical specification with architecture, database ERD, and API definitions; a financial-model validation report; a user guide; and a final presentation. The student should be able to explain the architecture, calculations, trade-offs, and limitations during the defense."
)
heading("8. Faculty mentorship and support")
add(
    "The advising faculty will supply or review financial formulas, pricing assumptions, and reference examples, as described in the original proposal. Weekly check-ins will review scope, model validation, technical decisions, and delivery risks. Required-versus-stretch classification and leaderboard rules should be confirmed with the supervisor."
)
heading("9. Individual evaluation criteria")
table(
    ["Criterion", "Weight", "Evidence"],
    [
        [
            "Full-stack architecture",
            "30%",
            "Modularity, schema design, transaction safety, and API behavior.",
        ],
        [
            "Accuracy and integration",
            "30%",
            "Order correctness, provider integration, and validated financial models.",
        ],
        [
            "UI/UX and gamification",
            "20%",
            "Usable dashboard, clear state feedback, and functioning challenge rules.",
        ],
        [
            "Documentation and report",
            "20%",
            "Technical specification, validation evidence, user guide, and defense.",
        ],
    ],
    [155, 60, 296],
)
heading("Implementation status - 30 September 2026")
add(
    "Implemented locally: dashboard, authentication, simulated market orders, portfolio P&amp;L, audit ledger, PostgreSQL migration, and automated tests. Synthetic quotes are active; a provider adapter exists but real-key verification is pending. Options/risk extensions, gamification, instructor controls, and deployment remain planned. Existing implementation does not imply full proposal completion.",
    "small",
)


def footer(canvas, doc):
    canvas.saveState()
    canvas.setFillColor(GREEN)
    canvas.rect(42, A4[1] - 24, 511, 4, fill=1, stroke=0)
    canvas.setStrokeColor(colors.HexColor("#d5e3da"))
    canvas.line(42, 38, 553, 38)
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(MUTED)
    canvas.drawString(42, 25, "GFMS | Individual capstone | Revised proposal for supervisor review")
    canvas.drawRightString(553, 25, f"{doc.page} / 3")
    canvas.restoreState()


SimpleDocTemplate(
    str(OUT),
    pagesize=A4,
    rightMargin=42,
    leftMargin=42,
    topMargin=40,
    bottomMargin=52,
    title="GFMS - Revised Capstone Proposal",
    author="",
).build(story, onFirstPage=footer, onLaterPages=footer)
print(OUT)
