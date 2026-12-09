import { useId, useState } from 'react'
import Chip from './Chip.jsx'
import Icono from './Icono.jsx'
import './selector-hallazgos.css'

// Desplegable con los genes de hallazgos secundarios de bioinformática: el médico tilda los que quiere analizar.
// Componente controlado: `valor` es la lista de símbolos elegidos y `onChange` recibe la lista nueva.
// `bloqueados`: { SÍMBOLO: motivo } de genes que ya vienen por otro lado (una patología, un análisis anterior):
// se ven tildados y no se pueden cambiar. `genes` es null mientras se cargan.
//
//   <SelectorHallazgos genes={lista} valor={elegidos} onChange={setElegidos} bloqueados={{ GLA: 'incluido por Fabry' }} />
export default function SelectorHallazgos({ genes, valor = [], onChange, bloqueados = {}, error, errorCarga, disabled = false }) {
  const id = useId()
  const panelId = `${id}-panel`
  const [abierto, setAbierto] = useState(false)
  const [filtro, setFiltro] = useState('')

  const elegidos = new Set(valor.map((g) => g.toUpperCase()))
  const bloqueo = (g) => bloqueados[g.toUpperCase()]
  const elegibles = (genes ?? []).filter((g) => !bloqueo(g))
  const buscado = filtro.trim().toUpperCase()
  const visibles = (genes ?? []).filter((g) => g.toUpperCase().includes(buscado))

  function alternar(gen) {
    onChange?.(elegidos.has(gen.toUpperCase()) ? valor.filter((g) => g.toUpperCase() !== gen.toUpperCase()) : [...valor, gen])
  }

  let resumen = 'Ninguno elegido'
  if (valor.length) resumen = `${valor.length} ${valor.length === 1 ? 'gen elegido' : 'genes elegidos'}`

  return (
    <div className="campo-grupo selector-hallazgos">
      <span className="campo-grupo__label">Hallazgos secundarios</span>

      <button type="button" className="selector-hallazgos__boton" onClick={() => setAbierto((a) => !a)}
        aria-expanded={abierto} aria-controls={panelId} disabled={disabled || !genes}>
        <span>{genes ? `Elegir genes (${genes.length} disponibles)` : 'Cargando genes…'}</span>
        <span className="selector-hallazgos__resumen">{resumen}</span>
      </button>

      {valor.length > 0 && (
        <ul className="selector-sintomas__elegidos" aria-label="Genes de hallazgos secundarios elegidos">
          {valor.map((g) => (
            <li key={g}>
              <Chip tipo="curso">
                <span className="selector-sintomas__termino">{g}</span>
                {!disabled && (
                  <button type="button" className="selector-sintomas__quitar" onClick={() => alternar(g)} aria-label={`Quitar ${g}`}>
                    <Icono nombre="cerrar" tamano={16} />
                  </button>
                )}
              </Chip>
            </li>
          ))}
        </ul>
      )}

      {abierto && genes && (
        <div id={panelId} className="selector-hallazgos__panel">
          <div className="selector-hallazgos__barra">
            <div className="campo-con-icono selector-hallazgos__filtro">
              <span className="campo-con-icono__icono"><Icono nombre="buscar" tamano={18} /></span>
              <input className="campo" type="text" value={filtro} onChange={(e) => setFiltro(e.target.value)}
                placeholder="Filtrar (ej. BRCA)" aria-label="Filtrar genes de hallazgos secundarios" autoComplete="off" />
            </div>
            <button type="button" className="alta-estudio__ver" onClick={() => onChange?.(elegibles)}>Seleccionar todos</button>
            <button type="button" className="alta-estudio__ver" onClick={() => onChange?.([])}>Ninguno</button>
          </div>
          {visibles.length === 0 ? (
            <p className="selector-sintomas__mensaje">No hay genes de hallazgos secundarios con ese símbolo</p>
          ) : (
            <fieldset className="selector-hallazgos__lista">
              <legend className="sr-only">Genes de hallazgos secundarios</legend>
              {visibles.map((g) => (
                <label key={g} className="selector-hallazgos__opcion" title={bloqueo(g)}>
                  <input type="checkbox" checked={Boolean(bloqueo(g)) || elegidos.has(g.toUpperCase())}
                    disabled={disabled || Boolean(bloqueo(g))} onChange={() => alternar(g)} />
                  <span>{g}{bloqueo(g) && <span className="selector-hallazgos__motivo"> ({bloqueo(g)})</span>}</span>
                </label>
              ))}
            </fieldset>
          )}
        </div>
      )}

      {errorCarga && <span className="campo-grupo__error" role="alert">{errorCarga}</span>}
      {error && <span className="campo-grupo__error">{error}</span>}
    </div>
  )
}
