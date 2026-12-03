-- WP01: the FastAPI Users table. Columns follow SQLAlchemyBaseUserTableUUID.
CREATE TABLE users (
    id uuid PRIMARY KEY,
    email varchar(320) NOT NULL,
    hashed_password varchar(1024) NOT NULL,
    is_active boolean NOT NULL DEFAULT true,
    is_superuser boolean NOT NULL DEFAULT false,
    is_verified boolean NOT NULL DEFAULT false
);
CREATE UNIQUE INDEX users_email ON users (email);
