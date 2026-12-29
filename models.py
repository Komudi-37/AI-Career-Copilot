from sqlalchemy import Column, Integer, String, Text, ForeignKey , DateTime
from sqlalchemy.dialects.mysql import MEDIUMTEXT
from db import Base

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    email = Column(String(100), unique=True)
    password = Column(String(255))
    reset_token_hash = Column(String(64))
    reset_expires = Column(DateTime)


class Reports(Base):
    __tablename__ = "reports"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    goal=Column(String(200))
    score=Column(Integer)
    resume_text = Column(Text)
    result = Column(Text)


class JobMatch(Base):
    """One job post checked against the resume of one report."""
    __tablename__ = "job_matches"

    id = Column(Integer, primary_key=True)
    report_id = Column(Integer, ForeignKey("reports.id", ondelete="CASCADE"), nullable=False, index=True)
    job_title = Column(String(120))
    job_text = Column(Text)          # contact details already removed
    # quotes from the post and resume can add up to more than MySQL's 64 KB TEXT
    result = Column(Text().with_variant(MEDIUMTEXT(), "mysql"))
    created_at = Column(DateTime)    # UTC
