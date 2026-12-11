import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../../api/client.js'
import Boton from '../../components/Boton.jsx'
import Campo from '../../components/Campo.jsx'
import EncabezadoPagina from '../../components/EncabezadoPagina.jsx'
import GrabadorHistoriaClinica from '../../components/GrabadorHistoriaClinica.jsx'
import OrientacionSintomas from '../../components/OrientacionSintomas.jsx'
import { useNotificar } from '../../components/Notificaciones.jsx'
import SeccionFamiliares from '../../components/SeccionFamiliares.jsx'
import SelectorSintomas from '../../components/SelectorSintomas.jsx'
import Tarjeta from '../../components/Tarjeta.jsx'
import { codigoDeError, mensajeDeError } from '../acceso/errores.js'
import './pacientes.css'

const LISTADO = '/medico/pacientes'
const AVISO_ORIENTACION = 'No pudimos consultar las recomendaciones en este momento. Podés seguir cargando el alta con normalidad.'
const VACIO = {
  nombre: '', apellido: '', dni: '', fecha_nacimiento: '', telefono: '', email: '',
  tipo_sospecha: '', patologia_ids: [], sintomas: [], historia_clinica: '', familiares: [],
}

// Menor de 18 años: el mail de contacto es el del padre, la madre o el tutor.
function esMenor(fechaIso) {
  if (!fechaIso) return false
  const nacimiento = new Date(`${fechaIso}T00:00:00`)
  const mayoria = new Date(nacimiento)
  mayoria.setFullYear(nacimiento.getFullYear() + 18)
  return new Date() < mayoria
}

// Años cumplidos a hoy, o null si todavía no hay fecha (para controlar la edad de los familiares).
function aniosCumplidos(fechaIso) {
  if (!fechaIso) return null
  const nacimiento = new Date(`${fechaIso}T00:00:00`)
  if (Number.isNaN(nacimiento.getTime())) return null
  const hoy = new Date()
  const cumplio = hoy.getMonth() > nacimiento.getMonth()
    || (hoy.getMonth() === nacimiento.getMonth() && hoy.getDate() >= nacimiento.getDate())
  const anios = hoy.getFullYear() - nacimiento.getFullYear() - (cumplio ? 0 : 1)
  return anios >= 0 ? anios : null
}

// Errores del backend por campo: "familiares[1].nombre" va a la sección de familiares, en la posición 1.
function repartirErrores(e) {
  const errores = {}
  const familiares = {}
  for (const { campo, problema } of e?.data?.error?.detalle?.campos ?? []) {
    const texto = `${problema.charAt(0).toUpperCase()}${problema.slice(1)}.`
    const familiar = campo.match(/^familiares\[(\d+)\]/)
    if (familiar) familiares[familiar[1]] ??= texto
    else errores[campo.split('[')[0]] ??= texto
  }
  return { errores, familiares }
}

const ETIQUETAS = {
  nombre: 'Nombre', apellido: 'Apellido', dni: 'DNI', fecha_nacimiento: 'Fecha de nacimiento',
  telefono: 'Teléfono', email: 'Mail', tipo_sospecha: 'Tipo de sospecha',
  patologia_ids: 'Patologías sospechadas', sintomas: 'Síntomas', historia_clinica: 'Historia clínica',
}

// Un solo error: se repite su mensaje ("Ingresá el nombre."). Varios: "Revisá estos campos: Nombre, DNI."
function resumenDeErrores(errores, erroresFamiliares = {}) {
  const textos = [...Object.values(errores), ...Object.values(erroresFamiliares)]
  if (textos.length === 1) return textos[0]

  const nombres = Object.keys(errores).map((c) => ETIQUETAS[c] ?? c)
  if (Object.keys(erroresFamiliares).length > 0) nombres.push('Familiares')
  return nombres.length ? `Revisá estos campos: ${nombres.join(', ')}.` : 'Revisá los datos ingresados.'
}

// Lleva la pantalla al primer error (el DOM sigue el orden del formulario).
function irAlPrimerError() {
  setTimeout(() => {
    document.querySelector('.campo-grupo__error')?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }, 0)
}

