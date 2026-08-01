from fastapi import FastAPI

app = FastAPI()


@app.get("/")
def root():
    return {
        "application": "InspectWP",
        "version": "0.0.1",
        "status": "Running"
    }