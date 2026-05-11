from motor.motor_asyncio import AsyncIOMotorClient
from fastapi import FastAPI, Form, Request, HTTPException, Query, UploadFile, File
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware
from passlib.hash import pbkdf2_sha256
from datetime import datetime
from bson.objectid import ObjectId
from random import sample
from starlette.middleware.base import BaseHTTPMiddleware
import shutil
import os
from uuid import uuid4
import random
from fastapi import WebSocket, WebSocketDisconnect

MAX_PENDING_MESSAGES = 3
MAX_IMAGE_SIZE = 10 * 1024 * 1024      # 10MB
MAX_VIDEO_SIZE = 50 * 1024 * 1024      # 50MB

ALLOWED_IMAGE_TYPES = ["image/jpeg", "image/png", "image/webp", "image/gif"]
ALLOWED_VIDEO_TYPES = ["video/mp4", "video/webm"]

UPLOAD_DIR_IMAGES = "static/uploads/post_images"
UPLOAD_DIR_VIDEOS = "static/uploads/post_videos"
FEED_PAGE_LIMIT = 10

os.makedirs(UPLOAD_DIR_IMAGES, exist_ok=True)
os.makedirs(UPLOAD_DIR_VIDEOS, exist_ok=True)

# =====================================================
# APP CONFIG
# =====================================================

app = FastAPI()
templates = Jinja2Templates(directory="templates")

app.mount("/static", StaticFiles(directory="static"), name="static")
app.add_middleware(SessionMiddleware, secret_key="supersecreto")

UPLOAD_DIR = "static/uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)

# =====================================================
# DATABASE
# =====================================================

MONGO_URL = "mongodb+srv://jjen527:35OpRHzih8l1N14m@jjannik.aliwych.mongodb.net/"
client = AsyncIOMotorClient(MONGO_URL)

db = client["social"]
users_collection = db["usuarios"]
posts_collection = db["post"]
comments_collection = db["comentarios"]
conversations_collection = db["conversation"]
messages_collection = db["messages"]

# =====================================================
# MIDDLEWARE USER
# =====================================================
# Primero SessionMiddleware



# =====================================================
# AUTH
# =====================================================

@app.get("/register", response_class=HTMLResponse)
async def register(request: Request):
    return templates.TemplateResponse(request,"register.html", {"request": request})


@app.post("/register")
async def register_user(
    request: Request,
    username: str = Form(...),
    email: str = Form(...),
    password: str = Form(...),
    name: str = Form(...),
    surname1: str = Form(...),
    surname2: str = Form(None),
    profile_image: UploadFile = File(...),
    location: str = Form(...)  # <--- nuevo campo

):
    if await users_collection.find_one({"email": email}):
        return templates.TemplateResponse("register.html", {"request": request, "error": "Email ya registrado"})

    if await users_collection.find_one({"username": username}):
        return templates.TemplateResponse("register.html", {"request": request, "error": "Usuario ya en uso"})

    filename = f"{username}_{profile_image.filename}"
    file_path = os.path.join(UPLOAD_DIR, filename)

    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(profile_image.file, buffer)

    hashed_password = pbkdf2_sha256.hash(password)

    await users_collection.insert_one({
    "username": username,
    "email": email,
    "password": hashed_password,
    "name": name,
    "surname1": surname1,
    "surname2": surname2,
    "profile_image": f"/static/uploads/{filename}",
    "followers": [],
    "following": [],
    "register_date": datetime.utcnow(),
    "rol": "user",
    "state": "active",
    "theme": "light",
    "location": location  # <--- guardar localidad
})


    return RedirectResponse("/login", status_code=303)


@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    return templates.TemplateResponse(request, "login.html", {"request": request})


@app.post("/login")
async def login_user(request: Request, username: str = Form(...), password: str = Form(...)):
    user = await users_collection.find_one({"username": username})

    if not user:
        return templates.TemplateResponse(request, "login.html", {"request": request, "error": "Usuario no encontrado"})

    if user.get("state") == "blocked":
        return templates.TemplateResponse(request, "login.html", {"request": request, "error": "Cuenta bloqueada"})

    if not pbkdf2_sha256.verify(password, user["password"]):
        return templates.TemplateResponse(request, "login.html", {"request": request, "error": "Contraseña incorrecta"})

    request.session["user"] = {
        "id": str(user["_id"]),
        "username": user["username"],
        "email": user["email"],
        "rol": user.get("rol", "user"),
        "location": user["location"]
    }

    return RedirectResponse("/", status_code=303)



@app.get("/logout")
async def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/login")

# =====================================================
# HOME
# =====================================================