function validar(d) {
  const p = {}
  for (const [campo, texto] of [['nombre', 'el nombre'], ['apellido', 'el apellido'], ['dni', 'el DNI'],
    ['fecha_nacimiento', 'la fecha de nacimiento'], ['telefono', 'el teléfono'], ['email', 'el mail']]) {
    if (!d[campo].trim()) p[campo] = `Ingresá ${texto}.`
  }
  if (d.dni.trim() && !/^\d{7,8}$/.test(d.dni.replace(/[.\s-]/g, ''))) p.dni = 'El DNI tiene que tener 7 u 8 números.'
  if (!d.tipo_sospecha) p.tipo_sospecha = 'Elegí el tipo de sospecha.'
  if (d.patologia_ids.length === 0) p.patologia_ids = 'Elegí al menos una patología sospechada.'
  if (d.tipo_sospecha === 'clinica' && d.sintomas.length === 0) p.sintomas = 'Con sospecha clínica, elegí al menos un síntoma.'
  if (!d.historia_clinica.trim()) p.historia_clinica = 'Grabá o escribí el resumen de la historia clínica.'
  return p
}

// Médico tratante: alta del paciente (escenario "Dar de alta el paciente"). Junta datos personales, sospecha,
// diagnóstico presuntivo, síntomas (SNOMED), historia clínica (grabada o escrita) y familiares (opcional).
// El diagnóstico presuntivo solo se orienta (recomendaciones), no se valida; el backend guarda todo junto.
export default function AltaPaciente() {
  const navigate = useNavigate()
  const notificar = useNotificar()
  const [datos, setDatos] = useState(VACIO)
  const [patologias, setPatologias] = useState([])
  const [errores, setErrores] = useState({})
  const [erroresFamiliares, setErroresFamiliares] = useState({})
  const [orientacion, setOrientacion] = useState(null) // recomendaciones sobre los síntomas (no bloquean el alta)  
  const [errorGeneral, setErrorGeneral] = useState('')
  const [familiogramaCaido, setFamiliogramaCaido] = useState(false)
  const [enviando, setEnviando] = useState(false)

  useEffect(() => {
    api.get('/patologias').then((d) => setPatologias(d.patologias)).catch((e) => setErrorGeneral(mensajeDeError(e)))
  }, [])

  const cambiar = (campo) => (valor) => setDatos((d) => ({ ...d, [campo]: valor }))
  const alEscribir = (campo) => (e) => cambiar(campo)(e.target.value)
  const menor = esMenor(datos.fecha_nacimiento)

  function alternarPatologia(id) {
    setDatos((d) => ({
      ...d,
      patologia_ids: d.patologia_ids.includes(id) ? d.patologia_ids.filter((x) => x !== id) : [...d.patologia_ids, id],
    }))
  }

  // Recomendaciones al marcar patologías o elegir síntomas (con espera, como el buscador de síntomas).
  useEffect(() => {
    if (datos.patologia_ids.length === 0) { setOrientacion(null); return undefined }
    let vigente = true
    const espera = setTimeout(() => {
      api.post('/patologias/orientar-sintomas', {
        patologia_ids: datos.patologia_ids, sintomas: datos.sintomas.map((s) => s.snomed_code),
      })
        .then((d) => vigente && setOrientacion(d))
        .catch(() => vigente && setOrientacion({ patologias: [], sintomas_ajenos: [], sugerencia: null, aviso: AVISO_ORIENTACION }))
    }, 300)
    return () => { vigente = false; clearTimeout(espera) }
  }, [datos.patologia_ids, datos.sintomas])

  function agregarSintoma({ snomed_code, termino }) {
    setDatos((d) => (d.sintomas.some((s) => s.snomed_code === snomed_code)
      ? d : { ...d, sintomas: [...d.sintomas, { snomed_code, termino }] }))
  }

  // Sospecha familiar: solo informativa, qué familiar cargado tiene diagnosticada cada patología marcada.
  const notasFamiliares = datos.tipo_sospecha !== 'familiar' ? [] : patologias
    .filter((p) => datos.patologia_ids.includes(p.id))
    .map((p) => {
      const quienes = datos.familiares.filter((f) => f.patologia_id === p.id)
      return quienes.length
        ? `${quienes.map((f) => `${f.nombre} (${f.parentesco})`).join(', ')} ${quienes.length === 1 ? 'tiene' : 'tienen'} diagnóstico de ${p.nombre}.`
        : `Todavía no cargaste a ningún familiar con diagnóstico de ${p.nombre}.`
    })

  async function enviar(sinFamiliograma = false) {
    setEnviando(true)
    setFamiliogramaCaido(false)
    try {
      const paciente = await api.post('/pacientes', { ...datos, sin_familiograma: sinFamiliograma })
      if (paciente.credenciales_enviadas) {
        notificar(`${paciente.nombre} ${paciente.apellido} quedó dado de alta. Le enviamos el usuario y la contraseña a ${datos.email.trim()}.`)
      } else {
        notificar(`${paciente.nombre} ${paciente.apellido} quedó dado de alta, pero no pudimos enviar el mail con su acceso. Podés reenviarlo desde Pacientes.`, 'error')
      }
      navigate(LISTADO)
    } catch (e) {
      const codigo = codigoDeError(e)
      if (codigo === 'VALIDACION') {
        const { errores: porCampo, familiares } = repartirErrores(e)
        setErrores(porCampo)
        setErroresFamiliares(familiares)
        setErrorGeneral(resumenDeErrores(porCampo, familiares))
        irAlPrimerError()
      } else if (codigo === 'DNI_DUPLICADO') setErrores({ dni: 'Ya hay un paciente con ese DNI.' })
      else if (codigo === 'MAIL_EN_USO') setErrores({ email: 'Ya hay un usuario con ese mail.' })
      else if (codigo === 'FAMILIOGRAMA_NO_DISPONIBLE') setFamiliogramaCaido(true)
      else setErrorGeneral(mensajeDeError(e))
    } finally {
      setEnviando(false)
    }
  }

  function guardar(e) {
    e.preventDefault()
    if (enviando) return
    const problemas = validar(datos)
    setErrores(problemas)
    setErroresFamiliares({})
    setErrorGeneral(Object.keys(problemas).length ? resumenDeErrores(problemas) : '')
    if (Object.keys(problemas).length === 0) enviar()
    else irAlPrimerError()
  }

  return (
    <>
      <EncabezadoPagina etiqueta="Médico tratante" titulo="Nuevo paciente" />
      <form className="alta-paciente" onSubmit={guardar} noValidate>
        <Tarjeta titulo="Datos personales">
          <div className="alta-paciente__grilla">
            <Campo etiqueta="Nombre" value={datos.nombre} maxLength={100} onChange={alEscribir('nombre')} error={errores.nombre} autoComplete="off" />
            <Campo etiqueta="Apellido" value={datos.apellido} maxLength={100} onChange={alEscribir('apellido')} error={errores.apellido} autoComplete="off" />
            <Campo etiqueta="DNI" value={datos.dni} inputMode="numeric" maxLength={12} onChange={alEscribir('dni')} error={errores.dni} ayuda="Sin puntos o con puntos, como prefieras." />
            <Campo etiqueta="Fecha de nacimiento" type="date" value={datos.fecha_nacimiento} onChange={alEscribir('fecha_nacimiento')} error={errores.fecha_nacimiento} />
            <Campo etiqueta="Teléfono" type="tel" value={datos.telefono} maxLength={30} onChange={alEscribir('telefono')} error={errores.telefono} />
            <Campo
              etiqueta={menor ? 'Mail del padre, madre o tutor' : 'Mail'} type="email" value={datos.email} maxLength={254}
              onChange={alEscribir('email')} error={errores.email}
              ayuda={menor ? 'Es menor de edad: el usuario y la contraseña le llegan al padre, la madre o el tutor.' : 'Ahí le llegan el usuario y la contraseña.'}
            />
          </div>
        </Tarjeta>

        <Tarjeta titulo="Sospecha y diagnóstico presuntivo">
          <fieldset className="alta-paciente__opciones" aria-describedby="sospecha-error">
            <legend className="campo-grupo__label">Tipo de sospecha</legend>
            {[['clinica', 'Clínica', 'Por los síntomas del paciente'], ['familiar', 'Familiar', 'Un familiar tiene la enfermedad diagnosticada']].map(([valor, texto, ayuda]) => (
              <label key={valor} className="alta-paciente__opcion">
                <input type="radio" name="tipo_sospecha" value={valor} checked={datos.tipo_sospecha === valor} onChange={() => cambiar('tipo_sospecha')(valor)} />
                <span><strong>{texto}</strong><span className="alta-paciente__ayuda">{ayuda}</span></span>
              </label>
            ))}
            <span id="sospecha-error">{errores.tipo_sospecha && <span className="campo-grupo__error">{errores.tipo_sospecha}</span>}</span>
          </fieldset>

          <fieldset id="seccion-diagnostico" className="alta-paciente__opciones" aria-describedby="diagnostico-error">
            <legend className="campo-grupo__label">Patologías sospechadas</legend>
            {patologias.map((p) => (
              <label key={p.id} className="alta-paciente__opcion alta-paciente__opcion--chica">
                <input type="checkbox" checked={datos.patologia_ids.includes(p.id)} onChange={() => alternarPatologia(p.id)} />
                <span>{p.nombre}</span>
              </label>
            ))}
            <span id="diagnostico-error">
              {errores.patologia_ids && <span className="campo-grupo__error">{errores.patologia_ids}</span>}
              {!errores.patologia_ids && datos.tipo_sospecha === 'familiar' && (
                <span className="campo-grupo__ayuda">Cargá en Familiares a quien tiene la patología diagnosticada.</span>
              )}
            </span>
          </fieldset>

          <SelectorSintomas
            etiqueta="Síntomas del paciente" valor={datos.sintomas} onChange={cambiar('sintomas')} error={errores.sintomas}
            ayuda={datos.tipo_sospecha === 'familiar' ? 'Opcional con sospecha familiar: puede no tener síntomas todavía.' : undefined}
          />
          <OrientacionSintomas orientacion={orientacion} sintomas={datos.sintomas} notasFamiliares={notasFamiliares}
            onAgregar={agregarSintoma} deshabilitado={enviando} />
        </Tarjeta>

        <Tarjeta titulo="Historia clínica">
          <GrabadorHistoriaClinica valor={datos.historia_clinica} onChange={cambiar('historia_clinica')} error={errores.historia_clinica} deshabilitado={enviando} />
        </Tarjeta>

        <Tarjeta titulo="Familiares" subtitulo="Opcional">
          <SeccionFamiliares valor={datos.familiares} onChange={cambiar('familiares')} errores={erroresFamiliares} deshabilitado={enviando}
            edadPaciente={aniosCumplidos(datos.fecha_nacimiento)} />
        </Tarjeta>

        {familiogramaCaido && (
          <div className="alta-paciente__familiograma" role="alert">
            <strong>No pudimos generar el familiograma</strong>
            <p>
              El servicio de familiograma no respondió y todavía no se guardó nada. Podés reintentar o dar de alta al
              paciente sin familiograma (los familiares se guardan igual).
            </p>
            <div className="alta-paciente__acciones">
              <Boton variante="secundario" onClick={() => enviar(true)} disabled={enviando}>Dar de alta sin familiograma</Boton>
              <Boton onClick={() => enviar(false)} disabled={enviando}>{enviando ? 'Reintentando…' : 'Reintentar'}</Boton>
            </div>
          </div>
        )}
        {errorGeneral && <p role="alert" className="pacientes__error">{errorGeneral}</p>}
        {!familiogramaCaido && <div className="alta-paciente__acciones">
          <Boton variante="ghost" onClick={() => navigate(LISTADO)} disabled={enviando}>Cancelar</Boton>
          <Boton type="submit" disabled={enviando}>{enviando ? 'Guardando…' : 'Dar de alta'}</Boton>
        </div>}
        {enviando && datos.familiares.length > 0 && (
          <p role="status" className="pacientes__suave">Generando el familiograma: puede tardar hasta un minuto.</p>
        )}
      </form>

    </>
  )
}
