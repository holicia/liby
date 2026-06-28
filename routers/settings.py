from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Request
import config
from templates_env import templates
from services.yt_cookies import cookie_status

router = APIRouter(prefix="/api/settings", tags=["settings"])

KST = ZoneInfo("Asia/Seoul")
UTC = ZoneInfo("UTC")


@router.get("/cost")
async def get_cost_widget(request: Request):
    from services.storage import get_monthly_cost, get_monthly_call_count
    claude_cost = await get_monthly_cost(config.DB_PATH, "claude")
    gpt_cost = await get_monthly_cost(config.DB_PATH, "gpt")
    claude_cli_count = await get_monthly_call_count(config.DB_PATH, "claude-cli")
    codex_cli_count = await get_monthly_call_count(config.DB_PATH, "codex-cli")
    return templates.TemplateResponse(
        request, "partials/api_cost.html",
        {
            "claude_cost": claude_cost,
            "claude_limit": config.CLAUDE_MONTHLY_LIMIT_USD,
            "gpt_cost": gpt_cost,
            "gpt_limit": config.GPT_MONTHLY_LIMIT_USD,
            "claude_cli_count": claude_cli_count,
            "codex_cli_count": codex_cli_count,
        },
    )


@router.get("/usage")
async def usage_report(request: Request):
    from services.storage import (
        get_monthly_cost, list_recent_api_costs,
        aggregate_daily_costs, aggregate_monthly_costs,
        get_monthly_call_count,
    )
    claude_cost = await get_monthly_cost(config.DB_PATH, "claude")
    gpt_cost = await get_monthly_cost(config.DB_PATH, "gpt")
    claude_cli_count = await get_monthly_call_count(config.DB_PATH, "claude-cli")
    codex_cli_count = await get_monthly_call_count(config.DB_PATH, "codex-cli")
    rows = await list_recent_api_costs(config.DB_PATH, limit=100)
    for r in rows:
        raw = r.get("recorded_at")
        if raw:
            try:
                dt = datetime.fromisoformat(raw).replace(tzinfo=UTC)
                r["recorded_at_kst"] = dt.astimezone(KST).strftime("%Y-%m-%d %H:%M")
            except (ValueError, TypeError):
                r["recorded_at_kst"] = raw
        else:
            r["recorded_at_kst"] = ""
    daily = await aggregate_daily_costs(config.DB_PATH, days=30)
    monthly = await aggregate_monthly_costs(config.DB_PATH, months=12)
    daily_max = max((d["total"] for d in daily), default=0.0)
    monthly_max = max((m["total"] for m in monthly), default=0.0)
    return templates.TemplateResponse(
        request, "usage.html",
        {
            "claude_cost": claude_cost,
            "claude_limit": config.CLAUDE_MONTHLY_LIMIT_USD,
            "gpt_cost": gpt_cost,
            "gpt_limit": config.GPT_MONTHLY_LIMIT_USD,
            "claude_cli_count": claude_cli_count,
            "codex_cli_count": codex_cli_count,
            "rows": rows,
            "daily": daily,
            "monthly": monthly,
            "daily_max": daily_max,
            "monthly_max": monthly_max,
            "cookie_status": cookie_status(),
        },
    )
