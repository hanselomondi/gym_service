-- Keycloak gets its own database and user; its tables never mix with the app's.
CREATE ROLE keycloak LOGIN PASSWORD 'keycloak';
CREATE DATABASE keycloak OWNER keycloak;
