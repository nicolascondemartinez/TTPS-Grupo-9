import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { api } from '../../api/client.js'
import Boton from '../../components/Boton.jsx'
import Chip from '../../components/Chip.jsx'
import EncabezadoPagina from '../../components/EncabezadoPagina.jsx'
import EstadoChip from '../../components/EstadoChip.jsx'
import ModalConfirmacion from '../../components/ModalConfirmacion.jsx'
import { useNotificar } from '../../components/Notificaciones.jsx'
import Tarjeta from '../../components/Tarjeta.jsx'
import { mensajeDeError } from '../acceso/errores.js'
import './bioinformatico.css'

const BANDEJA = '/bioinformatico/estudios'
const CLASIFICACIONES = {
  patogenica: { texto: 'Patogénica', tipo: 'error' },
  vus: { texto: 'VUS', tipo: 'atencion' },
  benigna: { texto: 'Benigna', tipo: 'neutro' },
  inocua: { texto: 'Inocua', tipo: 'neutro' },
}
const MAXIMO_VISIBLE = 100 // evita renderizar miles de filas
const ORIGENES = { patologia: 'Patología', hallazgo_secundario: 'Hallazgo secundario', manual: 'Agregado a mano' }

const mismoConjunto = (a, b) => a.size === b.size && [...a].every((c) => b.has(c))

