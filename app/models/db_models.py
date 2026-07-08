import uuid
from datetime import datetime

from sqlalchemy import String, Text, DateTime, ForeignKey, Float, JSON
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    privy_user_id: Mapped[str] = mapped_column(String, unique=True, index=True)
    email: Mapped[str | None] = mapped_column(String, nullable=True)
    org_name: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    calls: Mapped[list["Call"]] = relationship(back_populates="user")
    rubrics: Mapped[list["Rubric"]] = relationship(back_populates="user")


class Rubric(Base):
    """Configurable scoring rubric per org/user."""
    __tablename__ = "rubrics"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    name: Mapped[str] = mapped_column(String)
    is_default: Mapped[bool] = mapped_column(default=False)
    # sections: [{ "key": "opening", "label": "Opening", "weight": 10, "criteria": [...] }, ...]
    sections: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    user: Mapped["User"] = relationship(back_populates="rubrics")


class Call(Base):
    __tablename__ = "calls"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    rubric_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("rubrics.id"), nullable=True)

    title: Mapped[str] = mapped_column(String)
    rep_name: Mapped[str | None] = mapped_column(String, nullable=True)
    prospect_name: Mapped[str | None] = mapped_column(String, nullable=True)

    cloudinary_public_id: Mapped[str] = mapped_column(String)
    cloudinary_url: Mapped[str] = mapped_column(String)
    duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)

    status: Mapped[str] = mapped_column(String, default="uploaded")
    # uploaded -> transcribing -> transcribed -> scoring -> scored -> failed

    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    user: Mapped["User"] = relationship(back_populates="calls")
    transcript: Mapped["Transcript"] = relationship(back_populates="call", uselist=False)
    score: Mapped["CallScore"] = relationship(back_populates="call", uselist=False)


class Transcript(Base):
    __tablename__ = "transcripts"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    call_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("calls.id"), unique=True)

    # segments: [{ "speaker": "SPEAKER_00", "start": 0.0, "end": 4.2, "text": "..." }, ...]
    segments: Mapped[list] = mapped_column(JSON)
    full_text: Mapped[str] = mapped_column(Text)

    speaker_map: Mapped[dict] = mapped_column(JSON, default=dict)
    # e.g. { "SPEAKER_00": "rep", "SPEAKER_01": "prospect" }

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    call: Mapped["Call"] = relationship(back_populates="transcript")


class CallScore(Base):
    __tablename__ = "call_scores"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    call_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("calls.id"), unique=True)

    overall_score: Mapped[float] = mapped_column(Float)
    # section_scores: [{ "key": "opening", "score": 8, "max": 10, "reasoning": "...", "timestamp": 12.4 }, ...]
    section_scores: Mapped[list] = mapped_column(JSON)

    # objections: [{ "type": "price", "timestamp": 145.2, "quote_ref": "...", "handled_well": true,
    #                "handling_notes": "..." }, ...]
    objections: Mapped[list] = mapped_column(JSON)

    talk_time_ratio: Mapped[dict] = mapped_column(JSON)  # { "rep": 0.62, "prospect": 0.38 }

    crm_summary: Mapped[str] = mapped_column(Text)
    deal_risk: Mapped[str] = mapped_column(String)  # low / medium / high
    next_steps: Mapped[list] = mapped_column(JSON)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    call: Mapped["Call"] = relationship(back_populates="score")
