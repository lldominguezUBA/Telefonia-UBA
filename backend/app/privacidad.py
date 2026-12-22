"""Permisos de archivos privados del laboratorio."""
import os


def privado(ruta):
    if ruta.is_symlink():
        return False
    if os.name != "nt":
        info = ruta.stat()
        return info.st_uid == os.getuid() and not info.st_mode & 0o077

    import win32api
    import win32security as sec
    import pywintypes
    try:
        if ruta.is_junction():
            return False
        token = sec.OpenProcessToken(win32api.GetCurrentProcess(), 8)
        try:
            sid = sec.GetTokenInformation(token, sec.TokenUser)[0]
        finally:
            token.Close()
        descriptor = sec.GetFileSecurity(str(ruta), sec.OWNER_SECURITY_INFORMATION |
                                         sec.DACL_SECURITY_INFORMATION)
        acl = descriptor.GetSecurityDescriptorDacl()
        if descriptor.GetSecurityDescriptorOwner() != sid or not acl or not acl.GetAceCount():
            return False
        # SYSTEM, Administradores locales y OWNER RIGHTS.
        permitidos = {"S-1-5-18", "S-1-5-32-544", "S-1-3-4", sec.ConvertSidToStringSid(sid)}
        for i in range(acl.GetAceCount()):
            ace = acl.GetAce(i)
            if ace[0][0] != sec.ACCESS_ALLOWED_ACE_TYPE or sec.ConvertSidToStringSid(ace[2]) not in permitidos:
                return False
        return True
    except pywintypes.error:
        return False


def proteger_prueba(ruta):
    """Configura una ACL exclusiva en un recurso temporal de prueba."""
    if os.name == "nt":
        import subprocess
        sid = subprocess.check_output(["whoami", "/user", "/fo", "csv", "/nh"],
                                      text=True).strip().split('","')[-1].strip('"')
        permiso = "(OI)(CI)F" if ruta.is_dir() else "F"
        subprocess.run(["icacls", ruta, "/inheritance:r", "/grant:r",
                        f"*{sid}:{permiso}"], check=True, stdout=subprocess.DEVNULL)
    else:
        ruta.chmod(0o700 if ruta.is_dir() else 0o600)
