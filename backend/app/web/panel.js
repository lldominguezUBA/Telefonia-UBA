
const $=id=>document.getElementById(id)
let edicion=false, actual='', version=0
function aviso(texto,error=false){$('estado').textContent=texto;$('estado').className=error?'error':''}
async function api(url,method='GET',datos){
 const r=await fetch(url,{method,headers:{'X-UBA':'1','Content-Type':'application/json'},body:JSON.stringify(datos)})
 if(r.status===401 && location.pathname==='/')location.reload()
 if(r.status===204)return
 const d=await r.json()
 if(!r.ok)throw Error(typeof d.detail==='string'?d.detail:'Revisá los datos ingresados.')
 return d
}
function modo(editar){
 seccion('asistente',editar?'editar':'nuevo')
 version++;edicion=editar;actual='';$('f').reset();aviso('')
 $('editar').setAttribute('aria-pressed',editar);$('nuevo').setAttribute('aria-pressed',!editar)
 $('interno').disabled=true
 $('interno').replaceChildren(new Option('Primero elegí la sede',''))
 mostrar(0)
 $('resumen').textContent=$('nota').textContent=''
}
$('nuevo').onclick=()=>modo(false);$('editar').onclick=()=>modo(true)
async function cargar(){
 const [catalogo,sedes]=await Promise.all([api('/modelos'),api('/sedes')])
 for(const [marca,lista] of Object.entries(catalogo)){
  for(const [modelo,nota] of Object.entries(lista)){
   const op=new Option(marca+' '+modelo,JSON.stringify([marca,modelo]))
   op.dataset.nota=nota;$('modelo').add(op)
  }
 }
 for(const s of sedes){
  const nombres=[...new Set(s.bloques.map(b=>b.dependencia))].join(' / ')
  $('sede').add(new Option(nombres+' · '+s.direccion,s.id))
 }
}
$('modelo').onchange=()=>{$('nota').textContent=$('modelo').selectedOptions[0].dataset.nota||''}
$('sede').onchange=async()=>{
 const v=++version,id=$('sede').value,lista=$('interno')
 lista.disabled=true;lista.replaceChildren(new Option('Elegí un interno',''));aviso('')
 if(!id)return
 try{
  for(let inicio=0;;inicio+=200){
   const filas=await api('/sedes/'+id+'/internos?limite=200&inicio='+inicio)
   if(v!==version)return
   for(const i of filas)if(i.activo)lista.add(new Option(i.extension+' · '+i.nombre,i.numero))
   if(filas.length<200)break
  }
  lista.disabled=lista.length===1
  if(lista.disabled)aviso('Esta sede aún no tiene internos activos. Dalo de alta antes de asignar el teléfono.',true)
 }catch(e){aviso(e.message,true)}
}
$('mac').oninput=()=>{if(edicion){version++;actual='';$('textos').hidden=true;aviso('')}}
$('buscar').onclick=async()=>{
 const v=++version
 if(!$('mac').reportValidity())return
 try{
  const d=await api('/telefonos/'+encodeURIComponent($('mac').value.trim()))
  if(v!==version)return
  actual=d.mac;$('textos').hidden=false;aviso('')
  $('resumen').textContent=d.fabricante+' '+d.modelo+' · '+(d.interno||'Sin interno')
  $('descripcion').value=d.descripcion;$('pantalla').value=d.pantalla
 }catch(e){aviso(e.message,true)}
}
$('f').onsubmit=async e=>{
 e.preventDefault()
 const campos=edicion?['mac']:['modelo','mac','interno','pantalla']
 if(!edicion && paso===2 && (!$('sede').reportValidity() || $('interno').disabled))return
 if(!$(campos[paso]).reportValidity())return
 if(!edicion && paso===1 && !/^(?:[0-9a-f]{12}|[0-9a-f]{2}([:-])[0-9a-f]{2}(?:\1[0-9a-f]{2}){4})$/i.test($('mac').value.trim()))return aviso('Ingresá los 12 caracteres hexadecimales de la MAC.',true)
 if(!edicion && paso<3)return mostrar(paso+1)
 if(edicion&&!actual)return $('buscar').click()
 if(!edicion&&!$('interno').value)return aviso('Elegí un interno activo.',true)
 const datos={descripcion:$('descripcion').value,pantalla:$('pantalla').value}
 if(!edicion){
  const [fabricante,modelo]=JSON.parse($('modelo').value)
  Object.assign(datos,{fabricante,modelo,mac:$('mac').value.trim(),sede:$('sede').value,interno:$('interno').value})
 }
 const esAlta=!edicion
 $('guardar').disabled=true
 try{
  const d=await api(edicion?'/telefonos/'+actual:'/telefonos',edicion?'PATCH':'POST',datos)
  if(esAlta && !$('asistente').hidden && !edicion){
   $('f').reset()
   $('busqueda').value=''
   consultar('telefonos')
  }
  notificar(esAlta?'¡Teléfono registrado correctamente!':'¡Cambios guardados!',d)
 }catch(e){aviso(e.message,true)}finally{$('guardar').disabled=false}
}

