import EncabezadoPagina from '../../components/EncabezadoPagina.jsx'
import HistorialEstudios from '../../components/HistorialEstudios.jsx'

// Paciente: sus estudios y la descarga del informe (escenarios "Consultar el historial de estudios" y "Descargar el resultado").
export default function Resultados() {
  return (
    <>
      <EncabezadoPagina etiqueta="Estudios" titulo="Resultados" />
      <HistorialEstudios textoVacio="Todavía no tenés estudios. Cuando tu médico te dé de alta uno, lo vas a ver acá." />
    </>
  )
}