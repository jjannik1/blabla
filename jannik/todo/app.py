from fastapi import FastAPI, Request
from fastapi.templating import Jinja2Templates
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
import asyncio

app = FastAPI()

templates = Jinja2Templates(directory="templates")
app.mount("/static", StaticFiles(directory="static"), name="static")


# Fake async "database call"
async def get_numbers():
    await asyncio.sleep(1)  # simulate slow I/O
    return [1, 2, 3, 4, 5]


@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    numbers = await get_numbers()
    total = sum(numbers)

    return templates.TemplateResponse(
        "index.html",
        {
            "request": request,
            "numbers": numbers,
            "total": total
        }
    )