// Bioinformático: cargar las variantes de cada gen del análisis y confirmarlo
// (escenarios "Cargar el resultado del análisis" y "Generar el informe del estudio").
export default function Analisis() {
  const { id } = useParams()
  const navigate = useNavigate()
  const notificar = useNotificar()

  const [filtro, setFiltro] = useState({ texto: '', clasificacion: '' })
  const [analisis, setAnalisis] = useState(null)
  const [estado, setEstado] = useState('cargando') // cargando | listo | error | no_encontrado
  const [error, setError] = useState('')
  const [gen, setGen] = useState(null)             // el gen abierto
  const [variantes, setVariantes] = useState({ estado: 'ninguno', lista: [], error: '' }) // ninguno | cargando | listo | error
  const [guardadas, setGuardadas] = useState(new Set()) // códigos registrados en el backend para el gen abierto
  const [tildadas, setTildadas] = useState(new Set())   // códigos tildados ahora (pueden diferir de guardadas)
  const [guardando, setGuardando] = useState(false)
  const [accion, setAccion] = useState(null)       // null | { tipo: 'confirmar' } | { tipo: 'cambiar', gen }
  const [confirmando, setConfirmando] = useState(false)
  const [resultado, setResultado] = useState(null) // lo que devuelve confirmar
  const pedido = useRef(0)                         // para ignorar respuestas viejas si cambia de gen rápido

  // No hay GET de un solo análisis: se busca entre "mis análisis".
  const buscarAnalisis = useCallback(async () => {
    const d = await api.get('/analisis/mios')
    return d.analisis.find((a) => a.analisis_id === id) ?? null
  }, [id])

  useEffect(() => {
    buscarAnalisis()
      .then((a) => { setAnalisis(a); setEstado(a ? 'listo' : 'no_encontrado') })
      .catch((e) => { setError(mensajeDeError(e)); setEstado('error') })
  }, [buscarAnalisis])

  const cargarVariantes = useCallback((genId) => {
    const numero = ++pedido.current
    setVariantes({ estado: 'cargando', lista: [], error: '' })
    api.get(`/analisis/${id}/genes/${genId}/variantes`)
      .then((d) => {
        if (numero !== pedido.current) return
        const marcadas = new Set(d.variantes.filter((v) => v.registrada).map((v) => v.codigo))
        setVariantes({ estado: 'listo', lista: d.variantes, error: '' })
        setGuardadas(marcadas)
        setTildadas(new Set(marcadas))
      })
      .catch((e) => {
        if (numero === pedido.current) setVariantes({ estado: 'error', lista: [], error: mensajeDeError(e) })
      })
  }, [id])

  const hayCambios = variantes.estado === 'listo' && !mismoConjunto(tildadas, guardadas)

  function abrirGen(g) {
    setGen(g)
    setFiltro({ texto: '', clasificacion: '' })
    cargarVariantes(g.gen_id)
  }

  function pedirGen(g) {
    if (g.gen_id === gen?.gen_id) return
    if (hayCambios) setAccion({ tipo: 'cambiar', gen: g }) // avisa que se descartan los cambios
    else abrirGen(g)
  }

  const alternar = (codigo) =>
    setTildadas((previas) => {
      const nuevas = new Set(previas)
      if (nuevas.has(codigo)) nuevas.delete(codigo)
      else nuevas.add(codigo)
      return nuevas
    })

  async function guardar() {
    setGuardando(true)
    try {
      await api.put(`/analisis/${id}/genes/${gen.gen_id}/variantes`, { variantes: [...tildadas] })
      setGuardadas(new Set(tildadas))
      notificar(`Variantes de ${gen.simbolo} guardadas`)
      // refresca los contadores de la lista de genes (si falla, no pasa nada: ya se guardó)
      buscarAnalisis().then((a) => a && setAnalisis(a)).catch(() => {})
    } catch (e) {
      notificar(mensajeDeError(e), 'error')
    } finally {
      setGuardando(false)
    }
  }

  async function confirmar() {
    setConfirmando(true)
    try {
      setResultado(await api.post(`/analisis/${id}/confirmar`))
    } catch (e) {
      notificar(mensajeDeError(e), 'error')
    } finally {
      setConfirmando(false)
      setAccion(null)
    }
  }

  if (estado === 'cargando') return <p role="status">Cargando análisis…</p>
  if (estado === 'error') return <p role="alert" className="bio__error">{error}</p>
  if (estado === 'no_encontrado') {
    return (
      <>
        <EncabezadoPagina etiqueta="Análisis" titulo="Análisis no encontrado" />
        <Tarjeta>
          <p>No encontramos este análisis entre los tuyos en curso. Puede que ya esté confirmado.</p>
          <div><Boton onClick={() => navigate(BANDEJA)}>Volver a la bandeja</Boton></div>
        </Tarjeta>
      </>
    )
  }

  const codigo = analisis.estudio_id.slice(0, 8).toUpperCase()
  const titulo = `Estudio ${codigo}`

  if (resultado) {
    const positivo = resultado.resultado === 'positivo'
    return (
      <>
        <EncabezadoPagina etiqueta="Análisis" titulo={titulo} />
        <Tarjeta titulo="Análisis confirmado" filo>
          <div className="bio__etiquetas">
            <Chip tipo={positivo ? 'atencion' : 'neutro'}>{positivo ? 'Resultado positivo' : 'Resultado negativo'}</Chip>
            <EstadoChip estado={resultado.estado} />
          </div>
          <p>
            {positivo ? 'Se registró al menos una variante patogénica.' : 'No se registraron variantes patogénicas.'}{' '}
            Se generó el informe y se avisó al paciente y al médico.
          </p>
          <div><Boton onClick={() => navigate(BANDEJA)}>Volver a la bandeja</Boton></div>
        </Tarjeta>
      </>
    )
  }

  const textoBusqueda = filtro.texto.trim().toLowerCase()
  const visibles = variantes.lista.filter((v) =>
    (!filtro.clasificacion || v.clasificacion === filtro.clasificacion) &&
    (!textoBusqueda ||
      String(v.codigo).toLowerCase().includes(textoBusqueda) ||
      v.nombre.toLowerCase().includes(textoBusqueda)))
  const mostradas = visibles.slice(0, MAXIMO_VISIBLE)
  const sinVariantes = analisis.genes.filter((g) => g.variantes_registradas === 0)
  const modal = accion?.tipo === 'cambiar'
    ? {
        titulo: 'Cambios sin guardar',
        textoConfirmar: 'Descartar y cambiar',
        peligro: true,
        onConfirmar: () => { abrirGen(accion.gen); setAccion(null) },
        cuerpo: <p>Tenés variantes tildadas en {gen.simbolo} que no guardaste. Si cambiás de gen, se descartan.</p>,
      }
    : {
        titulo: 'Confirmar análisis',
        textoConfirmar: confirmando ? 'Confirmando…' : 'Confirmar análisis',
        peligro: true,
        onConfirmar: confirmar,
        cuerpo: (
          <>
            <p>Al confirmar se genera el informe y el estudio pasa a Finalizado. No se puede deshacer.</p>
            {hayCambios && <p>Tenés cambios sin guardar en {gen.simbolo}: no se van a incluir.</p>}
            {sinVariantes.length > 0 && (
              <p>Estos genes no tienen variantes registradas y quedan como “sin variantes”: {sinVariantes.map((g) => g.simbolo).join(', ')}.</p>
            )}
          </>
        ),
      }

  return (
    <>
      <EncabezadoPagina etiqueta="Análisis" titulo={titulo}>
        <Boton variante="ghost" onClick={() => navigate(BANDEJA)}>Volver a la bandeja</Boton>
        <Boton onClick={() => setAccion({ tipo: 'confirmar' })}>Confirmar análisis</Boton>
      </EncabezadoPagina>

      <div className="analisis__cuerpo">
        <div className="analisis__genes">
          <Tarjeta titulo="Genes" subtitulo={`Patologías: ${analisis.patologias.join(', ')}`}>
            <ul className="gen-lista">
              {analisis.genes.map((g) => (
                <li key={g.gen_id}>
                  <button
                    type="button" className="gen-item"
                    aria-current={g.gen_id === gen?.gen_id ? 'true' : undefined}
                    onClick={() => pedirGen(g)}
                  >
                    <strong>{g.simbolo}</strong>
                    <span className="gen-item__detalle">
                      {ORIGENES[g.origen]} · {g.variantes_registradas === 0
                        ? 'sin variantes registradas'
                        : `${g.variantes_registradas} registrada${g.variantes_registradas === 1 ? '' : 's'}`}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          </Tarjeta>
        </div>

        <div className="analisis__variantes">
          {!gen && <Tarjeta><p>Elegí un gen para ver sus variantes.</p></Tarjeta>}
          {gen && (
            <Tarjeta
              titulo={`Variantes de ${gen.simbolo}`}
              subtitulo="Tildá las variantes que encontraste en el paciente. Guardar reemplaza lo registrado para este gen."
            >
              {variantes.estado === 'cargando' && <p role="status">Cargando variantes…</p>}
              {variantes.estado === 'error' && (
                <div>
                  <p role="alert" className="bio__error">{variantes.error}</p>
                  <Boton variante="secundario" onClick={() => cargarVariantes(gen.gen_id)}>Reintentar</Boton>
                </div>
              )}
              {variantes.estado === 'listo' && (
                <>
                  {variantes.lista.length === 0 && <p>No hay variantes registradas para este gen.</p>}
                  {variantes.lista.length > 0 && (
                    <div className="variantes__filtros">
                      <input
                        type="search"
                        placeholder="Buscar por código o notación (ej. c.1024)"
                        aria-label="Buscar variantes"
                        value={filtro.texto}
                        onChange={(e) => setFiltro((f) => ({ ...f, texto: e.target.value }))}
                      />
                      <select
                        aria-label="Filtrar por clasificación"
                        value={filtro.clasificacion}
                        onChange={(e) => setFiltro((f) => ({ ...f, clasificacion: e.target.value }))}
                      >
                        <option value="">Todas las clasificaciones</option>
                        {Object.entries(CLASIFICACIONES).map(([valor, c]) => (
                          <option key={valor} value={valor}>{c.texto}</option>
                        ))}
                      </select>
                    </div>
                  )}
                  {variantes.lista.length > 0 && (
                    <p className="variantes__conteo">
                      {visibles.length === variantes.lista.length
                        ? `${variantes.lista.length} variantes`
                        : `${visibles.length} de ${variantes.lista.length} variantes`}
                      {visibles.length > MAXIMO_VISIBLE && ` · mostrando las primeras ${MAXIMO_VISIBLE}, afiná la búsqueda`}
                    </p>
                  )}
                  {variantes.lista.length > 0 && visibles.length === 0 && <p>Ninguna variante coincide con el filtro.</p>}
                  <fieldset className="variantes__lista">
                    <legend className="sr-only">Variantes de {gen.simbolo}</legend>
                    {mostradas.map((v) => {
                      const clasif = CLASIFICACIONES[v.clasificacion] ?? { texto: v.clasificacion, tipo: 'neutro' }
                      return (
                        <label key={v.codigo} className="variantes__fila">
                          <input type="checkbox" checked={tildadas.has(v.codigo)} onChange={() => alternar(v.codigo)} />
                          <span className="variantes__codigo">{v.codigo}</span>
                          <span className="variantes__nombre">{v.nombre}</span>
                          <Chip tipo={clasif.tipo}>{clasif.texto}</Chip>
                        </label>
                      )
                    })}
                  </fieldset>
                  <div className="variantes__pie">
                    <span>{tildadas.size} seleccionada{tildadas.size === 1 ? '' : 's'}</span>
                    <Boton onClick={guardar} disabled={!hayCambios || guardando}>
                      {guardando ? 'Guardando…' : 'Guardar variantes'}
                    </Boton>
                  </div>
                </>
              )}
            </Tarjeta>
          )}
        </div>
      </div>

      <ModalConfirmacion
        abierto={accion !== null}
        titulo={modal.titulo}
        textoConfirmar={modal.textoConfirmar}
        peligro={modal.peligro}
        onConfirmar={modal.onConfirmar}
        onCancelar={() => !confirmando && setAccion(null)}
      >
        {accion && modal.cuerpo}
      </ModalConfirmacion>
    </>
  )
}