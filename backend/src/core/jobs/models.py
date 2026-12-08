"""Registro de cada ejecución de una tarea programada (para ver qué corrió, cuándo y si falló)."""
import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.core.database import Base, UuidPk


class JobRun(Base, UuidPk):
    """Una ejecución de una tarea. Solo se agregan filas, nunca se modifican después de terminar."""

    __tablename__ = "job_run"
    job: Mapped[str] = mapped_column(String(50))
    disparado_por: Mapped[str] = mapped_column(String(20))  # scheduler | cron | usuario | consola
    usuario_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("usuario.id", ondelete="SET NULL"))
    fecha_simulada: Mapped[date | None] = mapped_column(Date)  # "hoy = X" para la demo
    iniciado_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    terminado_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ok: Mapped[bool | None] = mapped_column(Boolean)  # None mientras corre
    resumen: Mapped[dict | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (Index("ix_job_run_job_iniciado_at", "job", "iniciado_at"),)