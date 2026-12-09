import { useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { api } from '../../api/client.js'
import Boton from '../../components/Boton.jsx'
import Campo from '../../components/Campo.jsx'
import Chip from '../../components/Chip.jsx'
import SelectorGenes from '../../components/SelectorGenes.jsx'
import SelectorHallazgos from '../../components/SelectorHallazgos.jsx'
import EncabezadoPagina from '../../components/EncabezadoPagina.jsx'
import { useNotificar } from '../../components/Notificaciones.jsx'
import Tarjeta from '../../components/Tarjeta.jsx'
import { mensajeDeError } from '../acceso/errores.js'
import './pacientes.css'

const LISTADO = '/medico/estudios'
const GENES_INCLUIDOS = 5 // hasta 5 genes, precio base (la regla de precios es de pagos)
const plural = (n, uno, varios) => `${n} ${n === 1 ? uno : varios}`

// Médico tratante: alta de un estudio (escenario "Dar de alta el estudio"). Elige el paciente (o viene elegido
// desde Pacientes) y las patologías sospechadas, ve los genes que trae bioinformática y confirma: el estudio queda
// en estado Creado. Con Pompe: menor de 4 meses es urgente automático; de 4 a 5 meses decide el médico.
// También puede elegir genes de la lista de hallazgos secundarios y sumar genes manuales (de bioinformática). Un gen
// se elige por un solo lado: el buscador manual no ofrece los de hallazgos secundarios ni los que ya trae una
// patología, y si una patología trae un gen elegido a mano o en hallazgos, se quita de ahí (con un aviso).
export default function AltaEstudio() {
  const navigate = useNavigate()
  const notificar = useNotificar()
  const [params] = useSearchParams()
  const [pacientes, setPacientes] = useState([])
  const [patologias, setPatologias] = useState([])
  const pacienteFijo = params.get('paciente')
  const [pacienteId, setPacienteId] = useState(pacienteFijo || '')
  const [pompeUrgente, setPompeUrgente] = useState(false)
  const [patologiaIds, setPatologiaIds] = useState([])
  const [hallazgos, setHallazgos] = useState([])
  const [listaHallazgos, setListaHallazgos] = useState({ genes: null, error: '' })
  const [manuales, setManuales] = useState([])
  const [quitados, setQuitados] = useState('')
  const [genes, setGenes] = useState({ estado: 'vacio' }) // vacio | cargando | listo | error
  const [errores, setErrores] = useState({})
  const [errorGeneral, setErrorGeneral] = useState('')
  const [enviando, setEnviando] = useState(false)

  useEffect(() => {
    Promise.all([api.get('/pacientes'), api.get('/patologias')])
      // solo los que dio de alta: de los pacientes que lo autorizaron ve los datos, pero no les da de alta estudios
      .then(([p, q]) => { setPacientes(p.pacientes.filter((x) => x.a_cargo)); setPatologias(q.patologias) })
      .catch((e) => setErrorGeneral(mensajeDeError(e)))
    api.get('/genes/hallazgos-secundarios')
      .then((d) => setListaHallazgos({ genes: d.genes, error: '' }))
      .catch((e) => setListaHallazgos({ genes: null, error: mensajeDeError(e) }))
  }, [])

  // Al elegir el paciente se preseleccionan las patologías de su diagnóstico presuntivo (se pueden cambiar).
  useEffect(() => {
    const paciente = pacientes.find((p) => p.id === pacienteId)
    if (paciente && patologias.length) {
      setPatologiaIds(patologias.filter((q) => paciente.patologias.includes(q.nombre)).map((q) => q.id))
    }
  }, [pacienteId, pacientes, patologias])

  // La decisión del Pompe urgente se vuelve a tomar si cambian el paciente o las patologías.
  useEffect(() => { setPompeUrgente(false) }, [patologiaIds, pacienteId])

  // Vista previa: genes por origen, total, monto estimado y regla del Pompe urgente.
  useEffect(() => {
    if (patologiaIds.length === 0) { setGenes({ estado: 'vacio' }); return undefined }
    let vigente = true
    setGenes((g) => ({ ...g, estado: 'cargando' }))
    const consulta = new URLSearchParams({ patologias: patologiaIds.join(',') })
    if (pacienteId) consulta.set('paciente', pacienteId)
    if (hallazgos.length) consulta.set('hallazgos', hallazgos.join(','))
    if (manuales.length) consulta.set('manuales', manuales.join(','))
    api.get(`/estudios/genes?${consulta}`)
      .then((d) => vigente && setGenes({ estado: 'listo', ...d }))
      .catch((e) => vigente && setGenes({ estado: 'error', mensaje: mensajeDeError(e) }))
    return () => { vigente = false }
  }, [patologiaIds, pacienteId, hallazgos, manuales])

  // Un gen que ya trae una patología no queda también como manual o de hallazgos: se quita de ahí y se avisa.
  useEffect(() => {
    if (genes.estado !== 'listo') return
    const porPatologia = genesDePatologias(genes.patologias)
    const repetidos = [...manuales, ...hallazgos].filter((g) => porPatologia[g.toUpperCase()])
    if (!repetidos.length) return
    setManuales((lista) => lista.filter((g) => !porPatologia[g.toUpperCase()]))
    setHallazgos((lista) => lista.filter((g) => !porPatologia[g.toUpperCase()]))
    setQuitados(repetidos.map((g) => `${g} ya lo incluye ${porPatologia[g.toUpperCase()]}`).join('. ')
      + ': se quitó de tu selección.')
  }, [genes]) // solo cuando llega una vista previa nueva: la selección que se lee es la que se mandó en esa consulta

  function alternarPatologia(id) {
    setPatologiaIds((ids) => (ids.includes(id) ? ids.filter((x) => x !== id) : [...ids, id]))
    setErrores((e) => ({ ...e, patologia_ids: undefined }))
  }

  async function guardar(evento) {
    evento.preventDefault()
    const faltan = {}
    if (!pacienteId) faltan.paciente_id = 'Elegí un paciente.'
    if (patologiaIds.length === 0) faltan.patologia_ids = 'Elegí al menos una patología sospechada.'
    setErrores(faltan)
    setErrorGeneral('')
    if (Object.keys(faltan).length) return

    setEnviando(true)
    try {
      const estudio = await api.post('/estudios', {
        paciente_id: pacienteId,
        patologia_ids: patologiaIds,
        pompe_urgente: genes.pompe_urgente === 'opcional' && pompeUrgente,
        hallazgos_secundarios: hallazgos,
        genes_manuales: manuales,
      })
      const paciente = pacientes.find((p) => p.id === pacienteId)
      notificar(`Estudio dado de alta para ${paciente?.nombre ?? ''} ${paciente?.apellido ?? ''}, con ${estudio.cantidad_genes} `
        + `${estudio.cantidad_genes === 1 ? 'gen' : 'genes'}. Ya está pendiente de presupuesto.`)
      navigate(LISTADO)
    } catch (e) {
      const campos = e.data?.error?.detalle?.campos
      if (campos) {
        setErrores(Object.fromEntries(campos.map((c) => [c.campo.replace(/\[\d+\]$/, ''), c.problema])))
      }
      else setErrorGeneral(mensajeDeError(e))
    } finally {
      setEnviando(false)
    }
  }

  const paciente = pacientes.find((p) => p.id === pacienteId)
  const listo = genes.estado === 'listo' || (genes.estado === 'cargando' && genes.genes)
  const porPatologia = listo ? genesDePatologias(genes.patologias) : {}
  const bloqueados = Object.fromEntries(Object.entries(porPatologia).map(([g, nombre]) => [g, `incluido por ${nombre}`]))
  const noManuales = [...(listaHallazgos.genes ?? []), ...Object.keys(porPatologia)]
  const opcionesPacientes = [
    { valor: '', texto: pacientes.length ? 'Elegí un paciente' : 'No tenés pacientes dados de alta' },
    ...pacientes.map((p) => ({
      valor: p.id,
      texto: `${p.apellido}, ${p.nombre} (DNI ${p.dni})${p.tiene_estudio_en_curso ? ' · estudio en curso' : ''}`,
      deshabilitada: p.tiene_estudio_en_curso,
    })),
  ]

  return (
    <>
      <EncabezadoPagina etiqueta="Médico tratante" titulo="Nuevo estudio" />
      <form className="alta-paciente" onSubmit={guardar} noValidate>
        <Tarjeta titulo="Paciente">
          {pacienteFijo ? (
            paciente ? (
              <div className="alta-estudio__paciente">
                <strong>{paciente.apellido}, {paciente.nombre}</strong>
                <span className="pacientes__suave">DNI {paciente.dni} · Diagnóstico presuntivo: {paciente.patologias.join(', ')}</span>
              </div>
            ) : <p className="pacientes__suave">{pacientes.length ? 'No encontramos al paciente.' : 'Cargando paciente…'}</p>
          ) : (
            <>
              <Campo etiqueta="Paciente" opciones={opcionesPacientes} value={pacienteId} error={errores.paciente_id}
                onChange={(e) => { setPacienteId(e.target.value); setErrores((x) => ({ ...x, paciente_id: undefined })) }} />
              <p className="alta-paciente__ayuda alta-estudio__nota">
                ¿No está en la lista? <Link to="/medico/pacientes/nuevo">Dalo de alta primero</Link>.
              </p>
            </>
          )}
          {paciente?.tiene_estudio_en_curso && (
            <p role="alert" className="pacientes__error alta-estudio__nota">
              Este paciente ya tiene un estudio sin finalizar: no se puede dar de alta otro hasta que termine.
            </p>
          )}
        </Tarjeta>

        <Tarjeta titulo="Patologías sospechadas">
          <fieldset className="alta-paciente__opciones" aria-describedby="patologias-error">
            <legend className="campo-grupo__label">Elegí una o más</legend>
            {patologias.map((p) => (
              <label key={p.id} className="alta-paciente__opcion alta-paciente__opcion--chica">
                <input type="checkbox" checked={patologiaIds.includes(p.id)} onChange={() => alternarPatologia(p.id)} />
                <span>{p.nombre}</span>
              </label>
            ))}
            <span id="patologias-error">
              {errores.patologia_ids && <span className="campo-grupo__error">{errores.patologia_ids}</span>}
            </span>
          </fieldset>
        </Tarjeta>

        <Tarjeta titulo="Genes a analizar" subtitulo="Los trae bioinformática según las patologías elegidas">
          {genes.estado === 'vacio' && <p className="pacientes__suave">Elegí una patología para ver sus genes.</p>}
          {genes.estado === 'cargando' && !genes.genes && <p role="status" className="pacientes__suave">Consultando a bioinformática…</p>}
          {genes.estado === 'error' && <p role="alert" className="pacientes__error">{genes.mensaje}</p>}
          {listo && (
            <div className="alta-estudio__genes">
              {genes.patologias.map((p) => (
                <div key={p.id} className="alta-estudio__patologia">
                  <strong>{p.nombre}</strong>
                  <div className="alta-estudio__chips">
                    {p.genes.length ? p.genes.map((g) => <Chip key={g}>{g}</Chip>)
                      : <span className="pacientes__suave">Bioinformática no tiene genes para esta patología.</span>}
                  </div>
                </div>
              ))}
            </div>
          )}

          <div className="alta-estudio__seccion">
            <SelectorGenes etiqueta="Agregar genes manualmente" valor={manuales} error={errores.genes_manuales}
              disabled={patologiaIds.length === 0} excluir={noManuales}
              onChange={(lista) => { setManuales(lista); setQuitados(''); setErrores((x) => ({ ...x, genes_manuales: undefined })) }} />
          </div>

          <div className="alta-estudio__seccion">
            <SelectorHallazgos genes={listaHallazgos.genes} valor={hallazgos} bloqueados={bloqueados}
              disabled={patologiaIds.length === 0} error={errores.hallazgos_secundarios} errorCarga={listaHallazgos.error}
              onChange={(lista) => { setHallazgos(lista); setQuitados(''); setErrores((x) => ({ ...x, hallazgos_secundarios: undefined })) }} />
          </div>

          {quitados && <p role="status" className="pacientes__suave alta-estudio__nota">{quitados}</p>}

          {listo && (
            <div className="alta-estudio__total" aria-live="polite">
              <p>
                Total: <strong>{plural(genes.cantidad_genes, 'gen', 'genes')}</strong>
                {genes.monto_estimado && <> · Estimado: <strong>USD {genes.monto_estimado}</strong></>}
              </p>
              {genes.cantidad_genes > GENES_INCLUIDOS && (
                <p className="alta-estudio__aviso">
                  Más de {GENES_INCLUIDOS} genes encarece el estudio: USD 500 hasta {GENES_INCLUIDOS} genes y USD 30 por cada gen
                  adicional. El presupuesto final lo emite el administrativo.
                </p>
              )}
            </div>
          )}
        </Tarjeta>

        {genes.estado === 'listo' && genes.pompe_urgente === 'automatico' && (
          <div className="alta-estudio__pompe" role="status">
            <strong>Pompe urgente</strong>
            <span>El paciente es menor de 4 meses: el estudio se marca como urgente y tiene prioridad en el análisis.</span>
          </div>
        )}
        {genes.estado === 'listo' && genes.pompe_urgente === 'opcional' && (
          <label className="alta-paciente__opcion alta-estudio__pompe-opcion">
            <input type="checkbox" checked={pompeUrgente} onChange={(e) => setPompeUrgente(e.target.checked)} />
            <span>
              <strong>Marcar como Pompe urgente</strong>
              <span className="alta-paciente__ayuda">
                El paciente tiene entre 4 y 5 meses: decidí si el estudio tiene prioridad en el análisis.
              </span>
            </span>
          </label>
        )}

        {errorGeneral && <p role="alert" className="pacientes__error">{errorGeneral}</p>}
        <div className="alta-paciente__acciones">
          <Boton variante="ghost" onClick={() => navigate(LISTADO)} disabled={enviando}>Cancelar</Boton>
          <Boton type="submit" disabled={enviando || genes.estado === 'cargando' || paciente?.tiene_estudio_en_curso}>
            {enviando ? 'Guardando…' : 'Dar de alta el estudio'}
          </Boton>
        </div>
      </form>
    </>
  )
}


// { SÍMBOLO: nombre de la patología } de los genes que traen las patologías elegidas.
function genesDePatologias(patologias = []) {
  return Object.fromEntries(patologias.flatMap((p) => p.genes.map((g) => [g.toUpperCase(), p.nombre])))
}
