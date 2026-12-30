
from sqlalchemy import text
from db import engine

try:
    with engine.connect() as connection:
        result = connection.execute(text("SELECT 1"))
        print("TiDB Cloud Connected Successfully!")
        print("Test Result:", result.fetchone())

except Exception as e:
    print("Database Connection Failed!")
    print("Error:", e)
