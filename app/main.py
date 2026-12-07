from fastapi import Depends, FastAPI, Request, status
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routes import appointments, doctors, patients
from app.db.session import get_db
from app.exceptions import register_exception_handlers

app = FastAPI(
    title="SIDocAppointments API",
    description="Clinic booking API: doctors, availability and appointments.",
    version="0.1.0",
)

# Attaching exception handlers to app
register_exception_handlers(app)
app.include_router(doctors.router)
app.include_router(appointments.router)
app.include_router(patients.router)



SKYLINE = r'''
                                                               .-""""-.
        *                     .                     *        .'        '.
                     |                                      /            \
   .                 |                .                    |              |
                    /_\                          *          \            /
        *          |:::|                                     '.        .'
                   |:::|               ___________             '-....-'
                   |:::|              (___________)
     ______        |:::|                |||||||||        /|
    |######|      _|:::|_               |||||||||       / |      .
    |######|     |:::::::|    _____     |||||||||      /  |
    |######|  __ |:::::::|   |:::::|    |||||||||     /:::|   ______
    |######| |::||:::::::|   |:::::|    |||||||||    |::::|  |::::::|
 __ |######| |::||:::::::| _ |:::::|    |||||||||    |::::|  |::::::|  __
|::||######|_|::||:::::::||#||:::::|___/=========\___|::::|__|::::::|_|::|
|::||######|:|::||:::::::||#||:::::|::/===========\::|::::|::|::::::|:|::|
|::||######|:|::||:::::::||#||:::::|:/_____________\:|::::|::|::::::|:|::|

   ___.______                                                ______.___
  (__   __   __)        N  A  I  R  O  B  I               (__   __   __)
     \/  \/                                                   \/  \/
       ||                                                       ||
_______||_______________________________________________________||________
'''

TERMINAL_TEXT = SKYLINE + """
  Clinic Booking API
  Malik Ibrahim · Savannah Informatics backend developer assessment

  Docs      /docs
  Health    /health
  GitHub    https://github.com/nerbrain/SIDocAppointments

  Try:
    curl "<this-host>/doctors/1/availability?date=YYYY-MM-DD"
"""

LANDING_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Clinic Booking API</title>
  <style>
    body {{ font-family: system-ui, sans-serif; max-width: 720px; margin: 3rem auto; padding: 0 1rem; color: #1f2937; line-height: 1.6; }}
    pre.skyline {{ background: #0f172a; color: #fbbf24; padding: 1rem; border-radius: 8px; overflow-x: auto; font-size: 12px; line-height: 1.2; }}
    h1 {{ margin-bottom: .25rem; }}
    .sub {{ color: #6b7280; margin-top: 0; }}
    a.btn {{ display: inline-block; margin: .25rem .5rem .25rem 0; padding: .5rem 1rem; border-radius: 6px; background: #2563eb; color: #fff; text-decoration: none; }}
    a.btn.alt {{ background: #e5e7eb; color: #1f2937; }}
    code {{ background: #f3f4f6; padding: .1rem .35rem; border-radius: 4px; }}
    li {{ margin: .25rem 0; }}
  </style>
</head>
<body>
  <pre class="skyline">{skyline}</pre>
  <h1>Clinic Booking API</h1>
  <p class="sub">Malik Ibrahim · Savannah Informatics backend developer assessment</p>
  <p>
    <a class="btn" href="/docs">Try it in Swagger</a>
    <a class="btn alt" href="/redoc">ReDoc</a>
    <a class="btn alt" href="/health">Health</a>
    <a class="btn alt" href="https://github.com/nerbrain/SIDocAppointments">GitHub</a>
  </p>
  <h3>Endpoints</h3>
  <ul>
    <li><code>GET /doctors/{{id}}/availability?date=YYYY-MM-DD</code></li>
    <li><code>POST /appointments</code></li>
    <li><code>PATCH /appointments/{{id}}/cancel</code></li>
    <li><code>PATCH /appointments/{{id}}/reschedule</code></li>
    <li><code>GET /patients/{{id}}/appointments</code></li>
  </ul>
  <p>Doctors 1–5 and patients 1–3 are seeded. Slots are 30 minutes, Mon–Fri 08:00–16:00 and Sat 08:00–12:00 (Africa/Nairobi).</p>
  <p class="sub">Tip: <code>curl</code> this page from a terminal.</p>
</body>
</html>
"""


@app.get("/", include_in_schema=False)
async def root(request: Request):
    user_agent = request.headers.get("user-agent", "").lower()
    if user_agent.startswith(("curl", "wget", "httpie")):
        return PlainTextResponse(TERMINAL_TEXT)
    return HTMLResponse(LANDING_HTML.format(skyline=SKYLINE))


# Health
@app.get("/health", tags=["health"])
async def health(db: AsyncSession = Depends(get_db)):
    try:
        await db.execute(text("SELECT 1"))
    except Exception:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "error", "database": "unreachable"},
        )
    return {"status": "ok", "database": "ok"}