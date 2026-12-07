import { useCallback, useEffect, useState } from 'react'
import { api } from '../../api/client.js'
import Boton from '../../components/Boton.jsx'
import Campo from '../../components/Campo.jsx'
import Chip from '../../components/Chip.jsx'
import EncabezadoPagina from '../../components/EncabezadoPagina.jsx'
import ModalConfirmacion from '../../components/ModalConfirmacion.jsx'
import { useNotificar } from '../../components/Notificaciones.jsx'
import Tabla from '../../components/Tabla.jsx'
import { mensajeDeError } from '../acceso/errores.js'
import { diaLargo, hora } from '../paciente/fechas.js'
import './administrativo.css'

const ESTADOS_TURNO = {
  reservado: { texto: 'Reservado', tipo: 'curso' },
  asistido: { texto: 'Asistió', tipo: 'listo' },
  ausente: { texto: 'No asistió', tipo: 'error' },
  cancelado: { texto: 'Cancelado', tipo: 'neutro' },
}

// Hoy en Argentina como "2026-12-07" (en-CA da justo ese formato).
const hoy = () => new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Argentina/Buenos_Aires' }).format(new Date())

// Administrativo: turnos de un día en todos los centros. Con el aviso del centro se registra la extracción
// o la inasistencia (escenarios "Extracción fallida por inasistencia" y "... por quinta inasistencia").
export default function Turnos() {
  const notificar = useNotificar()
  const [fecha, setFecha] = useState(hoy())
  const [turnos, setTurnos] = useState([])
  const [estado, setEstado] = useState('cargando') // cargando | listo | error
  const [error, setError] = useState('')
  const [accion, setAccion] = useState(null) // { tipo: 'extraccion' | 'inasistencia', turno }
  const [enviando, setEnviando] = useState(false)

  const cargar = useCallback(() => {
    setEstado('cargando')
    api.get(`/turnos?fecha=${fecha}`)
      .then((d) => { setTurnos(d.turnos); setEstado('listo') })
      .catch((e) => { setError(mensajeDeError(e)); setEstado('error') })
  }, [fecha])

  useEffect(cargar, [cargar])

  const confirmar = async () => {
    const { tipo, turno } = accion
    setAccion(null)
    setEnviando(true)
    try {
      const r = await api.post(`/turnos/${turno.id}/${tipo}`)
      if (tipo === 'extraccion') notificar(`Extracción registrada: la muestra de ${turno.paciente} queda lista para retirar.`)
      else if (r.estado_estudio === 'creado') notificar(`Quinta inasistencia: ${turno.paciente} perdió el pago.`, 'error')
      else notificar(`Inasistencia registrada (${r.inasistencias} de ${r.inasistencias_maximas}).`)
      cargar()
    } catch (e) {
      notificar(mensajeDeError(e), 'error')
    } finally {
      setEnviando(false)
    }
  }

  const verConsentimiento = (t) =>
    api.descargar(`/estudios/${t.estudio_id}/consentimiento.pdf`, `consentimiento-${t.dni}.pdf`)
      .catch((e) => notificar(mensajeDeError(e), 'error'))

  const esQuinta = (t) => t.inasistencias + 1 >= t.inasistencias_maximas
  const yaPaso = (t) => new Date(t.fecha_hora) <= new Date()

  const columnas = [
    { clave: 'fecha_hora', titulo: 'Hora', render: (t) => <strong>{hora(t.fecha_hora)}</strong> },
    { clave: 'centro', titulo: 'Centro', render: (t) => <>{t.centro}<span className="admin__detalle">{t.provincia}</span></> },
    { clave: 'paciente', titulo: 'Paciente', render: (t) => <>{t.paciente}<span className="admin__detalle">DNI {t.dni}</span></> },
    {
      clave: 'estado',
      titulo: 'Estado',
      render: (t) => <Chip tipo={ESTADOS_TURNO[t.estado].tipo}>{ESTADOS_TURNO[t.estado].texto}</Chip>,
    },
    {
      clave: 'inasistencias',
      titulo: 'Inasistencias',
      render: (t) => (
        <span className={t.estado === 'reservado' && esQuinta(t) ? 'admin__alerta' : undefined}>
          {t.inasistencias} de {t.inasistencias_maximas}
        </span>
      ),
    },
    {
      clave: 'consentimiento',
      titulo: 'Consentimiento',
      render: (t) => (t.consentimiento_cargado
        ? <Boton variante="ghost" onClick={() => verConsentimiento(t)}>Ver PDF</Boton>
        : <span className="admin__detalle">Sin cargar</span>),
    },
    {
      clave: 'acciones',
      titulo: <span className="sr-only">Acciones</span>,
      render: (t) => t.estado === 'reservado' && (
        <div className="admin__acciones">
          <Boton
            variante="secundario" disabled={enviando || !t.consentimiento_cargado}
            title={t.consentimiento_cargado ? undefined : 'Falta el consentimiento firmado'}
            onClick={() => setAccion({ tipo: 'extraccion', turno: t })}
          >
            Registrar extracción
          </Boton>
          <Boton
            variante="ghost" disabled={enviando || !yaPaso(t)}
            title={yaPaso(t) ? undefined : 'Todavía no llegó el horario del turno'}
            onClick={() => setAccion({ tipo: 'inasistencia', turno: t })}
          >
            Registrar inasistencia
          </Boton>
        </div>
      ),
    },
  ]

  const quinta = accion?.tipo === 'inasistencia' && esQuinta(accion.turno)

  return (
    <>
      <EncabezadoPagina etiqueta="Turnos" titulo="Turnos del día" />

      <div className="admin__filtros">
        <Campo etiqueta="Día" type="date" value={fecha} onChange={(e) => e.target.value && setFecha(e.target.value)} />
        <Boton variante="secundario" onClick={() => setFecha(hoy())}>Hoy</Boton>
      </div>

      {estado === 'cargando' && <p role="status">Cargando turnos…</p>}
      {estado === 'error' && <p role="alert" className="admin__error">{error}</p>}
      {estado === 'listo' && (
        <Tabla
          titulo={`Turnos del ${diaLargo(fecha)}`} columnas={columnas} filas={turnos}
          vacio={`No hay turnos el ${diaLargo(fecha)}.`}
        />
      )}

      <ModalConfirmacion
        abierto={accion !== null} peligro={quinta}
        titulo={accion?.tipo === 'extraccion' ? '¿Registrar la extracción?' : quinta ? '¿Registrar la quinta inasistencia?' : '¿Registrar la inasistencia?'}
        textoConfirmar={accion?.tipo === 'extraccion' ? 'Registrar extracción' : 'Registrar inasistencia'}
        onConfirmar={confirmar} onCancelar={() => setAccion(null)}
      >
        {accion?.tipo === 'extraccion' && (
          <>El centro avisó que le tomó la muestra a {accion.turno.paciente}. El estudio pasa a Listo para retirar.</>
        )}
        {accion?.tipo === 'inasistencia' && !quinta && (
          <>
            {accion.turno.paciente} no fue al turno del {diaLargo(fecha)} a las {hora(accion.turno.fecha_hora)}.
            Va a tener {accion.turno.inasistencias + 1} de {accion.turno.inasistencias_maximas} inasistencias y podrá sacar otro turno.
          </>
        )}
        {quinta && (
          <>
            Es la <strong>quinta inasistencia</strong> de {accion.turno.paciente}: <strong>pierde el pago</strong>, el estudio
            vuelve a Creado y va a tener que volver a pagarlo. No se puede deshacer.
          </>
        )}
      </ModalConfirmacion>
    </>
  )
}