from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from .endpoints import router as ci_cd_router  # Import relatif

app = FastAPI(title="CI/CD Server API")

# Configuration CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(ci_cd_router, prefix="/api/v1/ci-cd", tags=["CI/CD"])

@app.get("/")
async def root():
    return {"message": "CI/CD Server API"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(".fastapi.main:app", host="0.0.0.0", port=8000, reload=True)