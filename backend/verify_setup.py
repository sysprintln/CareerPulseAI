import os
import time
import psycopg
import redis
import orjson
from dotenv import load_dotenv

load_dotenv(dotenv_path="../.env")

def verify_infrastruture():
    print("Infrastureture verification....")

    do_url= os.getenv(
        "LANGGRAPH_CHECKPOINT_DB_URL",
        "postgresql://"

    )