@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    user = request.session.get("user")
    posts = []

    if user:
        user_obj_id = ObjectId(user["id"])
        user_data = await users_collection.find_one({"_id": user_obj_id})

        following_ids = user_data.get("following", [])
        following_obj_ids = []

        for uid in following_ids:
            try:
                following_obj_ids.append(ObjectId(uid))
            except Exception:
                pass  # ignorar si no es ObjectId válido

        # Buscamos posts:
        # 1. Públicos
        # 2. Privados de los que sigo
        # 3. Mis propios privados
        cursor = posts_collection.find({
            "$or": [
                {"visibility": "public"},
                {"visibility": "private", "userId": {"$in": following_obj_ids}},
                {"userId": user_obj_id}  # siempre ver mis posts privados
            ]
        }).sort("creacionDate", -1)

        posts = await cursor.to_list(length=20)

    else:
        # Usuario no logueado: solo posts públicos
        cursor = posts_collection.find({"visibility": "public"}).sort("creacionDate", -1)
        posts = await cursor.to_list(length=20)

    # Enriquecemos los posts con usuario, comentarios y likes
    enriched_posts = []
    for post in posts:
        post_user = await users_collection.find_one({"_id": post["userId"]})
        if not post_user:
            continue

        post["username"] = post_user["username"]
        post["profile_image"] = post_user.get("profile_image")

        # Comentarios completos
        comment_objects = []
        for comment_id in post.get("comments", []):
            comment = await comments_collection.find_one({"_id": comment_id})
            if comment:
                comment_user = await users_collection.find_one({"_id": comment["userId"]})
                comment["username"] = comment_user["username"] if comment_user else "Usuario"
                comment["userId"] = str(comment["userId"])
                from datetime import timezone

# dentro del for comment
                if "creationDate" in comment:
                    dt = comment["creationDate"]

    # Aseguramos que es UTC
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=timezone.utc)

                    comment["creationDateFormatted"] = dt.strftime("%H:%M %d/%m/%y")
                comment_objects.append(comment)

        post["comment_objects"] = comment_objects
        post["likes_count"] = len(post.get("likes", []))

        enriched_posts.append(post)

    return templates.TemplateResponse(request, "home.html", {
        "request": request,
        "user": user,
        "posts": enriched_posts
    })




# =====================================================
# PROFILE
# =====================================================

@app.get("/profile/{userid}", response_class=HTMLResponse)
async def profile(request: Request, userid: str):
    user_data = await users_collection.find_one({"_id": ObjectId(userid)})
    if not user_data:
        raise HTTPException(status_code=404)

    session_user = request.session.get("user")

    # 👇 Si es dueño del perfil o admin → ver todo
    if session_user and (
        session_user["id"] == userid or
        session_user.get("rol") == "admin"
    ):
        query = {"userId": ObjectId(userid)}

    # 👇 Si es otro usuario o no está logueado → solo públicos
    else:
        query = {
            "userId": ObjectId(userid),
            "visibility": "public"
        }

    posts_cursor = posts_collection.find(query).sort("creacionDate", -1)
    posts = await posts_cursor.to_list(length=50)

    return templates.TemplateResponse(request, "profile.html", {
        "request": request,
        "user": user_data,
        "posts": posts
    })

# =====================================================
# CONFIG
# =====================================================

@app.get("/config", response_class=HTMLResponse)
async def config_page(request: Request):
    user = request.session.get("user")
    if not user:
        return RedirectResponse(request, "/login", status_code=303)

    user_data = await users_collection.find_one({"_id": ObjectId(user["id"])})

    return templates.TemplateResponse(request, "config.html", {
        "request": request,
        "user": user_data
    })


@app.post("/config")
async def update_config(
    request: Request,
    username: str = Form(None),
    name: str = Form(None),
    surname1: str = Form(None),
    surname2: str = Form(None),
    email: str = Form(None),
    theme: str = Form(None),
    location: str = Form(None),
    current_password: str = Form(None),
    new_password: str = Form(None),
    profile_image: UploadFile = File(None)  # 👈 NUEVO
):
    user = request.session.get("user")
    if not user:
        return RedirectResponse("/login", status_code=303)

    user_id = ObjectId(user["id"])
    user_data = await users_collection.find_one({"_id": user_id})

    update_data = {}

    # =========================
    # CAMBIO FOTO PERFIL
    # =========================
    if profile_image and profile_image.filename:

        # borrar foto anterior si no es default
        old_image = user_data.get("profile_image")
        if old_image and "default.png" not in old_image:
            old_path = old_image.replace("/static/", "static/")
            if os.path.exists(old_path):
                os.remove(old_path)

        filename = f"{user_data['username']}_{profile_image.filename}"
        file_path = os.path.join(UPLOAD_DIR, filename)

        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(profile_image.file, buffer)

        update_data["profile_image"] = f"/static/uploads/{filename}"

    # =========================
    # CAMBIO CONTRASEÑA
    # =========================
    if current_password and new_password:
        if not pbkdf2_sha256.verify(current_password, user_data["password"]):
            return templates.TemplateResponse(request, "config.html", {
                "request": request,
                "user": user_data,
                "error": "Contraseña actual incorrecta"
            })

        update_data["password"] = pbkdf2_sha256.hash(new_password)

    # =========================
    # OTROS CAMPOS (resumido)
    # =========================
    if username and username != user_data["username"]:
        existing_user = await users_collection.find_one({"username": username})
        if existing_user:
            return templates.TemplateResponse(request, "config.html", {
                "request": request,
                "user": user_data,
                "error": "Ese username ya está en uso"
            })
        update_data["username"] = username
        request.session["user"]["username"] = username

    if email and email != user_data["email"]:
        existing_email = await users_collection.find_one({"email": email})
        if existing_email:
            return templates.TemplateResponse(request, "config.html", {
                "request": request,
                "user": user_data,
                "error": "Ese email ya registrado"
            })
        update_data["email"] = email
        request.session["user"]["email"] = email

    if name:
        update_data["name"] = name
    if surname1:
        update_data["surname1"] = surname1
    if surname2:
        update_data["surname2"] = surname2
    if theme:
        update_data["theme"] = theme
    if location:
        update_data["location"] = location

    if update_data:
        await users_collection.update_one(
            {"_id": user_id},
            {"$set": update_data}
        )

    return RedirectResponse("/config", status_code=303)

