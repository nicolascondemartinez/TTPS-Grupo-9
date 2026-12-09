import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { api } from '../../api/client.js'
import Boton from '../../components/Boton.jsx'
import Chip from '../../components/Chip.jsx'
import EncabezadoPagina from '../../components/EncabezadoPagina.jsx'
import { useNotificar } from '../../components/Notificaciones.jsx'
import SelectorGenes from '../../components/SelectorGenes.jsx'
import SelectorHallazgos from '../../components/SelectorHallazgos.jsx'
import Tarjeta from '../../components/Tarjeta.jsx'
import { ESTADOS_ESTUDIO } from '../../constants/estados.js'
import { mensajeDeError } from '../acceso/errores.js'
import './pacientes.css'

const RESULTADO = { positivo: 'Positivo', negativo: 'Negativo' }
const plural = (n, uno, varios) => `${n} ${n === 1 ? uno : varios}`
const fecha = (iso) => (iso ? new Date(iso).toLocaleDateString('es-AR') : null)

// Médico tratante: re-análisis de un estudio Finalizado (escenario "Solicitar el re-análisis de un estudio").
// Se analizan otros genes del mismo exoma, sin nueva extracción. El médico elige patologías que no se analizaron,
// genes manuales y genes de la lista de hallazgos secundarios; los genes ya analizados no se vuelven a pedir. Las
// mismas reglas que el alta: el buscador manual no ofrece los de hallazgos secundarios, los que trae una patología
// nueva ni los ya analizados, y si una patología nueva trae un gen elegido a mano o en hallazgos, se quita de ahí.
// Al confirmar, el estudio pasa a En análisis por bioinformática. Por ahora no se cobra ni se muestra monto.
export default function Reanalisis() {
  const { id } = useParams()
  const navigate = useNavigate()
  const notificar = useNotificar()
  const [estudio, setEstudio] = useState(null)
  const [patologias, setPatologias] = useState([])
  const [patologiaIds, setPatologiaIds] = useState([])
  const [hallazgos, setHallazgos] = useState([])
  const [listaHallazgos, setListaHallazgos] = useState({ genes: null, error: '' })
  const [manuales, setManuales] = useState([])
  const [quitados, setQuitados] = useState('')
  const [pompeUrgente, setPompeUrgente] = useState(false)
  const [verAnalizados, setVerAnalizados] = useState(false)
  const [genes, setGenes] = useState({ estado: 'vacio' }) // vacio | cargando | listo | error
  const [errores, setErrores] = useState({})
  const [errorGeneral, setErrorGeneral] = useState('')
  const [enviando, setEnviando] = useState(false)

  useEffect(() => {
    Promise.all([api.get(`/estudios/${id}/reanalisis`), api.get('/patologias')])
      .then(([e, q]) => { setEstudio(e); setPatologias(q.patologias) })
      .catch((e) => setErrorGeneral(mensajeDeError(e)))
    api.get('/genes/hallazgos-secundarios')
      .then((d) => setListaHallazgos({ genes: d.genes, error: '' }))
      .catch((e) => setListaHallazgos({ genes: null, error: mensajeDeError(e) }))
  }, [id])

  useEffect(() => { setPompeUrgente(false) }, [patologiaIds])

  // Vista previa: genes nuevos, los ya analizados que no se vuelven a pedir y la regla del Pompe urgente.
  const algoElegido = patologiaIds.length > 0 || hallazgos.length > 0 || manuales.length > 0
  useEffect(() => {
    if (!estudio?.puede_pedir_reanalisis || !algoElegido) { setGenes({ estado: 'vacio' }); return undefined }
    let vigente = true
    setGenes((g) => ({ ...g, estado: 'cargando' }))
    const consulta = new URLSearchParams()
    if (patologiaIds.length) consulta.set('patologias', patologiaIds.join(','))
    if (hallazgos.length) consulta.set('hallazgos', hallazgos.join(','))
    if (manuales.length) consulta.set('manuales', manuales.join(','))
    api.get(`/estudios/${id}/reanalisis/genes?${consulta}`)
      .then((d) => vigente && setGenes({ estado: 'listo', ...d }))
      .catch((e) => vigente && setGenes({ estado: 'error', mensaje: mensajeDeError(e) }))
    return () => { vigente = false }
  }, [id, estudio, algoElegido, patologiaIds, hallazgos, manuales])

  // Un gen que ya trae una patología nueva no queda también como manual o de hallazgos: se quita de ahí y se avisa.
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

  function alternarPatologia(pid) {
    setPatologiaIds((ids) => (ids.includes(pid) ? ids.filter((x) => x !== pid) : [...ids, pid]))
  }

  async function pedir(evento) {
    evento.preventDefault()
    setErrores({})
    setErrorGeneral('')
    if (!algoElegido) {
      setErrores({ patologia_ids: 'Elegí una patología nueva, agregá genes o elegí genes de hallazgos secundarios.' })
      return
    }
    setEnviando(true)
    try {
      const analisis = await api.post(`/estudios/${id}/reanalisis`, {
        patologia_ids: patologiaIds,
        pompe_urgente: genes.pompe_urgente === 'opcional' && pompeUrgente,
        hallazgos_secundarios: hallazgos,
        genes_manuales: manuales,
      })
      const { nombre, apellido } = estudio.paciente
      notificar(`Re-análisis pedido para ${nombre} ${apellido}, con ${plural(analisis.cantidad_genes, 'gen nuevo', 'genes nuevos')}. `
        + 'Ya está en la lista de bioinformática.')
      navigate(`/medico/estudios/${id}`)
    } catch (e) {
      const campos = e.data?.error?.detalle?.campos
      if (campos) {
        setErrores(Object.fromEntries(campos.map((c) => [c.campo.replace(/\[\d+\]$/, ''), c.problema])))
      } else setErrorGeneral(mensajeDeError(e))
    } finally {
      setEnviando(false)
    }
  }

  if (!estudio) {
    return (
      <>
        <EncabezadoPagina etiqueta="Médico tratante" titulo="Re-análisis del estudio" />
        {errorGeneral ? <p role="alert" className="pacientes__error">{errorGeneral}</p>
          : <p role="status" className="pacientes__suave">Cargando estudio…</p>}
      </>
    )
  }

  const analizadas = new Set(estudio.patologias_analizadas.map((p) => p.id))
  const listo = genes.estado === 'listo' || (genes.estado === 'cargando' && genes.genes)
  const porPatologia = listo ? genesDePatologias(genes.patologias) : {}
  const bloqueados = {
    ...Object.fromEntries(Object.entries(porPatologia).map(([g, nombre]) => [g, `incluido por ${nombre}`])),
    ...Object.fromEntries(estudio.genes_analizados.map((g) => [g.toUpperCase(), 'ya analizado'])),
  }
  const noManuales = [...(listaHallazgos.genes ?? []), ...Object.keys(porPatologia), ...estudio.genes_analizados]
  const estado = ESTADOS_ESTUDIO[estudio.estado] ?? { texto: estudio.estado, tipo: 'neutro' }
  const { paciente } = estudio

  return (
    <>
      <EncabezadoPagina etiqueta="Médico tratante" titulo="Re-análisis del estudio" />
      <form className="alta-paciente" onSubmit={pedir} noValidate>
        <Tarjeta titulo="Estudio" subtitulo="Se analizan otros genes del mismo exoma: no hace falta otra muestra">
          <div className="alta-estudio__paciente">
            <strong>{paciente.apellido}, {paciente.nombre}</strong>
            <span className="pacientes__suave">DNI {paciente.dni}</span>
          </div>
          <div className="alta-estudio__seccion">
            <span>Estado: <Chip tipo={estado.tipo}>{estado.texto}</Chip></span>
            <ul className="reanalisis__analisis">
              {estudio.analisis.map((a) => (
                <li key={a.id}>
                  <strong>{a.numero === 1 ? 'Análisis original' : `Re-análisis ${a.numero - 1}`}</strong>
                  {' · '}{a.patologias.length ? a.patologias.join(', ') : 'Sin patologías nuevas'}
                  {' · '}{plural(a.cantidad_genes, 'gen', 'genes')}
                  {a.incluye_hallazgos_secundarios && ' · con hallazgos secundarios'}
                  {a.resultado && <> · Resultado: <strong>{RESULTADO[a.resultado]}</strong></>}
                  {a.finalizado_at && <span className="pacientes__suave"> ({fecha(a.finalizado_at)})</span>}
                </li>
              ))}
            </ul>
            <span>
              {plural(estudio.genes_analizados.length, 'gen ya analizado', 'genes ya analizados')}{' '}
              <button type="button" className="alta-estudio__ver" onClick={() => setVerAnalizados((v) => !v)} aria-expanded={verAnalizados}>
                {verAnalizados ? 'Ocultar lista' : 'Ver lista'}
              </button>
            </span>
            {verAnalizados && (
              <div className="alta-estudio__chips">{estudio.genes_analizados.map((g) => <Chip key={g}>{g}</Chip>)}</div>
            )}
          </div>
          {!estudio.puede_pedir_reanalisis && (
            <p role="alert" className="pacientes__error alta-estudio__nota">
              Solo se puede pedir el re-análisis de un estudio Finalizado.
            </p>
          )}
        </Tarjeta>

        {estudio.puede_pedir_reanalisis && (
          <>
            <Tarjeta titulo="Qué analizar ahora" subtitulo="Los genes ya analizados no se vuelven a pedir">
              <fieldset className="alta-paciente__opciones" aria-describedby="patologias-error">
                <legend className="campo-grupo__label">Patologías nuevas</legend>
                {patologias.map((p) => (
                  <label key={p.id} className="alta-paciente__opcion alta-paciente__opcion--chica">
                    <input type="checkbox" disabled={analizadas.has(p.id)} checked={patologiaIds.includes(p.id)}
                      onChange={() => { alternarPatologia(p.id); setErrores((x) => ({ ...x, patologia_ids: undefined })) }} />
                    <span>{p.nombre}{analizadas.has(p.id) && <span className="pacientes__suave"> (ya analizada)</span>}</span>
                  </label>
                ))}
                <span id="patologias-error">
                  {errores.patologia_ids && <span className="campo-grupo__error">{errores.patologia_ids}</span>}
                </span>
              </fieldset>

              <div className="alta-estudio__seccion">
                <SelectorGenes etiqueta="Agregar genes manualmente" valor={manuales} error={errores.genes_manuales}
                  excluir={noManuales}
                  onChange={(lista) => { setManuales(lista); setQuitados(''); setErrores((x) => ({ ...x, genes_manuales: undefined, patologia_ids: undefined })) }} />
              </div>

              <div className="alta-estudio__seccion">
                <SelectorHallazgos genes={listaHallazgos.genes} valor={hallazgos} bloqueados={bloqueados}
                  error={errores.hallazgos_secundarios} errorCarga={listaHallazgos.error}
                  onChange={(lista) => { setHallazgos(lista); setQuitados(''); setErrores((x) => ({ ...x, hallazgos_secundarios: undefined, patologia_ids: undefined })) }} />
              </div>

              {quitados && <p role="status" className="pacientes__suave alta-estudio__nota">{quitados}</p>}
            </Tarjeta>

            <Tarjeta titulo="Genes del re-análisis">
              {genes.estado === 'vacio' && <p className="pacientes__suave">Elegí qué analizar para ver los genes nuevos.</p>}
              {genes.estado === 'cargando' && !genes.genes && <p role="status" className="pacientes__suave">Consultando a bioinformática…</p>}
              {genes.estado === 'error' && <p role="alert" className="pacientes__error">{genes.mensaje}</p>}
              {listo && (
                <div className="alta-estudio__genes" aria-live="polite">
                  {genes.cantidad_genes > 0 ? (
                    <div className="alta-estudio__chips">{genes.genes.map((g) => <Chip key={g.simbolo} tipo="curso">{g.simbolo}</Chip>)}</div>
                  ) : (
                    <p className="pacientes__error">Todos los genes elegidos ya se analizaron: no hay nada nuevo para pedir.</p>
                  )}
                  {genes.ya_analizados.length > 0 && (
                    <p className="pacientes__suave">
                      No se vuelven a pedir porque ya se analizaron: {genes.ya_analizados.join(', ')}.
                    </p>
                  )}
                  <p className="alta-estudio__total">Total: <strong>{plural(genes.cantidad_genes, 'gen nuevo', 'genes nuevos')}</strong></p>
                </div>
              )}
            </Tarjeta>

            {genes.estado === 'listo' && genes.pompe_urgente === 'automatico' && (
              <div className="alta-estudio__pompe" role="status">
                <strong>Pompe urgente</strong>
                <span>El paciente es menor de 4 meses: el re-análisis se marca como urgente y tiene prioridad.</span>
              </div>
            )}
            {genes.estado === 'listo' && genes.pompe_urgente === 'opcional' && (
              <label className="alta-paciente__opcion alta-estudio__pompe-opcion">
                <input type="checkbox" checked={pompeUrgente} onChange={(e) => setPompeUrgente(e.target.checked)} />
                <span>
                  <strong>Marcar como Pompe urgente</strong>
                  <span className="alta-paciente__ayuda">
                    El paciente tiene entre 4 y 5 meses: decidí si el re-análisis tiene prioridad.
                  </span>
                </span>
              </label>
            )}
          </>
        )}

        {errorGeneral && <p role="alert" className="pacientes__error">{errorGeneral}</p>}
        <div className="alta-paciente__acciones">
          <Boton variante="ghost" onClick={() => navigate(`/medico/estudios/${id}`)} disabled={enviando}>Volver</Boton>
          {estudio.puede_pedir_reanalisis && (
            <Boton type="submit" disabled={enviando || genes.estado === 'cargando' || (genes.estado === 'listo' && genes.cantidad_genes === 0)}>
              {enviando ? 'Pidiendo…' : 'Pedir re-análisis'}
            </Boton>
          )}
        </div>
      </form>
    </>
  )
}


// { SÍMBOLO: nombre de la patología } de los genes que traen las patologías elegidas.
function genesDePatologias(patologias = []) {
  return Object.fromEntries(patologias.flatMap((p) => p.genes.map((g) => [g.toUpperCase(), p.nombre])))
}
