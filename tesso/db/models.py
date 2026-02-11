"""SQLAlchemy models for tracking stores, emails, and meetings."""

import datetime
from sqlalchemy import (
    create_engine,
    Column,
    Integer,
    String,
    Text,
    DateTime,
    Boolean,
    Enum,
    ForeignKey,
)
from sqlalchemy.orm import declarative_base, relationship, sessionmaker
import enum

from tesso.config import settings

Base = declarative_base()


class OutreachStatus(str, enum.Enum):
    PENDING = "pending"
    INITIAL_SENT = "initial_sent"
    FOLLOW_UP_1 = "follow_up_1"
    FOLLOW_UP_2 = "follow_up_2"
    FOLLOW_UP_3 = "follow_up_3"
    FOLLOW_UP_4 = "follow_up_4"
    REPLIED = "replied"
    MEETING_REQUESTED = "meeting_requested"
    MEETING_CONFIRMED = "meeting_confirmed"
    DECLINED = "declined"
    UNSUBSCRIBED = "unsubscribed"


class Store(Base):
    __tablename__ = "stores"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(500), nullable=False)
    address = Column(String(1000))
    city = Column(String(200))
    state = Column(String(50), default="NY")
    zip_code = Column(String(20))
    phone = Column(String(50))
    email = Column(String(500))
    website = Column(String(1000))
    contact_name = Column(String(300))

    # Apollo enrichment fields
    apollo_id = Column(String(200))
    apollo_domain = Column(String(500))

    # Outreach tracking
    status = Column(
        String(50), default=OutreachStatus.PENDING.value, nullable=False
    )
    follow_up_count = Column(Integer, default=0)
    last_contacted_at = Column(DateTime)
    next_follow_up_at = Column(DateTime)
    meeting_time = Column(DateTime)
    meeting_notes = Column(Text)

    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(
        DateTime,
        default=datetime.datetime.utcnow,
        onupdate=datetime.datetime.utcnow,
    )

    emails = relationship("EmailLog", back_populates="store", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<Store(name='{self.name}', status='{self.status}')>"


class EmailLog(Base):
    __tablename__ = "email_log"

    id = Column(Integer, primary_key=True, autoincrement=True)
    store_id = Column(Integer, ForeignKey("stores.id"), nullable=False)
    gmail_message_id = Column(String(200))
    gmail_thread_id = Column(String(200))
    direction = Column(String(10))  # 'sent' or 'received'
    subject = Column(String(1000))
    body = Column(Text)
    sent_at = Column(DateTime, default=datetime.datetime.utcnow)

    store = relationship("Store", back_populates="emails")

    def __repr__(self):
        return f"<EmailLog(store_id={self.store_id}, direction='{self.direction}')>"


engine = create_engine(settings.database_url, echo=False)


def init_db():
    """Create all tables."""
    Base.metadata.create_all(engine)


def get_session():
    """Return a new SQLAlchemy session."""
    Session = sessionmaker(bind=engine)
    return Session()