# =====================================================
# DELETE OWN ACCOUNT
# =====================================================

@app.post("/delete-my-account")
async def delete_my_account(request: Request):
    user = request.session.get("user")
    if not user:
        return RedirectResponse("/login", status_code=303)

    obj_id = ObjectId(user["id"])

    # 1️⃣ Quitarme de followers/following de otros
    await users_collection.update_many(
        {"followers": user["id"]},
        {"$pull": {"followers": user["id"]}}
    )
    await users_collection.update_many(
        {"following": user["id"]},
        {"$pull": {"following": user["id"]}}
    )

    # 2️⃣ Eliminar comentarios del usuario y guardar IDs
    deleted_comments_cursor = comments_collection.find({"userId": obj_id}, {"_id": 1})
    deleted_comment_ids = [c["_id"] async for c in deleted_comments_cursor]
    await comments_collection.delete_many({"userId": obj_id})

    # 3️⃣ Limpiar comentarios del usuario en posts existentes
    if deleted_comment_ids:
        await posts_collection.update_many(
            {"comments": {"$in": deleted_comment_ids}},
            {"$pull": {"comments": {"$in": deleted_comment_ids}}}
        )

    # 4️⃣ Quitar likes del usuario en posts existentes
    await posts_collection.update_many(
        {"likes": user["id"]},
        {"$pull": {"likes": user["id"]}}
    )

    # 5️⃣ Eliminar posts del usuario
    await posts_collection.delete_many({"userId": obj_id})

    # 6️⃣ Limpiar posts de otros usuarios que quedaron vacíos de interacción
    await posts_collection.delete_many({
        "$and": [
            {"comments": {"$size": 0}},
            {"likes": {"$size": 0}}
        ]
    })

    # 7️⃣ Eliminar al usuario
    await users_collection.delete_one({"_id": obj_id})

    request.session.clear()

    return RedirectResponse("/", status_code=303)


@app.post("/delete-my-post/{postid}")
async def delpost(request: Request, postid: str):
    user = request.session.get("user")
    if not user:
        return RedirectResponse(request, "/login", status_code=303)

    objpost = ObjectId(postid)
    objuser = ObjectId(user["id"])

    # 1️⃣ Buscar el post y verificar que es del usuario
    post = await posts_collection.find_one({"_id": objpost})

    if not post or post["userId"] != objuser:
        raise HTTPException(status_code=403, detail="No autorizado")

    # 2️⃣ Borrar todos los comentarios del post
    comment_ids = post.get("comments", [])
    if comment_ids:
        await comments_collection.delete_many({"_id": {"$in": comment_ids}})

    # 3️⃣ Borrar el post
    await posts_collection.delete_one({"_id": objpost})

    return RedirectResponse("/", status_code=303)

@app.post("/delete-my-comment/{commentid}")
async def delcom(request: Request, commentid: str):
    user = request.session.get("user")
    if not user:
        return JSONResponse({"error": "No autorizado"}, status_code=401)

    objcomm = ObjectId(commentid)
    objuser = ObjectId(user["id"])

    comment = await comments_collection.find_one({"_id": objcomm})

    if not comment or comment["userId"] != objuser:
        return JSONResponse({"error": "No autorizado"}, status_code=403)

    # Borrar comentario
    await comments_collection.delete_one({"_id": objcomm})

    # Quitar referencia del post
    await posts_collection.update_many(
        {"comments": objcomm},
        {"$pull": {"comments": objcomm}}
    )

    # Devolver info para que el frontend actualice la UI
    return JSONResponse({
        "success": True,
        "comment_id": commentid,
        "userId": user["id"]
    })

@app.get("/comments/{post_id}")
async def get_comments(post_id: str):
    post = await posts_collection.find_one({"_id": ObjectId(post_id)})
    if not post:
        return JSONResponse([], status_code=404)

    comments = []
    for cid in post.get("comments", []):
        comment = await comments_collection.find_one({"_id": cid})
        if comment:
            user = await users_collection.find_one({"_id": comment["userId"]})
            comments.append({
                "id": str(comment["_id"]),
                "text": comment["text"],
                "username": user["username"] if user else "Usuario",
                "userId": str(comment["userId"]),
                "creationDate": str(comment["creationDate"])
            })

    return JSONResponse(comments)

"""
@app.post("/delete-my-comment/{commentid}")
async def delcom(request: Request, commentid: str):
    user = request.session.get("user")
    if not user:
        return RedirectResponse("/login", status_code=303)

    objcomm = ObjectId(commentid)
    objuser = ObjectId(user["id"])

    # 1️⃣ Buscar comentario
    comment = await comments_collection.find_one({"_id": objcomm})

    if not comment or comment["userId"] != objuser:
        raise HTTPException(status_code=403, detail="No autorizado")

    # 2️⃣ Eliminar comentario
    await comments_collection.delete_one({"_id": objcomm})

    # 3️⃣ Quitar referencia del post
    await posts_collection.update_many(
        {"comments": objcomm},
        {"$pull": {"comments": objcomm}}
    )

    return RedirectResponse("/", status_code=303)
"""
# =====================================================
# ADMIN
# =====================================================

def admin_required(user):
    return user and user.get("rol") == "admin"


