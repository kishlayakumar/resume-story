from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from app.services.country_guide import country_guide, list_countries


async def get_country_guide(country: str | None = None) -> dict[str, Any]:
    """What a recruiter in a country expects: document name, paper size, length, photo, personal details, language, how pay is quoted and how to state the right to work.

    Pass a name or ISO code ("Germany", "DE"). known is false for a country that is not on
    file; the guide then holds safe defaults. Without country, lists the countries on file.
    """
    if country is None:
        return {
            "countries": [
                {"code": guide.code, "name": guide.name} for guide in list_countries()
            ]
        }
    if not country.strip():
        raise ToolError("country must not be empty.")
    return country_guide(country).model_dump()
