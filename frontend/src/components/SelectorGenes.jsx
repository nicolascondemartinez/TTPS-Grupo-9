import { useEffect, useId, useRef, useState } from 'react'
import { api } from '../api/client.js'
import Chip from './Chip.jsx'
import Icono from './Icono.jsx'

// Autocompletado de genes de bioinformática (escenario "Agregar genes manualmente al estudio"). Mismo
// comportamiento y estilos que SelectorSintomas: no hay texto libre, solo se eligen genes de la lista.
// Componente controlado: `valor` es la lista de símbolos elegidos y `onChange` recibe la lista nueva.
// `excluir`: símbolos que la búsqueda no ofrece (por ejemplo, los que ya vienen por otro lado).
//
//   <SelectorGenes etiqueta="Genes manuales" valor={genes} onChange={setGenes} excluir={['GLA']} />
const MINIMO_LETRAS = 2 // hay genes de 2 caracteres (F8)
const ESPERA_MS = 300
const MENSAJE_ERROR = 'No pudimos consultar los genes. Intentá de nuevo en unos minutos.'

export default function SelectorGenes({ etiqueta = 'Genes', valor = [], onChange, ayuda, error, disabled = false, excluir = [] }) {
  const id = useId()
  const listaId = `${id}-lista`
  const avisoId = `${id}-aviso`
  const inputRef = useRef(null)
  const [texto, setTexto] = useState('')
  const [resultados, setResultados] = useState([])
  const [estado, setEstado] = useState('inactivo') // inactivo | buscando | listo | error
  const [errorApi, setErrorApi] = useState('')
  const [abierto, setAbierto] = useState(false)
  const [activo, setActivo] = useState(-1)

  const buscable = texto.trim()
  const elegidos = new Set(valor.map((g) => g.toUpperCase()))
  const excluidos = new Set(excluir.map((g) => g.toUpperCase()))
  const opciones = resultados.filter((g) => !elegidos.has(g.toUpperCase()) && !excluidos.has(g.toUpperCase()))

  // Debounce: consulta cuando se deja de escribir; una respuesta vieja no pisa a una nueva.
  useEffect(() => {
    if (buscable.length < MINIMO_LETRAS) {
      setResultados([])
      setEstado('inactivo')
      return undefined
    }
    let vigente = true
    setEstado('buscando')
    const espera = setTimeout(() => {
      api.get(`/genes?q=${encodeURIComponent(buscable)}`)
        .then((d) => {
          if (!vigente) return
          setResultados(d.genes ?? [])
          setEstado('listo')
          setErrorApi('')
          setActivo(-1)
        })
        .catch((e) => {
          if (!vigente) return
          setResultados([])
          setEstado('error')
          setErrorApi(e?.data?.error?.mensaje || MENSAJE_ERROR)
        })
    }, ESPERA_MS)
    return () => {
      vigente = false
      clearTimeout(espera)
    }
  }, [buscable])

  function elegir(gen) {
    if (!elegidos.has(gen.toUpperCase())) onChange?.([...valor, gen])
    setTexto('')
    setAbierto(false)
    setActivo(-1)
    inputRef.current?.focus()
  }

  function quitar(gen) {
    onChange?.(valor.filter((g) => g !== gen))
    setTimeout(() => inputRef.current?.focus())
  }

  function alPresionarTecla(e) {
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setAbierto(true)
      setActivo((i) => Math.min(i + 1, opciones.length - 1))
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setActivo((i) => Math.max(i - 1, 0))
    } else if (e.key === 'Enter') {
      e.preventDefault() // nunca envía el formulario: solo elige la opción marcada
      if (abierto && opciones[activo]) elegir(opciones[activo])
    } else if (e.key === 'Escape') {
      setAbierto(false)
    }
  }

  function alSalir() {
    setTexto('')
    setAbierto(false)
    setActivo(-1)
  }

  const mostrarPanel = abierto && buscable.length >= MINIMO_LETRAS && estado !== 'error'
  let aviso = ayuda
  if (buscable.length > 0 && buscable.length < MINIMO_LETRAS) aviso = `Escribí al menos ${MINIMO_LETRAS} caracteres para buscar`

  return (
    <div className="campo-grupo selector-sintomas">
      <label htmlFor={id} className="campo-grupo__label">{etiqueta}</label>

      {valor.length > 0 && (
        <ul className="selector-sintomas__elegidos" aria-label={`${etiqueta} elegidos`}>
          {valor.map((g) => (
            <li key={g}>
              <Chip tipo="curso">
                <span className="selector-sintomas__termino">{g}</span>
                {!disabled && (
                  <button type="button" className="selector-sintomas__quitar" onClick={() => quitar(g)} aria-label={`Quitar ${g}`}>
                    <Icono nombre="cerrar" tamano={16} />
                  </button>
                )}
              </Chip>
            </li>
          ))}
        </ul>
      )}

      <div className="campo-con-icono">
        <span className="campo-con-icono__icono"><Icono nombre="buscar" tamano={18} /></span>
        <input
          ref={inputRef}
          id={id}
          className="campo"
          type="text"
          role="combobox"
          autoComplete="off"
          aria-autocomplete="list"
          aria-expanded={mostrarPanel}
          aria-controls={listaId}
          aria-activedescendant={mostrarPanel && opciones[activo] ? `${listaId}-${activo}` : undefined}
          aria-invalid={error || errorApi ? true : undefined}
          aria-describedby={avisoId}
          placeholder="Escribí el símbolo del gen (ej. CFTR)"
          value={texto}
          disabled={disabled}
          onChange={(e) => { setTexto(e.target.value); setAbierto(true) }}
          onFocus={() => setAbierto(true)}
          onBlur={alSalir}
          onKeyDown={alPresionarTecla}
        />
        {mostrarPanel && (
          <div className="selector-sintomas__panel" onMouseDown={(e) => e.preventDefault()}>
            {estado === 'buscando' && <p className="selector-sintomas__mensaje">Buscando…</p>}
            {estado === 'listo' && opciones.length === 0 && (
              <p className="selector-sintomas__mensaje">
                {resultados.length > 0 ? 'Los resultados de esta búsqueda ya están incluidos o no se pueden agregar a mano'
                  : 'No encontramos genes con ese símbolo'}
              </p>
            )}
            {estado === 'listo' && opciones.length > 0 && (
              <ul id={listaId} role="listbox" aria-label={etiqueta} className="selector-sintomas__lista">
                {opciones.map((g, i) => (
                  <li key={g} id={`${listaId}-${i}`} role="option" aria-selected={i === activo}
                    className="selector-sintomas__opcion" onMouseEnter={() => setActivo(i)} onClick={() => elegir(g)}>
                    {g}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
      </div>

      <div id={avisoId} aria-live="polite">
        {errorApi && estado === 'error' && <span className="campo-grupo__error" role="alert">{errorApi}</span>}
        {error && <span className="campo-grupo__error">{error}</span>}
        {!error && !(errorApi && estado === 'error') && aviso && <span className="campo-grupo__ayuda">{aviso}</span>}
      </div>
    </div>
  )
}
