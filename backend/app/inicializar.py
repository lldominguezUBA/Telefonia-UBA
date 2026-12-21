"""Alta local del primer administrador. Nunca publica una ruta de registro."""
import sys
from sqlalchemy.orm import Session

from .acceso import iniciar_admin
from .database import Base, engine


if __name__ == "__main__":
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        try:
            clave = iniciar_admin(db)
        except ValueError as exc:
            sys.exit(str(exc))
    print(clave)