@app.get("/admin/dashboard", response_class=HTMLResponse)
async def admin_dashboard(request: Request):
    user = request.session.get("user")
    if not admin_required(user):
        return RedirectResponse(request, "/logout", status_code=303)

    total_users = await users_collection.count_documents({})
    total_posts = await posts_collection.count_documents({})
    total_comments = await comments_collection.count_documents({})
    blocked_users = await users_collection.count_documents({"state": "blocked"})

    return templates.TemplateResponse("dashboard.html", {
        "request": request,
        "stats": {
            "users": total_users,
            "posts": total_posts,
            "comments": total_comments,
            "blocked": blocked_users
        }
    })


@app.post("/admin/toggle-block/{userid}")
async def toggle_block_user(request: Request, userid: str):
    user = request.session.get("user")
    if not admin_required(user):
        return RedirectResponse("/logout", status_code=303)

    target = await users_collection.find_one({"_id": ObjectId(userid)})
    if not target:
        raise HTTPException(status_code=404)

    new_state = "blocked" if target.get("state") == "active" else "active"

    await users_collection.update_one(
        {"_id": ObjectId(userid)},
        {"$set": {"state": new_state}}
    )

    return RedirectResponse(f"/profile/{userid}", status_code=303)


@app.post("/admin/delete/{userid}")
async def admin_delete_user(request: Request, userid: str):
    user = request.session.get("user")
    if not admin_required(user):
        return RedirectResponse("/logout", status_code=303)

    obj_id = ObjectId(userid)

    # Quitar el usuario de followers/following
    await users_collection.update_many(
        {"followers": userid},
        {"$pull": {"followers": userid}}
    )
    await users_collection.update_many(
        {"following": userid},
        {"$pull": {"following": userid}}
    )

    # Eliminar comentarios y posts
    deleted_comments = await comments_collection.delete_many({"userId": obj_id})
    deleted_posts = await posts_collection.delete_many({"userId": obj_id})

    # Eliminar el usuario
    await users_collection.delete_one({"_id": obj_id})

    print(f"Admin eliminó usuario {userid}, posts borrados: {deleted_posts.deleted_count}, comentarios borrados: {deleted_comments.deleted_count}")

    return RedirectResponse("/admin/dashboard", status_code=303)


@app.get("/search", response_class=HTMLResponse)
async def search(request: Request, q: str = Query(None)):
    users = []

    if q:
        cursor = users_collection.find({
            "username": {"$regex": q, "$options": "i"}
        })
        users = await cursor.to_list(length=20)

    return templates.TemplateResponse("search.html", {
        "request": request,
        "users": users,
        "query": q
    })
@app.post("/create-post")
async def create_post(
    request: Request,
    text: str = Form(...),
    visibility: str = Form("public"),
    media: list[UploadFile] = File(None)  # lista de archivos
):
    user = request.session.get("user")
    if not user:
        return RedirectResponse("/login", status_code=303)

    images_urls = []
    videos_urls = []

    if media:
        for f in media:
            # Ignorar inputs vacíos
            if not f.filename:
                continue

            content = await f.read()
            size = len(content)
            extension = f.filename.split(".")[-1]
            filename = f"{uuid4().hex}.{extension}"

            # Imagen o GIF
            if f.content_type in ALLOWED_IMAGE_TYPES:
                if size > MAX_IMAGE_SIZE:
                    raise HTTPException(status_code=400, detail=f"Imagen demasiado grande: {f.filename}")
                file_path = os.path.join(UPLOAD_DIR_IMAGES, filename)
                with open(file_path, "wb") as buf:
                    buf.write(content)
                images_urls.append("/" + file_path.replace("\\", "/"))

            # Video
            elif f.content_type in ALLOWED_VIDEO_TYPES:
                if size > MAX_VIDEO_SIZE:
                    raise HTTPException(status_code=400, detail=f"Video demasiado grande: {f.filename}")
                file_path = os.path.join(UPLOAD_DIR_VIDEOS, filename)
                with open(file_path, "wb") as buf:
                    buf.write(content)
                videos_urls.append("/" + file_path.replace("\\", "/"))

            else:
                raise HTTPException(status_code=400, detail=f"Tipo de archivo no permitido: {f.filename}")

    # Guardar post en DB
    await posts_collection.insert_one({
        "userId": ObjectId(user["id"]),
        "text": text,
        "images": images_urls,
        "videos": videos_urls,
        "visibility": visibility,
        "likes": [],
        "comments": [],
        "creacionDate": datetime.utcnow()
    })

    return RedirectResponse("/", status_code=303)

@app.post("/follow/{userid}")
async def follow_user(request: Request, userid: str):
    user = request.session.get("user")
    if not user:
        return RedirectResponse("/login", status_code=303)

    if user["id"] == userid:
        return RedirectResponse("/", status_code=303)

    await users_collection.update_one(
        {"_id": ObjectId(user["id"])},
        {"$addToSet": {"following": userid}}
    )

    await users_collection.update_one(
        {"_id": ObjectId(userid)},
        {"$addToSet": {"followers": user["id"]}}
    )

    return RedirectResponse(f"/profile/{userid}", status_code=303)
from fastapi.responses import JSONResponse

