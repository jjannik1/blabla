from fastapi import FastAPI, Request, Form, Depends, Cookie
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from jose import jwt, JWTError
from database import users_collection, posts_collection
from auth import hash_password, verify_password, create_token, SECRET_KEY, ALGORITHM
from bson import ObjectId

app = FastAPI()

app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")


# ------------------------
# Obtener usuario actual
# ------------------------
async def get_current_user(token: str = Cookie(None)):
    if not token:
        return None
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        user = await users_collection.find_one({"username": payload["sub"]})
        return user
    except JWTError:
        return None


# ------------------------
# HOME
# ------------------------
@app.get("/", response_class=HTMLResponse)
async def home(request: Request, user=Depends(get_current_user)):
    
    if user:
        followed = user.get("following", [])
        posts = posts_collection.find({
            "$or": [
                {"author": {"$in": followed}},
                {"public": True}
            ]
        })
    else:
        posts = posts_collection.find({"public": True})

    posts_list = await posts.to_list(50)

    return templates.TemplateResponse("home.html", {
        "request": request,
        "user": user,
        "posts": posts_list
    })


# ------------------------
# LOGIN
# ------------------------
@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    return templates.TemplateResponse("login.html", {"request": request})


@app.post("/login")
async def login(username: str = Form(...), password: str = Form(...)):
    user = await users_collection.find_one({"username": username})
    if not user or not verify_password(password, user["password"]):
        return RedirectResponse("/login", status_code=302)

    token = create_token({"sub": username})
    response = RedirectResponse("/", status_code=302)
    response.set_cookie("token", token, httponly=True)
    return response


# ------------------------
# REGISTER
# ------------------------
@app.get("/register", response_class=HTMLResponse)
async def register_page(request: Request):
    return templates.TemplateResponse("register.html", {"request": request})


@app.post("/register")
async def register(username: str = Form(...), email: str = Form(...), password: str = Form(...)):

    existing = await users_collection.find_one({"username": username})
    if existing:
        return RedirectResponse("/register", status_code=302)

    await users_collection.insert_one({
        "username": username,
        "email": email,
        "password": hash_password(password),
        "following": []
    })

    return RedirectResponse("/login", status_code=302)


# ------------------------
# PROFILE
# ------------------------
@app.get("/profile/{username}", response_class=HTMLResponse)
async def profile(username: str, request: Request, user=Depends(get_current_user)):

    profile_user = await users_collection.find_one({"username": username})
    if not profile_user:
        return RedirectResponse("/", status_code=302)

    posts = await posts_collection.find({"author": username}).to_list(50)

    return templates.TemplateResponse("profile.html", {
        "request": request,
        "user": user,
        "profile": profile_user,
        "posts": posts
    })


# ------------------------
# SEARCH
# ------------------------
@app.get("/search", response_class=HTMLResponse)
async def search(request: Request, q: str = ""):

    users = []
    if q:
        users = await users_collection.find({
            "username": {"$regex": q, "$options": "i"}
        }).to_list(20)

    return templates.TemplateResponse("search.html", {
        "request": request,
        "users": users
    })


# ------------------------
# CONFIG
# ------------------------
@app.get("/config", response_class=HTMLResponse)
async def config_page(request: Request, user=Depends(get_current_user)):
    if not user:
        return RedirectResponse("/login", status_code=302)

    return templates.TemplateResponse("config.html", {
        "request": request,
        "user": user
    })
