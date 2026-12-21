const perfiles = new Map(Array.from($('perfil').options, op => [op.value, op.text]))
let editando, sedesAcceso=[]
const seleccion = id => Array.from($(id).selectedOptions, op=>op.value)
const informar = mensaje => $('resultado').textContent=mensaje

function verLista(){
 $('tituloAcceso').textContent='Usuarios y permisos'
 $('permiso').hidden=$('enlazar').hidden=true
 $('cuentas').hidden=$('agregar').hidden=false
}

async function listarAccesos(){
 const [cuentas, sedes]=await Promise.all([api('/accesos'),api('/sedes')])
 sedesAcceso=sedes
 usuarios=cuentas
 mostrarCuentas()
 verLista()
}

function actualizarBloques(elegidos){
 const ids=seleccion('destinos')
 $('rangos').replaceChildren()
 for(const sede of sedesAcceso.filter(s=>ids.includes(s.id))){
  for(const b of sede.bloques){
   $('rangos').add(new Option(b.inicio+' · '+b.dependencia,b.inicio,false,elegidos.includes(b.inicio)))
  }
 }
}

function alcance(){
 const rol=$('perfil').value
 $('ayudaRol').textContent=rol==='admin_sede'?'Solo consulta de métricas, teléfonos e internos de las sedes asignadas.':rol==='superadmin'?'Acceso total a todas las sedes y a la administración de usuarios.':'Rol anterior conservado para esta cuenta.'
 $('alcance').hidden=['superadmin','auditor'].includes(rol)
 $('destinos').required=!$('alcance').hidden
 $('equipo').hidden=rol!=='usuario'
 $('asignado').required=rol==='usuario'
}

function editarAcceso(u){
 editando=u
 informar('')
 $('agregar').hidden=$('cuentas').hidden=true
 $('permiso').hidden=false
 $('correo').value=u?.nombre||''
 $('correo').disabled=!!u
 $('tituloAcceso').textContent=u?'Editar usuario':'Agregar usuario'
 $('perfil').querySelector('[data-anterior]')?.remove()
 if(u&&!['admin_sede','superadmin'].includes(u.rol)){
  const op=new Option(perfiles.get(u.rol)||u.rol,u.rol)
  op.dataset.anterior='1'
  $('perfil').add(op)
 }
 $('perfil').value=u?.rol||'admin_sede'
 $('activo').checked=u?.activo??true
 $('asignado').value=u?.mac||''
 $('destinos').replaceChildren()
 for(const s of sedesAcceso){
  $('destinos').add(new Option(s.direccion,s.id,false,u?.sedes.includes(s.id)||false))
 }
 actualizarBloques(u?.bloques||[])
 alcance()
 $('enlazar').hidden=!u
 $('oid').value=u?.oid||''
 $('vinculo').textContent=u?.oid?'Cuenta vinculada a Microsoft.':
   'Para ingresar con Microsoft, guardá los permisos y vinculá el ID de objeto de Entra.'
}

$('permisos').onclick=async()=>{
 seccion('accesos','permisos')
 informar('Cargando usuarios…')
 try{await listarAccesos();informar('')}catch(e){informar(e.message)}
}
$('cancelar').onclick=()=>{verLista();informar('')}
$('agregar').onclick=()=>editarAcceso(null)
$('perfil').onchange=alcance
$('destinos').onchange=()=>actualizarBloques(seleccion('rangos'))
$('permiso').onsubmit=async e=>{
 e.preventDefault()
 const nombre=editando?.nombre||$('correo').value.trim().toLowerCase()
 const rol=$('perfil').value
 const datos={rol,activo:$('activo').checked,sedes:[],bloques:[],mac:null}
 if(!$('alcance').hidden){
  datos.sedes=seleccion('destinos')
  datos.bloques=seleccion('rangos')
  if(rol==='usuario')datos.mac=$('asignado').value
 }
 if(rol==='superadmin'&&!confirm('¿Otorgar acceso total a '+nombre+', incluida la gestión de usuarios?'))return
 if(editando?.bloques.length && !datos.bloques.length && datos.sedes.length &&
    !confirm('¿Permitir todos los bloques de las sedes seleccionadas?'))return
 try{
  if(editando)await api('/usuarios/'+encodeURIComponent(nombre),'PUT',datos)
  else await api('/accesos','POST',{nombre,...datos})
  await listarAccesos()
  informar('Permisos guardados para '+nombre+'.')
 }catch(err){informar(err.message)}
}
$('enlazar').onsubmit=async e=>{
 e.preventDefault()
 if(!confirm('¿Vincular '+editando.nombre+' con este ID? Se deshabilitará el acceso local y se cerrarán sus sesiones.'))return
 try{
  await api('/usuarios/'+encodeURIComponent(editando.nombre)+'/microsoft','PUT',{oid:$('oid').value.trim()})
  await listarAccesos()
  informar('Cuenta vinculada.')
 }catch(err){informar(err.message)}
}

let usuarios=[]
for(const [rol,nombre] of Object.entries({auditor:'Auditor',usuario:'Usuario',operador:'Operador'}))perfiles.set(rol,nombre)
for(const [rol,nombre] of perfiles)$('filtroRol').add(new Option(nombre,rol))
function mostrarCuentas(){
 $('lista').replaceChildren()
 const texto=$('buscarCuenta').value.trim().toLowerCase()
 for(const u of usuarios){
  const estado=u.activo?'Activa':'Suspendida'
  const sedes=sedesAcceso.filter(s=>u.sedes.includes(s.id)).map(s=>s.direccion).join(' · ')||'Toda la UBA'
  if($('filtroEstado').value&&$('filtroEstado').value!==estado)continue
  if($('filtroRol').value&&$('filtroRol').value!==u.rol)continue
  if(!(u.nombre+' '+sedes).toLowerCase().includes(texto))continue
  const boton=document.createElement('button')
  boton.disabled=u.nombre===$('nombre').textContent
  boton.textContent=u.nombre+(boton.disabled?' (vos)':'')
  boton.onclick=()=>editarAcceso(u)
  const etiqueta=document.createElement('span')
  etiqueta.className=u.activo?'estado activa':'estado'
  etiqueta.textContent=estado
  fila($('lista'),[etiqueta,boton,perfiles.get(u.rol),sedes,u.oid?'Vinculado':'Sin vincular'])
 }
 $('cantidad').textContent=$('lista').childElementCount+' resultados'
}
for(const id of ['buscarCuenta','filtroEstado','filtroRol'])$(id).oninput=mostrarCuentas