@app.post("/comment")
async def create_comment(request: Request, post_id: str = Form(...), text: str = Form(...)):
    user = request.session.get("user")
    if not user:
        return JSONResponse({"error": "No logueado"}, status_code=401)

    creation_date = datetime.utcnow()

    comment_doc = {
        "userId": ObjectId(user["id"]),
        "text": text,
        "creationDate": creation_date
    }

    result = await comments_collection.insert_one(comment_doc)

    # Añadir a post
    await posts_collection.update_one(
        {"_id": ObjectId(post_id)},
        {"$push": {"comments": result.inserted_id}}
    )

    # Devuelve info necesaria para actualizar UI
    return JSONResponse({
        "comment_id": str(result.inserted_id),
        "username": user["username"],
        "text": text,
        "creationDate": creation_date.isoformat()
    })
@app.get("/create-post", response_class=HTMLResponse)
async def create_post_page(request: Request):
    # Revisamos si el usuario está logueado
    user = request.session.get("user")
    if not user:
        return RedirectResponse("/login", status_code=303)

    return templates.TemplateResponse("create_post.html", {
        "request": request,
        "user": user
    })
from fastapi.responses import JSONResponse

@app.post("/like/{post_id}")
async def like_post(request: Request, post_id: str):
    user = request.session.get("user")
    if not user:
        return JSONResponse({"error": "No logueado"}, status_code=401)

    await posts_collection.update_one(
        {"_id": ObjectId(post_id)},
        {"$addToSet": {"likes": user["id"]}}
    )

    post = await posts_collection.find_one({"_id": ObjectId(post_id)})
    likes_count = len(post.get("likes", []))
    liked = user["id"] in post.get("likes", [])

    return JSONResponse({"liked": liked, "likes_count": likes_count})


@app.post("/dislike/{post_id}")
async def dislike_post(request: Request, post_id: str):
    user = request.session.get("user")
    if not user:
        return JSONResponse({"error": "No logueado"}, status_code=401)

    await posts_collection.update_one(
        {"_id": ObjectId(post_id)},
        {"$pull": {"likes": user["id"]}}
    )

    post = await posts_collection.find_one({"_id": ObjectId(post_id)})
    likes_count = len(post.get("likes", []))
    liked = user["id"] in post.get("likes", [])

    return JSONResponse({"liked": liked, "likes_count": likes_count})
import httpx

import httpx

@app.get("/navbar-info")
async def navbar_info(request: Request):
    user = request.session.get("user")
    if not user:
        return {"time": None, "weather": None}

    user_data = await users_collection.find_one({"_id": ObjectId(user["id"])})
    if not user_data:
        return {"time": None, "weather": None}

    location = user_data.get("location")
    if not location:
        return {"time": None, "weather": None}

    # 1️⃣ Geocodificar ciudad (OpenStreetMap Nominatim)
    lat, lon = None, None
    try:
        async with httpx.AsyncClient() as client:
            nom_url = f"https://nominatim.openstreetmap.org/search?city={location}&format=json"
            res = await client.get(nom_url, headers={"User-Agent": "SocialApp"})
            geo = res.json()
            if len(geo) > 0:
                lat = float(geo[0]["lat"])
                lon = float(geo[0]["lon"])
    except:
        pass

    # Si no hay coordenadas, enviar vacío
    if not lat or not lon:
        return {"time": None, "weather": None}

    # 2️⃣ Clima con Open‑Meteo (sin API key ⚡)
    weather = None
    try:
        async with httpx.AsyncClient() as client:
            wm_url = f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&current_weather=true"
            resw = await client.get(wm_url)
            if resw.status_code == 200:
                weather = resw.json().get("current_weather")
    except:
        weather = None

    # 3️⃣ Hora con WorldTimeAPI
    time = None
    try:
        async with httpx.AsyncClient() as client:
            wm_url = f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&current_weather=true&timezone=auto"
            resw = await client.get(wm_url)
            if resw.status_code == 200:
                weather_data = resw.json().get("current_weather")
                weather = weather_data

                # Obtenemos hora actual según timezone
                timezone = resw.json().get("timezone")
                if timezone:
                    # Solo hora en formato HH:MM
                    from datetime import datetime
                    import pytz
                    now = datetime.now(pytz.timezone(timezone))
                    time = now.strftime("%H:%M")
    except:
        weather = None
        time = None

    return {"time": time, "weather": weather, "location": location}

@app.get("/feed", response_class=HTMLResponse)
async def feed_page(request: Request):
    user = request.session.get("user")
    if not user:
        return RedirectResponse("/login", status_code=303)

    user_obj_id = ObjectId(user["id"])
    
    # Guardamos IDs de posts ya vistos en la sesión
    seen_posts = request.session.get("seen_posts", [])

    # Obtenemos todos los posts públicos o privados de usuarios que sigo
    user_data = await users_collection.find_one({"_id": user_obj_id})
    following_ids = [ObjectId(uid) for uid in user_data.get("following", []) if ObjectId.is_valid(uid)]

    cursor = posts_collection.find({
        "$or": [
            {"visibility": "public"},
            {"visibility": "private", "userId": {"$in": following_ids}}
        ],
        "_id": {"$nin": [ObjectId(pid) for pid in seen_posts]}  # evitamos repetir
    })

    all_posts = await cursor.to_list(length=None)

    # Seleccionamos aleatoriamente FEED_PAGE_LIMIT posts
    if len(all_posts) > FEED_PAGE_LIMIT:
        random_posts = random.sample(all_posts, FEED_PAGE_LIMIT)
    else:
        random_posts = all_posts

    # Añadimos IDs a sesión para no repetirlos
    new_seen_posts = seen_posts + [str(p["_id"]) for p in random_posts]
    request.session["seen_posts"] = new_seen_posts

    # Enriquecemos posts con username y profile_image
    enriched_posts = []
    for post in random_posts:
        post_user = await users_collection.find_one({"_id": post["userId"]})
        if not post_user:
            continue
        post["username"] = post_user["username"]
        post["profile_image"] = post_user.get("profile_image")
        enriched_posts.append(post)

    return templates.TemplateResponse("feed.html", {
        "request": request,
        "user": user,
        "posts": enriched_posts
    })

