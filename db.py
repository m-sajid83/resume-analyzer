import os
from pathlib import Path
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import URL
from sqlalchemy.orm import sessionmaker, declarative_base

# Project directory
BASE_DIR = Path(__file__).resolve().parent

# Load .env locally, without overriding Vercel environment variables
ENV_FILE = BASE_DIR / ".env"
load_dotenv(dotenv_path=ENV_FILE, override=False)

# Read database credentials
host = os.getenv("TIDB_HOST")
username = os.getenv("TIDB_USER")
password = os.getenv("TIDB_PASSWORD")
database = os.getenv("TIDB_DATABASE", "test")
ca_path = os.getenv("CA_PATH", "tidb-ca.pem")

# Resolve certificate path
ca_path = Path(ca_path)

if not ca_path.is_absolute():
    ca_path = BASE_DIR / ca_path

# Validate settings
if not all([host, username, password]):
    raise ValueError("Missing TiDB environment variables.")

if not ca_path.is_file():
    raise FileNotFoundError(f"TiDB CA certificate not found: {ca_path}")

# Create database connection
DATABASE_URL = URL.create(
    drivername="mysql+pymysql",
    username=username,
    password=password,
    host=host,
    port=4000,
    database=database,
)

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    pool_recycle=300,
    connect_args={"ssl": {"ca": str(ca_path), "check_hostname": True}},
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()
