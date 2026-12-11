from src.adapters import HttpClient, RespuestaInvalida
from src.adapters.cdss.interfaz import (PatologiaCatalogo, PatologiaSugerida, PuntajePatologia, SintomaCatalogo,
                                        SugerenciaCdss, sin_sintomas)

class CdssReal:
    def __init__(self, http: HttpClient):
        self.http = http

    def sugerir(self, codigos_snomed: list[str]) -> SugerenciaCdss:
        codigos = list(dict.fromkeys(c.strip() for c in codigos_snomed if c and c.strip()))
        if not codigos:  # la API responde 422 con la lista vacía
            return sin_sintomas()
        datos = self.http.post("diagnostico", {"sintomas": codigos})
        try:
            return SugerenciaCdss(
                compatible=bool(datos["compatible"]),
                estrategia=str(datos["estrategia"]),
                patologias=tuple(PatologiaSugerida(p["codigo"], p["nombre"]) for p in datos["patologias"]),
                ranking=tuple(PuntajePatologia(r["codigo"], r["puntaje"], int(r["cardinales_coincidentes"]),
                                               int(r["sintomas_coincidentes"])) for r in datos["ranking"]),
                mensaje=datos.get("mensaje"),
            )
        except (KeyError, TypeError, ValueError, AttributeError):
            raise RespuestaInvalida(self.http.modulo, {"motivo": "diagnostico"})

    def catalogo(self) -> tuple[PatologiaCatalogo, ...]:
        datos = self.http.get("patologias")
        try:
            return tuple(
                PatologiaCatalogo(p["codigo"], p["nombre"], tuple(
                    SintomaCatalogo(str(s["snomed_codigo"]), str(s["termino"]), bool(s["es_cardinal"]))
                    for s in p["sintomas"]))
                for p in datos)
        except (KeyError, TypeError, ValueError, AttributeError):
            raise RespuestaInvalida(self.http.modulo, {"motivo": "patologias"})