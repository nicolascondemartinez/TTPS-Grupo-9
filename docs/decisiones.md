# Decisiones del equipo

Una entrada por decisión. Sirve para la defensa: cada "¿por qué hicieron X?" tiene su respuesta acá.

## Plantilla

### D-XX: Título corto
- **Fecha:**
- **Contexto:** qué problema o duda había.
- **Decisión:** qué elegimos.
- **Por qué:** alternativas que descartamos y motivo.

---

### D-01: React en el frontend y Flask como API REST
- **Fecha:**
- **Contexto:** el profesor pide arquitectura MVC.
- **Decisión:** Flask expone una API JSON organizada en modelos, controladores, vistas (JSON) y servicios; React es la vista para el usuario.
- **Por qué:**

### D-02: El análisis termina cuando se confirma, y ahí se genera el informe
- **Fecha:** 2026-12-05
- **Contexto:** hacía falta definir cuándo el estudio pasa a Finalizado y quién genera el informe PDF.
- **Decisión:** el bioinformático confirma el análisis; en ese momento, dentro de la misma transacción, el sistema genera el PDF, lo guarda, pasa el estudio a Finalizado y avisa al paciente y al médico.
- **Por qué:** si algo falla (por ejemplo, el PDF), no queda un resultado confirmado sin informe. Además, el escenario "Generar el informe del estudio" pide que el sistema lo haga solo, sin otro paso manual.

### D-03: Regla del resultado positivo o negativo
- **Fecha:** 2026-12-05
- **Contexto:** hay que decidir cuándo un estudio es positivo.
- **Decisión:** es positivo si hay alguna variante patogénica en cualquiera de los genes analizados (de la patología, agregados a mano o de hallazgos secundarios). Las VUS, benignas e inocuas se listan en el informe pero no lo vuelven positivo.
- **Por qué:** es la regla del escenario "Generar el informe del estudio" y de la entrevista: el diagnóstico se hace si la variante es patogénica. La clasificación de cada variante la pone el módulo 5, no el bioinformático.

### D-04: Muestra no legible en Corea (pendiente)
- **Fecha:** 2026-12-05
- **Contexto:** el cliente dijo que si el ADN llega desnaturalizado hay que volver a tomar la muestra sin costo. El flujo de análisis solo contempla que Corea manda datos válidos.
- **Decisión:** por ahora no está cubierto. Falta definir cómo se registra "Corea no pudo leer la muestra" y cómo se conecta con el remuestreo de la persona 4 (el estudio vuelve a Pagado y se avisa al paciente).
- **Por qué:** es una decisión que cruza con logística y con el cliente. A consultar.

### D-05: El CDSS reemplaza la regla local del diagnóstico presuntivo
- **Fecha:** 2026-12-08
- **Contexto:** la regla local (cardinal o dos secundarios) convive con el módulo 4 (CDSS), que sugiere la patología según una estrategia configurable.
- **Decisión:** con CDSS_MODE=real, cada patología sospechada es válida si está entre las que sugiere el CDSS (incluye empates). Las patologías fuera de las 5 se validan con la regla local, y la sospecha familiar no cambia. Si el CDSS no responde, el alta devuelve 503.
- **Por qué:** el cliente definió el CDSS como el sistema de soporte a la decisión. Sin caída silenciosa a la regla local porque las dos reglas dan resultados distintos (el CDSS exige síntoma cardinal; la local acepta dos secundarios).