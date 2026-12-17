# Credit: @VJ_Bots
from motor.motor_asyncio import AsyncIOMotorClient

from config import DB_URI


class Database:
    def __init__(self, uri):
        self.col = AsyncIOMotorClient(uri)["TechVJDemoBot"].users

    async def setup(self):
        await self.col.create_index("id")  # fast lookups

    async def add_user(self, id, name):
        await self.col.update_one({"id": id}, {"$setOnInsert": {"name": name, "session": None}}, upsert=True)

    async def get_user(self, id):
        return await self.col.find_one({"id": int(id)}) or {}

    async def get_session(self, id):
        return (await self.get_user(id)).get("session")

    async def set_field(self, id, key, value):
        await self.col.update_one({"id": int(id)}, {"$set": {key: value}}, upsert=True)

    async def set_session(self, id, session):
        await self.set_field(id, "session", session)

    async def add_saved(self, id, count):
        await self.col.update_one({"id": int(id)}, {"$inc": {"saved": count}}, upsert=True)

    async def delete_user(self, id):
        await self.col.delete_many({"id": int(id)})


db = Database(DB_URI)