@app.get("/feed/load-more", response_class=HTMLResponse)
async def feed_load_more(request: Request):
    user = request.session.get("user")
    if not user:
        raise HTTPException(status_code=401, detail="No autorizado")

    user_obj_id = ObjectId(user["id"])
    seen_posts = request.session.get("seen_posts", [])

    user_data = await users_collection.find_one({"_id": user_obj_id})
    following_ids = [ObjectId(uid) for uid in user_data.get("following", []) if ObjectId.is_valid(uid)]

    cursor = posts_collection.find({
        "$or": [
            {"visibility": "public"},
            {"visibility": "private", "userId": {"$in": following_ids}}
        ],
        "_id": {"$nin": [ObjectId(pid) for pid in seen_posts]}
    })

    all_posts = await cursor.to_list(length=None)
    if not all_posts:
        return HTMLResponse("")  # No hay más posts

    FEED_PAGE_LIMIT = 10
    if len(all_posts) > FEED_PAGE_LIMIT:
        random_posts = random.sample(all_posts, FEED_PAGE_LIMIT)
    else:
        random_posts = all_posts

    # Añadimos IDs a sesión
    request.session["seen_posts"] = seen_posts + [str(p["_id"]) for p in random_posts]

    # Enriquecemos posts con username y profile_image
    enriched_posts = []
    for post in random_posts:
        post_user = await users_collection.find_one({"_id": post["userId"]})
        if not post_user:
            continue
        post["username"] = post_user["username"]
        post["profile_image"] = post_user.get("profile_image")
        enriched_posts.append(post)

    # Renderizamos solo los posts como HTML parcial
    return templates.TemplateResponse("feed_posts_partial.html", {
        "request": request,
        "posts": enriched_posts
    })
"""
@app.get("/chat-search")
async def chat_search(q: str, request: Request):
    user = request.session.get("user")
    if not user:
        raise HTTPException(status_code=401)

    users = await users_collection.find({
        "username": {"$regex": q, "$options": "i"},
        "_id": {"$ne": ObjectId(user["id"])}
    }).limit(10).to_list(10)

    return [
        {
            "id": str(u["_id"]),
            "username": u["username"]
        }
        for u in users
    ]
"""
"""
@app.get("/chat/{other_user_id}")
async def open_chat(other_user_id: str, request: Request):
    user = request.session.get("user")
    if not user:
        return RedirectResponse("/login", status_code=303)

    user_id = ObjectId(user["id"])
    other_id = ObjectId(other_user_id)

    # Buscar o crear conversación
    conversation = await conversations_collection.find_one({
        "participants": {"$all": [user_id, other_id]}
    })

    if not conversation:
        conversation = {
            "participants": [user_id, other_id],
            "accepted": False,
            "blocked_by": None,
            "created_at": datetime.utcnow()
        }
        result = await conversations_collection.insert_one(conversation)
        conversation["_id"] = result.inserted_id

    # Marcar mensajes como leídos para este usuario
    await conversations_collection.update_one(
        {"_id": conversation["_id"]},
        {"$set": {f"unread.{str(user_id)}": 0}}
    )

    # Obtener mensajes
    messages = await messages_collection.find({"conversation_id": conversation["_id"]}).sort("created_at", 1).to_list(100)

    return templates.TemplateResponse("chat.html", {
        "request": request,
        "conversation": conversation,
        "messages": messages,
        "other_user_id": other_user_id
    })
"""
"""
@app.post("/send-message")
async def send_message(request: Request, conversation_id: str = Form(...), text: str = Form(...)):
    user = request.session.get("user")
    if not user:
        raise HTTPException(status_code=401, detail="No logueado")

    user_id = ObjectId(user["id"])
    conv = await conversations_collection.find_one({"_id": ObjectId(conversation_id)})

    if not conv:
        raise HTTPException(status_code=404, detail="Conversación no encontrada")

    if conv.get("blocked_by"):
        raise HTTPException(status_code=403, detail="Conversación bloqueada")

    # Límite de 3 mensajes si no ha sido aceptada
    if not conv.get("accepted", False):
        count = await messages_collection.count_documents({
            "conversation_id": conv["_id"],
            "sender_id": user_id
        })
        if count >= MAX_PENDING_MESSAGES:
            raise HTTPException(status_code=403, detail="Límite de mensajes alcanzado")

    # Guardar mensaje
    msg_doc = {
        "conversation_id": conv["_id"],
        "sender_id": user_id,
        "text": text,
        "created_at": datetime.utcnow()
    }
    result = await messages_collection.insert_one(msg_doc)

    # Actualizar preview + contador de no leídos
    other_user = [p for p in conv["participants"] if p != user_id][0]
    await conversations_collection.update_one(
        {"_id": conv["_id"]},
        {
            "$set": {
                "last_message": text,
                "last_message_date": datetime.utcnow()
            },
            "$inc": {
                f"unread.{str(other_user)}": 1
            }
        }
    )

    # Devolver el mensaje recién creado para agregarlo al DOM
    return JSONResponse({
        "message": {
            "id": str(result.inserted_id),
            "sender_id": str(user_id),
            "text": text,
            "created_at": msg_doc["created_at"].isoformat()
        }
    })

"""
"""
@app.post("/accept-chat/{conversation_id}")
async def accept_chat(conversation_id: str, request: Request):
    user = request.session.get("user")
    if not user:
        raise HTTPException(status_code=401)

    conv_id = ObjectId(conversation_id)

    result = await conversations_collection.update_one(
        {"_id": conv_id},
        {"$set": {"accepted": True}}
    )

    # Redirigir a la página del chat
    return RedirectResponse(f"/chat/{conversation_id}", status_code=303)

"""
"""
@app.post("/block-chat/{conversation_id}")
async def block_chat(conversation_id: str, request: Request):
    user = request.session.get("user")
    if not user:
        raise HTTPException(status_code=401)

    await conversations_collection.update_one(
        {"_id": ObjectId(conversation_id)},
        {"$set": {"blocked_by": ObjectId(user["id"])}}
    )

    return {"success": True}

"""
"""
@app.get("/chats")
async def chats_list(request: Request):
    user = request.session.get("user")
    if not user:
        return RedirectResponse("/login", status_code=303)

    user_id = ObjectId(user["id"])

    conversations = await conversations_collection.find({
        "participants": user_id
    }).sort("last_message_date", -1).to_list(50)

    chats = []

    for conv in conversations:
        other_id = next(p for p in conv["participants"] if str(p) != str(user["id"]))
        other_user = await users_collection.find_one({"_id": other_id})
        if not other_user:
        # Salta este chat o muestra un nombre genérico
            continue  # o usa: username = "Usuario eliminado"

        chats.append({
            "conversation_id": str(conv["_id"]),
            "username": other_user["username"],
            "last_message": conv.get("last_message", ""),
            "unread": conv.get("unread", {}).get(str(user_id), 0)
        })

    return templates.TemplateResponse("chats.html", {
        "request": request,
        "chats": chats
    })

active_connections = {}
"""
"""
@app.websocket("/ws/chat/{conversation_id}")
async def websocket_chat(websocket: WebSocket, conversation_id: str):
    await websocket.accept()

    if conversation_id not in active_connections:
        active_connections[conversation_id] = []

    active_connections[conversation_id].append(websocket)

    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        active_connections[conversation_id].remove(websocket)

"""
"""
@app.get("/chat-messages/{conversation_id}")
async def get_messages(conversation_id: str, request: Request):
    user = request.session.get("user")
    if not user:
        raise HTTPException(status_code=401)

    messages = await messages_collection.find({
        "conversation_id": ObjectId(conversation_id)
    }).sort("created_at", 1).to_list(100)

    return [
        {
            "sender_id": str(m["sender_id"]),
            "text": m["text"],
            "created_at": m["created_at"].isoformat()
        }
        for m in messages
    ]
"""
"""
"""
"""
from fastapi import FastAPI, Request, Form, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import RedirectResponse, JSONResponse
from bson import ObjectId
from datetime import datetime


MAX_PENDING_MESSAGES = 3"""
active_connections = {}  # ws en tiempo real