let paso=0
const etapas=['Modelo','Dirección MAC','Sede e interno','Descripción y pantalla']
function mostrar(n){
 paso=n
 aviso('')
 $('progreso').hidden=edicion
 Array.from($('progreso').children).forEach((el,i)=>el.setAttribute('aria-current',i===n?'step':'false'))
 $('paso').textContent=edicion?'TELÉFONOS':'ALTA DE TELÉFONO · PASO '+(n+1)+' DE 4'
 $('titulo').textContent=edicion?'Editar textos':etapas[n]
 $('catalogo').hidden=edicion||n!==0
 $('direccion').hidden=!edicion&&n!==1
 $('ubicacion').hidden=edicion||n!==2
 $('textos').hidden=edicion||n!==3
 $('buscar').hidden=!edicion
 $('anterior').hidden=edicion||n===0
 $('guardar').textContent=edicion?'Guardar cambios':n===3?'Registrar teléfono':'Siguiente'
 if(!edicion&&n===3){
  $('resumen').textContent=[$('modelo').selectedOptions[0].text,$('mac').value,
   $('sede').selectedOptions[0].text,$('interno').selectedOptions[0].text].join(' · ')
 }
 $('titulo').focus()
}
$('anterior').onclick=()=>mostrar(paso-1)
$('tema').onclick=()=>{
 const root=document.documentElement
 const oscuro=root.dataset.tema?root.dataset.tema==='oscuro':matchMedia('(prefers-color-scheme: dark)').matches
 root.dataset.tema=oscuro?'claro':'oscuro'
 $('tema').textContent=oscuro?'☾':'☀'
}
$('microsoft').onclick=()=>location.assign('/auth/microsoft')
$('salir').onclick=async()=>{
 try{await api('/auth/salir','POST');location.replace('/')}
 catch(e){alert(e.message)}
}
async function iniciar(){
 const {usuario:cuenta,configurado,laboratorio}=await api('/auth/sesion')
 $('lab').hidden=!laboratorio
 if(!cuenta){
  $('microsoft').disabled=!configurado
  $('mensaje').textContent=location.search.includes('error=acceso')?
   'No pudimos iniciar sesión. Verificá con administración que tu cuenta esté vinculada y activa.':
   configurado?'Acceso exclusivo para usuarios habilitados.':'Falta configurar Microsoft Entra para habilitar el ingreso.'
  return
 }
 $('ingreso').hidden=true
 $('panel').hidden=$('desplegar').hidden=false
 $('salir').hidden=false
 $('nombre').textContent=cuenta.nombre
 const general=cuenta.rol==='superadmin'
 permitirBaja=general
 $('rol').textContent=perfiles.get(cuenta.rol)||cuenta.rol
 for(const id of ['permisos','gestion','nuevo','editar'])$(id).hidden=!general
 if(cuenta.rol==='usuario'){
  $('aviso').hidden=false
  return
 }
 $('menu').hidden=false
 $('metricas').click()
 if(general)try{await cargar()}catch(e){aviso(e.message,true)}
}
$('local').onsubmit=async e=>{
 e.preventDefault()
 const clave=$('clave').value
 $('clave').value=''
 try{
  const r=await fetch('/auth/laboratorio',{method:'POST',headers:{'Content-Type':'application/json','X-UBA':'1'},
   body:JSON.stringify({nombre:$('login').value.trim().toLowerCase(),clave})})
  if(!r.ok)throw Error('Revisá tu cuenta y clave de laboratorio.')
  location.replace('/')
 }catch(err){$('errorLocal').textContent=err.message}
}
document.addEventListener('DOMContentLoaded',()=>{
iniciar().catch(e=>$('mensaje').textContent=e.message)
})

$('desplegar').onclick=()=>{
 const cerrar=!$('lateral').hidden
 $('lateral').hidden=cerrar
 $('panel').classList.toggle('cerrado',cerrar)
 $('desplegar').setAttribute('aria-expanded',String(!cerrar))
}
