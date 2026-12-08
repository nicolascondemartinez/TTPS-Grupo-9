import { useCallback, useEffect, useState } from 'react'
import { api } from '../../api/client.js'
import Boton from '../../components/Boton.jsx'
import EncabezadoPagina from '../../components/EncabezadoPagina.jsx'
import { useNotificar } from '../../components/Notificaciones.jsx'
import SubirArchivo from '../../components/SubirArchivo.jsx'
import Tabla from '../../components/Tabla.jsx'
import Tarjeta from '../../components/Tarjeta.jsx'
import { mensajeDeError } from '../acceso/errores.js'
import ModalConfirmacion from '../../components/ModalConfirmacion.jsx'
import './estudios.css'

// Mismas reglas que el backend (analisis/service.py): no vacío y solo letras y saltos de línea.
async function validarDatosCrudos(archivo) {
  const texto = await archivo.text()
  if (!texto.trim()) return 'El archivo está vacío.'
  if (!/^[A-Za-z\r\n]+$/.test(texto)) return 'El archivo solo puede tener letras y saltos de línea.'
  return null
}

const formatearFecha = (iso) => new Date(iso).toLocaleDateString('es-AR')

// Administrativo: cargar los datos crudos que llegan de Corea (escenario "Cargar el resultado de un estudio").
export default function Resultados() {
  const notificar = useNotificar()
  const [estudios, setEstudios] = useState([])
  const [estado, setEstado] = useState('cargando') // cargando | listo | error
  const [error, setError] = useState('')
  const [seleccionado, setSeleccionado] = useState(null)
  const [archivo, setArchivo] = useState(null)
  const [errorSubida, setErrorSubida] = useState('')
  const [enviando, setEnviando] = useState(false)
  const [confirmandoRemuestreo, setConfirmandoRemuestreo] = useState(false)

  const cargar = useCallback(() => {
    setEstado('cargando')
    setError('')
    api.get('/resultados/pendientes')
      // la Tabla identifica las filas por `id`, y el backend manda `estudio_id`
      .then((d) => { setEstudios(d.estudios.map((e) => ({ ...e, id: e.estudio_id }))); setEstado('listo') })
      .catch((e) => { setError(mensajeDeError(e)); setEstado('error') })
  }, [])

  useEffect(cargar, [cargar])

  const columnas = [
    { clave: 'paciente', titulo: 'Paciente', render: (e) => <strong>{e.paciente}</strong> },
    { clave: 'dni', titulo: 'DNI' },
    { clave: 'creado_at', titulo: 'Estudio creado', render: (e) => formatearFecha(e.creado_at) },
  ]

  const elegir = (fila) => {
    setSeleccionado(fila)
    setArchivo(null)
    setErrorSubida('')
  }

  async function cargarResultado() {
    if (!archivo || enviando) return
    setEnviando(true)
    setErrorSubida('')
    try {
      const formData = new FormData()
      formData.append('archivo', archivo)
      await api.enviarArchivos(`/estudios/${seleccionado.id}/resultado`, formData)
      notificar('Resultado cargado: el estudio pasó a análisis por bioinformática')
      setSeleccionado(null)
      setArchivo(null)
      cargar()
    } catch (e) {
      setErrorSubida(mensajeDeError(e))
      if (e.status === 409) cargar() // el estudio ya no estaba esperando resultado: se refresca la lista
    } finally {
      setEnviando(false)
    }
  }

  async function remuestrear() {
    if (enviando) return
    setConfirmandoRemuestreo(false)
    setEnviando(true)
    setErrorSubida('')
    try {
      await api.post(`/estudios/${seleccionado.id}/remuestreo`)
      notificar('Remuestreo solicitado: el estudio volvió a Pagado y se avisó al paciente')
      setSeleccionado(null)
      setArchivo(null)
      cargar()
    } catch (e) {
      setErrorSubida(mensajeDeError(e))
      if (e.status === 409) cargar() // el estudio ya no estaba en viaje a Corea
    } finally {
      setEnviando(false)
    }
  }

  return (
    <>
      <EncabezadoPagina etiqueta="Análisis" titulo="Resultados pendientes" />

      {estado === 'cargando' && <p role="status">Cargando estudios…</p>}
      {estado === 'error' && <p role="alert" className="resultados__error">{error}</p>}
      {estado === 'listo' && (
        <>
          <Tabla
            titulo="Estudios esperando resultado"
            columnas={columnas}
            filas={estudios}
            seleccionadaId={seleccionado?.id}
            onSeleccionar={elegir}
            vacio="No hay estudios esperando resultado."
          />
          {seleccionado && (
            <div className="resultados__carga">
              <Tarjeta
                titulo={`Cargar resultado de ${seleccionado.paciente}`}
                subtitulo="Subí el archivo con los datos crudos que llegó de Corea."
                filo
              >
                <SubirArchivo
                  key={seleccionado.id} // al cambiar de estudio, el componente arranca limpio
                  etiqueta="Datos crudos (.txt)"
                  formato="txt"
                  validarContenido={validarDatosCrudos}
                  error={errorSubida}
                  onChange={setArchivo}
                />
                <div>
                  <Boton onClick={cargarResultado} disabled={!archivo || enviando}>
                    {enviando ? 'Cargando…' : 'Cargar resultado'}
                  </Boton>
                  <Boton variante="secundario" onClick={() => setConfirmandoRemuestreo(true)} disabled={enviando}>
                    Remuestrear
                  </Boton>
                </div>

                <ModalConfirmacion
                  abierto={confirmandoRemuestreo}
                  titulo="¿Remuestrear este estudio?"
                  textoConfirmar="Remuestrear"
                  peligro
                  onConfirmar={remuestrear}
                  onCancelar={() => setConfirmandoRemuestreo(false)}
                >
                  Corea informó que la muestra de {seleccionado.paciente} se desnaturalizó. El estudio vuelve a
                  Pagado y el paciente recibe un aviso para sacar un nuevo turno sin cargo.
                </ModalConfirmacion>
              </Tarjeta>
            </div>
          )}
        </>
      )}
    </>
  )
}