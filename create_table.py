
from db import engine, Base
from model import User, Report

try:
    Base.metadata.create_all(bind=engine)
    print("Database tables created successfully!")

except Exception as e:
    print("Table creation failed!")
    print("Error:", e)
