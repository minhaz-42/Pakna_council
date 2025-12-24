from fastapi import FastAPI

app = FastAPI(
    title="Pakna Council API",
    version="0.1.0",
    description="API surface for planning AI governance cycles",
)


@app.get("/", tags=["health"])
async def health_check():
    return {
        "service": "Pakna Council API",
        "status": "healthy",
        "next_actions": [
            "POST /proposals to seed a review",
            "GET /cycles to inspect ongoing deliberations",
        ],
    }


@app.get("/pillars", tags=["meta"])
async def pillars():
    return {
        "pillars": [
            "Transparency",
            "Multi-perspective debate",
            "Evidence-first resolution",
        ]
    }
