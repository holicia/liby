"""Shared Jinja2Templates instance with custom filters."""
import json
from fastapi.templating import Jinja2Templates
import config

templates = Jinja2Templates(directory="templates")
templates.env.filters["fromjson"] = json.loads
templates.env.globals["export_warn_chars"] = config.EXPORT_WARN_CHARS
