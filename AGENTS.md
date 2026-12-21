# Telefonía UBA

## Objetivo
Desarrollar una plataforma propia de administración de telefonía IP, independiente de FusionPBX.

## Tecnologías
- FreeSWITCH como motor telefónico.
- FastAPI para el backend.
- PostgreSQL como base de datos.
- Docker Compose para la infraestructura.
- Git para control de versiones.

## Entorno de desarrollo
- Host Ubuntu 24.04 LTS.
- VM Debian 12 con IP 192.168.122.109.

## Reglas de desarrollo
- Mantener el código organizado y modular.
- Documentar las funciones de la API.
- No guardar contraseñas en el repositorio.
- No modificar sistemas de producción.
- Solicitar autorización antes de reiniciar servicios.
- Explicar los cambios realizados.
- Verificar el funcionamiento después de cada cambio.

## Objetivos funcionales
- Administración de internos.
- Administración de dispositivos.
- Aprovisionamiento de teléfonos IP.
- Enrutamiento de llamadas.
- Monitoreo en tiempo real.
- Integración con Cisco y Alcatel.

## Prioridad actual
Mientras falta la plantilla de interfaz, trabajar en el backend, el registro SIP,
la asignación de internos y las llamadas entre internos y hacia celulares.
Contemplar Alcatel 4018 y 4038 y Cisco 7821, 8845, 8851, 9841 y 9861.
Verificar edición y firmware antes de afirmar compatibilidad con FreeSWITCH.
