from motor.motor_asyncio import AsyncIOMotorClient

MONGO_URL = "mongodb://localhost:27017"

client = AsyncIOMotorClient(MONGO_URL)
db = client["mi_red_social"]

users_collection = db["users"]
posts_collection = db["posts"]
