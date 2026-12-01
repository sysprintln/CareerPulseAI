import os
import time
from dotenv import load_dotenv

import psycopg
import redis

load_dotenv("../.env")


def check_env():
    print("\n[ENV] Checking Environment Variables...")

    required_vars = [
        "LANGGRAPH_CHECKPOINT_DB_URL",
        "REDIS_URL",
    ]

    success = True

    for var in required_vars:
        value = os.getenv(var)

        if value:
            print(f"✅ {var}")
        else:
            print(f"❌ {var} Missing")
            success = False

    return success


def check_postgres():
    print("\n[POSTGRES] Checking PostgreSQL...")

    db_url = os.getenv("LANGGRAPH_CHECKPOINT_DB_URL")

    if not db_url:
        print("❌ Database URL Missing")
        return False

    try:
        start = time.time()

        with psycopg.connect(db_url) as conn:
            with conn.cursor() as cur:

                cur.execute("SELECT version();")
                version = cur.fetchone()[0]

                cur.execute("SELECT 1;")
                result = cur.fetchone()[0]

        elapsed = round(time.time() - start, 3)

        print(f"✅ Connected")
        print(f"✅ Test Query: {result}")
        print(f"✅ Response Time: {elapsed}s")
        print(f"✅ PostgreSQL Version: {version[:50]}")

        return True

    except Exception as e:
        print(f"❌ PostgreSQL Failed")
        print(e)
        return False


def check_pgvector():
    print("\n[PGVECTOR] Checking pgvector Extension...")

    db_url = os.getenv("LANGGRAPH_CHECKPOINT_DB_URL")

    try:
        with psycopg.connect(db_url) as conn:
            with conn.cursor() as cur:

                cur.execute("""
                    SELECT EXISTS (
                        SELECT 1
                        FROM pg_extension
                        WHERE extname='vector'
                    );
                """)

                installed = cur.fetchone()[0]

                if installed:
                    print("✅ pgvector Installed")
                    return True

                print("❌ pgvector Not Installed")
                return False

    except Exception as e:
        print(f"❌ pgvector Check Failed: {e}")
        return False


def check_redis():
    print("\n[REDIS] Checking Redis...")

    redis_url = os.getenv(
        "REDIS_URL",
        "redis://localhost:6379/0"
    )

    try:
        start = time.time()

        client = redis.from_url(redis_url)

        client.ping()

        elapsed = round(time.time() - start, 3)

        print("✅ Redis Connected")
        print(f"✅ Response Time: {elapsed}s")

        return True

    except Exception as e:
        print(f"❌ Redis Failed")
        print(e)

        return False


def check_redis_rw():
    print("\n[REDIS] Checking Read/Write...")

    redis_url = os.getenv(
        "REDIS_URL",
        "redis://localhost:6379/0"
    )

    try:
        client = redis.from_url(redis_url)

        key = "health_check"
        value = "ok"

        client.set(key, value, ex=60)

        stored = client.get(key)

        if stored.decode() == value:
            print("✅ Redis Read/Write Working")
            return True

        print("❌ Redis Read/Write Failed")
        return False

    except Exception as e:
        print(e)
        return False


def check_langgraph_checkpoint():
    print("\n[LANGGRAPH] Checking Checkpoint Database...")

    db_url = os.getenv("LANGGRAPH_CHECKPOINT_DB_URL")

    try:
        with psycopg.connect(db_url) as conn:
            with conn.cursor() as cur:

                cur.execute("""
                    SELECT table_name
                    FROM information_schema.tables
                    WHERE table_schema='public';
                """)

                tables = [row[0] for row in cur.fetchall()]

                print(f"✅ Found {len(tables)} tables")

                for table in tables[:10]:
                    print(f"   • {table}")

        return True

    except Exception as e:
        print("❌ LangGraph Check Failed")
        print(e)
        return False


def main():

    print("=" * 60)
    print("INFRASTRUCTURE HEALTH CHECK")
    print("=" * 60)

    results = {
        "Environment": check_env(),
        "PostgreSQL": check_postgres(),
        "pgvector": check_pgvector(),
        "Redis": check_redis(),
        "Redis RW": check_redis_rw(),
        "LangGraph": check_langgraph_checkpoint(),
    }

    print("\n")
    print("=" * 60)
    print("SUMMARY")
    print("=" * 60)

    healthy = True

    for service, status in results.items():

        icon = "✅" if status else "❌"

        print(f"{icon} {service}")

        if not status:
            healthy = False

    print("=" * 60)

    if healthy:
        print("🚀 ALL SYSTEMS HEALTHY")
    else:
        print("⚠️ SOME SERVICES FAILED")

    print("=" * 60)


if __name__ == "__main__":
    main()