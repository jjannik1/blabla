from fastapi import FastAPI, Request, Form
from fastapi.templating import Jinja2Templates
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
#import asyncio
#from pymongo import MongoClient
#from datetime import date, datetime
#from bson.objectid import ObjectId
#from passlib.hash import pbkdf2_sha256

app = FastAPI()
# Clave mongodb
#app.secret_key = "clave_super_secreta"

#Conexion mongodb
#online = MongoClient("ruta-servidor-mongo")
#app.db = online.social

#Variables para enseñar en la pagina web (provisional)
#nombre_admin = "Jannik"
#dbname = "Red Social"
#fecha = date.today()

templates = Jinja2Templates(directory="templates")
app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/", response_class=HTMLResponse)
async def home(request: Request):

    return templates.TemplateResponse(
        "index.html",
        {
            "request": request,
        }
    )

#@app.post("/login",response_class=HTMLResponse)
#async def login_user(email: str = Form(...), password: str = Form(...)):

#    user = app.db.users.find_one()
#    return user


@app.get("/login", response_class=HTMLResponse)
async def login(request: Request):

    return templates.TemplateResponse(
        "login.html", {
            "request": request
        }
    )

@app.get("/register", response_class=HTMLResponse)
async def register(request: Request):
    return templates.TemplateResponse(
        "register.html",{
            "request": request
        }
    )

#@app.post("/register")
#async def register(
#    name: str = Form(...),
#    email: str = Form(...),
#    password: str = Form(...)
#):
#   print(name,email,password)
#
#  return RedirectResponse(
#       url="/login",
#        status_code=303
#    )

#@app.post("/register")
#async def register_user(
#    name: str = Form(None),
#    surname: str = Form(None),
#    username: str = Form(None),
#    password: str = Form(None),
#    date: str = Form(None),
#    email: str = Form(None),
#    location: str = Form(None)
#):
#    return {
#        "name": name,
#        "surname": surname,
#        "username": username,
#        "password": password,
#        "date": date,
#        "email": email,
#        "location": location
#    }

@app.get("/config", response_class=HTMLResponse)
async def config(request: Request):

    return templates.TemplateResponse(
        "config.html",{
            "request":request
        }
    )

@app.get("/profile",response_class=HTMLResponse)
async def profile(request: Request):
    return templates.TemplateResponse(
        "profile.html",{
            "request": request
        }
    )

@app.get("/search",response_class=HTMLResponse)
async def search(request: Request):
    return templates.TemplateResponse(
        "search.html",{
        "request": request}
    )