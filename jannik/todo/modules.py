class Usuario:
    def __init__(self, nombre, email, contraseña, fecha_registro, activo, rol="Cliente"):
        self.nombre = nombre
        self.email = email
        self.contraseña = contraseña
        self.fecha_registro = fecha_registro
        self.activo = activo
        self.rol = rol