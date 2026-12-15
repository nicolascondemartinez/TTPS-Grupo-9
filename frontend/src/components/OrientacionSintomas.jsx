const plural = (n, uno, varios) => `${n} ${n === 1 ? uno : varios}`
const lista = (textos) => textos.join(', ')

// Recomendaciones sobre los síntomas según la patología marcada (alta del paciente). Son orientativas:
// no bloquean nada ni se muestran como error. `orientacion` es la respuesta de POST /patologias/orientar-sintomas.
export default function OrientacionSintomas({ orientacion, sintomas = [], notasFamiliares = [], onAgregar, deshabilitado = false }) {
  if (!orientacion && notasFamiliares.length === 0) return null
  const { patologias = [], sintomas_ajenos: ajenos = [], sugerencia = null, aviso = null } = orientacion ?? {}
  const terminoDe = (codigo) => sintomas.find((s) => s.snomed_code === codigo)?.termino ?? codigo
  const pendientes = (p) => [
    ...p.cardinales_faltantes.map((s) => ({ ...s, cardinal: true })),
    ...p.secundarios_faltantes.map((s) => ({ ...s, cardinal: false })),
  ]

  return (
    <div className="orientacion" role="region" aria-label="Recomendaciones sobre los síntomas" aria-live="polite">
      <strong>Recomendaciones</strong>
      {aviso && <p>{aviso}</p>}
      {notasFamiliares.map((nota) => <p key={nota}>{nota}</p>)}
      {sugerencia?.compatible && (
        <p>Con los síntomas cargados, el CDSS sugiere {lista(sugerencia.patologias.map((p) => p.nombre))}.</p>
      )}
      {sugerencia && !sugerencia.compatible && (
        <p>El CDSS todavía no sugiere ninguna patología: ninguno de los síntomas cargados es cardinal de las cinco que atendemos.</p>
      )}
      {ajenos.length > 0 && (
        <p>
          {lista(ajenos.map(terminoDe))} no {ajenos.length === 1 ? 'figura' : 'figuran'} entre los síntomas de{' '}
          {lista(patologias.map((p) => p.patologia))}. Es solo una referencia.
        </p>
      )}
      {patologias.map((p) => {
        const faltan = pendientes(p)
        return (
          <div key={p.patologia_id ?? p.patologia} className="orientacion__grupo">
            <p>
              <strong>{p.patologia}</strong>: ya cargaste {plural(p.cardinales_presentes.length, 'síntoma cardinal', 'síntomas cardinales')}
              {' '}y {plural(p.secundarios_presentes.length, 'secundario', 'secundarios')}.
            </p>
            {faltan.length > 0 && (
              <>
                <span className="alta-paciente__ayuda">Síntomas que podrías evaluar (tocá uno para agregarlo)</span>
                <ul className="orientacion__sintomas">
                  {faltan.map((s) => (
                    <li key={s.snomed_code}>
                      <button type="button" disabled={deshabilitado} onClick={() => onAgregar(s)}
                        className={`orientacion__sintoma${s.cardinal ? ' orientacion__sintoma--cardinal' : ''}`}>
                        {s.termino}{s.cardinal ? ' · cardinal' : ''}
                      </button>
                    </li>
                  ))}
                </ul>
              </>
            )}
          </div>
        )
      })}
      <span className="alta-paciente__ayuda">Son solo orientativas: la decisión es tuya.</span>
    </div>
  )
}