# --- Buscar usuarios para iniciar chat ---
@app.get("/chat-search")
async def chat_search(q: str, request: Request):
    user = request.session.get("user")
    if not user:
        raise HTTPException(status_code=401)

    users = await users_collection.find({
        "username": {"$regex": q, "$options": "i"},
        "_id": {"$ne": ObjectId(user["id"])}
    }).limit(10).to_list(10)

    return [{"id": str(u["_id"]), "username": u["username"]} for u in users]

# --- Abrir chat y cargar mensajes ---
@app.get("/chat/{other_user_id}")
async def open_chat(other_user_id: str, request: Request):
    user = request.session.get("user")
    if not user:
        return RedirectResponse("/login", status_code=303)

    user_id = ObjectId(user["id"])
    other_id = ObjectId(other_user_id)

    # Buscar o crear conversación
    conversation = await conversations_collection.find_one({
        "participants": {"$all": [user_id, other_id]}
    })

    if not conversation:
        conversation = {
            "participants": [user_id, other_id],
            "accepted": False,
            "blocked_by": None,
            "created_at": datetime.utcnow(),
            "unread": {str(user_id): 0, str(other_id): 0}
        }
        result = await conversations_collection.insert_one(conversation)
        conversation["_id"] = result.inserted_id

    # Marcar mensajes como leídos para este usuario
    await conversations_collection.update_one(
        {"_id": conversation["_id"]},
        {"$set": {f"unread.{str(user_id)}": 0}}
    )

    # Obtener todos los mensajes
    messages = await messages_collection.find({"conversation_id": conversation["_id"]}).sort("created_at", 1).to_list(100)

    return templates.TemplateResponse("chat.html", {
        "request": request,
        "conversation": conversation,
        "messages": messages,
        "other_user_id": other_user_id
    })

