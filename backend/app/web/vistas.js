function seccion(id,boton){
 for(const vista of ['asistente','inventario','accesos','aviso'])$(vista).hidden=vista!==id
 $('progreso').hidden=true
 for(const op of $('menu').querySelectorAll('button'))op.setAttribute('aria-pressed',String(op.id===boton))
}
function fila(destino,valores,tipo='td'){
 const tr=document.createElement('tr')
 for(const valor of valores){
  const td=document.createElement(tipo)
  if(valor instanceof Node)td.append(valor)
  else td.textContent=valor??'Sin datos'
  tr.append(td)
 }
 destino.append(tr)
}
const vistas={
 metricas:{url:'/monitoreo/sedes',columnas:['Sede','Dirección','Teléfonos','Registrados','Sin registro','Llamadas activas'],
  campos:s=>[s.dependencias.join(' · '),s.direccion,s.telefonos,s.registrados,s.sin_registro,s.simultaneas]},
 telefonos:{url:'/dispositivos',columnas:['Fabricante','Modelo','MAC','Interno'],
  campos:d=>[d.fabricante,d.modelo,d.mac,d.interno?.slice(-5)||'Sin asignar']},
 internos:{url:'/internos',columnas:['Interno','Número completo','Nombre','Sede','Estado'],
  campos:i=>[i.extension,i.numero,i.nombre,i.sede,i.activo?'Activo':'Inactivo']}
}
let permitirBaja=false
let vistaActual,datosVista=[],peticion=0
function filtrarVista(){
 const texto=$('busqueda').value.toLowerCase().trim()
 const filas=datosVista.filter(f=>f.join(' ').toLowerCase().includes(texto))
 $('filas').replaceChildren()
 for(const f of filas){
  if(vistaActual==='telefonos' && permitirBaja){
   const boton=document.createElement('button')
   boton.textContent='Eliminar'
   boton.className='eliminar'
   boton.setAttribute('aria-label','Eliminar teléfono '+f[2])
   boton.onclick=()=>solicitarBaja(f)
   fila($('filas'),[...f,boton])
  }else fila($('filas'),f)
 }
 $('total').textContent=filas.length+' resultados'
}
async function consultar(id){
 const turno=++peticion
 seccion('inventario',id)
 if(vistaActual!==id)$('busqueda').value=''
 vistaActual=id
 const vista=vistas[id]
 $('encabezado').textContent=$(id).textContent
 $('columnas').replaceChildren()
 const columnas=[...vista.columnas]
 if(id==='telefonos' && permitirBaja)columnas.push('Acciones')
 fila($('columnas'),columnas,'th')
 datosVista=[]
 filtrarVista()
 $('errorVista').textContent='Consultando…'
 try{
  const datos=[]
  if(id==='metricas')datos.push(...(await api(vista.url)).sedes)
  else for(let inicio=0;;inicio+=200){
   const pagina=await api(vista.url+'?inicio='+inicio+'&limite=200')
   if(turno!==peticion)return
   datos.push(...pagina)
   if(pagina.length<200)break
  }
  if(turno!==peticion)return
  datosVista=datos.map(vista.campos)
  filtrarVista()
  $('errorVista').textContent=datos.length?'':'No hay registros en tu alcance.'
 }catch(e){if(turno===peticion)$('errorVista').textContent=e.message}
}
for(const id of Object.keys(vistas))$(id).onclick=()=>consultar(id)
$('actualizar').onclick=()=>consultar(vistaActual)
$('busqueda').oninput=filtrarVista

let temporizador, pendiente
function notificar(mensaje,equipo){
 clearTimeout(temporizador)
 $('notificacion').hidden=false
 $('mensajeExito').textContent=mensaje
 $('detalleExito').textContent=equipo.fabricante+' '+equipo.modelo+' · '+equipo.mac
 temporizador=setTimeout(()=>$('notificacion').hidden=true,5500)
}
$('cerrarExito').onclick=()=>$('notificacion').hidden=true

function solicitarBaja([fabricante,modelo,mac,interno]){
 pendiente={fabricante,modelo,mac}
 $('notificacion').hidden=true
 $('equipoBaja').textContent=fabricante+' '+modelo+' · MAC '+mac+' · Interno '+interno
 $('errorBaja').textContent=''
 $('baja').showModal()
}
$('cancelarBaja').onclick=()=>$('baja').close()
$('baja').oncancel=e=>{
 if($('confirmarBaja').disabled)e.preventDefault()
}
$('confirmarBaja').onclick=async()=>{
 $('cancelarBaja').disabled=$('confirmarBaja').disabled=true
 try{
  await api('/telefonos/'+encodeURIComponent(pendiente.mac),'DELETE')
  $('baja').close()
  notificar('¡Teléfono eliminado correctamente!',pendiente)
  consultar('telefonos')
 }catch(e){
  $('errorBaja').textContent=e.message
 }finally{
  $('cancelarBaja').disabled=$('confirmarBaja').disabled=false
 }
}
