
import os
from pathlib import Path
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import URL
from sqlalchemy.orm import sessionmaker, declarative_base

# Find the folder containing db.py
BASE_DIR = Path(__file__).resolve().parent

# Explicitly load .env from the same folder
ENV_FILE = BASE_DIR / ".env"
load_dotenv(dotenv_path=ENV_FILE, override=True)

# Read credentials
host = os.getenv("TIDB_HOST")
username = os.getenv("TIDB_USER")
password = os.getenv("TIDB_PASSWORD")
database = os.getenv("TIDB_DATABASE", "test")
ca_path = os.getenv("CA_PATH")

# Debug information
print("Environment file:", ENV_FILE)
print("Environment file exists:", ENV_FILE.is_file())
print("Host loaded:", bool(host))
print("Username loaded:", bool(username))
print("Password loaded:", bool(password))
print("CA path loaded:", bool(ca_path))

# Validate settings
if not all([host, username, password, ca_path]):
    raise ValueError("Missing TiDB environment variables. Check .env")

if not Path(ca_path).is_file():
    raise FileNotFoundError(f"CA certificate not found: {ca_path}")

# Create database connection
DATABASE_URL = URL.create(
    drivername="mysql+pymysql",
    username=username,
    password=password,
    host=host,
    port=4000,
    database=database
)

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    pool_recycle=300,
    connect_args={
        "ssl": {
            "ca": ca_path,
            "check_hostname": True
        }
    }
)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine
)

Base = declarative_base()