# --- Enviar mensaje ---
@app.post("/send-message")
async def send_message(request: Request, conversation_id: str = Form(...), text: str = Form(...)):
    user = request.session.get("user")
    if not user:
        raise HTTPException(status_code=401, detail="No logueado")

    user_id = ObjectId(user["id"])
    conv = await conversations_collection.find_one({"_id": ObjectId(conversation_id)})
    if not conv:
        raise HTTPException(status_code=404, detail="Conversación no encontrada")

    if conv.get("blocked_by"):
        raise HTTPException(status_code=403, detail="Conversación bloqueada")

    # Límite de 3 mensajes si no aceptada
    if not conv.get("accepted", False):
        count = await messages_collection.count_documents({
            "conversation_id": conv["_id"],
            "sender_id": user_id
        })
        if count >= MAX_PENDING_MESSAGES:
            raise HTTPException(status_code=403, detail="Límite de mensajes alcanzado")

    # Guardar mensaje
    msg_doc = {
        "conversation_id": conv["_id"],
        "sender_id": user_id,
        "text": text,
        "created_at": datetime.utcnow()
    }
    result = await messages_collection.insert_one(msg_doc)

    # Actualizar preview y contador unread
    other_user = [p for p in conv["participants"] if p != user_id][0]
    await conversations_collection.update_one(
        {"_id": conv["_id"]},
        {
            "$set": {"last_message": text, "last_message_date": datetime.utcnow()},
            "$inc": {f"unread.{str(other_user)}": 1}
        }
    )

    # Enviar vía WebSocket si el otro está conectado
    if str(conv["_id"]) in active_connections:
        for ws in active_connections[str(conv["_id"])]:
            try:
                await ws.send_json({
                    "sender_id": str(user_id),
                    "text": text,
                    "created_at": msg_doc["created_at"].isoformat()
                })
            except:
                pass

    # Devolver mensaje para frontend
    return JSONResponse({
        "message": {
            "id": str(result.inserted_id),
            "sender_id": str(user_id),
            "text": text,
            "created_at": msg_doc["created_at"].isoformat()
        }
    })

# --- Aceptar chat ---
@app.post("/accept-chat/{conversation_id}")
async def accept_chat(conversation_id: str, request: Request):
    user = request.session.get("user")
    if not user:
        raise HTTPException(status_code=401)

    conv_id = ObjectId(conversation_id)
    await conversations_collection.update_one({"_id": conv_id}, {"$set": {"accepted": True}})

    # Redirigir directamente a la página del chat
    return RedirectResponse(f"/chat/{conversation_id}", status_code=303)

# --- Bloquear chat ---
@app.post("/block-chat/{conversation_id}")
async def block_chat(conversation_id: str, request: Request):
    user = request.session.get("user")
    if not user:
        raise HTTPException(status_code=401)

    await conversations_collection.update_one(
        {"_id": ObjectId(conversation_id)},
        {"$set": {"blocked_by": ObjectId(user["id"])}}
    )
    return {"success": True}

# --- Lista de chats ---
@app.get("/chats")
async def chats_list(request: Request):
    user = request.session.get("user")
    if not user:
        return RedirectResponse("/login", status_code=303)

    user_id = ObjectId(user["id"])
    conversations = await conversations_collection.find({"participants": user_id}).sort("last_message_date", -1).to_list(50)

    chats = []
    for conv in conversations:
        other_id = next((p for p in conv["participants"] if str(p) != str(user["id"])), None)
        if not other_id:
            continue
        other_user = await users_collection.find_one({"_id": other_id})
        username = other_user["username"] if other_user else "Usuario eliminado"

        chats.append({
            "conversation_id": str(conv["_id"]),
            "username": username,
            "last_message": conv.get("last_message", ""),
            "unread": conv.get("unread", {}).get(str(user_id), 0)
        })

    return templates.TemplateResponse(request, "chats.html", {"request": request, "chats": chats})

# --- Obtener mensajes por conversation_id (para refresco) ---
@app.get("/chat-messages/{conversation_id}")
async def get_messages(conversation_id: str, request: Request):
    user = request.session.get("user")
    if not user:
        raise HTTPException(status_code=401)

    messages = await messages_collection.find({"conversation_id": ObjectId(conversation_id)}).sort("created_at", 1).to_list(100)
    return [{"sender_id": str(m["sender_id"]), "text": m["text"], "created_at": m["created_at"].isoformat()} for m in messages]

# --- WebSocket en tiempo real ---
@app.websocket("/ws/chat/{conversation_id}")
async def websocket_chat(websocket: WebSocket, conversation_id: str):
    await websocket.accept()
    if conversation_id not in active_connections:
        active_connections[conversation_id] = []
    active_connections[conversation_id].append(websocket)

    try:
        while True:
            await websocket.receive_text()  # solo mantener vivo
    except WebSocketDisconnect:
        active_connections[conversation_id].remove(websocket)

@app.get("/chat/conversation/{conversation_id}")
async def open_chat_by_conversation(conversation_id: str, request: Request):
    user = request.session.get("user")
    if not user:
        return RedirectResponse("/login", status_code=303)

    user_id = ObjectId(user["id"])
    conv = await conversations_collection.find_one({"_id": ObjectId(conversation_id)})

    if not conv:
        raise HTTPException(status_code=404)

    # 🔒 Seguridad importante
    if user_id not in conv["participants"]:
        raise HTTPException(status_code=403)

    # Reset unread
    await conversations_collection.update_one(
        {"_id": conv["_id"]},
        {"$set": {f"unread.{str(user_id)}": 0}}
    )

    messages = await messages_collection.find(
        {"conversation_id": conv["_id"]}
    ).sort("created_at", 1).to_list(100)

    # Obtener el otro usuario
    other_id = next(p for p in conv["participants"] if p != user_id)

    return templates.TemplateResponse(request, "chat.html", {
        "request": request,
        "conversation": conv,
        "messages": messages,
        "other_user_id": str(other_id)
    })