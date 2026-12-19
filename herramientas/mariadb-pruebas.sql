-- Bases vacías para correr las pruebas contra MariaDB (las pruebas las borran en cada corrida).
-- Docker ejecuta este archivo solo la primera vez que crea la base de desarrollo.
CREATE DATABASE IF NOT EXISTS bitacora_pruebas CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE DATABASE IF NOT EXISTS bitacora_pruebas2 CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
GRANT ALL PRIVILEGES ON bitacora_pruebas.* TO 'bitacora'@'%';
GRANT ALL PRIVILEGES ON bitacora_pruebas2.* TO 'bitacora'@'%';
