"""JSON de pacientes: lo que muestran el resultado del alta, el listado y la ficha del médico, y los médicos que
autorizó el paciente."""


def paciente_resumen_view(paciente, estudio_en_curso: bool = False, a_cargo: bool = True) -> dict:
    """`a_cargo` = lo dio de alta el médico que mira; si no, lo ve como médico autorizado y no hace cambios."""
    return {
        "id": str(paciente.usuario_id),
        "nombre": paciente.usuario.nombre,
        "apellido": paciente.usuario.apellido,
        "dni": paciente.dni,
        "fecha_nacimiento": paciente.fecha_nacimiento.isoformat(),
        "tipo_sospecha": paciente.tipo_sospecha.value,
        "patologias": sorted(p.nombre for p in paciente.diagnostico_presuntivo),
        "tiene_familiograma": paciente.familiograma_url is not None,
        "primer_ingreso_pendiente": paciente.usuario.debe_cambiar_password,
        "fecha_alta": paciente.created_at.isoformat() if paciente.created_at else None,
        "tiene_estudio_en_curso": estudio_en_curso,
        "a_cargo": a_cargo,
    }


def pacientes_view(pacientes, con_estudio_en_curso: set = frozenset(), medico_id=None) -> dict:
    return {"pacientes": [paciente_resumen_view(p, p.usuario_id in con_estudio_en_curso, p.medico_alta_id == medico_id)
                          for p in pacientes]}


def _medico(medico) -> dict:
    u = medico.usuario
    return {"id": str(u.id), "nombre": u.nombre, "apellido": u.apellido, "matricula": medico.matricula,
            "especialidades": sorted(e.nombre for e in u.especialidades)}


def ficha_paciente_view(paciente, medico_alta, estudio_en_curso: bool, a_cargo: bool) -> dict:
    """La ficha del paciente para el médico: el resumen más la historia clínica, los síntomas, el contacto y su
    médico tratante. Los familiares no van: se ven en el familiograma."""
    return {
        **paciente_resumen_view(paciente, estudio_en_curso, a_cargo),
        "correo": paciente.usuario.email,
        "telefono": paciente.usuario.telefono,
        "historia_clinica": paciente.historia_clinica,
        "sintomas": sorted(({"snomed_code": s.snomed_code, "termino": s.termino} for s in paciente.sintomas),
                           key=lambda s: s["termino"]),
        "medico_alta": _medico(medico_alta),
    }


def medicos_del_paciente_view(medicos) -> dict:
    """Para la pantalla Mis médicos: el tratante, los autorizados (con la fecha) y los que puede autorizar."""
    return {
        "medico_alta": _medico(medicos.medico_alta),
        "autorizados": [{**_medico(a.medico), "autorizado_at": a.autorizado_at.isoformat()} for a in medicos.autorizados],
        "disponibles": [_medico(m) for m in medicos.disponibles],
    }


def autorizacion_view(autorizacion) -> dict:
    return {**_medico(autorizacion.medico), "autorizado_at": autorizacion.autorizado_at.isoformat()}
