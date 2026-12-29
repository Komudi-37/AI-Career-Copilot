import os
import ssl

import certifi
from dotenv import load_dotenv
from sqlalchemy import create_engine, make_url
from sqlalchemy.orm import declarative_base, sessionmaker

load_dotenv()

DATABASE_URL = os.environ["DATABASE_URL"]  # Required secret, set in .env


def connection_settings(database_url):
    """(url, connect_args) for the database.

    TiDB Cloud is reached over the internet, so its certificate is always checked. The list of
    trusted certificates comes from certifi, because a file path in the URL, such as
    ssl_ca=C:\\..., works on one computer only.
    """
    url = make_url(database_url)
    if not (url.host or "").endswith(".tidbcloud.com"):
        return url, {}
    url = url.difference_update_query([name for name in url.query if name.startswith("ssl")])
    return url, {"ssl": ssl.create_default_context(cafile=certifi.where())}


_url, _connect_args = connection_settings(DATABASE_URL)
engine = create_engine(
    _url,
    connect_args=_connect_args,
    pool_pre_ping=True,
    pool_recycle=300,
    hide_parameters=True,       # keeps resume text and emails out of the error log
)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine
)

Base = declarative_base()
