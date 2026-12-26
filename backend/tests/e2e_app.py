"""The real application for the browser tests, with the internet refused and two more routes."""

from app.tools.check_demo import refuse_the_internet

# Before the application, so that nothing can connect while it is being imported.
attempts = refuse_the_internet()

from starlette.routing import Mount  # noqa: E402

from app.main import app  # noqa: E402
from app.voice.turns import turn_state  # noqa: E402


@app.get("/api/test/turn")
def turn(text: str) -> dict[str, str]:
    """The tests script what the recogniser heard. Its reply also says whether that is finished."""
    return {"turn": turn_state(text)}


@app.get("/api/test/outside")
def outside() -> list[str]:
    """Every host other than this computer that the server has tried to reach."""
    return attempts


# The built pages answer every address that is left, so they come last.
app.router.routes.sort(key=lambda route: isinstance(route, Mount))
