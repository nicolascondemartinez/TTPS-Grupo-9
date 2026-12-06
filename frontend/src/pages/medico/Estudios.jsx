import EncabezadoPagina from '../../components/EncabezadoPagina.jsx'
import HistorialEstudios from '../../components/HistorialEstudios.jsx'

// Médico tratante: estudios de sus pacientes y descarga de los informes.
export default function EstudiosMedico() {
  return (
    <>
      <EncabezadoPagina etiqueta="Médico tratante" titulo="Estudios" />
      <HistorialEstudios mostrarPaciente textoVacio="Todavía no hay estudios de tus pacientes." />
    </>
  )
}