"""Pacientes, familiares, patologías y síntomas."""
import uuid
from datetime import date, datetime

from sqlalchemy import (Boolean, Column, Date, DateTime, ForeignKey, Index, Integer, String, Table,
                        Text, func, text)
from sqlalchemy import Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.core.database import Base, CreatedAt, UuidPk, pg_enum
from src.core.enums import Sexo, TipoSospecha


class Patologia(Base, UuidPk, CreatedAt):
    __tablename__ = "patologia"
    nombre: Mapped[str] = mapped_column(String(100), unique=True)
    descripcion: Mapped[str | None] = mapped_column(Text)

    sintomas: Mapped[list["PatologiaSintoma"]] = relationship(back_populates="patologia", cascade="all, delete-orphan")


class Sintoma(Base, UuidPk):
    """Caché local de términos SNOMED (se completa al seleccionar un síntoma desde el módulo 2)."""

    __tablename__ = "sintoma"
    snomed_code: Mapped[str] = mapped_column(String(30), unique=True)
    termino: Mapped[str] = mapped_column(String(255))


class PatologiaSintoma(Base):
    """Definición de la patología (la edita el gerente médico): uno o más cardinales y N secundarios.
    Un mismo síntoma puede ser cardinal de varias patologías."""

    __tablename__ = "patologia_sintoma"
    patologia_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("patologia.id", ondelete="CASCADE"), primary_key=True)
    sintoma_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sintoma.id", ondelete="RESTRICT"), primary_key=True)
    es_cardinal: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))

    patologia: Mapped["Patologia"] = relationship(back_populates="sintomas")
    sintoma: Mapped["Sintoma"] = relationship()


class Paciente(Base, CreatedAt):
    """Perfil 1:1 con usuario (nombre, apellido, teléfono y mail están en `usuario`). Si es menor, el mail/teléfono
    del usuario son los del padre/madre. El diagnóstico presuntivo es una o más patologías (al menos una se valida
    en el alta). Los datos clínicos los ven el médico que lo dio de alta, los médicos que autorizó el paciente y el
    propio paciente (se filtra en la aplicación, en core/clinico/acceso.py: si no puede verlo, 404)."""

    __tablename__ = "paciente"
    usuario_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("usuario.id", ondelete="CASCADE"), primary_key=True)
    dni: Mapped[str] = mapped_column(String(15), unique=True)
    fecha_nacimiento: Mapped[date] = mapped_column(Date)
    medico_alta_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("medico.usuario_id", ondelete="RESTRICT"))
    tipo_sospecha: Mapped[TipoSospecha] = mapped_column(pg_enum(TipoSospecha, "tipo_sospecha"))
    historia_clinica: Mapped[str] = mapped_column(Text)  # texto transcripto y confirmado (no se guarda el audio)
    familiograma_url: Mapped[str | None] = mapped_column(Text)  # ruta del SVG del módulo 1 (almacenamiento); opcional

    usuario: Mapped["Usuario"] = relationship()  # noqa: F821
    sintomas: Mapped[list["Sintoma"]] = relationship(secondary="paciente_sintoma")
    familiares: Mapped[list["Familiar"]] = relationship(back_populates="paciente", cascade="all, delete-orphan")
    diagnostico_presuntivo: Mapped[list["Patologia"]] = relationship(secondary="paciente_patologia")
    medicos_autorizados: Mapped[list["PacienteMedicoAutorizado"]] = relationship(
        back_populates="paciente", cascade="all, delete-orphan")

    __table_args__ = (Index("ix_paciente_medico_alta_id", "medico_alta_id"),)


class PacienteMedicoAutorizado(Base):
    """Médicos que el paciente autorizó a ver su historia clínica (#23). Solo ven: los cambios (alta de estudio,
    re-análisis, cupones, credenciales) los hace el médico que lo dio de alta. La autorización no se quita."""

    __tablename__ = "paciente_medico_autorizado"
    paciente_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("paciente.usuario_id", ondelete="CASCADE"), primary_key=True)
    medico_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("medico.usuario_id", ondelete="CASCADE"), primary_key=True,
                                                 index=True)
    autorizado_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    paciente: Mapped["Paciente"] = relationship(back_populates="medicos_autorizados")
    medico: Mapped["Medico"] = relationship()  # noqa: F821


paciente_sintoma = Table(
    "paciente_sintoma",
    Base.metadata,
    Column("paciente_id", Uuid(as_uuid=True), ForeignKey("paciente.usuario_id", ondelete="CASCADE"), primary_key=True),
    Column("sintoma_id", Uuid(as_uuid=True), ForeignKey("sintoma.id", ondelete="RESTRICT"), primary_key=True),
)

# Diagnóstico presuntivo: las patologías que el médico sospecha (una o más).
paciente_patologia = Table(
    "paciente_patologia",
    Base.metadata,
    Column("paciente_id", Uuid(as_uuid=True), ForeignKey("paciente.usuario_id", ondelete="CASCADE"), primary_key=True),
    Column("patologia_id", Uuid(as_uuid=True), ForeignKey("patologia.id", ondelete="RESTRICT"), primary_key=True),
)


class Familiar(Base, UuidPk):
    __tablename__ = "familiar"
    paciente_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("paciente.usuario_id", ondelete="CASCADE"), index=True)
    parentesco: Mapped[str] = mapped_column(String(50))
    nombre: Mapped[str] = mapped_column(String(150))
    # El módulo de familiograma lo necesita para ubicar abuelos, tíos y medio hermanos de cada lado.
    sexo: Mapped[Sexo] = mapped_column(pg_enum(Sexo, "sexo"), default=Sexo.no_identificado,
                                       server_default=Sexo.no_identificado.value)
    edad: Mapped[int | None] = mapped_column(Integer)  # años al momento del alta; opcional
    fallecido: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    patologia_diagnosticada_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("patologia.id", ondelete="RESTRICT"))

    paciente: Mapped["Paciente"] = relationship(back_populates="familiares")
    sintomas: Mapped[list["Sintoma"]] = relationship(secondary="familiar_sintoma")


familiar_sintoma = Table(
    "familiar_sintoma",
    Base.metadata,
    Column("familiar_id", Uuid(as_uuid=True), ForeignKey("familiar.id", ondelete="CASCADE"), primary_key=True),
    Column("sintoma_id", Uuid(as_uuid=True), ForeignKey("sintoma.id", ondelete="RESTRICT"), primary_key=True),
)
